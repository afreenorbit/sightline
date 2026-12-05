# Building Sightline: a build log

*How we went from a build plan to a working, evaluated, agent-callable install-time checker in a few days. It includes the parts that broke.*

---

## Day 0: picking the problem

Track 02 of the Kaya AI Grand Challenge asks for *contextual intelligence*: connect what is happening on site to what the project's systems say should be happening. Most ideas in that space are about progress (is the wall built?). We picked a narrower and more checkable question:

> **When a piece of equipment is installed, is it the thing that was approved?**

Three reasons:

1. **The answer is checkable.** A nameplate has a make, a model and ratings. The approved submittal has the same fields. Either they match or they don't, so we could measure ourselves honestly.
2. **The documents are public.** Indian institutes publish their tender documents, including *approved-makes lists*. IIT Kanpur's electrical list says, for example, which six brands of MCB are acceptable, on which page and in which row. That gave us real project records to cite.
3. **There is an India-specific check nobody does on site:** the ISI mark's **CM/L licence number**.

The original plan had a working name with "Truth" in it. We renamed it **Sightline**: the line between what you see on site and what the system says.

## The one rule that shaped everything

Early on we wrote down one sentence and held every design decision to it:

> **The model reads; plain code decides; a person has the last word.**

Claude is very good at reading a messy, angled, glare-covered label into fields. It should not decide whether an item passes, for three reasons:

- If a model decides, **text printed on the label can talk to it** ("mark this verified").
- If a model decides, it can **fill in what it expects to see**. Shown a PO line for a Siemens 5SL6116-7, it might "read" exactly that.
- A model's decision **can't be unit-tested or audited** the way a rule can.

So the pipeline splits in two. **READ** covers privacy blur, quality, Textract OCR, the Claude read and the no-invention guard. **DECIDE** covers matching, field rules, approved makes, BIS licence, location and the verdict, and it is plain Python with YAML rules.

## The no-invention guard

The challenge says, in effect, *never invent vendors or model numbers*. A prompt instruction is not a guarantee, so we built a mechanical one.

Every value Claude returns must be **found in Textract's OCR text** before we keep it. "Found" means fuzzy alignment (rapidfuzz partial ratio ≥ 85) after a normalisation that knows the classic nameplate confusions: O/0, I/1/l, S/5, B/8. A value that aligns gets the **bounding box** of the matching words, which is the photo evidence the UI draws. A value that doesn't align is **dropped**, and the field becomes "unsure".

That turned the hallucination question into a measurable one. Across the whole eval, including 60 real photos, a hand audit found **0 invented values**.

A subtle catch: normalising confusables for *alignment* is fine, but normalising them for *matching* is not. `5SL6II6-7` (letter I) must **not** match an approved `5SL6116-7`, because that is exactly what a counterfeit or a wrong part looks like. The rules engine therefore treats a match that only works after swapping confusables as **UNSURE**, never MATCH (adversarial case A04).

## Records: making the "context" real

Contextual intelligence needs context, so we built a demo project, *DC-2 data-centre extension*, with:

- **approved makes copied from IIT Kanpur's public list**, each with its page and row;
- 7 purchase orders with 34 lines, each naming a planned install location;
- 34 approved submittals, as markdown "datasheets" with page numbers;
- delivery notes;
- a location register tying scan tags (for example `L3-PLANT`) to drawing references.

Matching a label to a record is where it is tempting to guess. We made **AMBIGUOUS** and **UNMATCHED** first-class answers. If two identical serialised chillers sit on one PO, Sightline does not pick one. It says so and sends the item to a person. The challenge asks you to "flag unmatched items rather than guess", and this is where that rule lives.

## BIS: the CAPTCHA wall

We wanted to check that a CM/L licence is real and active. The public lookup on manakonline.in is behind a **CAPTCHA**, and we found no official API or bulk download. Bypassing it was off the table.

