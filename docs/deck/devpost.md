# Devpost submission draft: SiteParakh

Paste-ready text for the Devpost form. Fields marked ⏳ need the team. Numbers are from `eval/report.md`, `eval/real_photo_blind_report.md` and `eval/real_photo_decisions_report.md` as of 5 Dec 2026.

---

## Form fields

| Field | Value |
|---|---|
| Project name | SiteParakh |
| Tagline (≤ 200 chars) | Photograph an equipment label; know if it is the approved item, from an approved make, with a listed ISI licence, in the right place. Every answer cited, uncertain ones sent to a person. |
| Track | Track 02: Contextual Intelligence |
| Division | Students |
| Team members and affiliations | ⏳ |
| Repository | https://github.com/afreenorbit/sightline |
| Live demo | https://dzmiyttaowyci.cloudfront.net |
| MCP endpoint | https://dzmiyttaowyci.cloudfront.net/mcp |
| API docs | https://dzmiyttaowyci.cloudfront.net/docs |
| Demo video (≤ 5 min) | ⏳ YouTube / Vimeo link |
| Deck (8–10 slides) | `docs/deck/siteparakh-deck.pdf` (10 slides) ⏳ upload |
| Built with | python, fastapi, mcp, claude-haiku-5-5, claude-sonnet-5-5, amazon-textract, amazon-rekognition, aws-lambda, amazon-cloudfront, amazon-dynamodb, amazon-s3, aws-ssm, github-actions, pydantic, opencv |

---

## Inspiration

On an Indian data-centre or building site, every piece of electrical and mechanical equipment is approved three times on paper: the purchase order, the approved submittal, and the approved-makes list. On site, the only link back to all of that is a small nameplate. A breaker from a brand that isn't on the list, a pump with the wrong rating, or a chiller installed on the wrong floor usually gets found at handover, when fixing it means removal and rework. Submittal review happens before delivery and checks paper; asset capture at handover records the label without checking it. Nothing checks at the moment of installation, when a mismatch is cheapest to fix.

## What it does

A site engineer photographs an equipment label. In about six seconds SiteParakh answers four questions: **is this the approved item, from an approved make, with a listed ISI licence, in the right place?** The answer is **PASS**, **FAIL** or **NEEDS REVIEW**. Every field shows what the label says, what was approved, and where the approved value came from (PO row, submittal page, the makes-list page and row, the scanned location tag), with a confidence. Anything uncertain goes to a person, and a person confirms every FAIL.

For Track 02 it goes beyond the check:

- **What should happen next:** every result says who does what (install, hold, move to the planned room and re-scan, re-photograph, confirm), and a FAIL gets a non-conformance report draft that is issued only after a person confirms it.
- **Where is it, and what is around it:** scan a room tag to see what the purchase orders plan for that room, what has been verified there, what turned up somewhere else, and what is in the room but belongs elsewhere. Gate deliveries are counted per PO line (COMPLETE / SHORT / OVER).
- **What was decided:** a site-walk recording becomes a decision log. Each decision quotes the exact words and the second they were said, is linked to the order line and its latest check, and waits for a person to confirm. "That pump" with two candidate pumps is flagged as ambiguous, not guessed.

It is a mobile web app, a REST API, and an **MCP server with 15 tools**, so an orchestrator agent such as Kaya's Amber can call `verify_item`, `get_room_status` or `extract_site_decisions` and get structured JSON with evidence, confidence and a next action.

## How we built it

One rule shaped every decision: **the model reads; plain code decides; a person has the last word.**

