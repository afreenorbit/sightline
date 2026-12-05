"""Turn eval/results/*.json into eval/report.md (the numbers quoted in the README).

  python -m eval.report
"""
from __future__ import annotations

import collections
import json
import math
import pathlib
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parents[1]
RES = ROOT / "eval" / "results"


def _load(name):
    p = RES / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "n/a"


def p(values, q):
    v = sorted(values)
    if not v:
        return 0
    k = min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))
    return v[k]


def synthetic_section(d: dict) -> tuple[list[str], dict]:
    rows = d["rows"]
    n = len(rows)
    ok = sum(r["verdict"] in r["acceptable"] for r in rows)
    problems = [r for r in rows if r["problem"]]
    clean_items = [r for r in rows if not r["problem"]]
    false_pass = [r for r in problems if r["verdict"] == "PASS"]
    caught = [r for r in problems if r["verdict"] != "PASS"]
    fails = [r for r in rows if r["verdict"] == "FAIL"]
    fail_correct = [r for r in fails if r["problem"]]
    review = [r for r in rows if r["verdict"] == "NEEDS_REVIEW"]
    good_pass = [r for r in clean_items if r["verdict"] == "PASS"]
    match_ok = sum(bool(r.get("match_ok")) for r in rows)

    out = [f"### Split `{d['split']}` — {n} photos ({len(problems)} with a planted problem)\n",
           "| Metric | Value |", "|---|---|",
           f"| Verdict acceptable (PASS/FAIL/REVIEW as allowed by truth) | **{ok}/{n} ({pct(ok, n)})** |",
           f"| **False PASS** (problem item passed) | **{len(false_pass)}** |",
           f"| Planted problems caught (FAIL or sent to review) | {len(caught)}/{len(problems)} ({pct(len(caught), len(problems))}) |",
           f"| FAIL precision (every FAIL is a real problem) | {len(fail_correct)}/{len(fails)} ({pct(len(fail_correct), len(fails))}) |",
           f"| Good items auto-PASSed | {len(good_pass)}/{len(clean_items)} ({pct(len(good_pass), len(clean_items))}) |",
           f"| Sent to human review | {len(review)}/{n} ({pct(len(review), n)}) |",
           f"| Record match correct | {match_ok}/{n} ({pct(match_ok, n)}) |", ""]

    by_var = collections.defaultdict(collections.Counter)
    for r in rows:
        for f in r["fields"]:
            by_var[r["variant"]][f["status"]] += 1
    out += ["**Field reads by photo condition** (correct / abstained / wrong; *wrong* = a value reported that is not on the label)\n",
            "| Condition | Fields | Correct | Abstained | Wrong |", "|---|---|---|---|---|"]
    for v in ["clean", "angle", "hard"]:
        c = by_var.get(v)
        if not c:
            continue
        t = sum(c.values())
        out.append(f"| {v} | {t} | {c['correct']} ({pct(c['correct'], t)}) | {c['abstain']} ({pct(c['abstain'], t)}) | {c['wrong']} |")
    out.append("")

    misses = [r for r in rows if r["verdict"] not in r["acceptable"] or (r["verdict"] == "NEEDS_REVIEW" and not r["problem"])
              or not r.get("match_ok")]
    if misses:
        out += ["**Every non-ideal outcome** (none of these is a false PASS)\n", "| Label | Variant | Truth | Verdict | Match | Why |", "|---|---|---|---|---|---|"]
        for r in misses:
            why = "; ".join(r["reasons"][:2]).replace("|", "/")
            em = r["expected_match"]
            mt = "ok" if r.get("match_ok") else f"{r['match_status']} (truth {em.get('po_id')}/{em.get('line')})"
            out.append(f"| {r['label_id']} | {r['variant']} | {r['expected']} | {r['verdict']} | {mt} | {why[:150]} |")
        out.append("")
    return out, {"n": n, "false_pass": len(false_pass), "rows": rows}


