# SiteParakh: build plan (Python package `sightline`)

This is the working plan for Sightline's Kaya AI Grand Challenge entry (Track 02, Contextual Intelligence, Students division). It replaces the pre-build draft in [BUILD_PLAN_original.md](BUILD_PLAN_original.md), and records what was decided, what was built and what is left. The story of *how* it went is in [BUILD_LOG.md](BUILD_LOG.md).

**Deadline:** 6 Dec 2026, 11:45 PM IST.

---

## 1. Pitch

A site engineer photographs an equipment label. In about six seconds Sightline answers four questions: **is it the approved item, from an approved make, with a listed ISI licence, in the right place?** Every answer cites its evidence (photo region, PO row, submittal page, makes-list page/row, BIS record and date, location tag), carries a confidence, and goes to a person when unsure. It never reports a value it cannot point to on the photo. It is an **MCP server + REST API + mobile web app**, so an orchestrator like Kaya's Amber can call it, and it produces the handover asset register as a by-product.

After the check it says **what should happen next** (who installs, holds, moves or re-photographs the item, with a draft non-conformance report for a FAIL), answers **what is planned for this spot** from a scanned location tag, and turns a site-walk recording into **a log of what was decided**, each decision tied to the item and the moment it was said.

**Design rule:** *the model reads; plain code decides; a person has the last word.*

### Track 02 fit (the four directions in the brief)

| Direction in the brief | What Sightline does | Status |
|---|---|---|
| *Is this the right thing, in the right place?* | Label photo vs PO line, submittal, approved makes, BIS licence and the scanned location tag | ✅ |
| *What should happen next?* | `next_steps` on every result (role, instruction, blocks install, evidence); NCR draft for a FAIL, issued only after a person confirms | ✅ 5 Dec |
| *Where is it, and what is around it?* | Room status from a scanned tag: planned items VERIFIED / NEEDS_ATTENTION / FOUND_ELSEWHERE / NOT_SEEN_YET, plus items there that belong elsewhere; gate delivery count (COMPLETE / SHORT / OVER) | ✅ 5 Dec |
| *What was decided?* | Site-walk recording (synthetic voices) → transcript → decisions, each quoting the moment it was said, linked to the item, the open check and the NCR; unmatched references flagged, not guessed | ✅ 5 Dec; live Haiku extraction recorded and 6/6 decisions checked |

The brief's own three situations map to: the chiller on the wrong floor → L31 check + room status of both plant rooms; two items short at the gate → `check_delivery`; the warehouse lead who can't find material → room status of `CABLE-STORE` (stores are locations like any other).

## 2. Challenge requirements → where they are met

| Requirement | Met by | Where |
|---|---|---|
| Structured JSON output | Pydantic models, exported JSON Schemas | `sightline/schemas.py`, `schemas/` |
| Callable by another agent | MCP server, 15 tools (stdio + streamable HTTP `/mcp`); REST + OpenAPI | `sightline/mcp_server.py`, `sightline/api.py` |
| Sources for every answer | `evidence[]` on every field verdict, make, licence and location check | `sightline/verify/` |
| Confidence + human handoff | Per-field + overall confidence; NEEDS_REVIEW; review queue; FAILs confirmed by a person | `verify/confidence.py`, `verify/engine.py`, `service.review` |
| Never invent vendors/models | No-invention guard: values must align to OCR text, otherwise dropped | `perception/guard.py`, `perception/align.py` |
| Works on unseen inputs | Label-level dev/test split, test run once; real public photos | `eval/` |
| README with simple setup | Offline mode with recorded responses, so no keys are needed | `README.md`, `cache/` |
| Models named, cost + latency per run | In every result, in the action log, and summarised in the eval | `eval/report.md` |
| Track 02: no tracking of people | Rekognition face blur; large face → reject; no people in data | `perception/privacy.py` |
| Track 02: show where answers came from | Boxes on the photo; document viewer; action log | `sightline/web/index.html` |
| Track 02: flag unmatched, don't guess | UNMATCHED / AMBIGUOUS match states; unresolved references in recorded decisions | `verify/match.py`, `decisions/` |
| Track 02: cite the moment in a recording | Every decision carries recording id, start/end time and the verbatim quote | `decisions/` |
| Track 02: synthetic voices only | Demo recordings are generated with a text-to-speech voice from a written script; speakers are roles (S1 site engineer), never names | `data/recordings/` |
| Use AWS | Lambda, CloudFront, S3, DynamoDB, Textract, Rekognition, SSM, ECR, IAM, CloudWatch | `deploy/aws/` |

