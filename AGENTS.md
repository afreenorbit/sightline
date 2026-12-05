# AGENTS.md

Guide for coding agents (and people) working in this repo. Read this first; [README.md](README.md) is the public-facing description, [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) the plan and status, [docs/BUILD_LOG.md](docs/BUILD_LOG.md) the history.

## What this is

**SiteParakh** (Python package `sightline`): Kaya AI Grand Challenge entry (Track 02 Contextual Intelligence, Students division; deadline **6 Dec 2026, 11:45 PM IST**). A photo of an equipment label → is it the approved item, from an approved make, with a listed ISI licence, in the right place? Every answer cites evidence and carries a confidence; uncertain items go to a person. Exposed as an MCP server (15 tools), REST API and mobile web UI, deployed on AWS.

## The rule that must not break

**The model reads; plain code decides; a person has the last word.**

- Claude (`claude-haiku-5-5`, fallback `claude-sonnet-5-5`) only turns a photo into fields. It never decides a verdict.
- `sightline/perception/guard.py` drops any value that does not align with Textract OCR text. Never bypass it, and never copy a value from project records into `observed`.
- Verdicts come from `sightline/verify/` (plain Python + YAML). Changes there need a test.
- A change must never create a **false PASS**. `tests/test_no_false_pass_replay.py` replays the held-out test split and must stay green.
- Thresholds (`config/thresholds.yaml`) are tuned on **dev** only. Do not tune on test.

## Commands

```bash
pip install -r requirements.txt -r requirements-dev.txt
OFFLINE=1 python -m pytest -q                     # 204 tests, no keys, no model cost
OFFLINE=1 PRIVACY_PROVIDER=opencv uvicorn sightline.api:app --port 8000   # app at /, API docs at /docs, MCP at /mcp
python -m sightline.mcp_server                    # MCP over stdio
python -m eval.run_eval --regrade && python -m eval.report   # re-score saved results, rewrite eval/report.md (no API calls)
python deploy/aws/deploy.py                       # idempotent AWS deploy (needs Docker + AWS creds + key in env or .env)
                                                  # resource IDs: deploy/aws/state.json (git-ignored; ask the owner)
```

`OFFLINE=1` replays recorded Textract/Claude responses from `cache/`. A live run (no `OFFLINE`) spends real money: about $0.004 per check, a few dollars for a full eval. Ask before running live evals.

## Layout

| Path | What |
|---|---|
| `sightline/perception/` | privacy blur, quality, Textract OCR, Claude read (`prompts/read_label.md`), alignment + guard, normalisation |
| `sightline/verify/` | match, rules (`rules.yaml`), makes (`make_aliases.yaml`), BIS (`isi_required.yaml`), confidence, engine (verdict) |
| `sightline/service.py` | the functions both REST and MCP call; keep the logic here, not in `api.py`/`mcp_server.py` |
| `sightline/api.py` | FastAPI + `/mcp` mount (`McpEndpoint`, one session manager per event loop, needed for Lambda) + static UI |
| `sightline/schemas.py` → `schemas/` | Pydantic contracts, exported JSON Schemas. Changing a model means re-exporting the schemas |
| `sightline/store.py` | `LocalStore` (files under `var/`) / `AwsStore` (DynamoDB + S3) |
| `sightline/web/` | single-file UI (`index.html`) + `assets/` (hero video, poster) |
| `data/` | demo project, synthetic + adversarial images, truth, BIS snapshot ([data/README.md](data/README.md)) |
| `eval/` | eval runner, report, saved results, public-photo hand audit |
| `synth/` | label renderer, demo project builder, adversarial builder, hero video |
| `deploy/aws/` | Dockerfile, `deploy.py`, guide |

## Guard rails

- **Secrets:** `.env` holds the Claude key. Never print it, commit it, or put it in the image. On AWS it lives in SSM (`/sightline/anthropic_api_key`). `deploy/aws/state.json` holds the CloudFront origin secret and is git-ignored.
- **Privacy (Track 02):** no real people in any data. The only face is a public-domain painting used by the adversarial tests.
- **BIS:** the licence portal is behind a CAPTCHA. Do not automate it. Snapshot wording must never claim "verified with BIS".
- **Synthetic data stays labelled** (`SYNTHETIC TEST LABEL`, `demo_fixture`, "(DEMO)").
- **Git:** commit in small logical pieces with clear messages. The owner has asked for work to be pushed as each piece is completed. Never commit `.env`, `var/`, `data/external/`, `eval/var/` or `deploy/aws/state.json`.
- **Concurrent sessions:** more than one agent session may work in this folder. Don't commit or revert files you didn't change, and stage paths explicitly (no `git add -A`).
- **Pushing to `main` deploys to the live site** (`.github/workflows/deploy.yml`) once the offline tests pass. Only push working code to `main`; use a branch for experiments.
- **Outward-facing actions** (AWS changes, pushing, posting anywhere) need the owner's go-ahead.

## Status (5 Dec 2026)

| Area | State |
|---|---|
| Perception, verify engine, service, REST, MCP (15 tools) | ✅ done |
| Track 02: next steps, NCR draft, room status, decision log from a site-walk recording (live Haiku run: 6 of 6 decisions) | ✅ done |
| Synthetic data (88 photos), adversarial (9), public real photos (60) | ✅ done |
| Evaluation: 0 false PASS dev+test, 9/9 adversarial; 10 real plate photos hand-transcribed and 30 real-photo-to-sample-approval decisions, with 0 false PASS | ✅ done ([README](README.md#all-tests-at-a-glance), [decision report](eval/real_photo_decisions_report.md)) |
| 204 offline tests, JSON Schemas | ✅ done |
| Web UI (dark cinematic redesign, hero video, `ui-refresh.css` polish) | ✅ done; UI work continues in parallel |
| Lambda container image (tested in the runtime emulator) | ✅ done |
| README, architecture diagram, build plan, build log, data notes, deploy guide | ✅ done |
| GitHub repo (`afreenorbit/sightline`) | ✅ pushed |
| AWS deploy (ap-south-1): **https://dzmiyttaowyci.cloudfront.net** (MCP at `/mcp`, API docs at `/docs`) | ✅ live, smoke-tested 3 Dec |
| Auto-deploy on push to `main` (GitHub Actions + OIDC): tests, then build, Lambda update, CloudFront invalidation, ~5 min | ✅ active |
| AWS console screenshots in README | ⏳ needs someone signed in to the AWS console |
| Deploy identity: move off the root account; budget + spend alerts | ⏳ owner |
| Team names + affiliations | ⏳ owner |
| Demo video (≤ 5 min), deck (8–10 slides), Devpost form | ⏳ owner (script and outline in BUILD_PLAN §10–11) |