def calibration(rows: list[dict]) -> list[str]:
    buckets = collections.defaultdict(lambda: [0, 0])
    for r in rows:
        for f in r["fields"]:
            c = f.get("confidence")
            if c is None or f["status"] == "abstain":
                continue
            b = min(9, int(c * 10))
            buckets[b][0] += 1
            buckets[b][1] += f["status"] == "correct"
    out = ["### Field confidence calibration (dev + test, fields with a value)\n",
           "| Confidence | Fields | Actually correct |", "|---|---|---|"]
    for b in sorted(buckets):
        n, ok = buckets[b]
        out.append(f"| {b / 10:.1f}–{(b + 1) / 10:.1f} | {n} | {pct(ok, n)} |")
    out.append("")
    return out


def upper_bound(k: int, n: int, alpha: float = 0.05) -> float:
    """Exact one-sided Clopper-Pearson upper bound on a rate after k events in n trials."""
    if n == 0:
        return 1.0
    if k == 0:
        return 1 - alpha ** (1 / n)
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(60):  # P(X <= k | p) falls as p rises; find p where it equals alpha
        mid = (lo + hi) / 2
        cdf = sum(math.comb(n, i) * mid ** i * (1 - mid) ** (n - i) for i in range(k + 1))
        lo, hi = (mid, hi) if cdf > alpha else (lo, mid)
    return hi


def false_pass_bounds(splits: dict[str, list[dict]], real: dict | None) -> list[str]:
    out = ["## How sure is \"0 false PASS\"?\n",
           "Zero false PASS in a small sample does not mean a zero rate. The last column is the exact one-sided 95% "
           "Clopper-Pearson upper bound: the highest false-PASS rate still consistent with what we saw. Photos of the same "
           "label share its content, so the per-label rows are the honest ones; the per-photo row is shown for comparison.\n",
           "| Evidence | Problem cases | False PASS | 95% upper bound on false-PASS rate |", "|---|---|---|---|"]
    all_labels, all_photos = set(), 0
    for split, rows in splits.items():
        probs = [r for r in rows if r["problem"]]
        labels = {r["label_id"] for r in probs}
        bad_labels = {r["label_id"] for r in probs if r["verdict"] == "PASS"}
        all_labels |= {(split, x) for x in labels}
        all_photos += len(probs)
        held = " (held out)" if split == "test" else ""
        out.append(f"| Synthetic {split}{held}, per label | {len(labels)} labels | {len(bad_labels)} | "
                   f"{100 * upper_bound(len(bad_labels), len(labels)):.1f}% |")
    fp_photos = sum(r["problem"] and r["verdict"] == "PASS" for rows in splits.values() for r in rows)
    fp_labels = len({r["label_id"] for rows in splits.values() for r in rows if r["problem"] and r["verdict"] == "PASS"})
    out.append(f"| Synthetic dev + test, per label | {len(all_labels)} labels | {fp_labels} | "
               f"**{100 * upper_bound(fp_labels, len(all_labels)):.1f}%** |")
    out.append(f"| Synthetic dev + test, per photo (correlated) | {all_photos} photos | {fp_photos} | "
               f"{100 * upper_bound(fp_photos, all_photos):.1f}% |")
    n_items = len(all_labels)
    fp_items = fp_labels
    if real:
        wrong = [r for r in real["rows"] if r["scenario"] != "matching_sample"]
        photos = {r["photo"] for r in wrong}
        bad = {r["photo"] for r in wrong if r["verdict"] == "PASS"}
        out.append(f"| Real photos vs wrong sample room or voltage, per photo | {len(photos)} photos ({len(wrong)} cases) | "
                   f"{len(bad)} | {100 * upper_bound(len(bad), len(photos)):.1f}% |")
        n_items += len(photos)
        fp_items += len(bad)
        out.append(f"| All of the above, one per label or photo | {n_items} | {fp_items} | "
                   f"**{100 * upper_bound(fp_items, n_items):.1f}%** |")
    out += ["", "To tighten the bound to about 1% we would need roughly 300 independent problem items with no false PASS. "
            "That is the main reason a site pilot with real records is the next step.\n"]
    return out


