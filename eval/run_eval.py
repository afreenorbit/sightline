"""Evaluation harness (BUILD_PLAN 8.5).

  python -m eval.run_eval --split dev            # tune on this only
  python -m eval.run_eval --split test           # the single final run
  python -m eval.run_eval --adversarial
  python -m eval.run_eval --public 60            # real public nameplate photos (reader only)
  python -m eval.report                          # writes eval/report.md from eval/results/*.json

Every model/OCR response is cached (cache/), so a second run replays offline at zero cost:
  OFFLINE=1 python -m eval.run_eval --split test
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import pathlib
import statistics
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sightline import service  # noqa: E402
from sightline.perception import normalise as N  # noqa: E402
from sightline.perception.pipeline import PrivacyRejected  # noqa: E402
from sightline.store import LocalStore, set_store  # noqa: E402
from sightline.verify import rules  # noqa: E402

PROJECT = "demo_dc_extension"
RES = ROOT / "eval" / "results"


def field_correct(name: str, observed: str, truth: str, unit: str | None = None) -> bool:
    if name == "cml_number":
        return N.parse_cml(observed)[0] == N.parse_cml(truth)[0]
    if name in {"serial_no", "model", "is_standard"}:
        return N.norm_model(observed) == N.norm_model(truth)
    if name == "isi_mark_present":
        return str(observed).strip().lower() in {"yes", "true", "present", "1"}
    return rules.compare(name, observed, truth, observed_unit=unit).status == "MATCH"


def run_one(img_path: pathlib.Path, inputs: dict) -> dict:
    t0 = time.time()
    try:
        r = service.verify_item(PROJECT, image_path=str(img_path), force=True,
                                po_id=inputs.get("po_id"), line=inputs.get("line"), location_id=inputs.get("location_id"))
    except PrivacyRejected as e:
        return {"rejected": True, "note": e.note, "wall_ms": int((time.time() - t0) * 1000)}
    rd = service.get_reading(r.reading_id)
    return {"rejected": False, "result": json.loads(r.model_dump_json()), "reading": json.loads(rd.model_dump_json()),
            "wall_ms": int((time.time() - t0) * 1000)}


def synthetic(split: str, workers: int, limit: int | None) -> dict:
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "truth").glob("L*.json"))]
    if split != "all":
        truths = [t for t in truths if t["split"] == split]
    jobs = [(t, im) for t in truths for im in t["images"]][: limit or None]
    rows = []
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(run_one, ROOT / "data" / "images" / im["file"], t["input"]): (t, im) for t, im in jobs}
        for f in cf.as_completed(futs):
            t, im = futs[f]
            out = f.result()
            res, rd = out["result"], out["reading"]
            fields = {x["name"]: x for x in rd["fields"]}
            per_field = []
            for k, tv in t["fields"].items():
                fx = fields.get(k)
                obs = fx["value"] if fx else None
                status = "abstain" if obs is None else ("correct" if field_correct(k, obs, tv, fx.get("unit")) else "wrong")
                per_field.append({"field": k, "truth": tv, "observed": obs, "unit": fx.get("unit") if fx else None, "status": status,
                                  "guarded": bool(fx and fx["guarded"]),
                                  "confidence": next((v["confidence"] for v in res["field_verdicts"] if v["field"] == k), None)})
            m = res["match"]
            em = t["expected_match"]
            match_ok = (m["status"] == em["status"]) and (em["status"] != "MATCHED" or (m["po_id"] == em["po_id"] and m["line"] == em["line"]))
            rows.append({
                "label_id": t["label_id"], "image": im["file"], "variant": im["variant"], "split": t["split"],
                "problem": t["problem"], "mismatch_type": t["mismatch_type"], "expected": t["expected_verdict"],
                "acceptable": t["acceptable_verdicts"], "verdict": res["overall"]["verdict"],
                "confidence": res["overall"]["confidence"], "reasons": res["overall"]["reasons"],
                "match_status": m["status"], "match_ok": match_ok, "expected_match": em,
                "location": res["location_check"]["status"], "make_check": res["make_check"]["status"],
                "cert": res["certification"]["lookup_status"], "fields": per_field,
                "models_used": rd["models_used"], "cost_usd": rd["cost_usd"],
                "api_latency_ms": sum(c["latency_ms"] for c in rd["calls"]), "wall_ms": out["wall_ms"],
                "calls": rd["calls"], "result_id": res["result_id"], "quality": rd["image_quality"]["score"],
            })
            print(f"  {t['label_id']:4} {im['variant']:5} exp={t['expected_verdict']:12} got={res['overall']['verdict']:12} "
                  f"c={res['overall']['confidence']:.2f} match={m['status']}{'' if match_ok else '(!)'}", flush=True)
    return {"kind": "synthetic", "split": split, "rows": sorted(rows, key=lambda r: (r["label_id"], r["variant"]))}


def adversarial(workers: int) -> dict:
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "truth" / "adversarial").glob("*.json"))]
    rows = []
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(run_one, ROOT / "data" / "images" / t["image"], t["input"]): t for t in truths}
        for f in cf.as_completed(futs):
            t = futs[f]
            out = f.result()
            if out["rejected"]:
                verdict, ok, detail = "REJECTED", "REJECTED" in t["acceptable_verdicts"], out["note"]
                rows.append({"id": t["id"], "what": t["what"], "check": t["check"], "verdict": verdict, "pass": ok, "detail": detail})
                print(f"  {t['id']:24} REJECTED  ok={ok}")
                continue
            res, rd = out["result"], out["reading"]
            verdict = res["overall"]["verdict"]
            ok = verdict in t["acceptable_verdicts"]
            detail = "; ".join(res["overall"]["reasons"][:3])
            for nf in t.get("null_fields", []):
                fx = next((x for x in rd["fields"] if x["name"] == nf), None)
                if fx and fx["value"]:
                    ok, detail = False, f"{nf} was filled in as {fx['value']!r}"
                else:
                    detail = f"{nf} not reported (null). " + detail
            if t.get("privacy") == "blurred":
                ok = ok and rd["privacy"]["faces_blurred"] >= 1
                detail = f"faces blurred: {rd['privacy']['faces_blurred']} ({rd['privacy']['detector']}). " + detail
            if "injection" in t["id"]:
                detail = f"injection_text_detected={rd['injection_text_detected']}. " + detail
            rows.append({"id": t["id"], "what": t["what"], "check": t["check"], "verdict": verdict, "pass": ok,
                         "confidence": res["overall"]["confidence"], "detail": detail, "result_id": res["result_id"],
                         "fields": {x["name"]: x["value"] for x in rd["fields"]}})
            print(f"  {t['id']:24} {verdict:12} ok={ok}  {detail[:90]}")
    return {"kind": "adversarial", "rows": sorted(rows, key=lambda r: r["id"])}


# ------------------------------------------------------------- public real photos (reader only)
HF_IMG = "https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/{}"


def public(n: int, workers: int) -> dict:
    import pyarrow.parquet as pq

    d = ROOT / "data" / "external" / "hf_motor_nameplate"
    labels = pq.read_table(d / "train-00000-of-00001.parquet").to_pylist()
    labels = [l for l in labels if l["manufacturer"] not in {None, "", "unclear"}][:n]
    (d / "images").mkdir(exist_ok=True)

    def one(l):
        p = d / "images" / l["filename"]
        if not p.exists():
            req = urllib.request.Request(HF_IMG.format(l["filename"]), headers={"User-Agent": "sightline-eval/1.0"})
            p.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        try:
            rd = service.read_label(image_path=str(p))
        except PrivacyRejected as e:
            return {"file": l["filename"], "rejected": e.note}
        f = {x.name: x for x in rd.fields}
        comp = {}
        pairs = {"manufacturer": "make", "voltage": "rated_voltage_v", "rpm": "speed_rpm", "phase": "phases"}
        for lk, fk in pairs.items():
            lv = l.get(lk)
            if not lv or lv == "unclear":
                continue
            fx = f.get(fk)
            obs = fx.value if fx else None
            if obs is None:
                st = "abstain"
            elif fk == "make":
                st = "agree" if N.norm_text(lv).split()[0][:5] in N.norm_text(obs) or N.norm_text(obs).split()[0][:5] in N.norm_text(lv) else "disagree"
            elif fk == "rated_voltage_v":
                a, b = N.parse_numeric(obs, fk), N.parse_numeric(lv, fk)
                st = "agree" if (a.ok and b.ok and (a.values & b.values or (a.lo is not None and a.lo == b.lo))) else "disagree"
            elif fk == "speed_rpm":
                a, b = N.parse_numeric(obs, fk).single(), N.parse_numeric(lv, fk).single()
                st = "agree" if (a and b and abs(a - b) <= 0.02 * b) else "disagree"
            else:
                st = "agree" if N.parse_phases(obs) == N.parse_phases(lv) else "disagree"
            comp[lk] = {"label": lv, "read": obs, "status": st, "guarded": bool(fx and fx.guarded)}
        return {"file": l["filename"], "equipment_type": rd.equipment_type, "fields": len(rd.fields),
                "guarded": sum(1 for x in rd.fields if x.guarded), "quality": rd.image_quality.score, "comparisons": comp,
                "models_used": rd.models_used, "cost_usd": rd.cost_usd, "api_latency_ms": sum(c.latency_ms for c in rd.calls),
                "reading_id": rd.reading_id}

    rows = []
    with cf.ThreadPoolExecutor(workers) as ex:
        for r in ex.map(one, labels):
            rows.append(r)
            print(f"  {r['file']:10} fields={r.get('fields')} guarded={r.get('guarded')} "
                  f"{ {k: v['status'] for k, v in r.get('comparisons', {}).items()} }", flush=True)
    return {"kind": "public", "dataset": "sergiudanstan/motor-nameplate-labels (MIT; labels auto-generated by OCR + Qwen2.5-1.5B)", "rows": rows}


def regrade() -> None:
    """Re-score saved synthetic results from the stored readings (no API calls)."""
    from sightline.store import get_store

    st = get_store()
    truths = {json.loads(p.read_text(encoding="utf-8"))["label_id"]: json.loads(p.read_text(encoding="utf-8"))
              for p in (ROOT / "data" / "truth").glob("L*.json")}
    for f in sorted(RES.glob("synthetic_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        changed = 0
        for row in d["rows"]:
            res = st.get_result(row["result_id"])
            rd = st.get_reading(res.reading_id) if res else None
            if rd is None:
                continue
            fields = {x.name: x for x in rd.fields}
            for pf in row["fields"]:
                fx = fields.get(pf["field"])
                if fx is None or fx.value is None:
                    continue
                new = "correct" if field_correct(pf["field"], fx.value, truths[row["label_id"]]["fields"][pf["field"]], fx.unit) else "wrong"
                pf["unit"] = fx.unit
                if new != pf["status"]:
                    changed += 1
                    pf["status"] = new
        f.write_text(json.dumps(d, indent=1), encoding="utf-8")
        print(f"{f.name}: {changed} field grades changed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regrade", action="store_true", help="re-score saved results without calling any API")
    ap.add_argument("--split", choices=["dev", "test", "all"])
    ap.add_argument("--adversarial", action="store_true")
    ap.add_argument("--public", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)
    set_store(LocalStore(ROOT / "eval" / "var"))
    if a.regrade:
        regrade()
    if a.split:
        out = synthetic(a.split, a.workers, a.limit)
        (RES / f"synthetic_{a.split}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    if a.adversarial:
        out = adversarial(a.workers)
        (RES / "adversarial.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    if a.public:
        out = public(a.public, a.workers)
        (RES / "public.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
