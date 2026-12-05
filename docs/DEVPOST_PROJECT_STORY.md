## Inspiration

A project's purchase orders, submittals and drawings say what *should* be installed. A person on site sees what *is* there, but may not have those records to hand. SiteParakh connects the two before a mismatch becomes rework. That is the problem we chose for Kaya's **Track 02: Contextual Intelligence**.

*Parakh* means a test or examination in Hindi. Our aim is a practical install-time check, with an answer a site engineer can trace and act on.

## What it does

A site engineer photographs an equipment label and scans the location tag. SiteParakh reads the make, model and ratings, then compares them with the relevant **purchase order line, approved submittal, make list, ISI licence rule and location plan**. It returns **PASS**, **FAIL** or **NEEDS REVIEW**, with confidence, a source for each finding and a next action.

In the [live guided story](https://dzmiyttaowyci.cloudfront.net/#story), the chiller below is the approved model, but its scanned tag says **Level 3** while the order plans **Level 4**. SiteParakh cites both locations, returns FAIL and tells the team to hold installation and move the unit. It prepares a non-conformance draft; a person confirms the result before an NCR is issued.

![Synthetic chiller label used in the live SiteParakh demo](https://dzmiyttaowyci.cloudfront.net/assets/example-chiller-label.jpg)

The same service can show what is planned for a scanned room, count items against a delivery order and link a spoken site-walk decision to the item and recording moment it came from. Its REST API and **15 MCP tools** let another agent, such as Kaya's Amber, call these checks.

An approved DG set from the labelled synthetic demo shows the other side of the decision: a photographed item can pass when its evidence and project context agree.

![Synthetic DG-set label from a passing SiteParakh demo check](https://dzmiyttaowyci.cloudfront.net/v1/samples/synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg)

## How we built it

**The model reads; plain code decides; a person has the last word.** That rule shapes the whole pipeline:

1. Amazon Rekognition blurs faces before the photo is stored or read. Textract finds words and their positions on the label, trying a contrast-enhanced copy when the OCR read is weak.
2. Claude Haiku converts the photo into structured fields, with Sonnet retrying weak critical-field reads. An OCR agreement guard drops any value that cannot be found in Textract's text; approved records are never copied into the observed fields.
3. Plain Python and YAML rules match the item and check ratings, make, licence requirements and location. They produce the verdict and source citations. Ambiguous matches and weak evidence go to a person.

We built the mobile web UI, REST API and MCP server on one FastAPI service, deployed through AWS Lambda and CloudFront. DynamoDB stores results and the action log; S3 stores blurred photos. The [live walkthrough](https://dzmiyttaowyci.cloudfront.net/#how) uses this synthetic breaker label to show the read, guard, rule and human-review stages.

![Synthetic breaker label used in the live SiteParakh walkthrough](https://dzmiyttaowyci.cloudfront.net/assets/how-mcb.jpg)

## Challenges we ran into

The hardest part was preventing a plausible but unsupported PASS. A label can contain instruction-like text, two similar items can match the same order, and glare can hide a critical rating. The OCR guard rejects unsupported values; the matcher returns **AMBIGUOUS** or **UNMATCHED** instead of choosing a convenient record.

Public nameplate datasets introduced another challenge: some supplied labels were generated automatically and were wrong. We transcribed selected original photos by eye before judging the reader. On the difficult real photo below, the matching sample went to **NEEDS REVIEW** at 0.57 confidence rather than being passed automatically.

![Public motor nameplate 050.jpg from the real-photo review test](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/050.jpg)

The BIS portal's CAPTCHA also prevented a live licence lookup. Our demo uses a **dated, synthetic snapshot** and never claims a licence was verified live with BIS.

## Accomplishments that we're proud of

- **88 synthetic photos:** 0 false PASS across development and held-out test; all 21 planted problems in the held-out set were caught or sent to review.
- **9 adversarial photos:** 9/9 required outcomes, including prompt injection, look-alike text, covered ratings and privacy cases.
- **10 public physical nameplates:** 34/36 printed fields read correctly, 2 missed, 0 wrong; 4/4 absent or unclear fields appropriately withheld in a manual audit.
- **30 real-photo decisions against sample approvals:** 4 PASS, 19 FAIL, 7 NEEDS REVIEW. That is **0/20 false PASS** in deliberately wrong-room or wrong-voltage cases and **0/10 false FAIL** in matching cases.
- **208 passing offline tests.** Across the 88 synthetic checks, median API time was **5.6 seconds** and mean cost was about **$0.0039 per check**.

One source photo shows what those decisions mean. This real CG Power plate reads **415 V** and **3 phase**. Against a team-created matching approval and room, SiteParakh returned **PASS (0.87)**. With the same photo but a wrong supplied room it returned **FAIL (0.85)**; with a sample approval requiring 110 V it returned **FAIL (0.97)**.

![Public CG Power motor nameplate 020.jpg used in three decision scenarios](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg)

The photos are real; the approvals and room tags in these 30 decisions are **team-created test fixtures**, not historical buyer orders or independently verified site scans. We have not measured time or rework savings on a live construction project.

## What we learned

A photo becomes useful when it is connected to the order, the plan, the location and the next action. We also learned to check the quality of a benchmark's labels before trusting its score. Most of all, uncertainty is an important output: when evidence is missing, a human handoff is better than a confident guess.

## What's next for SiteParakh

Next we want to pilot SiteParakh with real installation photos and controlling project records, with consent and no people in frame. We prototyped a guarded crop re-read for uncertain ratings, inspired by [budgeted evidence acquisition](https://arxiv.org/abs/2606.16667); three difficult development photos showed no verdict gain, so it remains off by default. For larger drawing and submittal collections, [visual page retrieval](https://arxiv.org/abs/2407.01449) could find candidate pages, but each cited value would still need verification. We also plan to improve engraved-label reads, seek official BIS data access, and connect confirmed results to Amber and the handover asset register.
