# Sightline: build plan (as built)

This is the working plan for Sightline's Kaya AI Grand Challenge entry (Track 02, Contextual Intelligence, Students division). It replaces the pre-build draft in [BUILD_PLAN_original.md](BUILD_PLAN_original.md), and records what was decided, what was built and what is left. The story of *how* it went is in [BUILD_LOG.md](BUILD_LOG.md).

**Deadline:** 6 Dec 2026, 11:45 PM IST.

---

## 1. Pitch

A site engineer photographs an equipment label. In about six seconds Sightline answers four questions: **is it the approved item, from an approved make, with a listed ISI licence, in the right place?** Every answer cites its evidence (photo region, PO row, submittal page, makes-list page/row, BIS record and date, location tag), carries a confidence, and goes to a person when unsure. It never reports a value it cannot point to on the photo. It is an **MCP server + REST API + mobile web app**, so an orchestrator like Kaya's Amber can call it, and it produces the handover asset register as a by-product.

**Design rule:** *the model reads; plain code decides; a person has the last word.*

## 2. Challenge requirements → where they are met

| Requirement | Met by | Where |
|---|---|---|
| Structured JSON output | Pydantic models, exported JSON Schemas | `sightline/schemas.py`, `schemas/` |
| Callable by another agent | MCP server, 10 tools (stdio + streamable HTTP `/mcp`); REST + OpenAPI | `sightline/mcp_server.py`, `sightline/api.py` |
| Sources for every answer | `evidence[]` on every field verdict, make, licence and location check | `sightline/verify/` |
| Confidence + human handoff | Per-field + overall confidence; NEEDS_REVIEW; review queue; FAILs confirmed by a person | `verify/confidence.py`, `verify/engine.py`, `service.review` |
| Never invent vendors/models | No-invention guard: values must align to OCR text, otherwise dropped | `perception/guard.py`, `perception/align.py` |
| Works on unseen inputs | Label-level dev/test split, test run once; real public photos | `eval/` |
| README with simple setup | Offline mode with recorded responses, so no keys are needed | `README.md`, `cache/` |
| Models named, cost + latency per run | In every result, in the action log, and summarised in the eval | `eval/report.md` |
| Track 02: no tracking of people | Rekognition face blur; large face → reject; no people in data | `perception/privacy.py` |
| Track 02: show where answers came from | Boxes on the photo; document viewer; action log | `sightline/web/index.html` |
| Track 02: flag unmatched, don't guess | UNMATCHED / AMBIGUOUS match states | `verify/match.py` |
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

**MCP tools (10):** `read_label`, `find_record`, `verify_item`, `check_cml_licence`, `get_review_queue`, `record_review_decision`, `get_asset_register`, `get_action_log`, `check_delivery`, `get_project`. Errors are raised as `ToolError` (`isError: true`). Over HTTP, `image_path` is confined to `data/images/`; over stdio it is open. DNS-rebinding protection is on for localhost and relaxed on the public deployment, where CloudFront plus the origin secret guard access.

**REST:** see the table in the README. The UI is one HTML file. Its deep links (`?result=`, `?tab=`, `?sample=`, `?shot=1`, `?still=1`) exist for screenshots and the demo video.

## 6. Data

See [data/README.md](../data/README.md). In short:

- **Demo project:** approved makes from IIT Kanpur's tender PDFs; synthetic PO lines, submittals, delivery notes and locations.
- **Synthetic labels:** 39 labels across 10 types, 88 photos, 23 with planted problems, split dev/test by label.
- **Adversarial:** 9 cases.
- **Real photos:** 60 public motor nameplates (MIT), plus a 12-photo hand audit.
- **BIS:** dated snapshot, because the public portal sits behind a CAPTCHA ([NOTES](../data/bis_snapshot/NOTES.md)).

## 7. Testing

| Layer | What | Status |
|---|---|---|
| Unit | normalise (units, confusables), rules, makes + aliases, BIS format and lookup, confidence, guard | ✅ |
| End-to-end offline | REST verify/read/review/register/delivery/docs; MCP `tools/list` + `tools/call` over HTTP; schema validation of every response; path confinement (REST samples, docs, MCP `image_path`) | ✅ |
| Replay | the whole held-out **test** split from recorded responses, asserting 0 false PASS | ✅ |
| Eval (live) | dev, test, adversarial, public-60, hand audit → `eval/report.md` | ✅ |
| Container | Lambda image in the runtime emulator: health, verify PASS/FAIL, MCP twice, UI | ✅ |
| Live AWS | https://dzmiyttaowyci.cloudfront.net: health, UI, hero video from S3, verify PASS (L07) and FAIL (L25 unapproved make), MCP `tools/list` + `verify_item` (L31 wrong place → FAIL), review queue, a never-seen photo checked live (Textract + Haiku, PASS, $0.003, 8.4 s), direct Lambda URL refused (403) | ✅ 3 Dec |
| Manual QA | phone upload, camera capture, review flow, CSV export | ✅ locally (browser pane) |