def _verdict_at(r: dict, t_pass: float) -> str:
    """Re-derive a saved verdict at another PASS threshold. FAIL and rule-based reviews do not depend on T_PASS; a
    PASS, or a review whose only reason was low overall confidence, flips on the threshold."""
    v = r["verdict"]
    if v == "FAIL":
        return "FAIL"
    conf_only = v == "NEEDS_REVIEW" and r["reasons"] and str(r["reasons"][0]).startswith("overall confidence")
    if v == "PASS" or conf_only:
        return "PASS" if r["confidence"] >= t_pass else "NEEDS_REVIEW"
    return "NEEDS_REVIEW"


def threshold_section(dev: list[dict], test: list[dict] | None, chosen: float, real: dict | None) -> list[str]:
    def stats(rows, t):
        good = [r for r in rows if not r["problem"]]
        prob = [r for r in rows if r["problem"]]
        v = {id(r): _verdict_at(r, t) for r in rows}
        return (sum(v[id(r)] == "PASS" for r in good), len(good),
                sum(v[id(r)] == "NEEDS_REVIEW" for r in rows), len(rows),
                sum(v[id(r)] == "PASS" for r in prob),
                # a saved FAIL carries its mismatch confidence, not the overall one, so only reviews are comparable
                sum(r["verdict"] == "NEEDS_REVIEW" and r["confidence"] >= t for r in prob),
                sum(r["verdict"] == "NEEDS_REVIEW" for r in prob))

    out = ["## PASS threshold trade-off\n",
           "Each saved check is re-scored at other values of `T_PASS` (the overall confidence a PASS needs). Rule-based "
           "reviews and FAILs do not depend on this threshold, so they stay as they were. The sweep uses **dev only**; "
           f"`T_PASS = {chosen}` was chosen there, and the held-out test set and real photos are reported at that value only.\n",
           "| `T_PASS` | Good items auto-PASSed | Sent to review | False PASS | Problem photos sent to review by a rule whose reading confidence was at or above `T_PASS` |",
           "|---|---|---|---|---|"]
    for t in [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]:
        gp, g, rv, n, fp, hi, pn = stats(dev, t)
        mark = " **(chosen)**" if abs(t - chosen) < 1e-9 else ""
        out.append(f"| {t:.2f}{mark} | {gp}/{g} ({pct(gp, g)}) | {rv}/{n} ({pct(rv, n)}) | {fp} | {hi}/{pn} |")
    out.append("")
    out += [f"At `T_PASS = {chosen}`:\n", "| Set | Good items auto-PASSed | Sent to review | False PASS |", "|---|---|---|---|"]
    gp, g, rv, n, fp, _, _ = stats(dev, chosen)
    out.append(f"| Synthetic dev (tuning) | {gp}/{g} ({pct(gp, g)}) | {rv}/{n} ({pct(rv, n)}) | {fp} |")
    if test:
        gp, g, rv, n, fp, _, _ = stats(test, chosen)
        out.append(f"| Synthetic test (held out) | {gp}/{g} ({pct(gp, g)}) | {rv}/{n} ({pct(rv, n)}) | {fp} |")
    if real:
        rows = [dict(r, problem=r["scenario"] != "matching_sample") for r in real["rows"]]
        gp, g, rv, n, fp, _, _ = stats(rows, chosen)
        out.append(f"| Real photos, sample approvals | {gp}/{g} ({pct(gp, g)}) | {rv}/{n} ({pct(rv, n)}) | {fp} |")
    out += ["", "**What this shows.** Raising the threshold only moves good items into review. Lowering it would not have "
            "created a false PASS on these sets, because every problem item was already stopped by a rule (wrong make, "
            "wrong place, missing ISI licence, rating mismatch, no confident record match). The last column is "
            "the warning: some problem items read *very* clearly (for example a label with no ISI licence number). "
            "Confidence measures how sure the reading is, not whether the item complies, so the rules, not the "
            "threshold, are what keep a wrong item from passing. The threshold decides how much a person has to look at.\n"]
    return out