1. **Read.** Faces are blurred first (Amazon Rekognition, OpenCV offline). Textract reads words and their boxes; when that OCR read is weak, it also tries a contrast-enhanced image. Claude Haiku 5.5 turns the photo into typed fields; Sonnet 5.5 retries when many critical fields are weak. These are bounded attempts, with each call's model, cost and latency logged.
2. **Guard.** Every value Claude returns must align with Textract's OCR text, or it is dropped. The model cannot copy an expected PO value into what it "saw".
3. **Decide.** Plain Python and YAML: match the PO line and submittal (AMBIGUOUS / UNMATCHED are answers, never a guess), field rules with units and tolerances, the approved-makes list (taken from IIT Kanpur's public tender documents), a BIS licence snapshot, and the location plan. No model output can flip a verdict, so text printed on a label can't talk its way to a PASS.
4. **A person.** Review queue, confirmations, NCR issue, decision confirmation; every step is in an action log with model, cost and latency.

It runs as one serverless stack in AWS ap-south-1: CloudFront in front of a Lambda container image that serves the REST API, the MCP endpoint and the web app; DynamoDB for results and the action log; S3 for blurred photos; the Claude key in SSM Parameter Store. Every push to `main` runs 208 offline tests, then builds and deploys through GitHub Actions with OIDC. An offline mode replays recorded Textract and Claude responses, so anyone can run the app and the whole test suite with no keys and no cost.

## Results

- **Synthetic project (88 photos of 39 rendered labels):** 0 false PASS on dev (55) and on the held-out test set (33), which was run once after thresholds were tuned on dev only. Every planted problem was failed or sent to a person; every FAIL was a real problem; 83–85% of good items passed automatically, and 24–35% of checks went to a person.
- **Adversarial (9):** prompt injection printed on a label, covered ratings, look-alike makes and model numbers, blur, and faces. 9/9 behaved as required.
- **Real nameplates:** ten public motor-plate photos, transcribed by hand before looking at the output: 34/36 printed fields read correctly, **0 wrong**, 2 missed, 4/4 unclear fields correctly left blank. The same photos against labelled sample approvals (matching, wrong room, wrong voltage): **0 false PASS in 20, 0 false FAIL in 10**.
- **What went wrong, kept in the reports:** on a Wikimedia Commons breaker photo it misread the make, breaking capacity and poles; a STRAHLEN motor plate had a power-unit error.
- **Site walk:** on a 76-second synthetic recording, the live Haiku run found all 6 scripted decisions.
- **Cost and speed:** $0.0039 mean and 5.6 s median per check on the synthetic set (p95 13.0 s); real photos averaged $0.0063 and 7.9 s because they need the Sonnet fallback more often.

## Challenges we ran into

- **Keeping the model honest.** Early versions happily "read" the approved value from context. The OCR-alignment guard fixed that, at the cost of more abstentions on hard photos.
- **Look-alike characters.** `5SL6II6` vs `5SL6116`: normalising confusable characters made matches too generous, so a match that only works after swapping I for 1 is never accepted.
- **Identical items.** Two identical chillers on one PO meant the system had to say AMBIGUOUS and let the scanned serial or a person decide.
- **BIS.** The licence portal sits behind a CAPTCHA, which we do not bypass, so licence status comes from a dated, clearly labelled demo snapshot.
- **MCP on Lambda.** The MCP session manager needed one instance per event loop to work under Mangum.

## Accomplishments that we're proud of

Zero false PASS on held-out data, real photos checked against our own hand transcription before we looked at the output, and failures published next to the successes. Every verification decision points to its source, and the whole system runs offline for judges with one command.

## What we learned

Splitting "reading" from "deciding" made everything easier: the deterministic half is unit-testable, explainable and immune to prompt injection, and the model only has to do what it is good at. Abstaining is a feature: a reviewer glancing at a flagged photo is far cheaper than ripping out a wrong breaker months later.

## What's next for SiteParakh

A pilot with real install photos against a real project's records; lowering the review rate without allowing a false PASS; Amazon Transcribe for consented site walks; BIS data through an official channel; engraved and embossed plates; and plugging into Amber so delivery and install events trigger checks automatically. Inspired by [budgeted evidence acquisition](https://arxiv.org/abs/2606.16667), we prototyped a guarded crop re-read, but its three-photo development trial did not reduce review, so it remains off by default. For larger drawing and submittal collections, we would evaluate [visual page retrieval](https://arxiv.org/abs/2407.01449) to find candidate pages, followed by exact cited-value verification.

## Honesty notes (keep in the submission)

- The demo project, label photos and site-walk audio are synthetic and labelled as such. The approved-makes lists are real public documents (IIT Kanpur tenders).
- Real-photo verdict tests use sample approvals and room tags made by the team from our own transcriptions; they are not a real buyer's records.
- BIS licence results come from a demo snapshot, never "verified with BIS".
- No real people appear in any data.
