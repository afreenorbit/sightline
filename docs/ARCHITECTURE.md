# SiteParakh architecture and evidence

This public guide describes the implemented system and its evaluation. The [README](../README.md) has the product overview and headline results.

---

## 1. Pitch

A site engineer photographs an equipment label. In about six seconds SiteParakh answers four questions: **is it the approved item, from an approved make, with a listed ISI licence, in the right place?** Every answer cites its evidence (photo region, PO row, submittal page, makes-list page/row, BIS record and date, location tag), carries a confidence, and goes to a person when unsure. It never reports a value it cannot point to on the photo. It is an **MCP server + REST API + mobile web app**, so an orchestrator like Kaya's Amber can call it, and it produces the handover asset register as a by-product.

After the check it says **what should happen next** (who installs, holds, moves or re-photographs the item, with a draft non-conformance report for a FAIL), answers **what is planned for this spot** from a scanned location tag, and turns a site-walk recording into **a log of what was decided**, each decision tied to the item and the moment it was said.

**Design rule:** *the model reads; plain code decides; a person has the last word.*

### Track 02 fit (the four directions in the brief)

| Direction in the brief | What SiteParakh does | Status |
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

![SiteParakh architecture](img/architecture.svg)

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

**REST:** OpenAPI is available at `/docs` on the running app. The UI is one HTML file. Its deep links (`?result=`, `?tab=`, `?sample=`, `?shot=1`, `?still=1`) exist for screenshots and the demo video.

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

`OFFLINE=1 pytest -q tests` → **208 passed** (5 Dec: real-label-format, next-step / NCR / room, decision-log, real-record, real-photo scoring, guarded crop recheck, and REST / MCP integration checks).

## 8. Results ([synthetic and public reader report](../eval/report.md), [real-photo decision report](../eval/real_photo_decisions_report.md))

0 false PASS in dev (55) and held-out test (33) · FAIL precision 100% · planted problems caught 100% · good items auto-PASS 83–85% · review rate 24–35% · adversarial 9/9 · previously unaudited physical photo subset: 34/36 printed fields correct, two misses, four correct abstentions · 30 real-photo-to-sample-approval decision cases: 0 false PASS, 19 FAIL, 7 review, 4 PASS · other public-photo audits exposed unit and pole errors · $0.0039 and 5.6 s median per check.
