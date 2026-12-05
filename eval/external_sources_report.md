# External-source evaluation, 5 December 2026

The four sources proposed for broader testing have different labels, so their results measure different things. The [original evaluation](report.md) still contains the synthetic install-time verdicts and 60 public motor-photo reader runs. No external source here has real purchase orders and site locations, so none measures a real-world PASS/FAIL rate.

| Source | What we ran | Result | Limitation |
|---|---|---|---|
| [Motor nameplates](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) | Existing 60 real photos; 12 hand-audited over 48 field slots | 38/41 printed fields correct, 3 missed, 0 wrong; 7/7 absent fields correctly empty | Dataset labels are automatically generated and noisy; [methods and audit](report.md) |
| [Wikimedia Commons equipment](commons_report.md) | 3 photos, transcribed by hand | 14 correct values, 1 correct abstention, 2 misses, 3 wrong | Small selected reader-only set; includes a breaker unit error |
| [Pompax](https://huggingface.co/datasets/kahua-ml/pompax-classification) | Held-out test split: all 30 `inne` (other) images and 30 evenly spaced `tabliczka-znamionowa` (nameplate) images | Field-emission proxy: 27/30 nameplate images yielded a field; 27/30 other images yielded none | No field truth, and SiteParakh has no dedicated nameplate-presence classifier; these are **not** classification accuracy scores |
| [STRAHLEN](https://zenodo.org/records/21862671) | 1 retrieved CC BY 3.0 motor plate image against its human-reviewed attribute table | 7 correct values, 2 correct abstentions, 1 wrong unit/value | The archive contains 200 tables but no photo bytes; most linked photos have restrictive or unclear reuse rights. This single image is a flat plate graphic, not a site photograph |

## Pompax: what the proxy shows

Pompax supplies 2,772 images and a nameplate-versus-other label, but no rating transcriptions. We downloaded its **236-row test split**, excluded the one unlabeled row, and fixed a 60-image subset in [`run_pompax_eval.py`](run_pompax_eval.py). Every request returned HTTP 200. The median number of non-null fields was 4.5 on the 30 labeled nameplates and zero on the 30 labeled other images. The three labeled nameplates with no fields (IDs 139, 146, 200) have visibly faded, damaged, or low-contrast plates. Of the three labeled other images with fields, IDs 4 and 5 show equipment or gauge branding without a plate. ID 8 visibly **does have a Potter plate** despite the dataset's `other` label. Treating all three as false detections would therefore overstate error. [Recorded per-image outputs](results/pompax_subset.json) include IDs, image hashes, fields, cost estimates, and API latency.

The 60 calls cost an estimated **$0.479** in the app's accounting; median API latency was **4.7 s**. This measures reader behavior on selected images, not whether any extracted field is correct. Pompax is CC BY 4.0 and traces its images to Mevaco's Roboflow release, as stated on its dataset card.

## STRAHLEN: reviewed fields exposed a unit error

The [STRAHLEN dataset](https://zenodo.org/records/21862671) has 200 human-reviewed records (50 each for motors, pumps, vessels, exchangers). Its archive includes source URLs, checksums, and three layers of attribute tables, but the photographs must be fetched separately. Of 200 photo metadata rows, one explicitly says `cc-by-3.0`; the others say copyright asserted, all rights reserved, unstated, uploader rights, or unknown. We retrieved that one image (`motor_image_002`) and verified its SHA-256 against STRAHLEN metadata. Its reviewed table prints **30.00 H.P.**, 34.9 A, 460 V, 3 phases, 60 Hz, and 1765 RPM.

SiteParakh read the make, model, current, voltage, phase, frequency, and speed correctly, and left absent serial number and power factor empty. It returned **`rated_power_kw = 30.00` with unit `H.P.`**, rather than converting to about 22.37 kW or withholding the incompatible value. That is a field error; matching OCR digits alone did not catch it. The [recorded output](results/strahlen_sample.json) includes the source page, image and table hashes, and API result. Run `python scripts/fetch_public_data.py strahlen` then `python -m eval.run_strahlen_eval` to reproduce this billable test.

## Next accuracy work

The public tests identify two concrete engineering fixes: enforce units before a numeric value enters a canonical `*_kw` or `*_ka` field, and require contextual evidence before assigning a pole count. These need verifier regression cases and the no-false-PASS replay before any production change. The recorded results above are pre-fix measurements.
