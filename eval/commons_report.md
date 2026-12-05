# Three external equipment photos: hand audit

On 5 December 2026 we downloaded three real, individually licensed photos from Wikimedia Commons: an [Electrolux motor plate](https://commons.wikimedia.org/wiki/File:Motor_Nameplate.jpg), [two ABL SURSUM circuit breakers](https://commons.wikimedia.org/wiki/File:Circuit_breaker_10amps.jpg), and a [Canadian Westinghouse generator plate](https://commons.wikimedia.org/wiki/File:Generator_Nameplate_PF_Percent.JPG). We inspected the full-size photos and transcribed the visible fields by hand in [`commons_audit.json`](commons_audit.json). The exact live `/v1/read` outputs, original-file SHA-256 hashes, model names, cost estimates, and API timings are in [`results/commons_equipment.json`](results/commons_equipment.json).

| Field-level outcome | Count | Meaning |
|---|---:|---|
| Correct value | 14 | Value matches the visible marking, including units |
| Correct abstention | 1 | No IS standard printed on the breaker |
| Missed field | 2 | Motor voltage was guarded; breaker model was not returned |
| Wrong value or unit | 3 | Breaker make, breaking capacity, and poles |

The generator's main eight fields were read correctly. The motor was classified as `other` despite being a motor, and its visible 110 V was withheld by the OCR guard. The breaker exposed the most important weakness: the plate prints `10000` A breaking capacity, but the reader returned `10000` **kA**; it also used an unrelated `3` as the pole count. These are field errors, even though the digits appear in the OCR text. We excluded the generator serial number from scoring because its final characters are not clear enough for a confident human transcription.

This is a small, selected, reader-only test. There are no purchase orders, approved submittals, or site locations for these historic public photos, so it does **not** measure end-to-end PASS/FAIL accuracy or deployment performance. The photos are not committed. Their source pages credit tony_duell (CC BY 2.0), Nogo (public domain), and Wtshymanski (CC BY-SA 3.0), respectively.

To reproduce, run `python scripts/fetch_public_data.py commons_equipment`, then `python -m eval.run_commons_eval`. The second command calls the deployed API and incurs a small charge; it requires network access. Compare the new output with the hand audit, since model responses can change. This run's three reported costs total **$0.0111** and its median API latency is **5.7 s**. These estimates omit the user's network upload time.
