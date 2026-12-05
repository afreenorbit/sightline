# Data

Everything SiteParakh (Python package `sightline`) is evaluated or demoed on, where it came from, and what is synthetic.

```
data/
  projects/demo_dc_extension/   the demo project: project.json + docs/ (PO CSVs, submittals, delivery notes, location register)
  images/synthetic/             88 rendered label photos (39 labels × clean / angle / hard)
  images/adversarial/           9 attack photos (injection, covered model, look-alikes, blur, faces)
  truth/                        ground truth per label (L*.json) and per attack (adversarial/*.json)
  bis_snapshot/records.csv      licence records used by snapshot mode (see NOTES.md)
  external/                     downloaded public data — NOT committed; run scripts/fetch_public_data.py
```

## Public sources

| Source | URL | Licence | Used for |
|---|---|---|---|
| IIT Kanpur IWD, *List of approved make – Electrical Works*, tender 13-AC-EE-2024-72 | https://iitk.ac.in/iwd/file/2024/13-AC-EE-2024-72/List-of-approved-make-Electrical-Works.pdf | Public tender document (linked, not redistributed) | `approved_makes` in the demo project. Every entry cites page and row |
| IIT Kanpur IWD, *Approved Make List*, ED-EE-260 | https://iitk.ac.in/iwd/file/2025/ED-EE-260/Approved-Make-List.pdf | Public tender document | Cross-check of make names and aliases |
| Hugging Face `sergiudanstan/motor-nameplate-labels` and upstream `motor-nameplate` images | https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels | Dataset card declares MIT; upstream says images were gathered as web thumbnails | 60 public motor-image reads, 12-photo and 10-photo manual audits, and 30 real-photo-to-sample-approval decision cases. Photos are embedded by source URL in the reports, not copied into the repo |
| Hugging Face `darjja/nameplate_sample2` | https://huggingface.co/datasets/darjja/nameplate_sample2 | MIT | Development samples |
| Wikimedia Commons, *Motor Nameplate* by tony_duell | https://commons.wikimedia.org/wiki/File:Motor_Nameplate.jpg | CC BY 2.0 | Hand-audited real motor reader check |
| Wikimedia Commons, *Circuit breaker 10amps* by Nogo | https://commons.wikimedia.org/wiki/File:Circuit_breaker_10amps.jpg | Public domain | Hand-audited real MCB reader check |
| Wikimedia Commons, *Generator Nameplate PF Percent* by Wtshymanski | https://commons.wikimedia.org/wiki/File:Generator_Nameplate_PF_Percent.JPG | CC BY-SA 3.0 | Hand-audited real generator reader check |
| Hugging Face `kahua-ml/pompax-classification` (Mevaco) | https://huggingface.co/datasets/kahua-ml/pompax-classification | CC BY 4.0 | 60 images from its held-out test split for nameplate versus other field-emission checks; no attribute truth |
| Zenodo STRAHLEN dataset | https://zenodo.org/records/21862671 | Tables CC BY 4.0; photo rights vary by source | Reviewed attributes for one retrieved CC BY 3.0 motor plate image; see [external-source report](../eval/external_sources_report.md) |
| Wikimedia Commons, *Mona Lisa* | https://commons.wikimedia.org/wiki/File:Mona_Lisa,_by_Leonardo_da_Vinci,_from_C2RMF_retouched.jpg | Public domain | The painted face in adversarial cases A08/A09, so no real person is ever pictured |

`python scripts/fetch_public_data.py` downloads the IIT Kanpur and Hugging Face sources into `data/external/`. `python scripts/fetch_public_data.py commons_equipment` downloads the three Commons photos used in the [separate hand audit](../eval/commons_report.md). Save the painting yourself as `data/external/wikimedia/mona_lisa.jpg` if you want to rebuild the adversarial set; the built images are already in `data/images/adversarial/`.

`python scripts/fetch_public_data.py pompax strahlen` downloads the Pompax test split and STRAHLEN tables/metadata archive. STRAHLEN's photos are not in its archive; [`eval/run_strahlen_eval.py`](../eval/run_strahlen_eval.py) fetches and hash-checks the one explicitly CC-licensed source image used here. The downloaded datasets and images remain ignored under `data/external/`.

**About the nameplate dataset's labels:** they were generated automatically (OCR + Qwen2.5-1.5B), not by people. Many are wrong. For example, `07.jpg` is a blank NEMA template whose labels claim 230/460 V and 1765 RPM. That is why the eval also reports a hand audit of 12 photos (`eval/public_audit.json`), in which we wrote down what is actually printed.

**New real-photo benchmark:** [Ten source photos and manual field audit](../eval/real_photo_blind_report.md) show the image and four field outcomes for each selected physical plate. [Thirty full decisions](../eval/real_photo_decisions_report.md) run the same ten photos through the cached photo pipeline and verifier with team-created sample approvals. Each photo is tested against a matching record, a wrong room and a wrong 110 V approval. The approved records and room tags are derived test fixtures; they are not real buyer POs or independently observed site locations. The [benchmark script](../eval/run_real_photo_decisions.py) and [per-case JSON](../eval/results/real_photo_decisions.json) preserve every result. The ten-photo set is inside the earlier 60-photo public run, so counts should not be added together.

## Synthetic data (ours)

- **Labels** are rendered by `synth/render.py` from `synth/catalogue.py`. The catalogue holds real makes with plausible model numbers and ratings for 10 equipment types. Every image carries the text **SYNTHETIC TEST LABEL**.
- **Variants:** `clean`; `angle` (perspective warp, shadow); `hard` (blur, glare, tape, low light, some with a covered field).
- **The demo project** (`synth/build_demo.py`): 7 POs with 34 lines, 34 submittals (markdown "datasheets" with page numbers), delivery notes, and a location register that ties scan tags to drawing references. Approved makes are copied from the IIT Kanpur list. Everything else is invented and marked as demo data in `project.json`.
- **Planted problems** (23 of 39 labels): wrong rating, look-alike model suffix, wrong phase, wrong trip curve, unapproved make, missing ISI licence, inactive licence, wrong place, two identical serialised units, and decoys that resemble another PO line.
- **Splits:** by label, not by photo, so no label's variants appear in both. **dev** (55 photos) was used for tuning. **test** (33 photos) was run once at the end.
- **Adversarial** (`synth/build_adversarial.py`): 9 cases with the required outcome written in `truth/adversarial/*.json`.

## Privacy

There are no real people in any image. The only face is a public-domain painting, used to test the blur and reject paths. Nothing here identifies a person, and reviewer names in the demo are free text.
