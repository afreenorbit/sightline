"""Render docs/img/json_output.png: the real JSON SiteParakh returns for the wrong-floor chiller (L31),
trimmed for reading, with the seven "what every entry must do" checks marked on it.

    OFFLINE=1 PRIVACY_PROVIDER=opencv python -m scripts.render_json_output

Runs the check through the REST API in offline mode (recorded Textract/Claude responses, no keys, no cost),
so the values on the image are the service's own output. Null fields and long lists are trimmed.
"""
import html
import json
import os
import pathlib

os.environ.setdefault("OFFLINE", "1")
os.environ.setdefault("PRIVACY_PROVIDER", "opencv")

from fastapi.testclient import TestClient  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from sightline.api import app  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img" / "json_output.png"
SAMPLE = "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg"


def clean(x):
    """Drop nulls so the evidence objects show only what they carry; shorten long notes."""
    if isinstance(x, dict):
        return {k: (v[:60] + "…" if k == "note" and len(v) > 61 else clean(v)) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def compact(x, ind=0, width=128):
    """JSON with small objects and lists kept on one line, so the whole response fits on one screen."""
    flat = json.dumps(x, ensure_ascii=False)
    if not isinstance(x, (dict, list)) or len(flat) + ind <= width:
        return flat
    pad, inner = " " * ind, " " * (ind + 2)
    if isinstance(x, list):
        body = [inner + compact(v, ind + 2, width) for v in x]
        return "[\n" + ",\n".join(body) + "\n" + pad + "]"
    body = [f"{inner}{json.dumps(k)}: {compact(v, ind + 2, width)}" for k, v in x.items()]
    return "{\n" + ",\n".join(body) + "\n" + pad + "}"


def main():
    r = TestClient(app).post("/v1/verify", data={"project_id": "demo_dc_extension", "sample": SAMPLE, "location_id": "L3-PLANT"})
    r.raise_for_status()
    d = r.json()
    model_seen = next(f for f in d["observed_fields"] if f["name"] == "model")
    model_verdict = next(f for f in d["field_verdicts"] if f["field"] == "model")
    trimmed = {
        "result_id": d["result_id"],
        "overall": d["overall"],
        "match": {k: d["match"][k] for k in ("status", "po_id", "line", "submittal_id", "evidence")},
        "observed_fields[model]": {k: model_seen[k] for k in ("value", "raw_text", "bbox", "ocr_confidence", "agreement", "guarded", "source")},
        "field_verdicts[model]": {k: model_verdict[k] for k in ("observed", "expected", "status", "confidence", "rule", "evidence")},
        "make_check": {k: d["make_check"][k] for k in ("status", "observed_make", "evidence")},
        "location_check": {k: d["location_check"][k] for k in ("status", "scanned_location", "planned_location", "evidence")},
        "next_steps[0]": {k: d["next_steps"][0][k] for k in ("action", "owner", "instruction", "blocks_install")},
        "models_used": d["models_used"],
        "cost_usd": d["cost_usd"],
        "latency_ms": d["latency_ms"],
    }
    lines = compact(clean(trimmed)).splitlines()

    # (substring, marker number): each marks the first line that contains it
    marks = [("\"overall\"", 4), ("\"evidence\": [", 3), ("\"raw_text\": \"30XW-352\"", 5), ("\"guarded\": false", 5),
             ("\"confidence\": 0.99", 4), ("\"next_steps[0]\"", 4), ("\"models_used\"", 7), ("\"cost_usd\"", 7),
             ("\"latency_ms\"", 7)]
    out = []
    for ln in lines:
        num = None
        for i, (key, n) in enumerate(marks):
            if key in ln:
                num = n
                marks.pop(i)
                break
        esc = html.escape(ln)
        esc = esc.replace("&quot;FAIL&quot;", "<b class=fail>&quot;FAIL&quot;</b>")
        if ln == "{" and not out:
            num = 1
        badge = f"<i>{num}</i>" if num else ""
        out.append(f"<div class=l><span class=g>{badge}</span><code>{esc}</code></div>")
    code = "\n".join(out)

    legend = [
        ("1", "Structured JSON", "Every answer is a Pydantic model with an exported JSON Schema (<code>schemas/</code>). This is the whole response, trimmed."),
        ("2", "MCP server", "The same object comes back from the MCP tool <code>verify_item</code> at <code>/mcp</code>; REST and MCP share one service."),
        ("3", "Sources on every answer", "<code>evidence[]</code>: photo region, PO row, submittal page, makes-list row, location tag and drawing."),
        ("4", "Confidence and a person", "Per-field and overall confidence; <code>needs_human_review</code>; a person confirms every FAIL; <code>next_steps</code> says who acts."),
        ("5", "Nothing made up", "Each value keeps its OCR <code>raw_text</code> and box; values that do not align with the OCR text are dropped (<code>guarded</code>)."),
        ("6", "Easy to run", "This output came from offline mode: recorded model responses, no keys, no cost. Command above."),
        ("7", "Models, cost, time", "<code>models_used</code>, <code>cost_usd</code> and <code>latency_ms</code> on every result. This replay was quick; live checks take a median 5.6 s and about $0.004."),
    ]
    leg = "\n".join(f"<li><i>{n}</i><div><b>{t}</b><p>{p}</p></div></li>" for n, t, p in legend)

    page = f"""<!doctype html><meta charset=utf-8>
<style>
body{{margin:0;background:#F6F8F7;font-family:'Segoe UI',Arial,sans-serif;color:#172E38}}
.wrap{{display:flex;gap:28px;padding:28px;width:1500px;box-sizing:border-box}}
.term{{flex:0 0 900px;background:#13252E;border-radius:12px;padding:18px 0 18px;box-shadow:0 10px 30px rgba(23,46,56,.2)}}
.cmd{{font:13px/1.5 Consolas,'Cascadia Mono',monospace;color:#8FA3AB;padding:0 22px 12px;border-bottom:1px solid rgba(255,255,255,.1);margin-bottom:10px}}
.cmd b{{color:#F2C94C;font-weight:600}}
.l{{display:flex;font:12.5px/1.55 Consolas,'Cascadia Mono',monospace;color:#D5E0E4;white-space:pre}}
.g{{flex:0 0 34px;text-align:center}}
i{{display:inline-grid;place-items:center;width:18px;height:18px;border-radius:50%;background:#F2C94C;color:#172E38;font:700 11px/1 Arial;font-style:normal}}
.fail{{color:#FF8A80}}
.side{{flex:1}}
h1{{font-size:24px;margin:4px 0 6px}}
.sub{{font-size:14px;color:#64777F;margin:0 0 18px;line-height:1.45}}
ul{{list-style:none;padding:0;margin:0;display:grid;gap:14px}}
li{{display:flex;gap:12px;background:#fff;border:1px solid rgba(23,46,56,.14);border-radius:10px;padding:12px 14px}}
li i{{flex:none;width:24px;height:24px;font-size:13px;margin-top:1px}}
li b{{font-size:16px}}
li p{{margin:3px 0 0;font-size:13.5px;line-height:1.45;color:#415761}}
code{{font-family:Consolas,monospace}}
li code{{background:rgba(42,79,134,.08);padding:0 4px;border-radius:4px;font-size:12.5px}}
</style>
<div class=wrap>
<div class=term>
<div class=cmd>$ <b>OFFLINE=1</b> curl -X POST /v1/verify -F project_id=demo_dc_extension -F sample={SAMPLE.split('/')[-1]} -F location_id=L3-PLANT<br><span>Same JSON from MCP: tools/call verify_item · trimmed: nulls and long lists removed</span></div>
{code}
</div>
<div class=side>
<h1>One real response, all seven requirements</h1>
<p class=sub>The wrong-floor chiller from the demo: right model, approved make, but scanned on Level 3 when the order plans Level 4. Numbers in the margin match the list.</p>
<ul>{leg}</ul>
</div>
</div>"""
    tmp = ROOT / "var" / "json_output.html"
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_text(page, encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1500, "height": 800}, device_scale_factor=2)
        pg.goto(tmp.as_uri())
        pg.locator(".wrap").screenshot(path=str(OUT))
        b.close()
    print(OUT)


if __name__ == "__main__":
    main()