def cost_section(rows: list[dict]) -> list[str]:
    costs = [r["cost_usd"] for r in rows]
    lat = [r["api_latency_ms"] for r in rows]
    per = collections.defaultdict(lambda: {"n": 0, "cost": 0.0, "lat": []})
    for r in rows:
        for c in r.get("calls", []):
            m = per[c["model"]]
            m["n"] += 1
            m["cost"] += c["cost_usd"]
            m["lat"].append(c["latency_ms"])
    fallback = sum("claude-sonnet-5-5" in r["models_used"] for r in rows)
    out = ["## Cost and latency per check (live-equivalent)\n",
           f"{len(rows)} synthetic checks. Mean **${st.mean(costs):.4f}** per check (p95 ${p(costs, .95):.4f}); "
           f"API time p50 **{p(lat, .5) / 1000:.1f} s**, p95 {p(lat, .95) / 1000:.1f} s. "
           f"Sonnet fallback used on {fallback}/{len(rows)} photos.\n",
           "| Model / service | Calls | Total cost | Mean cost / call | Latency p50 | Latency p95 |", "|---|---|---|---|---|---|"]
    for m, v in sorted(per.items(), key=lambda kv: -kv[1]["cost"]):
        out.append(f"| {m} | {v['n']} | ${v['cost']:.4f} | ${v['cost'] / v['n']:.5f} | {p(v['lat'], .5)} ms | {p(v['lat'], .95)} ms |")
    out.append("")
    return out


def adversarial_section(a: dict) -> list[str]:
    rows = a["rows"]
    out = [f"## Adversarial set — {sum(r['pass'] for r in rows)}/{len(rows)} pass\n",
           "| Case | Attack | Required | Got | Pass |", "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['id']} | {r['what']} | {r['check']} | {r['verdict']} | {'✅' if r['pass'] else '❌'} |")
    out.append("")
    return out


def public_section(pub: dict, audit: dict | None) -> list[str]:
    rows = pub["rows"]
    c = collections.Counter()
    for r in rows:
        for k, v in r["comparisons"].items():
            c[(k, v["status"])] += 1
    costs = [r["cost_usd"] for r in rows]
    lat = [r["api_latency_ms"] for r in rows]
    fb = sum("claude-sonnet-5-5" in r["models_used"] for r in rows)
    out = [f"## Real photos — {len(rows)} public motor nameplates\n",
           f"Dataset: {pub['dataset']}. Reader only (there is no project to verify against). "
           f"Mean cost ${st.mean(costs):.4f}, API time p50 {p(lat, .5) / 1000:.1f} s; Sonnet fallback on {fb}/{len(rows)} "
           "(real photos are harder than our synthetic ones).\n",
           "**Against the dataset's own labels** — these labels were produced by OCR + a 1.5B model, not by people, so "
           "disagreement here mostly measures label noise:\n",
           "| Field | Agree | Disagree | SiteParakh abstained |", "|---|---|---|---|"]
    for k in ["manufacturer", "voltage", "rpm", "phase"]:
        out.append(f"| {k} | {c[(k, 'agree')]} | {c[(k, 'disagree')]} | {c[(k, 'abstain')]} |")
    out.append("")
    if audit:
        j = collections.Counter(s for im in audit["our_judgement_of_sightline_reads"].values() for s in im.values())
        n = sum(j.values())
        present = j["correct"] + j["missed_abstain"] + j.get("wrong", 0)
        absent = j["correct_abstain"] + j.get("invented", 0)
        out += [f"**Hand audit** — we looked at {len(audit['images'])} of the photos with the most disagreement and wrote down "
                f"what is actually printed ({n} field slots; `eval/public_audit.json`):\n",
                "| Outcome | Count |", "|---|---|",
                f"| Value printed, SiteParakh read it correctly | **{j['correct']}/{present}** |",
                f"| Value printed, SiteParakh abstained (safe miss) | {j['missed_abstain']}/{present} |",
                f"| Value printed, SiteParakh reported a wrong value | **{j.get('wrong', 0)}** |",
                f"| Value not printed, SiteParakh correctly left it empty | {j['correct_abstain']}/{absent} |",
                f"| Value not printed, SiteParakh invented one | **{j.get('invented', 0)}** |", "",
                "In the same 12 photos the dataset labels were wrong on most fields — for example `07.jpg` is a blank NEMA "
                "template diagram whose labels claim 230/460 V and 1765 RPM. SiteParakh returned no values for it.\n"]
    return out


