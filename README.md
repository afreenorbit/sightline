# SiteParakh

### Know what is actually installed.

SiteParakh checks an equipment label against what a project approved, at the moment of installation. One photo becomes a clear **PASS**, **FAIL**, or **NEEDS REVIEW**, with evidence for the decision.

*Parakh* is Hindi for a test or an assay. The repository and Python package are still called `sightline`, the project's earlier working name.

**[Try the live product](https://dzmiyttaowyci.cloudfront.net/#story)** · **[See the real photos and 30 decisions](eval/real_photo_decisions_report.md)** · [All evaluation results](eval/report.md) · [AWS console proof](#aws-deployment-proof)

Built for the [Kaya AI Grand Challenge](https://kaya-ai-grand-challenge.devpost.com/), Track 02 Contextual Intelligence, Students division. The model reads the label; deterministic code decides; a person has the last word.

![SiteParakh landing page](docs/img/ui_hero.jpg)

## The problem

Equipment is approved in purchase orders, submittals, make lists, and location plans before it reaches site. The physical item can still have a different rating, an unapproved make, a missing licence, or the wrong destination. These differences are easy to miss when the only link back to the paperwork is a small nameplate. Discovering them at handover can mean removal, rework, and delay.

## Our solution

1. **Capture the label.** A site engineer takes a photo or selects a synthetic demo label. Faces are blurred before the photo is stored or read.
2. **Check the evidence.** SiteParakh reads label fields, ties each value to words on the photo, and compares them with the matching PO line, approved submittal, approved make list, licence snapshot, and planned location.
3. **Act on a traceable result.** Plain rules issue the verdict. Uncertain readings go to a person; a reviewer has the last word. The result shows the observed value, approved value, and source for each check.

After a check, SiteParakh also says what should happen next and who does it, drafts a non-conformance report for a FAIL, shows what a room is still missing, and turns a recorded site walk into a decision log in which every decision links to the moment it was said and the order line it is about. A person confirms each one.

The same checks are available in the mobile web app, REST API, and an MCP server with **15 tools**. Another agent can call a tool and receive structured JSON with evidence, confidence and a next action. [Architecture and implementation](docs/ARCHITECTURE.md).

## What makes this useful on site

- **The check is tied to an action.** A wrong-floor item is held and moved to the planned room. A FAIL gets an NCR draft and a review-queue entry. A good item becomes an asset-register row.
- **A supervisor can trace the decision.** The photo region, PO row, approved submittal, make-list row and scanned location appear with the result. A site-walk decision links back to the recording moment and the item discussed.
- **Uncertainty stays visible.** Low confidence, unreadable markings, ambiguous items and missing records go to review. The reader cannot copy an expected PO value into a photo observation; [the OCR guard](sightline/perception/guard.py) requires agreement with text on the image.
- **It is callable as a specialist.** The REST API and MCP tools use the same service as the web UI. Outputs are structured for an orchestrator such as Amber. [API and MCP details](docs/ARCHITECTURE.md#5-interfaces).

**Intended impact:** catch a substitution or wrong destination while equipment is still accessible, and give the site engineer a cited hold, move or review instruction. We have measured decision accuracy, cost and latency in the tests below; we have **not** measured time or rework savings on a live construction project.

## Research and what we tested

Recent work on [budgeted evidence acquisition](https://arxiv.org/abs/2606.16667) asks a vision system to look again before abstaining. [Loud and Clear](https://arxiv.org/abs/2610.21318) shows that a relevant document region and its OCR can help a model use visual evidence. SiteParakh applies the narrower idea to an equipment label: it chooses an uncertain field with a located text region, crops the **privacy-processed** photo, asks Haiku to re-read it, and accepts a recovered value only when a fresh Textract read of that crop supports it and the value is consistent with the first read's raw text. Existing values cannot be replaced by a different value or by lower-scoring evidence. The original photo-quality cap, deterministic project checks, and human review still control the verdict. This is an **experimental opt-in** (`EVIDENCE_RECHECK=1`), not the default deployed path or a claim of conformal guarantees.

We compared the opt-in path with the saved baseline on three difficult **development** photos, using paid crop reads on 5 December 2026. L01, L10 and L12 all remained **NEEDS REVIEW**, with the same final confidence after the safety fix; no additional field changed a decision. Each recheck added one Haiku call and two Textract calls, about **$0.0033–$0.0035** in model-service charges per photo. This small trial shows **no measured improvement** and is not folded into the 88-photo or real-photo headline results. A wider development comparison and a fresh held-out evaluation are required before enabling it by default. The offline tests exercise the guard and confirm the held-out no-false-PASS replay, but missing crop-response caches mean they do not measure recheck accuracy.

[ColPali](https://arxiv.org/abs/2407.01449) is a different, page-level retrieval method. We have not added it: the current demo's PO lines and submittals are already identified, and this repo has no labelled page-retrieval benchmark that could establish a gain. A future pilot with large drawing and submittal collections could compare visual retrieval with text search on page recall and cost. Retrieved pages would remain candidates; SiteParakh would still verify exact approved values and cite the controlling page or row. **Our distinct contribution is the link from a guarded photo reading to the project's PO, approval, make list and location, followed by a rule-based install decision and human handoff.**

## See the difference

This synthetic chiller label matches the approved model, but its scanned site tag says **Level 3** while the PO plans **Level 4**. SiteParakh flags the location before the installation is accepted.

| Before the check: a label on site | After the check: a decision with sources |
|---|---|
| ![Synthetic chiller nameplate](sightline/web/assets/example-chiller-label.jpg) | ![SiteParakh console showing a wrong-place result](docs/img/ui_check_fail.jpg) |

![SiteParakh example explaining the wrong-floor problem](docs/img/ui_example.jpg)

The [guided site story](https://dzmiyttaowyci.cloudfront.net/#story) follows this item through the photo, PO and submittal, FAIL, next action, human review and the spoken site-walk decision.

## Real photos through a complete decision

We tested **ten physical motor nameplate photos** with **30 photo-to-record decisions**. The photos came from a [public motor image collection](https://huggingface.co/datasets/sergiudanstan/motor-nameplate); the dataset's automatically generated labels were too noisy to use as truth. We [transcribed the visible make, voltage, speed and phase ourselves](eval/real_photo_blind_report.md) before inspecting these saved reader outputs. The [full report embeds every source photo next to its three results](eval/real_photo_decisions_report.md).

<img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg" alt="Original CG Power motor nameplate, source photo 020.jpg" width="360">

**One worked example — [original photo 020.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/020.jpg):** the plate shows CG Power, 415 V ±10%, and 3 phase. We made a labelled **sample** PO and approved submittal for CG Power, 415 V, 3 phase, planned for `ROOM-A`. SiteParakh read those values from the photo; the PO values were never supplied to the reader as observations.

| Same real photo, different supplied site evidence | Product result | Reason |
|---|---|---|
| Sample PO matches; scan says `ROOM-A` | **PASS**, confidence 0.87 | Required fields and approved make match; location is right; confidence exceeds 0.80. |
| Same PO; scan says `ROOM-B` | **FAIL**, confidence 0.85 | The location conflicts with the sample PO, so installation is held. |
| Sample submittal requires 110 V; scan says `ROOM-A` | **FAIL**, confidence 0.97 | The photographed 415 V rating conflicts with the sample approval. |

For each of the ten photos, we repeated those three scenarios. A **false PASS** is a wrong-room or wrong-voltage case marked PASS: **0/20**. A **false FAIL** is a matching-sample case marked FAIL: **0/10**. `NEEDS_REVIEW` is a separate, deliberate handoff; it is neither PASS nor FAIL.

| Reference scenario | PASS | FAIL | NEEDS_REVIEW |
|---|---:|---:|---:|
| Matching sample approval and room | **4** | **0** | **6** |
| Wrong sample room | **0** | **10** | **0** |
| Wrong sample voltage | **0** | **9** | **1** |

The six matching cases sent to review had missing or low-confidence evidence. For example, [photo 047.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/047.jpg) visibly says Baldor Reliance, but the OCR guard withheld its make; [photo 050.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/050.jpg) had overall confidence 0.57, below the 0.80 PASS threshold. The wrong-voltage case on 050 also went to review because its mismatch confidence was 0.64, below the 0.70 automatic-FAIL threshold. [All ten photos, observed fields, verdicts and reasons](eval/real_photo_decisions_report.md).

**Scope of this result:** the images are real; the approvals and room tags are **team-created sample records derived from our manual transcriptions**. We supplied the sample PO line tag, so this test measures reading and verification, not autonomous PO search. It does not claim accuracy against a real buyer's controlling PO or a verified physical location. The [challenge permits cited public sources and sample data](https://kaya-ai-grand-challenge.devpost.com/). All sample evidence is labelled as such in the benchmark.

## All tests at a glance

| Test | What was measured | Result and evidence |
|---|---|---|
| Offline code and API suite | Rules, guard, REST, MCP, decision log, schemas and no-false-PASS replay | **208 passed** (`OFFLINE=1 python -m pytest -q tests`); [test suite](tests/) |
| Synthetic end-to-end, dev and held-out test | 88 photos of 39 rendered labels against a complete sample project; dev used for thresholds, test held out | **0 false PASS** in 55 dev + 33 test; 21/21 planted test problems caught or reviewed; [full confusion and review counts](eval/report.md) |
| Adversarial photos | Prompt injection, covered ratings, look-alike makes/models, blur and face privacy | **9/9 required outcomes**; [case table](eval/report.md#adversarial-set--99-pass) |
| Hand-transcribed physical plates | Four fields on ten previously unaudited real photos, including absent fields | **34/36** printed values correct, **2 missed**, **0 wrong**; **4/4** appropriate abstentions; [photos and audit](eval/real_photo_blind_report.md) |
| Real-photo decision replay | Ten of those photos × matching, wrong room and wrong voltage sample approvals | **4 PASS, 19 FAIL, 7 REVIEW; 0 false PASS, 0 false FAIL**; [photos and full decisions](eval/real_photo_decisions_report.md) |
| Wikimedia Commons cross-equipment audit | One motor, one breaker and one generator photo, manually transcribed | **14 correct, 1 correct abstention, 2 misses, 3 wrong fields**; breaker unit and pole errors are disclosed; [photo audit](eval/commons_report.md) |
| Pompax held-out images | Whether labelled plates and non-plates yielded any fields; no rating truth supplied | **27/30** plates yielded a field; **27/30** non-plates yielded none; [label caveats](eval/external_sources_report.md#pompax-what-the-proxy-shows) |
| STRAHLEN human-reviewed table | One source image with reviewed motor attributes | **7 correct, 2 correct abstentions, 1 power-unit error**; [source and error](eval/external_sources_report.md#strahlen-reviewed-fields-exposed-a-unit-error) |
| Public asset and document cases | Five real-photo reads tied to DC HVAC, Metro switchgear and HOS equipment records | DC models linked to asset rows; Metro's conflicting revisions require review; one HOS model read disagreed; [case evidence](eval/public_cases_report.md) |
| NRC real-record decisions | Seven serial-level relief-valve plate-marking mismatches against required settings, from published records | **7/7 mismatches** reproduced; text records without original plate photos; [NRC, NEBB and DOE cases](eval/real_record_report.md) |

The ten-photo hand audit is a subset of the earlier 60 public motor-photo reads; the rows above are **not additive sample sizes**. The external tests also exposed breaker and motor unit errors, a wrong pole count, and a HOS model disagreement. We keep those failures in the reports. The 88-photo synthetic evaluation recorded **$0.0039 mean cost per check**, **5.6 s median API time**, and p95 **13.0 s**; real public photos averaged **$0.0063** and median **7.9 s** because they more often needed the Sonnet fallback. [Evaluation methods and cost breakdown](eval/report.md) · [Data provenance](data/README.md).

## AWS deployment proof

These console captures were taken in the deployed account on 5 December 2026. Account identifiers and the function URL are obscured. The underlying AWS resource names retain `sightline`, the repository and Python package name; the product and API are SiteParakh. [Deployment architecture and reproduction steps](deploy/aws/README.md).

| Lambda: the function configuration | CloudFront: the live HTTPS distribution |
|---|---|
| <a href="docs/img/aws_lambda.png"><img src="docs/img/aws_lambda.png" alt="Lambda general configuration with SiteParakh description, memory and timeout" width="520"></a> | <a href="docs/img/aws_cloudfront.png"><img src="docs/img/aws_cloudfront.png" alt="CloudFront settings showing the SiteParakh description and live domain" width="520"></a> |
| **DynamoDB:** active on-demand table with point-in-time recovery | **CloudWatch:** Lambda invocations, duration, and errors over a selected three-hour window |
| <a href="docs/img/aws_dynamodb.png"><img src="docs/img/aws_dynamodb.png" alt="DynamoDB table settings showing active status, on-demand capacity and point-in-time recovery" width="520"></a> | <a href="docs/img/aws_cloudwatch.png"><img src="docs/img/aws_cloudwatch.png" alt="Lambda Monitor tab showing CloudWatch invocation, duration and error graphs" width="520"></a> |

The screenshots show deployed infrastructure and console settings, including 38 invocations and zero reported errors in the selected CloudWatch window. That window is a point-in-time operational check, not an accuracy measure. The [live product](https://dzmiyttaowyci.cloudfront.net/) and its [OpenAPI documentation](https://dzmiyttaowyci.cloudfront.net/docs) show the running app; the tests above measure its behavior. [Automated test and deployment workflow](https://github.com/afreenorbit/sightline/actions/workflows/deploy.yml).

## Try it and reproduce the evidence

Open **[SiteParakh](https://dzmiyttaowyci.cloudfront.net/#story)** and select **Follow the story** for a guided wrong-floor chiller check. Run the check to see the photo, PO and submittal evidence, FAIL, next actions and NCR draft; open human review, then play the chiller decision from the synthetic site-walk recording. The walkthrough uses the working product, and a person must confirm any decision. You can also select **Check equipment** to take or upload your own label photo or try the other synthetic examples.

The demo labels and BIS licence snapshot are clearly marked as synthetic. The snapshot is not a live BIS lookup and the app does not claim an item is genuine.

For a local run on macOS or Linux, with recorded model responses and no API keys:

~~~bash
pip install -r requirements.txt -r requirements-dev.txt
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m uvicorn sightline.api:app --port 8000
~~~

Open http://localhost:8000. In a second terminal, reproduce the tests and real-photo decisions:

~~~bash
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m pytest -q tests
python -m eval.score_real_photo_blind --fetch-images
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions
~~~

The image-fetch command downloads ten upstream photos into ignored `data/external/`; the other two commands use recorded Textract and Claude responses from `cache/` and make no paid model calls. On Windows PowerShell, set `$env:OFFLINE='1'; $env:PRIVACY_PROVIDER='opencv'` before the Python commands. The results are written to [the decision JSON](eval/results/real_photo_decisions.json) and [photo audit JSON](eval/results/real_photo_blind.json).

The pipeline uses Amazon Rekognition for live face detection, Textract for OCR, Claude Haiku 5.5 for field reading, Sonnet 5.5 on weak reads, and Python/YAML rules for verdicts. [API, MCP, AWS and setup details](deploy/aws/README.md) · [Architecture](docs/ARCHITECTURE.md).
