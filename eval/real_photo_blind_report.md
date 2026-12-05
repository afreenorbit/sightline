# Pre-transcribed real equipment photos

Ten physical motor nameplate photos from the [public motor dataset](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) were selected from previously unaudited saved reads. Two seeded samples of ten also contained ten diagrams or editorial graphics; those were excluded **before** looking at outputs. The four fields for each retained photo were transcribed visually in [the frozen truth file](real_photo_blind_truth.json) before opening its saved reader output. This is a blinded *manual comparison* of existing outputs, not a new live or prospective model run.

**Result:** 34/36 printed fields correct; 2 missed; 0 wrong; 4/4 unclear or absent fields correctly withheld. These are field counts from ten selected photos, not a population accuracy estimate.

| Photo | Correct printed | Missed | Wrong | Correct abstention | Unsupported |
|---|---:|---:|---:|---:|---:|
| 050.jpg | 4 | 0 | 0 | 0 | 0 |
| 015.jpg | 4 | 0 | 0 | 0 | 0 |
| 079.jpg | 2 | 0 | 0 | 2 | 0 |
| 076.jpg | 4 | 0 | 0 | 0 | 0 |
| 053.jpg | 3 | 1 | 0 | 0 | 0 |
| 020.jpg | 4 | 0 | 0 | 0 | 0 |
| 042.jpg | 4 | 0 | 0 | 0 | 0 |
| 047.jpg | 3 | 1 | 0 | 0 | 0 |
| 04.jpg | 4 | 0 | 0 | 0 | 0 |
| 080.jpg | 2 | 0 | 0 | 2 | 0 |

The misses are `053.jpg` (the plate says `3~motor`, but the reader left phase empty) and `047.jpg` (the visible Baldor Reliance make was withheld). On `079.jpg` and `080.jpg`, maker or phase information was unclear or unprinted, and the reader withheld it. Multiple voltage and speed values were accepted only when printed on the same plate; this evaluation does not check whether the reader kept a coherent frequency row across fields.

The dataset's generated labels were **not** used as truth. The [per-photo result](results/real_photo_blind.json) includes the saved reader values, accepted markings, status, image SHA-256, cost estimates, and API timings. Image bytes remain in ignored `data/external/`. Reproduce with `python -m eval.score_real_photo_blind --fetch-images` (or omit the flag when the photos are already present). This may download the ten source images but makes no billable model calls.

These photos have no linked project purchase orders, controlling submittals, or verified site locations. This result measures selected photo field reading only. It does **not** establish real-world installation PASS/FAIL accuracy or calibrated confidence. Previous [external-source tests](external_sources_report.md) exposed a breaker unit and pole error and a motor power-unit error, so this ten-photo result should not be presented as eliminating those known failures.