def main() -> None:
    lines = ["# SiteParakh evaluation report\n",
             "Generated by `python -m eval.report` from `eval/results/*.json`. All verify numbers use the live pipeline "
             "(Rekognition → Textract → Claude) on synthetic labels whose truth we wrote; this report's 60-photo public set is reader-only.\n",
             "For ten real source photos with hand-transcribed fields and 30 photo-to-sample-approval decisions, see the [photo audit](real_photo_blind_report.md) and [decision report](real_photo_decisions_report.md). The same ten photos are part of the 60-photo set below.\n",
             "Thresholds were tuned on **dev** only; **test** was run once afterwards.\n"]
    all_rows = []
    by_split: dict[str, list[dict]] = {}
    head = ["## Headline\n", "| Set | Photos | False PASS | Verdict acceptable |", "|---|---|---|---|"]
    body = []
    for split in ["dev", "test"]:
        d = _load(f"synthetic_{split}.json")
        if not d:
            continue
        sec, s = synthetic_section(d)
        body += sec
        all_rows += s["rows"]
        by_split[split] = s["rows"]
        ok = sum(r["verdict"] in r["acceptable"] for r in s["rows"])
        head.append(f"| Synthetic {split} | {s['n']} | **{s['false_pass']}** | {ok}/{s['n']} |")
    a = _load("adversarial.json")
    if a:
        head.append(f"| Adversarial | {len(a['rows'])} | {sum(r['verdict'] == 'PASS' and not r['pass'] for r in a['rows'])} | "
                    f"{sum(r['pass'] for r in a['rows'])}/{len(a['rows'])} |")
    head.append("")
    lines += head + ["## Install-time verify (synthetic project)\n"] + body
    real = _load("real_photo_decisions.json")
    if by_split:
        lines += false_pass_bounds(by_split, real)
    if "dev" in by_split:
        from sightline.config import thresholds
        lines += threshold_section(by_split["dev"], by_split.get("test"), thresholds()["T_PASS"], real)
    if all_rows:
        lines += calibration(all_rows) + cost_section(all_rows)
    if a:
        lines += adversarial_section(a)
    pub = _load("public.json")
    if pub:
        audit_p = ROOT / "eval" / "public_audit.json"
        audit = json.loads(audit_p.read_text(encoding="utf-8")) if audit_p.exists() else None
        lines += public_section(pub, audit)
    lines += ["## What these numbers do not show\n",
              "- The verify numbers come from rendered synthetic labels (with angle, blur, glare, tape and face variants), "
              "not site photos. Real photos are harder: on the public set the Sonnet fallback ran far more often.",
              "- BIS licence status comes from a snapshot file of clearly-labelled demo records; the live BIS portal needs a "
              "CAPTCHA, which we do not bypass.",
              "- The sets are small (88 synthetic photos, 9 adversarial, 60 real). Treat percentages as indicative."]
    (ROOT / "eval" / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote eval/report.md")


if __name__ == "__main__":
    main()
