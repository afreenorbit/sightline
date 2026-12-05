"""Turn eval/results/*.json into eval/report.md (the numbers quoted in the README).

  python -m eval.report
"""
from __future__ import annotations

import collections
import json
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
    head = ["## Headline\n", "| Set | Photos | False PASS | Verdict acceptable |", "|---|---|---|---|"]
    body = []
    for split in ["dev", "test"]:
        d = _load(f"synthetic_{split}.json")
        if not d:
            continue
        sec, s = synthetic_section(d)
        body += sec
        all_rows += s["rows"]
        ok = sum(r["verdict"] in r["acceptable"] for r in s["rows"])
        head.append(f"| Synthetic {split} | {s['n']} | **{s['false_pass']}** | {ok}/{s['n']} |")
    a = _load("adversarial.json")
    if a:
        head.append(f"| Adversarial | {len(a['rows'])} | {sum(r['verdict'] == 'PASS' and not r['pass'] for r in a['rows'])} | "
                    f"{sum(r['pass'] for r in a['rows'])}/{len(a['rows'])} |")
    head.append("")
    lines += head + ["## Install-time verify (synthetic project)\n"] + body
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