## 3. Architecture

![architecture](img/architecture.png)

| Layer | Choice | Reason |
|---|---|---|
| Privacy | Rekognition `DetectFaces` → blur; OpenCV Haar fallback offline | Runs before anything is stored or sent to a model |
| Quality | Laplacian blur, glare fraction, exposure → `quality` 0–1 | Caps field confidence on poor photos (`Q_MIN`, `Q_REF`) |
| OCR | Textract `DetectDocumentText`, contrast retry | Word boxes become evidence, and the guard checks values against them |
| Reader | `claude-haiku-5-5` with structured outputs; `claude-sonnet-5-5` when > 30% of critical fields are weak | Haiku is accurate enough on clean labels at about $0.0006 a read; Sonnet only where it pays |
| Guard | Fuzzy alignment (rapidfuzz ≥ 85) with confusable-aware normalisation | Removes model invention; attaches boxes |
| Decide | match → rules → makes → BIS → location → confidence → verdict, all plain Python | Deterministic, testable and explainable. No model call can flip a verdict |
| Store | `LocalStore` (files) / `AwsStore` (DynamoDB + S3) behind one interface | Same code locally and on Lambda |
| Interfaces | FastAPI (REST + static UI) with the MCP app mounted at `/mcp`; Mangum for Lambda | One image, one URL |

### Thresholds (`config/thresholds.yaml`, tuned on dev only)

`T_PASS 0.80` · `T_FAIL 0.70` · `Q_MIN 0.45` · `Q_REF 0.70` · `MATCH_MIN 0.85` · `MATCH_GAP 0.10` · `ALIGN_MIN 85` · `FACE_REJECT_FRAC 0.05` · `FALLBACK_LOW_FRAC 0.30`

### Verdict logic

- **FAIL**: a critical field MISMATCH at confidence ≥ T_FAIL, an unapproved make, an inactive licence, or the wrong place. The item still goes to the review queue for confirmation.
- **PASS**: matched record, every critical field MATCH, approved make, licence listed active or not required, right place, and overall confidence ≥ T_PASS.
- **NEEDS_REVIEW**: everything else, including AMBIGUOUS/UNMATCHED records, unsure fields, licence NOT_FOUND, and poor photos.

## 4. Contracts

All are in `sightline/schemas.py` and exported to `schemas/*.schema.json`: `BBox`, `ExtractedField`, `LabelReading`, `Project`, `FieldVerdict`, `VerificationResult`, `ActionLogEntry`, `ReviewDecision`, `DeliveryCheck`. Every evidence item has the same shape: `type` (photo / document / bis_record / location_tag), plus `image_id`+`bbox`+`raw_text`, or `doc`+`page`+`row`+`url`, or `retrieved_at`, and a `note`.

## 5. Interfaces

**MCP tools (15):** `read_label`, `find_record`, `verify_item`, `check_cml_licence`, `get_review_queue`, `record_review_decision`, `get_asset_register`, `get_action_log`, `check_delivery`, `get_ncr_draft`, `get_room_status`, `extract_site_decisions`, `get_decision_log`, `confirm_site_decision`, `get_project`. Errors are raised as `ToolError` (`isError: true`). Over HTTP, `image_path` is confined to `data/images/`; over stdio it is open. DNS-rebinding protection is on for localhost and relaxed on the public deployment, where CloudFront plus the origin secret guard access.

**REST:** see the table in the README. The UI is one HTML file. Its deep links (`?result=`, `?tab=`, `?sample=`, `?shot=1`, `?still=1`) exist for screenshots and the demo video.

## 6. Data

See [data/README.md](../data/README.md). In short:

- **Demo project:** approved makes from IIT Kanpur's tender PDFs; synthetic PO lines, submittals, delivery notes and locations.
- **Synthetic labels:** 39 labels across 10 types, 88 photos, 23 with planted problems, split dev/test by label.
- **Adversarial:** 9 cases.
- **Real photos:** 60 public motor-nameplate reads, a 12-photo disagreement audit, and a separate ten-photo hand transcription with [source images](../eval/real_photo_blind_report.md). The same ten photos also drive [30 sample-approval decisions](../eval/real_photo_decisions_report.md); sample PO and room records are not real buyer records.
- **BIS:** dated snapshot, because the public portal sits behind a CAPTCHA ([NOTES](../data/bis_snapshot/NOTES.md)).

## 7. Testing

| Layer | What | Status |
|---|---|---|
| Unit | normalise (units, confusables), rules, makes + aliases, BIS format and lookup, confidence, guard | ✅ |
| End-to-end offline | REST verify/read/review/register/delivery/docs; MCP `tools/list` + `tools/call` over HTTP; schema validation of every response; path confinement (REST samples, docs, MCP `image_path`) | ✅ |
| Replay | the whole held-out **test** split from recorded responses, asserting 0 false PASS | ✅ |
| Eval (live) | dev, test, adversarial, public-60, hand audit → `eval/report.md` | ✅ |
| Real-photo decisions (offline replay) | Ten physical public photos × matching sample approval, wrong sample room and wrong 110 V approval; real reader replay through the production verifier; [photos and outcomes](../eval/real_photo_decisions_report.md) | ✅ 0 false PASS, 0 false FAIL; 4 PASS, 19 FAIL, 7 review |
| Container | Lambda image in the runtime emulator: health, verify PASS/FAIL, MCP twice, UI | ✅ |
| Live AWS | https://dzmiyttaowyci.cloudfront.net: health, UI, hero video from S3, verify PASS (L07) and FAIL (L25 unapproved make), MCP `tools/list` + `verify_item` (L31 wrong place → FAIL), review queue, a never-seen photo checked live (Textract + Haiku, PASS, $0.003, 8.4 s), direct Lambda URL refused (403) | ✅ 3 Dec |
| Manual QA | phone upload, camera capture, review flow, CSV export | ✅ locally (browser pane) |

`OFFLINE=1 pytest -q tests` → **204 passed** (5 Dec: real-label-format, next-step / NCR / room, decision-log, real-record, real-photo scoring, and REST / MCP integration checks).

## 8. Results ([synthetic and public reader report](../eval/report.md), [real-photo decision report](../eval/real_photo_decisions_report.md))

0 false PASS in dev (55) and held-out test (33) · FAIL precision 100% · planted problems caught 100% · good items auto-PASS 83–85% · review rate 24–35% · adversarial 9/9 · previously unaudited physical photo subset: 34/36 printed fields correct, two misses, four correct abstentions · 30 real-photo-to-sample-approval decision cases: 0 false PASS, 19 FAIL, 7 review, 4 PASS · other public-photo audits exposed unit and pole errors · $0.0039 and 5.6 s median per check.

## 9. Remaining work to submission