`OFFLINE=1 pytest -q` → **121 passed**.

## 8. Results (from `eval/report.md`)

0 false PASS in dev (55) and held-out test (33) · FAIL precision 100% · planted problems caught 100% · good items auto-PASS 83–85% · review rate 24–35% · adversarial 9/9 · real-photo audit: 0 wrong values, 0 invented values · $0.0039 and 5.6 s median per check.

## 9. Remaining work to submission

| # | Task | Owner | Status |
|---|---|---|---|
| 1 | Deploy to AWS (`deploy/aws/deploy.py`), ap-south-1 → **https://dzmiyttaowyci.cloudfront.net** | Claude | ✅ 3 Dec |
| 2 | Live smoke test (REST, MCP, UI, a never-seen photo) | Claude | ✅ 3 Dec |
| 3 | GitHub repo [afreenorbit/sightline](https://github.com/afreenorbit/sightline) (public), pushed; a fresh clone passes all 121 tests offline | team + Claude | ✅ 3 Dec |
| 4 | Auto-deploy: every push to `main` → tests → live (`.github/workflows/deploy.yml`, OIDC role from `deploy/aws/github_oidc.py`) | Claude | ✅ 3 Dec: role created, workflow live; see the Actions tab |
| 4b | AWS console screenshots (Lambda, CloudFront, DynamoDB items, CloudWatch log) into `docs/img/` + README | team (needs console sign-in) | ⏳ |
| 4c | Team names and affiliations in the README and Devpost | team | ⏳ |
| 4d | Move deploys off the root account to an IAM user/SSO role; set an AWS Budget alert and an Anthropic spend limit | team | ⏳ |
| 5 | Demo video ≤ 5 min (script below) | team | ⏳ |
| 6 | Deck, 8–10 slides (outline below) | team | ⏳ |
| 7 | Devpost form: Track 02, Students, repo, video, deck | team | ⏳ |

## 10. Demo video script (≤ 5 min)

1. **0:00–0:30 Problem.** Substituted or wrong equipment gets found late, and fixing it means rework. Today's check is a person, a nameplate and a printout.
2. **0:30–1:00 What Sightline is.** One photo, four questions, every answer cited, a person for anything uncertain. Callable over MCP.
3. **1:00–1:50 PASS.** DG set (L07): the boxes on the photo, each field against the submittal page, the makes list page/row, the asset-register row.
4. **1:50–2:40 Two FAILs.** Chiller on the wrong floor (L31); MCB from an unapproved make (L25), citing IIT Kanpur's list.
5. **2:40–3:20 Honesty.** Hard photo → unsure fields go to review, not guessed. Prompt injection on the label → FAIL anyway. Large face → upload rejected.
6. **3:20–3:50 Agent call.** An MCP client calls `verify_item` and gets the same JSON.
7. **3:50–4:30 Proof.** Eval table: 0 false PASS on the held-out test set, 9/9 adversarial, real-photo audit with 0 invented values, $0.004 and 5.6 s per check.
8. **4:30–5:00 Fit with Kaya.** Amber knows what was ordered and when it ships. Sightline tells it whether what got installed is right, on AWS.

## 11. Deck outline (10 slides)

1. Title: *Sightline. The site, seen against the system.* Team and affiliations.
2. The problem: three paper approvals, one nameplate, no check at install.
3. Why existing tools miss it: submittal review happens before delivery; asset capture records the label but doesn't check it.
4. Product: PASS / FAIL / NEEDS_REVIEW screenshots.
5. How it works: the model reads, code decides, a person has the last word (diagram).
6. Trust: citations, confidence, the no-invention guard, abstention, review queue, action log, privacy.
7. Results: eval table, held-out test, adversarial, real-photo audit.
8. Cost and speed: models named, $/check, seconds/check, AWS services.
9. Integration: MCP tools, JSON schemas, asset register, delivery check.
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
