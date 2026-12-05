# SiteParakh

### Know what is actually installed.

SiteParakh checks an equipment label against what a project approved, at the moment of installation. One photo becomes a clear **PASS**, **FAIL**, or **NEEDS REVIEW**, with evidence for the decision.

*Parakh* is Hindi for a test or an assay. The repository and Python package are still called `sightline`, the project's earlier name.

**[Try the live demo](https://dzmiyttaowyci.cloudfront.net/)** · [Evaluation results](eval/report.md) · [Deployment details](deploy/aws/README.md)

![SiteParakh landing page](docs/img/ui_hero.jpg)

## The problem

Equipment is approved in purchase orders, submittals, make lists, and location plans before it reaches site. The physical item can still have a different rating, an unapproved make, a missing licence, or the wrong destination. These differences are easy to miss when the only link back to the paperwork is a small nameplate. Discovering them at handover can mean removal, rework, and delay.

## Our solution

1. **Capture the label.** A site engineer takes a photo or selects a synthetic demo label. Faces are blurred before the photo is stored or read.
2. **Check the evidence.** SiteParakh reads label fields, ties each value to words on the photo, and compares them with the matching PO line, approved submittal, approved make list, licence snapshot, and planned location.
3. **Act on a traceable result.** Plain rules issue the verdict. Uncertain readings go to a person; a reviewer has the last word. The result shows the observed value, approved value, and source for each check.

After a check, SiteParakh also says what should happen next and who does it, drafts a non-conformance report for a FAIL, shows what a room is still missing, and turns a recorded site walk into a decision log in which every decision links to the moment it was said and the order line it is about. A person confirms each one.

The same checks are available in the mobile web app, the REST API, and an MCP server with **15 tools**. [See the architecture and implementation notes](docs/BUILD_PLAN.md).

## See the difference

This synthetic chiller label matches the approved model, but its scanned site tag says **Level 3** while the PO plans **Level 4**. SiteParakh flags the location before the installation is accepted.

| Before the check: a label on site | After the check: a decision with sources |
|---|---|
| ![Synthetic chiller nameplate](sightline/web/assets/example-chiller-label.jpg) | ![SiteParakh console showing a wrong-place result](docs/img/ui_check_fail.jpg) |

![SiteParakh example explaining the wrong-floor problem](docs/img/ui_example.jpg)

**Impact:** a mismatch can be raised while the item is still accessible. The team gets a next action and an evidence record for review, rather than relying on memory at handover. This is the intended workflow benefit; we have not measured time or rework savings on live projects.

## What we have measured

| Evaluation | Observed result |
|---|---|
| Install-time checks on 88 synthetic photos | **0 false PASS** observed across dev and held-out test |
| Adversarial labels | **9/9** handled without a false PASS |
| Pre-transcribed real equipment photos | **34/36** visible fields read correctly on ten previously unaudited physical plate photos; **2 misses, 0 wrong values, 4/4 correct abstentions**; [selection and per-photo evidence](eval/real_photo_blind_report.md) |
| Real-photo decision replay with sample approvals | **30 photo-to-record cases**: 4/10 matching items auto-PASS, 6/10 sent to review, 0/10 falsely FAIL; 10/10 wrong-room cases FAIL; 9/10 wrong-voltage cases FAIL and 1/10 goes to review; **0 false PASS**; [case-by-case evidence](eval/real_photo_decisions_report.md) |
| Three hand-audited real equipment photos | **14 correct values, 1 correct abstention, 2 misses, 3 wrong fields**; [see the errors and source photos](eval/commons_report.md) |
| Pompax held-out subset | **60 images tested**; 27/30 labeled plates yielded fields, 27/30 labeled non-plates yielded none; [label caveats](eval/external_sources_report.md) |
| STRAHLEN reviewed table | **1 licensed source image tested**; 7 correct fields, 2 correct abstentions, 1 unit error; [details](eval/external_sources_report.md) |
| Public asset-record case studies | **5 real-photo reads** across DC HVAC, Metro switchgear and HOS compressors; the DC models linked to source asset rows, Metro exposed conflicting revisions, and a HOS model read disagreed with its listing; [full evidence and limits](eval/public_cases_report.md) |
| Public real-record decision cases | **7/7 original valve plate-marking mismatches** reproduced from an NRC serial-level table; a signed AHU exception and unlinked DOE examples stay unresolved; **text records, not photo-to-PO product accuracy**; [source and replay](eval/real_record_report.md) |
| Median check time | **5.6 s** in the recorded evaluation |

The original 88-photo verdict numbers use a synthetic project, not a field deployment. The new [real-photo decision replay](eval/real_photo_decisions_report.md) runs the photo pipeline and verifier against **team-created sample approvals and locations**, with those sources explicitly labelled in every result. The [pre-transcribed photo check](eval/real_photo_blind_report.md) is reader-only. The [four-source external evaluation](eval/external_sources_report.md) tests label reading and field emission. The [public asset-record cases](eval/public_cases_report.md) add real documents and locations; the [NRC/NEBB/DOE record cases](eval/real_record_report.md) add documented decisions and missing-evidence checks. No public packet here establishes accuracy against a real buyer's controlling PO and actual scanned site location. Earlier tests exposed breaker and motor unit errors, an incorrect pole count, and a HOS model disagreement that need correction before relying on those fields.

## Try the demo

Open **[SiteParakh](https://dzmiyttaowyci.cloudfront.net/#story)** and select **Follow the story** for a guided wrong-floor chiller check. Run the check to see the photo, PO and submittal evidence, FAIL, next actions and NCR draft; open human review, then play the chiller decision from the synthetic site-walk recording. The walkthrough uses the working product, and a person must confirm any decision. You can also select **Check equipment** to take or upload your own label photo or try the other synthetic examples.

The demo labels and BIS licence snapshot are clearly marked as synthetic. The snapshot is not a live BIS lookup and the app does not claim an item is genuine.

For a local, offline run:

~~~bash
pip install -r requirements.txt -r requirements-dev.txt
OFFLINE=1 PRIVACY_PROVIDER=opencv python -m uvicorn sightline.api:app --port 8000
~~~

Open http://localhost:8000. The replay data in cache/ lets the demo run without external model calls. Run OFFLINE=1 PRIVACY_PROVIDER=opencv python -m pytest -q for the offline checks. [API, MCP, AWS, and setup details](deploy/aws/README.md).