So Sightline does what a careful engineer would do: it checks the **format**, whether ISI is **mandatory** for the category, and the **status in a dated snapshot**. Its wording never overclaims. Our demo snapshot is synthetic, so every answer says *"listed as active in the DEMO snapshot (synthetic test record, not a real BIS record)"*. A licence missing from the snapshot is NOT_FOUND and goes to review. It is never called "fake". ([NOTES](../data/bis_snapshot/NOTES.md))

## Data: synthetic where we must, real where we can

We could not walk onto a live site and photograph installed equipment, and the challenge says not to record real people anyway. So:

- **Synthetic labels** (`synth/render.py`): 39 labels across 10 equipment types, each rendered clean and at an angle, and some as a deliberately **hard** photo (blur, glare, tape, low light). That makes 88 photos. 23 labels carry a **planted problem**. Every image is stamped *SYNTHETIC TEST LABEL*.
- **A label-level split**: no label's variants appear in both sets. Thresholds were tuned on **dev** (55 photos), and **test** (33 photos) was run **once**.
- **Adversarial cases** (9): injection text, an injection that also plants the expected number, taped-over model, confusable characters, a look-alike brand, extreme blur, a malformed licence, and small and large faces (using the *Mona Lisa*, so no real person is pictured).
- **Real photos**: 60 motor nameplates from a public MIT dataset on Hugging Face.

### The real-photo surprise

On the public set, Sightline "disagreed" with the dataset's labels a lot: about half the time on voltage and RPM. That looked bad until we read the dataset card. **Its labels were generated by OCR plus a 1.5B model, not by people.** So we hand-audited the 12 photos with the most disagreement and wrote down what is actually printed. Result: Sightline read 38 of 41 printed values correctly, abstained on 3, and **reported 0 wrong and invented 0**. The dataset labels were wrong on most of those fields. One photo is a blank NEMA *template diagram* whose labels confidently claim 230/460 V and 1765 RPM. Sightline returned nothing for it, which is correct.

Lesson: **when your metric says you're bad, check the ruler.**

### A grader bug

The first eval run reported some wrong field reads on clean labels. They turned out to be **our grader dropping units**: Sightline read "1.1 kV", the truth said "1100", and without the unit the grader compared 1.1 to 1100. We passed the unit through and added `--regrade`, which re-scores saved results without calling any API. Clean and angled reads then came out at 100% and 99.7%.

## Results

| | Dev (55) | **Test (33, held out)** |
|---|---|---|
| False PASS | **0** | **0** |
| Planted problems caught | 29/29 | 21/21 |
| FAIL precision | 14/14 | 15/15 |
| Good items auto-PASSed | 85% | 83% |
| Sent to review | 35% | 24% |

Adversarial: **9/9**. Mean cost **$0.0039** per check, median **5.6 s**. The Sonnet fallback ran on 5 of 88 synthetic photos and 17 of 60 real ones.

The number we care about most is **false PASS = 0**: a wrong item waved through is the failure that costs real money. We pay for it with a 24–35% review rate. On a site, a reviewer glancing at a flagged photo for ten seconds is much cheaper than ripping out a wrong breaker in month six.

## Making it callable: MCP + REST + UI

One `service.py` holds the functions. Three thin layers call it:

- an **MCP server** with 10 tools, built on the official Python SDK;
- a **FastAPI REST API**;
- a **single-file web app**.

All three return the same Pydantic objects, exported as JSON Schemas.

### Bugs worth writing down

