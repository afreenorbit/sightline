# Real-photo decision replay with sample approvals

Ten [public motor nameplate photos](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) were run through SiteParakh's **offline photo reader replay and actual verifier**. The [hand-transcribed fields](real_photo_blind_truth.json) were used to create clearly labelled **sample** PO, submittal, approved-make, and location records. For each photo we tested a matching sample record, a wrong sample room, and a deliberately wrong 110 V sample voltage: 30 full decision cases. The sample records are test fixtures derived from the photos, **not historical purchase orders or verified physical locations**.

| Scenario | PASS | FAIL | NEEDS_REVIEW |
|---|---:|---:|---:|
| matching sample | 4 | 0 | 6 |
| wrong sample room | 0 | 10 | 0 |
| wrong sample voltage | 0 | 9 | 1 |

A wrong-room or wrong-voltage case must never PASS. Matching sample cases may go to review when a visible field is missed or evidence is unclear. A FAIL on a matching sample is an error and is reported in the rows below.

| Photo | Matching sample | Wrong room | Wrong voltage |
|---|---|---|---|
| 050.jpg | NEEDS_REVIEW | FAIL | NEEDS_REVIEW |
| 015.jpg | PASS | FAIL | FAIL |
| 079.jpg | NEEDS_REVIEW | FAIL | FAIL |
| 076.jpg | PASS | FAIL | FAIL |
| 053.jpg | NEEDS_REVIEW | FAIL | FAIL |
| 020.jpg | PASS | FAIL | FAIL |
| 042.jpg | NEEDS_REVIEW | FAIL | FAIL |
| 047.jpg | NEEDS_REVIEW | FAIL | FAIL |
| 04.jpg | PASS | FAIL | FAIL |
| 080.jpg | NEEDS_REVIEW | FAIL | FAIL |

[Per-case outputs](results/real_photo_decisions.json) retain the photo hash, verdict, confidence, reason, make, location, voltage result, and evidence types. Run `OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions` after downloading the ten images with `python -m eval.score_real_photo_blind --fetch-images`; the decision run makes no paid model calls.

This closes the **real-image-to-sample-approval decision test**. It does not establish accuracy against a real buyer's controlling order or actual scanned site location. The public cases we located do not publish a linked, authoritative photo + approval + location packet for the same item. The sample records are cited as sample records so the output cannot be mistaken for a real procurement decision.
