# Real photos through the decision path

**What this tests.** Ten physical motor-plate photos from the [source dataset](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) went through the privacy, OCR, model-reading and OCR-guard pipeline in `OFFLINE=1` replay mode, then the production verifier. Cached Textract and Claude responses preserve the original reads; all 30 cases report `cached: true`. The photos are embedded below from the [upstream image collection](https://huggingface.co/datasets/sergiudanstan/motor-nameplate). The dataset's automatically generated field labels were **not** used as truth.

**How we made the reference.** Before inspecting these ten saved reads, we [transcribed four fields by eye](real_photo_blind_truth.json): make, voltage, speed and phase. A script then made a clearly labelled **sample** PO line, approved-makes entry, submittal and planned `ROOM-A` from each transcription. No value from the PO was copied into `observed`; the reader supplied observed values from the image. The sample submittal checks make, voltage and phase; speed is transcribed for the separate reading audit but not an approval criterion here. The user-supplied PO tag `SAMPLE-xx/1` isolates verification from autonomous PO search.

**Three scenarios per photo.** (1) Matching sample: transcribed make and voltage, scanned `ROOM-A`. (2) Wrong room: same approved item, scanned `ROOM-B`. (3) Wrong voltage: the sample approval requests **110 V** while the photographed plate shows a different rating, scanned `ROOM-A`. These are controlled test fixtures, **not historical purchase orders or verified physical locations**. Each field cites the photo region and the [sample truth record](real_photo_blind_truth.json); a location result cites the sample record and supplied room tag.

## How outcomes were judged

- **PASS:** the sample PO is matched, required photo fields match the sample submittal, the make is on the sample approved list, location is `ROOM-A`, and overall confidence reaches 0.80 without unresolved checks.
- **FAIL:** a sufficiently confident critical mismatch or a wrong scanned room. The result still goes to a person for confirmation.
- **NEEDS_REVIEW:** a missing or low-confidence field, or a mismatch whose confidence is below the 0.70 automatic-FAIL threshold. It is an abstention, not a PASS.
- **False PASS** means a deliberately wrong-room or wrong-voltage case returned PASS. **False FAIL** means a matching sample case returned FAIL. Review is counted separately in both groups.

## One case from photo to verdict

<img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg" alt="CG Power motor nameplate, source photo 020.jpg" width="420">

[Original photo 020.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/020.jpg) shows **CG Power**, **415 V ±10%**, and **3 phase**. The team-created sample approval records CG Power, 415 V, 3 phase and planned `ROOM-A`. The reader returned the same make, 415 V ±10% and 3 phase from the image. Its source fields cite the photo and sample record. The three recorded decisions were:

| Scenario | Actual result | Why |
|---|---|---|
| matching sample | **PASS** (0.87) | Field checks, approved make and room agree; confidence clears 0.80. |
| wrong sample room | **FAIL** (0.85) | The planned room is `ROOM-A`; supplied scan is `ROOM-B`. |
| wrong sample voltage | **FAIL** (0.97) | The sample expects 110 V; the plate reads 415 V ±10%. |

## Results across all ten real photos

| Scenario | PASS | FAIL | NEEDS_REVIEW |
|---|---:|---:|---:|
| matching sample | 4 | 0 | 6 |
| wrong sample room | 0 | 10 | 0 |
| wrong sample voltage | 0 | 9 | 1 |

**0/20 false PASS; 0/10 false FAIL.** Four matching items auto-PASSed; six went to review. Ten wrong-room cases FAILed. Nine wrong-voltage cases FAILed, and one went to review because its voltage confidence was below the automatic-FAIL threshold.

## Source photos and each result

The thumbnail links to its original file. The `Read` column is the production reader output; `—` means withheld. Each result shows verdict and overall confidence. The full [machine-readable results](results/real_photo_decisions.json) include image SHA-256, source URL, observed and approved values, reasons and evidence types.

| Source photo | Human transcription: make; voltage; phase | Reader: make; voltage; phase | Matching | Wrong room | Wrong voltage |
|---|---|---|---|---|---|
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/050.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/050.jpg" alt="Source motor plate 050.jpg" width="180"></a><br>[050.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/050.jpg) | EMERSON; 208-230/460; 3 | EMERSON; 208-230/460; 3 | **NEEDS_REVIEW** (0.57) | **FAIL** (0.85) | **NEEDS_REVIEW** (0.57) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/015.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/015.jpg" alt="Source motor plate 015.jpg" width="180"></a><br>[015.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/015.jpg) | MALMBERGS; 230/400; 3 | MALMBERGS; 230/400; THREE-PHASE | **PASS** (0.89) | **FAIL** (0.85) | **FAIL** (1.00) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/079.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/079.jpg" alt="Source motor plate 079.jpg" width="180"></a><br>[079.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/079.jpg) | unclear / absent; 208-230/460; unclear / absent | —; 208-230/460; — | **NEEDS_REVIEW** (0.80) | **FAIL** (0.85) | **FAIL** (1.00) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/076.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/076.jpg" alt="Source motor plate 076.jpg" width="180"></a><br>[076.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/076.jpg) | CHIN-CHO ELECTRICALS; 380/660; 3 | Chin-Cho Electricals; 380/660; 3 | **PASS** (0.89) | **FAIL** (0.85) | **FAIL** (1.00) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/053.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/053.jpg" alt="Source motor plate 053.jpg" width="180"></a><br>[053.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/053.jpg) | HOYER; 400/690; 3 | HOYER; 400/690; — | **NEEDS_REVIEW** (0.80) | **FAIL** (0.85) | **FAIL** (0.99) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg" alt="Source motor plate 020.jpg" width="180"></a><br>[020.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/020.jpg) | CG POWER AND INDUSTRIAL SOLUTIONS LTD; 415±10%; 3 | CG Power and Industrial Solutions Ltd; 415±10%; 3 PHASE | **PASS** (0.87) | **FAIL** (0.85) | **FAIL** (0.97) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/042.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/042.jpg" alt="Source motor plate 042.jpg" width="180"></a><br>[042.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/042.jpg) | ALFRED IMHOF AG; 220-240/380-415; 3 | ALFRED IMHOF AG; 220-240 / 380-415; 3 | **NEEDS_REVIEW** (0.72) | **FAIL** (0.85) | **FAIL** (0.80) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/047.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/047.jpg" alt="Source motor plate 047.jpg" width="180"></a><br>[047.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/047.jpg) | BALDOR RELIANCE; 230/460; 3 | —; 230/460; 3 | **NEEDS_REVIEW** (0.89) | **FAIL** (0.85) | **FAIL** (1.00) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/04.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/04.jpg" alt="Source motor plate 04.jpg" width="180"></a><br>[04.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/04.jpg) | CROWN TRITON; 460; 3 | Crown Triton; 460; 3 | **PASS** (0.89) | **FAIL** (0.85) | **FAIL** (1.00) |
| <a href="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/080.jpg"><img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/080.jpg" alt="Source motor plate 080.jpg" width="180"></a><br>[080.jpg source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/080.jpg) | unclear / absent; 230/400; unclear / absent | —; 230/400; — | **NEEDS_REVIEW** (0.72) | **FAIL** (0.85) | **FAIL** (0.81) |

## Why six matching cases went to review

- `050.jpg`: the overall confidence was 0.57, below the 0.80 PASS threshold. Its wrong-voltage scenario also went to review: the voltage mismatch confidence was 0.64, below the 0.70 automatic-FAIL threshold.
- `079.jpg`: the maker is unreadable, so the approved make cannot be established.
- `053.jpg`: the visible 3-phase marking was missed; without a model in the sample approval, all approved ratings must be read.
- `042.jpg`: the overall confidence was 0.72, below the 0.80 PASS threshold.
- `047.jpg`: the Baldor Reliance make was withheld by the OCR agreement guard.
- `080.jpg`: no clear maker or phase is printed on the photographed plate.

## Reproduce and interpret

```bash
python -m eval.score_real_photo_blind --fetch-images
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions
OFFLINE=1 python -m pytest -q tests
```

The first command downloads the ten original images if absent. The evaluation uses committed cached responses and makes **no paid model calls**. Its sample records are created by [`project_for`](run_real_photo_decisions.py) from the [frozen manual transcription](real_photo_blind_truth.json); the [result JSON](results/real_photo_decisions.json) contains all 30 outputs. Raw source photos remain in ignored `data/external/` and are displayed here from their source host.

**Scope:** this is a real-image-to-**sample-approval** decision test. It demonstrates the product's decision path on realistic photographs, including appropriate human handoff. It does not measure performance against a real buyer's controlling PO or an independently verified site location. Earlier public-photo tests found a breaker unit and pole error and a motor power-unit error; see the [external-source report](external_sources_report.md).