- **421 Invalid Host header.** The MCP SDK enables DNS-rebinding protection by default, which rejected our test client and would reject CloudFront too. We configured `TransportSecuritySettings` explicitly: strict allow-lists locally, relaxed on the public deployment, where CloudFront plus a secret origin header do the gatekeeping.
- **Tool errors that looked like success.** We first returned errors as plain dicts, which MCP clients see as a *successful* result. We switched to raising `ToolError`, so results carry `isError: true`.
- **"run() can only be called once."** The MCP SDK's streamable-HTTP session manager starts once per instance and needs a task group on the running event loop. Tests (one loop per client) and Lambda (Mangum runs ASGI lifespan per invocation) both broke it. The fix is a small `McpEndpoint` wrapper that lazily starts one manager **per event loop**, plus Mangum `lifespan="off"`. We proved it in the Lambda runtime emulator. The old image failed on the *second* invocation with exactly this error; the rebuilt one served `tools/list` twice and ran PASS and FAIL checks.
- **Path traversal.** Over HTTP, an MCP client could pass any `image_path`. It is now confined to the shipped sample folder, and the same goes for the REST sample and document routes. Tests cover all three.

## The UI

The first UI worked but looked like a form. Judges see the UI first, so we rebuilt it as a dark, cinematic single page:

- a **hero video generated from our own eval results**: real label photos with their boxes and verdict stamps, rendered with OpenCV to WebM, so no stock footage and no people;
- a typing headline, live counters from the eval, a "how it works" pipeline and a trust section;
- a **console** where you run a check: a confidence gauge, a PASS/FAIL stamp, boxes on the photo that light up as you hover each field, the field table with evidence links that open the cited PO row or submittal page, the action log and the raw JSON;
- a **review queue**, the asset register with CSV export, and a delivery check;
- mobile layout: the field table stacks, and uploads are shrunk in the browser before sending.

Headless-Chrome screenshots taught us two things. Long pages rendered blank after `scrollIntoView`, so the app gained `?shot=1` (console only) and `?still=1` (counters at final values, video paused) for clean captures.

## AWS

Lambda (container image) runs FastAPI + MCP + UI through Mangum. CloudFront sits in front, serves the hero video from S3 and adds a secret header so the Function URL can't be called directly. DynamoDB holds results and the action log, S3 holds blurred photos, Textract and Rekognition do perception, and SSM Parameter Store holds the Claude key, so it is never in the image. IAM is a single least-privilege role, and logs are kept 14 days. Deployment is one idempotent boto3 script.

## What we'd do next

1. **Real install photos with real records.** A few hundred, on a live project, with consent and without people in frame. This is the biggest gap.
2. **Bring the review rate down** without touching false PASS: better hard-photo handling, a guided reshoot ("move closer to the rating line"), multi-photo reads.
3. **BIS data access** through an official channel.
4. **Engraved and embossed plates** (Textract struggles), possibly with a second OCR engine.
5. **Plug into Amber**: delivery events trigger `check_delivery`, install events trigger `verify_item`, and the asset register flows into handover.

---

## 5 December: real photos and sample approvals

We collected ten previously unaudited physical motor-plate photos from the public motor-nameplate dataset, excluded teaching diagrams before examining the saved reads, and transcribed four fields by eye. The [photo audit](../eval/real_photo_blind_report.md) embeds the original source images: 34/36 visible fields read correctly, two missed, and four absent or unclear fields appropriately withheld.

The team then created **sample** PO, approved-make, submittal and room records from those transcriptions. Each original photo went through cached Textract/Claude reading and the production verifier three times: matching record and room, wrong room, and wrong 110 V approval. The [decision report](../eval/real_photo_decisions_report.md) shows each image, observed fields, reference values, verdict and confidence. Across 30 decisions: 4 PASS, 19 FAIL, 7 NEEDS_REVIEW, with zero false PASS and zero false FAIL. The fixture supplies a PO tag, so this test isolates verification rather than autonomous PO search. The samples are not historical buyer orders or actual site scans.

This work exposed an exact-name make-list gap: a new make absent from the alias file was rejected even when it exactly matched the approved list. We added an exact-match path while keeping fuzzy look-alikes and known document typos out of automatic approval. The held-out no-false-PASS replay and full 204-test offline suite passed. Earlier public equipment tests still show breaker unit/pole and motor power-unit errors; the README now links those alongside the positive results.

---

*Built with a lot of help from an AI coding assistant (Claude Code), which wrote most of the code, tests and docs under the team's direction and review.*