| # | Task | Owner | Status |
|---|---|---|---|
| 1 | Deploy to AWS (`deploy/aws/deploy.py`), ap-south-1 → **https://dzmiyttaowyci.cloudfront.net** | Claude | ✅ 3 Dec |
| 2 | Live smoke test (REST, MCP, UI, a never-seen photo) | Claude | ✅ 3 Dec |
| 3 | GitHub repo [afreenorbit/sightline](https://github.com/afreenorbit/sightline) (public), pushed; offline suite currently passes 204 tests | team + Claude | ✅ 5 Dec |
| 4 | Auto-deploy: every push to `main` → tests → live (`.github/workflows/deploy.yml`, OIDC role from `deploy/aws/github_oidc.py`) | Claude | ✅ 3 Dec: role created, workflow live; see the Actions tab |
| 4b | AWS console screenshots (Lambda, CloudFront, DynamoDB items, CloudWatch log) into `docs/img/` + README | team (needs console sign-in) | ⏳ |
| 4c | Team names and affiliations in the README and Devpost | team | ⏳ |
| 4d | Move deploys off the root account to an IAM user/SSO role; set an AWS Budget alert and an Anthropic spend limit | team | ⏳ |
| 5 | Demo video ≤ 5 min (script below) | team | ⏳ |
| 6 | Deck, 8–10 slides (outline below) | team | ⏳ |
| 7 | Devpost form: Track 02, Students, repo, video, deck | team | ⏳ |
| 8 | **What was decided?** Site-walk recording → decision log (design in §13): synthetic recording `walk_01` (77 s, TTS), transcript parser, guard, resolver, links + conflict notes, confirmation, 3 MCP tools, REST, 10 tests | Claude | ✅ 5 Dec, built and tested with a stubbed reader |
| 8b | Record the live Claude response for `walk_01` so offline mode can replay it; check the reading against `data/recordings/truth/walk_01.json` | Claude | ✅ 5 Dec; 6/6 decisions |
| 9 | **What should happen next?** `next_steps` + NCR draft; **room status** from a scanned tag | Claude | ✅ 5 Dec |
| 10 | Flaw hunt on real label formats: HP read as kW, look-alike makes, rating out of frame, 240/415 V, thousands separators, injection false alarms, privacy fail-closed | Claude | ✅ 5 Dec |
| 11 | UI: show next steps as the main action on a result, NCR draft view, "scan a room tag" view, decision log with the recording player (`/v1/recordings/walk_01/audio`, jump to each decision's `start_s`); tool count 10 → 15 | Codex (UI) | ◐ next steps, NCR and recording done; room tag view pending |
| 12 | Product name: SiteParakh in the UI and README; Python package retains `sightline` | owner + Codex | ✅ 5 Dec |
| 13 | Re-run the live eval so `eval/report.md` reflects the 5 Dec rules (a few dollars) | owner's OK | ⏳ |
| 14 | Update tool and test counts in the public README and build plan | Codex | ✅ 5 Dec |

## 10. Demo video script (≤ 5 min)

1. **0:00–0:30 Problem.** Substituted or wrong equipment gets found late, and fixing it means rework. Today's check is a person, a nameplate and a printout.
2. **0:30–1:00 What Sightline is.** One photo, four questions, every answer cited, a person for anything uncertain. Callable over MCP.
3. **1:00–1:50 PASS.** DG set (L07): the boxes on the photo, each field against the submittal page, the makes list page/row, the asset-register row.
4. **1:50–2:40 Two FAILs, and what happens next.** Chiller on the wrong floor (L31): hold, move to L4, scan there; the L4 room status shows its chiller "found elsewhere". MCB from an unapproved make (L25), citing IIT Kanpur's list, and its NCR draft waiting for a QA/QC engineer.
5. **2:40–3:20 What was decided.** Play 20 s of the synthetic site-walk recording; the decision log shows "move the chiller to L4 on Thursday" linked to the L31 check, and "that pump" flagged as ambiguous instead of guessed.
6. **3:20–3:50 Honesty.** Hard photo → unsure fields go to review, not guessed. Prompt injection on the label → FAIL anyway. Large face → upload rejected.
7. **3:50–4:20 Agent call + proof.** An MCP client calls `verify_item`, `get_room_status` and `get_decision_log`. Eval table: 0 false PASS on the held-out test set, 9/9 adversarial, real-photo audit with 0 invented values, $0.004 and 5.6 s per check.
8. **4:20–5:00 Fit with Kaya.** Amber knows what was ordered and when it ships. Sightline tells it what is actually on site, where, what was decided about it, and what someone should do next.

## 11. Deck outline (10 slides)

1. Title: *Sightline. The site, seen against the system.* Team and affiliations.
2. The problem: three paper approvals, one nameplate, no check at install.
3. Why existing tools miss it: submittal review happens before delivery; asset capture records the label but doesn't check it.
4. Product: the four Track 02 questions on one slide. PASS / FAIL / NEEDS_REVIEW with next steps; room status; decision log.
5. How it works: the model reads, code decides, a person has the last word (diagram).
6. Trust: citations, confidence, the no-invention guard, abstention, review queue, action log, privacy.
7. Results: eval table, held-out test, adversarial, real-photo audit.
8. Cost and speed: models named, $/check, seconds/check, AWS services.
9. Integration: 15 MCP tools, JSON schemas, asset register, delivery check, NCR draft, decision log.
10. Limits and next steps: real install photos, BIS data access, more equipment types, engraved plates.

## 12. Risks

| Risk | Mitigation |
|---|---|
| Model invents a value | Guard drops it; the verdict is computed by code; adversarial A03/A04 |
| Prompt injection on a label | The verdict ignores model opinions; A01/A02 |
| Photo of a person | Blur, or reject when large; A08/A09 |
| BIS not automatable | Dated snapshot with honest wording; NOT_FOUND goes to review |
| Judges can't run it | Offline mode with recorded responses; hosted URL |
| Lambda + MCP session manager lifecycle | Per-event-loop manager, Mangum `lifespan="off"`; tested in the emulator |
| Overfitting thresholds | Tuned on dev only; test run once; label-level split |
| Cost leak on a public URL | ~$0.004/check; AWS Budget + Anthropic spend limit; idempotent results |
| A decision is "heard" that was never said | Every decision must quote a span that is really in the transcript, or it is dropped (same guard idea as OCR alignment) |
| A spoken reference is linked to the wrong item | References are resolved by code against tags, PO lines and locations; two candidates → AMBIGUOUS, none → UNMATCHED, both go to a person |

## 13. Design: what was decided (site-walk recordings)

**The moment it covers.** On a site walk the engineer says "the L3 chiller goes up to L4 on Thursday, crane is booked" or "we'll take the Havells MCBs on concession, the consultant agreed on the call". None of it reaches the system, so the hold tag stays on, the NCR stays open, and a week later nobody remembers who agreed what.

**Pipeline** (same rule: the model reads, code decides, a person confirms):

1. **Recording → transcript.** Input contract: WebVTT with timestamps and speaker labels (`S1`, `S2`; roles, never names). Speech-to-text is a plug-in step: Amazon Transcribe on AWS (needs the owner's go-ahead; about $0.024 a minute) or any phone dictation. The demo recordings are generated with a text-to-speech voice from a written script, so the transcript is exact and labelled as such.
2. **Transcript → candidate decisions** (Claude Haiku, structured output): decision type (MOVE, ACCEPT_BY_CONCESSION, REJECT_AND_RETURN, REPLACE, HOLD, RELEASE_HOLD, RESHOOT, OTHER), the words used to name the item, who is to act (a role), when, and the verbatim quote with its segment ids.
3. **Guard** (code): the quote must be found in the cited segments, or the decision is dropped and logged. Nothing is paraphrased into the record.
4. **Resolve references** (code): asset tags, PO lines, location ids and names, equipment type + make + location → one PO line (MATCHED), several (AMBIGUOUS, with candidates) or none (UNMATCHED). No guessing.
5. **Link** (code): attach the latest check result for that item, its verdict and NCR ref; note conflicts (e.g. "accept on concession" for an item whose FAIL is a wrong rating, which needs the consultant's written approval).
6. **Record** as `PENDING_CONFIRMATION`. A person confirms or rejects each decision; only confirmed decisions show as decided. The action log keeps both.

**Contracts:** `SiteDecision` (id, recording id, start/end seconds, speaker role, quote, type, actor role, due, reference text, resolution status, linked PO line/tag/location/result, confidence, status) and `DecisionLog`. **Tools:** `extract_site_decisions(project_id, recording_id | transcript_vtt)`, `get_decision_log(project_id)`, `confirm_site_decision(decision_id, confirm, reviewer)`. **REST:** `POST /v1/decisions/extract`, `GET /v1/decisions`, `POST /v1/decisions/{id}/confirm`, `GET /v1/recordings[/{id}[/audio]]`. **Code:** `sightline/decisions/` (transcript, reader, resolve), `synth/build_recordings.py`.

**How a reference resolves** (all code, `decisions/resolve.py`): an asset tag or "PO-xxxx line n" wins outright. Otherwise the words must name a kind of equipment; any descriptive word that no order line of that kind carries ("fire", "jockey") makes it UNMATCHED rather than a near miss; a make narrows by order line or by what a check actually saw on the label; a destination ("up to level four") picks the line planned there; a place ("the chiller in the level three plant room") prefers what a check found there over what was only planned there. One line left → MATCHED; several → AMBIGUOUS unless the words are plural ("the Havells MCBs"). **Data:** `data/recordings/` with the script, the synthetic audio and the VTT, plus truth (expected decisions and resolutions) for a small eval: decisions found, invented decisions (must be 0), references resolved correctly, ambiguous ones flagged.
