<div align="center">

<img src="sightline/web/assets/siteparakh-mark.svg" alt="SiteParakh mark" width="84">

# SiteParakh

### Know what is actually installed.

**One photo of an equipment label → PASS, FAIL or NEEDS REVIEW.**<br>
Checked against the purchase order, approved submittal, approved-makes list, ISI licence rule and location plan, at the moment of installation.

[![Live demo](https://img.shields.io/badge/live_demo-open_SiteParakh-172C43?style=for-the-badge)](https://dzmiyttaowyci.cloudfront.net/#story)
[![MCP server](https://img.shields.io/badge/MCP-15_tools-F2C94C?style=for-the-badge&labelColor=172C43)](#for-other-agents)
[![Offline tests](https://img.shields.io/badge/offline_tests-212_passed-2E7D32?style=for-the-badge)](#run-it-yourself)
[![Deploy](https://github.com/afreenorbit/sightline/actions/workflows/deploy.yml/badge.svg)](https://github.com/afreenorbit/sightline/actions/workflows/deploy.yml)

![Track 02](https://img.shields.io/badge/Kaya_AI_Grand_Challenge-Track_02_%C2%B7_Contextual_Intelligence-555?style=flat-square)
![Claude](https://img.shields.io/badge/Claude-Haiku_5.5_%C2%B7_Sonnet_5.5-D97757?style=flat-square)
![AWS](https://img.shields.io/badge/AWS-Lambda_%C2%B7_Textract_%C2%B7_Rekognition_%C2%B7_DynamoDB-FF9900?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12_%C2%B7_FastAPI_%C2%B7_Pydantic-3776AB?style=flat-square)

[**Try it live**](https://dzmiyttaowyci.cloudfront.net/#story) · [For judges](#for-judges-the-short-version) · [Results](#results-honest-numbers) · [How it works](#how-it-works) · [For agents](#for-other-agents) · [Run it yourself](#run-it-yourself) · [Devpost](https://kaya-ai-iit-hackathon-2026.devpost.com/)

</div>

![SiteParakh landing page](docs/img/ui_hero.jpg)

<table>
<tr>
<td align="center" width="25%"><h2>0 / 88</h2>false PASS on synthetic photos, including a held-out test set run once</td>
<td align="center" width="25%"><h2>34 / 36</h2>fields read right on hand-transcribed real nameplates, <b>0 wrong</b></td>
<td align="center" width="25%"><h2>0 / 30</h2>false PASS or false FAIL in real-photo decisions</td>
<td align="center" width="25%"><h2>$0.004 · 6 s</h2>per check: $0.0039 mean, 5.6 s median</td>
</tr>
</table>

> **The model reads the label. Plain code decides. A person has the last word.**

SiteParakh checks an equipment label against what a project approved, at the moment of installation. Every result carries a source for each finding, a confidence, and the next thing someone on site should do. Built for the [Kaya AI Grand Challenge](https://kaya-ai-iit-hackathon-2026.devpost.com/), **Track 02: Contextual Intelligence**, Students division, by **Afreen Hossain** and **Abhishek M. S.** (Dr. Ambedkar Institute of Technology).

<sub>*Parakh* is Hindi for a test or an assay. The repository and Python package are still called `sightline`, the project's earlier working name.</sub>

## The problem

Equipment is approved in purchase orders, submittals, make lists and location plans before it reaches site. The physical item can still arrive with a different rating, an unapproved make, a missing licence, or a different destination. On site, the only link back to that paperwork is a small nameplate, and nobody compares the two until handover, when a mismatch means removal, rework and delay.

The Track 02 brief describes this exact moment: *a chiller that is the right model, but meant for the fourth floor, bolted in on the third.*

## Why it matters

- **A late catch is the expensive catch.** A wrong item found at handover has already been lifted, fixed, wired or piped. Removing it, re-ordering and re-testing costs far more than holding it at the door of the room.
- **Data centres raise the stakes.** Chillers, DG sets and switchboards are long-lead items with tight ratings. One wrong rating, or one unit in the wrong plant room, can delay commissioning of everything it serves.
- **Today's check is a person, a nameplate and a printout.** It depends on someone having the right PO revision, submittal page and makes list to hand, on a busy site, for every item.
- **SiteParakh moves the check to the moment of installation.** It takes about six seconds and under half a US cent per check (**$0.0039** and **5.6 s** median on 88 synthetic photos). It is honest about the rest: a FAIL is a recommendation that a QA/QC engineer confirms, and uncertain photos go to a person instead of being guessed.

We have not yet measured time or rework saved on a live project; that is the first goal of a [site pilot](#what-we-will-do-next-round-2).

## Research we did

**How equipment is approved in India.** We followed the paper trail an item passes through: purchase order line, approved submittal (datasheet), the client's approved-makes list, and the location plan. For the approved makes we used a real public tender document, IIT Kanpur's [*List of approved make: Electrical Works*](https://iitk.ac.in/iwd/file/2024/13-AC-EE-2024-72/List-of-approved-make-Electrical-Works.pdf), and every make SiteParakh approves cites its page and row.

**ISI marks and BIS licences.** We read BIS's [compulsory certification scheme](https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-i-mark-scheme/?lang=en) and the 2003 Quality Control Order for electrical wires, cables and protection devices, so SiteParakh knows where an ISI licence is mandatory (MCBs under IS/IEC 60898-1, RCCBs under IS 12640-1, PVC cables under IS 694) and where it is not. The BIS licence portal sits behind a CAPTCHA. We do not bypass it, so licences are checked against a dated, clearly labelled snapshot and never reported as "verified with BIS".

**Real nameplates.** Labels in the field are messy: HP and kW on one plate, 240/415 V, look-alike makes, ratings out of frame, glare and engraving. We read real public photos from [Hugging Face](https://huggingface.co/datasets/sergiudanstan/motor-nameplate), Wikimedia Commons, the Pompax and STRAHLEN datasets and published NRC records, transcribed samples by hand before scoring, and turned what broke into rules and tests ([sources](data/README.md)).

**Papers.** Recent work on [budgeted evidence acquisition](https://arxiv.org/abs/2606.16667) asks a vision model to look again before abstaining, and [Loud and Clear](https://arxiv.org/abs/2610.21318) shows a relevant region plus its OCR helps a model use visual evidence. We built the narrow version for labels: crop an uncertain field from the privacy-processed photo, ask Haiku to re-read it, and accept the value only if a fresh Textract read of the crop supports it. It is an **opt-in experiment** (`EVIDENCE_RECHECK=1`). On three hard development photos it changed no verdict and added about $0.0034 per photo, so it stays off by default. [ColPali](https://arxiv.org/abs/2407.01449)-style page retrieval would help with large drawing sets, but we have no labelled retrieval benchmark to show a gain, so we have not added it. For setting the PASS threshold with a statistical guarantee we looked at [Learn then Test](https://arxiv.org/abs/2110.01052); it needs a far larger calibration set, so it is planned for Round 2.

## The solution: what SiteParakh does

1. **Capture.** A site engineer photographs the label and scans the room tag. Faces are blurred before the photo is stored or read.
2. **Check.** SiteParakh reads the label fields, ties each value to words on the photo, and compares them with the PO line, approved submittal, approved-makes list, ISI licence rule and planned location.
3. **Act.** Plain rules issue the verdict. The result says what to do next and who does it; a FAIL gets an NCR draft; uncertain readings go to a reviewer, who has the last word.

It answers the four Track 02 questions:

| Track 02 direction | SiteParakh |
|---|---|
| *Is this the right thing, in the right place?* | Label vs PO line, submittal, approved makes, BIS licence snapshot and the scanned location |
| *What should happen next?* | `next_steps` on every result; NCR draft for a FAIL, issued only after a person confirms |
| *Where is it, and what is around it?* | Room status from a scanned tag: planned items verified, found elsewhere or not seen yet, and items that belong elsewhere; gate delivery counts |
| *What was decided?* | Site-walk recording → decisions quoted word for word, with the second they were said, linked to the order line and its check |

## What a site engineer sees

The guided walkthrough follows one synthetic chiller from the photo to the FAIL, the hold instruction, a person's review, and the decision spoken on a site walk.

![The walkthrough: a chiller on the wrong floor, caught before installation](docs/img/ui_story.jpg)

| A FAIL with its sources: right model, wrong floor | The NCR draft a QA/QC engineer confirms |
|---|---|
| ![Wrong-place FAIL with identity, make, licence and location checks](docs/img/ui_check_fail.jpg) | ![Non-conformance draft citing the scanned tag, location register and PO row](docs/img/ui_ncr_draft.jpg) |
| **PASS:** DG set matches its order line, submittal and the IIT Kanpur makes list | **NEEDS REVIEW:** a glare-covered photo is not guessed; it asks for a retake |
| ![PASS for an approved DG set](docs/img/ui_pass_dg.jpg) | ![NEEDS REVIEW at 55% confidence with a retake instruction](docs/img/ui_review_hard_photo.jpg) |
| **FAIL:** a breaker from a make that is not on the approved list | **Injection:** a label that tells the AI to approve it still fails on its rating |
| ![FAIL for an unapproved make](docs/img/ui_fail_unapproved_make.jpg) | ![Prompt-injection label still FAILs](docs/img/ui_injection.jpg) |
| **Room status:** the Level 4 chiller was found on Level 3 | **Site walk:** each decision quotes the recording and links to the check |
| ![Room status for L4-PLANT showing the chiller found elsewhere](docs/img/ui_room_status.jpg) | ![Site-walk decision log with transcript and recording player](docs/img/ui_site_walk.jpg) |
| **Review queue:** items waiting for a person | **Asset register:** PASS and confirmed items, ready for handover |
| ![Review queue](docs/img/ui_review_queue.jpg) | ![Handover asset register](docs/img/ui_asset_register.jpg) |

<img src="docs/img/ui_mobile.jpg" alt="SiteParakh result on a phone" width="300" align="right">

**On a phone.** The workspace is built for one-handed use on site: take the photo, pick the scanned room, read the verdict and next action. Uploads are shrunk in the browser before sending.

All demo labels and project records are synthetic and labelled as such; the approved-makes list is copied from IIT Kanpur's public tender documents with page and row.

<br clear="right">

## How it works

Every check follows the same three ideas: **AI reads the label, ordinary code makes the decision, and a person has the last word.**

![One real check: the breaker label on the left, each field it read, and how each compares with the approved record](docs/img/ui_how_it_works.jpg)

The example above is a breaker label from the demo project. Each field read from the photo is lined up with the approved record: the make (Havells instead of the approved Siemens), the model and the rated voltage do not match, so the result is FAIL.

1. **Protect privacy.** If a face is in the photo, it is blurred before the photo is saved or read. A photo that is mostly a person is refused.
2. **Find the words.** Amazon Textract finds every word on the label and where it sits on the photo.
3. **Read the label.** Claude Haiku 5.5 turns the label into named fields, such as make, model and rated current. If important fields are hard to read, Claude Sonnet 5.5 tries again.
4. **Double-check the reading.** Every value Claude gives must also be in the words Textract found on the photo. If it is not, the value is dropped. So the AI cannot make up a value or copy the expected one from the order.
5. **Compare with what was approved.** Ordinary code, not AI, compares each field with the purchase order and approved datasheet, checks the make against the approved list, checks whether an ISI licence is needed, and checks the room. It gives **PASS**, **FAIL** or **NEEDS REVIEW**, with the source of every finding.
6. **A person confirms.** Every FAIL and every unsure result waits for a named reviewer. Each step is logged with what it cost and how long it took: about $0.004 and 6 seconds per check.

```mermaid
flowchart LR
    P["📷 Label photo<br/>+ scanned room tag"] --> B

    subgraph READ["The model reads"]
        B["Privacy blur<br/>Rekognition"] --> T["Textract<br/>words + positions"]
        T --> H["Claude Haiku 5.5<br/>typed fields<br/><i>Sonnet 5.5 on weak reads</i>"]
    end

    H --> G{"OCR guard:<br/>is the value<br/>on the photo?"}
    G -- no --> D["value dropped"]
    G -- yes --> R

    subgraph DECIDE["Plain code decides"]
        R["Match PO line + submittal"] --> C["Field rules · approved makes<br/>ISI licence · location"]
        C --> V(["PASS · FAIL · NEEDS REVIEW<br/>+ evidence + confidence + next steps"])
    end

    V --> U

    subgraph PERSON["A person has the last word"]
        U["Review queue · NCR confirm<br/>decision confirm · action log"]
    end
```

Architecture, contracts and interfaces: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## For other agents

The web app, REST API and MCP server call the same service and return the same Pydantic models, exported as [JSON Schemas](schemas/). Errors come back as MCP tool errors (`isError: true`), and over HTTP an `image_path` is confined to the shipped sample photos.

![MCP tools and connection snippet on the site](docs/img/ui_mcp.jpg)

### An agent calling SiteParakh

[`examples/amber_calls_siteparakh.py`](examples/amber_calls_siteparakh.py) plays the orchestrator. It passes only the photo and the scanned room tag, reads the structured results, and leaves every decision to a person. Run it against the live endpoint, or with `--local` to start the server over stdio with recorded responses.

![An MCP client running verify_item, get_ncr_draft, get_room_status and get_decision_log against the live endpoint](docs/img/mcp_client_live.png)

## Results: honest numbers

### All tests at a glance

| Test | What was measured | Result and evidence |
|---|---|---|
| Offline code and API suite | Rules, guard, REST, MCP, decision log, schemas, no-false-PASS replay, the MCP example | **212 passed** (`OFFLINE=1 python -m pytest -q`); [test suite](tests/) |
| Synthetic end-to-end, dev and held-out test | 88 photos of 39 rendered labels against a complete sample project; thresholds tuned on dev, test run once | **0 false PASS** in 55 dev + 33 test; 21/21 planted test problems caught or reviewed; [full report](eval/report.md) |
| How sure is "0 false PASS"? | Exact 95% upper bound, one count per independent label or photo | 0 of 23 synthetic problem labels → ≤ **12.2%**; with 10 real photos, 0 of 33 → ≤ **8.7%**; [bounds](eval/report.md#how-sure-is-0-false-pass) |
| PASS threshold trade-off | Re-scoring dev at other `T_PASS` values; test and real photos at the chosen 0.80 | Rules, not the threshold, stop every wrong item; the threshold sets the review load; [table](eval/report.md#pass-threshold-trade-off) |
| Adversarial photos | Prompt injection, covered ratings, look-alike makes and models, blur, faces | **9/9 required outcomes**; [cases](eval/report.md#adversarial-set--99-pass) |
| Hand-transcribed physical plates | Four fields on ten previously unaudited real photos | **34/36** correct, **2 missed**, **0 wrong**; **4/4** correct abstentions; [photos and audit](eval/real_photo_blind_report.md) |
| Real-photo decision replay | The same ten photos × matching, wrong-room and wrong-voltage sample approvals | **4 PASS, 19 FAIL, 7 REVIEW; 0 false PASS, 0 false FAIL**; [every photo and decision](eval/real_photo_decisions_report.md) |
| Wikimedia Commons cross-equipment audit | One motor, one breaker and one generator photo, transcribed by hand | 14 correct, 1 correct abstention, 2 misses, **3 wrong fields** (breaker unit and poles); [audit](eval/commons_report.md) |
| Pompax held-out images | Whether plates and non-plates yield fields; no rating truth | 27/30 plates yielded a field; 27/30 non-plates yielded none; [caveats](eval/external_sources_report.md#pompax-what-the-proxy-shows) |
| STRAHLEN human-reviewed table | One image with reviewed motor attributes | 7 correct, 2 correct abstentions, **1 power-unit error**; [details](eval/external_sources_report.md#strahlen-reviewed-fields-exposed-a-unit-error) |
| Public asset and document cases | Five real-photo reads tied to DC HVAC, Metro switchgear and HOS records | DC models linked to asset rows; conflicting Metro revisions go to review; one HOS model read disagreed; [cases](eval/public_cases_report.md) |
| NRC real-record decisions | Seven relief-valve plate-marking mismatches from published records | **7/7** reproduced; text records without the original photos; [cases](eval/real_record_report.md) |

![Offline test run: 212 passed, grouped by test file](docs/img/tests_offline.png)

The ten-photo audit is a subset of an earlier 60-photo read, so the rows above are **not additive sample sizes**. We keep the failures (breaker unit and pole errors, a motor power-unit error, a HOS model disagreement) in the reports. The 88-photo synthetic run averaged **$0.0039** per check with a **5.6 s** median (p95 13.0 s); real public photos averaged **$0.0063** and **7.9 s** because they needed the Sonnet fallback more often.

### Real photos through a complete decision

We took **ten physical motor-nameplate photos** from a [public collection](https://huggingface.co/datasets/sergiudanstan/motor-nameplate), whose automatic labels were too noisy to trust, and [transcribed them by hand](eval/real_photo_blind_report.md) before looking at SiteParakh's reads. Then each photo went through the production verifier three times, against labelled **sample** approvals.

<img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg" alt="CG Power motor nameplate, source photo 020.jpg" width="340">

| Same real photo ([020.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/020.jpg)), different sample records | Result | Reason |
|---|---|---|
| Sample PO matches; scan says `ROOM-A` | **PASS**, 0.87 | Fields and approved make match; right room; confidence above 0.80 |
| Same PO; scan says `ROOM-B` | **FAIL**, 0.85 | Wrong room, so installation is held |
| Sample submittal requires 110 V | **FAIL**, 0.97 | The plate's 415 V conflicts with the approval |

Across all ten photos: **0/20 false PASS** on the wrong-room and wrong-voltage cases, **0/10 false FAIL** on the matching cases, and 6 matching cases sent to review because evidence was missing or weak (for example, [050.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/050.jpg) at 0.57 confidence). **Scope:** the photos are real; the approvals and room tags are team-made samples, and we supplied the PO tag, so this measures reading and verification, not PO search or a real buyer's records.

## For judges: the short version

| | |
|---|---|
| **Try it live** | **[dzmiyttaowyci.cloudfront.net](https://dzmiyttaowyci.cloudfront.net/#story)**: open *Walkthrough* for the wrong-floor chiller, or *Try a check* to upload your own label photo |
| **Connect an agent** | `claude mcp add --transport http siteparakh https://dzmiyttaowyci.cloudfront.net/mcp` (15 tools) · [REST API docs](https://dzmiyttaowyci.cloudfront.net/docs) |
| **See an agent use it** | `python -m examples.amber_calls_siteparakh`: an orchestrator standing in for Amber runs the chiller case end to end over MCP ([code](examples/amber_calls_siteparakh.py), [output](#an-agent-calling-siteparakh)) |
| **Run it with no keys** | `pip install -r requirements.txt -r requirements-dev.txt`, then `OFFLINE=1 python -m pytest -q` (**212 passed**) and `OFFLINE=1 PRIVACY_PROVIDER=opencv uvicorn sightline.api:app` ([details](#run-it-yourself)) |
| **Demo video and pitch deck** | Linked from our Devpost submission |

**Where each judging criterion is answered**

| Criterion | Evidence |
|---|---|
| **Accuracy** | 0 false PASS on 88 synthetic photos, including a held-out test set run once; 34/36 printed fields read correctly on hand-transcribed real nameplates, 0 wrong; 0 false PASS and 0 false FAIL in 30 real-photo decisions. With samples this small, the honest 95% upper bound on the false-PASS rate is **8.7%** ([how sure is "0 false PASS"?](eval/report.md#how-sure-is-0-false-pass)). |
| **Customer value** | Every result names who does what next (hold, move, retake the photo, raise an NCR); a FAIL gets a non-conformance draft; a scanned room tag shows what belongs there; a site-walk recording becomes a decision log; good items become asset-register rows ([screens](#what-a-site-engineer-sees)). |
| **Trustworthiness** | Each finding cites the photo region, PO row, submittal page, approved-makes row, licence record or recording moment. An OCR guard drops any value it cannot find on the photo. Uncertain or ambiguous items go to a person, who confirms every FAIL. Prompt injection on a label cannot produce a PASS (9/9 adversarial cases). |
| **Build quality** | 212 offline tests with recorded model responses; every push to `main` runs them and then deploys to AWS. Models are named on every result: Claude Haiku 5.5 reads, Sonnet 5.5 retries weak reads. **$0.0039** and **5.6 s** median per check ([cost and latency](eval/report.md#cost-and-latency-per-check-live-equivalent)). |

### What every entry must do: all seven, with proof

The challenge lists seven things every entry must do. Each one is built, tested and visible in the output.

| # | Requirement | How SiteParakh does it | Proof |
|---|---|---|---|
| 1 | **Structured output (JSON)** | Every answer is a Pydantic model, exported as a [JSON Schema](schemas/) (`VerificationResult`, `RoomStatus`, `DecisionLog`, `NcrDraft` and 10 more). REST and MCP return the same objects. | Screenshot below; [`test_result_matches_published_schema`](tests/test_end_to_end_offline.py) validates live responses against the schema |
| 2 | **Callable by another agent (MCP)** | MCP server with **15 tools**, over streamable HTTP at [`/mcp`](https://dzmiyttaowyci.cloudfront.net/mcp) and over stdio (`python -m sightline.mcp_server`). | [An orchestrator calling the live endpoint](#an-agent-calling-siteparakh); [`test_mcp_tools_and_call`](tests/test_end_to_end_offline.py) |
| 3 | **Sources for every answer** | `evidence[]` on every field, make, licence, location and next step: photo region with the OCR text, PO row, submittal page, approved-makes page and row, location tag and drawing, or the second in a recording. | Screenshot below; [FAIL with its sources](docs/img/ui_check_fail.jpg); [site-walk decisions quoting the recording](docs/img/ui_site_walk.jpg) |
| 4 | **Confidence, and a person when unsure** | Confidence per field and overall. Anything unsure, ambiguous or unmatched is **NEEDS REVIEW**; a person confirms every FAIL, NCR and spoken decision. | [Glare photo sent to review at 55%](docs/img/ui_review_hard_photo.jpg); [review queue](docs/img/ui_review_queue.jpg) |
| 5 | **Never make things up** | Every value Claude reads must match words Textract found on the photo, or the guard drops it (`guarded: true`). Approved records are never copied into what was seen, and a decision is kept only if its quote is in the transcript. | **0 wrong** fields on [hand-checked real plates](eval/real_photo_blind_report.md); [prompt injection still FAILs](docs/img/ui_injection.jpg); [`test_guard_drops_unconfirmed_critical_value`](tests/test_confidence_guard.py) |
| 6 | **Easy to run (README, simple setup)** | Two commands with no keys and no cost: `OFFLINE=1` replays recorded Textract and Claude responses. Or use the [live site](https://dzmiyttaowyci.cloudfront.net/#story). | [Run it yourself](#run-it-yourself); [212 tests passing](docs/img/tests_offline.png) |
| 7 | **Models named, with cost and time per run** | Every result carries `models_used`, `cost_usd` and `latency_ms`. Claude Haiku 5.5 reads; Claude Sonnet 5.5 retries weak reads. Live: **$0.0039** mean and **5.6 s** median per check. | Screenshot below; [cost and latency report](eval/report.md#cost-and-latency-per-check-live-equivalent) |

One real response shows most of them at once: the wrong-floor chiller, returned by `POST /v1/verify` in offline mode (the MCP tool `verify_item` returns the same object). Nulls and long lists are trimmed; the numbers in the margin match the table above. [`scripts/render_json_output.py`](scripts/render_json_output.py) makes this image from the live code.

![The JSON returned for the wrong-floor chiller, with the seven requirements marked](docs/img/json_output.png)

## Run it yourself

```bash
pip install -r requirements.txt -r requirements-dev.txt
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m uvicorn sightline.api:app --port 8000   # app at /, API docs at /docs, MCP at /mcp
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m pytest -q                               # 212 tests, no keys, no cost
python -m examples.amber_calls_siteparakh --local                                   # an agent runs the chiller case over MCP
python -m sightline.mcp_server                                                      # MCP over stdio, for any MCP client
```

`OFFLINE=1` replays recorded Textract and Claude responses from `cache/`, so nothing is billed. On Windows PowerShell, set `$env:OFFLINE='1'; $env:PRIVACY_PROVIDER='opencv'` first. To reproduce the real-photo decisions:

```bash
python -m eval.score_real_photo_blind --fetch-images              # downloads ten public photos into data/external/
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions
python -m eval.report                                             # rewrites eval/report.md from saved results
```

Live mode (no `OFFLINE`) needs AWS credentials for Textract and Rekognition and an Anthropic key, and costs about $0.004 per check. Screenshots in this README come from the live site via [`scripts/capture_screenshots.py`](scripts/capture_screenshots.py).

## Deployed on AWS

One serverless stack in `ap-south-1`: CloudFront in front of a Lambda container image that serves the app, REST API and MCP endpoint; DynamoDB for results and the action log; S3 for blurred photos; Textract and Rekognition for perception; the Claude key in SSM Parameter Store. The Lambda is capped at 20 concurrent requests so a public URL cannot run up model spend. Every push to `main` runs the offline tests and then deploys through GitHub Actions with OIDC ([workflow](.github/workflows/deploy.yml), [deployment guide](deploy/aws/README.md)).

| Lambda configuration | CloudFront distribution |
|---|---|
| <a href="docs/img/aws_lambda.png"><img src="docs/img/aws_lambda.png" alt="Lambda general configuration" width="480"></a> | <a href="docs/img/aws_cloudfront.png"><img src="docs/img/aws_cloudfront.png" alt="CloudFront settings and live domain" width="480"></a> |
| **DynamoDB:** on-demand table with point-in-time recovery | **CloudWatch:** invocations, duration and errors |
| <a href="docs/img/aws_dynamodb.png"><img src="docs/img/aws_dynamodb.png" alt="DynamoDB table settings" width="480"></a> | <a href="docs/img/aws_cloudwatch.png"><img src="docs/img/aws_cloudwatch.png" alt="Lambda CloudWatch graphs" width="480"></a> |

Console captures from 5 December 2026, with account identifiers obscured; AWS resource names keep the package name `sightline`. The [OpenAPI page](https://dzmiyttaowyci.cloudfront.net/docs) lists every REST route:

<img src="docs/img/api_docs.jpg" alt="SiteParakh OpenAPI documentation" width="720">

## Limits

- End-to-end verdicts use a synthetic project and team-made sample approvals, not a live site's controlling records.
- The BIS licence check uses a dated, clearly labelled demo snapshot. The BIS portal sits behind a CAPTCHA, which we do not bypass, and SiteParakh never claims a licence was verified with BIS.
- Samples are small, so the false-PASS bound is still wide (8.7%). We have not measured time or rework saved on a real project.
- Real photos expose unit and pole errors on some plates; those are in the reports, not hidden.

## What we will do next (Round 2)

1. **A proven bound on false PASS.** Set the PASS threshold with a method that comes with a statistical guarantee, such as [Learn then Test](https://arxiv.org/abs/2110.01052), instead of tuning by hand. That needs a calibration set far larger than the 55 dev photos: roughly 300 independent problem items to bring the bound near 1%, which is why a site pilot with real records comes first.
2. **Ask for a second photo instead of a person.** Most reviews come from hard photos: on dev, 13 of 46 fields on hard photos were withheld. When one rating is unreadable, SiteParakh can ask for a close-up of that line and fuse the two reads under the same OCR guard. The goal is to cut the 24–35% review rate without allowing a single false PASS.
3. **Real speech-to-text for site walks.** Replace the text-to-speech demo recording with Amazon Transcribe and word-level timestamps. The existing guard still applies: a decision is kept only if its quote is really in the transcript.
4. **A second OCR engine for engraved and embossed plates.** Textract struggles with stamped metal. An open-weight engine such as PaddleOCR, run alongside it, could add a second independent reading and also allows a fully offline deployment.
5. **Re-run the live evaluation on the current rules.** The saved synthetic results predate the 5 December rule changes; the offline replay already confirms no false PASS on the held-out set, and a fresh paid run (a few dollars) will refresh every number in the report.
6. **Plug into Amber.** Delivery events call `check_delivery`, install events call `verify_item`, and confirmed results flow into the handover asset register.

## Team

| Name | Affiliation |
|---|---|
| Afreen Hossain | Dr. Ambedkar Institute of Technology |
| Abhishek M. S. | Dr. Ambedkar Institute of Technology |

## Repository map

| Path | What |
|---|---|
| [`sightline/perception/`](sightline/perception/) | privacy blur, photo quality, Textract OCR, Claude read, OCR alignment and guard, normalisation |
| [`sightline/verify/`](sightline/verify/) | record matching, field rules, approved makes, BIS licence, confidence, verdict, next steps |
| [`sightline/decisions/`](sightline/decisions/) | site-walk transcript, decision reader, reference resolution |
| [`sightline/service.py`](sightline/service.py), [`api.py`](sightline/api.py), [`mcp_server.py`](sightline/mcp_server.py) | one service; REST and MCP are thin layers over it |
| [`sightline/web/`](sightline/web/) | the single-page web app |
| [`data/`](data/) | demo project, synthetic and adversarial labels, truth, BIS snapshot ([provenance](data/README.md)) |
| [`eval/`](eval/) | evaluation runners, saved results and reports |
| [`examples/`](examples/) | an orchestrator agent calling SiteParakh over MCP |
| [`synth/`](synth/), [`scripts/`](scripts/) | label renderer, demo builders, public-data fetchers, screenshot capture |
| [`deploy/aws/`](deploy/aws/) | Dockerfile, idempotent deploy script, guide |
