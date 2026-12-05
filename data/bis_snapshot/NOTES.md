# BIS licence snapshot: what it is and why

Products under compulsory certification in India (for example MCBs to IS/IEC 60898-1, RCCBs to IS 12640-1, PVC cables to IS 694) must carry the ISI mark with a licence number of the form **CM/L-xxxxxxxxxx**. Checking that the number is real and active is a strong install-time signal that almost nobody checks on site.

## What we found

The public lookup is the BIS licence search on **manakonline.in** (and the BIS Care app). The web search sits behind a **CAPTCHA**. We did **not** bypass or automate it, because doing so would break the site's terms and the challenge's spirit. We found no official public API or bulk data download.

## What SiteParakh does instead (`sightline/verify/bis.py`)

1. **Format check.** Is it a well-formed CM/L number? Malformed numbers go to NEEDS_REVIEW (adversarial case A07).
2. **Is ISI mandatory for this category?** The table is in `sightline/verify/isi_required.yaml`. A mandatory category with no readable licence goes to NEEDS_REVIEW.
3. **Status lookup in a dated snapshot** (`records.csv`):
   - `record_type=manual`: a person looked it up on the BIS site. `retrieved_at` is the date and `source_url` is the page.
   - `record_type=demo_fixture`: **synthetic** records for the synthetic labels. Each says "NOT a BIS record", and the licensee name carries "(DEMO)".
   - The answer always states the mode and the retrieval date, for example *"listed as active in the DEMO snapshot (synthetic test record, not a real BIS record)"*. It never says "verified with BIS".
4. **Not in the snapshot**: the result is NOT_FOUND, the item goes to review, and the explanation says the snapshot is incomplete. It does not say the licence is fake.

## For a real deployment

Use manual lookups by the QA team, recorded in this file with dates, or an official BIS data feed if one becomes available. The interface (`check_cml_licence`) stays the same.
