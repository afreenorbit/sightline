# Real documentary decision cases, 5 December 2026

This benchmark uses **actual reported equipment records**, hand-transcribed from primary public sources. It tests a narrow, deterministic comparison of what a record says was **required** against what it says a plate **printed**. It does **not** send a photograph through SiteParakh, run its REST/MCP verifier, or measure installed-item PASS/FAIL accuracy. The input, evaluation code, and saved output are [`real_record_cases.json`](real_record_cases.json), [`run_real_record_eval.py`](run_real_record_eval.py), and [`results/real_record_decisions.json`](results/real_record_decisions.json). Run `python -m eval.run_real_record_eval` offline at no API cost.

## Seven NRC valve records: real plate-marking mismatches

The [US Nuclear Regulatory Commission's initial Part 21 report, event 36931](https://www.nrc.gov/regulations-legislation/reports-associated-with-events/part-21-reports/2000/2000150) identifies Southern Nuclear PO **6040304**, contract item **002**, Dresser part **3990C-1-S4-MS-33-SC-SC-GS**, and seven valve serial numbers. The customer's receiving inspection found that the code plates and nameplates had the set-pressure markings interchanged. We transcribed the report's `SET PRESSURE REQD`, `CODE PLATE`, and `NAME PLATE` columns; we did not transcribe a photograph.

| Serials | Required | Printed on both plates | Decision on *printed marking* |
|---|---:|---:|---|
| `B119588-2-1` through `B119588-2-5` | 250 psig | 170 psig | 5 mismatches |
| `B119588-3-1` and `B119588-3-2` | 170 psig | 250 psig | 2 mismatches |

The deterministic replay reports **7/7 original nameplate mismatches and 7/7 original code-plate mismatches**. This is the result of comparing already published numbers, not a measured photo-reading success rate. The [NRC follow-up](https://www.nrc.gov/regulations-legislation/reports-associated-with-events/part-21-reports/2000/2000151) states that the **physical set pressures were correct** against the approved general arrangement drawing. Dresser made replacement plates, checked them against that drawing, and installed them with an Authorized Nuclear Inspector witnessing. It does **not** publish seven replacement plate readings. The benchmark therefore records a **reported group correction** and leaves each replacement-plate comparison at `NEEDS_REVIEW`; it does not count seven new PASS cases. No installation-location check is possible: this was caught at receiving inspection.

This case is about a dangerous *marking error*, not proof of seven physically mis-set valves. SiteParakh currently has no pressure-relief-valve category or set-pressure field, so its product verifier did not generate these decisions. Adding those fields would require a separate supported workflow, guard coverage, and tests before any product claim.

## Signed commissioning exception: evidence remains incomplete

The [NEBB presentation, PDF page 18](https://www.nebb.org/wp-content/uploads/2021/09/Panel_Discussion.pdf#page=18) reproduces a signed pre-functional checklist for `AHU-E-02`, serving Study Collection Level 2, room 118.37. Among its listed exceptions is **“AHU fan for E02 does not match approved submittal.”** This is a real documented field exception, but the slide does not publish the fan plate photo, the approved fan values, the specific difference, or its final disposition. The benchmark records the stated exception and returns `NEEDS_REVIEW` for a field-by-field comparison. The checklist's approval is explicitly **with exceptions**; it is not proof that this fan was accepted as installed.

## DOE examples: an apparent pair is not an item match

The [US Department of Energy webinar slide, PDF page 22](https://www.energy.gov/sites/default/files/2023-09/UPDATED%20SEPT%2020%20-%20Slides%20from%20Transformer%20and%20Extended%20Product%20Systems%20Information%20Webinar%20Aug%209%202023.pdf#page=22) places an ABB transformer nameplate photo and a City of Lompoc transformer purchase order under **“Examples of Supporting Documentation.”** It does not link the photographed serial to an order line, establish project approval, or show installation location. The benchmark returns `NEEDS_REVIEW` even though the two images share a slide. Treating their proximity as evidence of a PASS would be a false association.

## What this establishes

- A reproducible, sourced **real-record plate-marking mismatch** case with seven distinct serials and a documented correction.
- Two evidence-boundary cases where an exception lacks field values or pictured documents lack an item link; neither becomes a MATCH.
- **No real-photo, end-to-end product PASS/FAIL measurement.** That still requires the original installed-item photo, a controlling approved PO/submittal revision, an item/location link, and independent review for the **same** item.

The input is a small, selected set of primary documents, not a representative sample or a measured accuracy estimate. The sources may remain accessible while their wording changes; the hand transcription and source URLs are preserved in the repository for audit. The tests check the seven exact original rows and the no-match behavior when item identity, authority, or a value is missing.
