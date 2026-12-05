"""Build the demo project, its documents, the synthetic image set and the truth files.

  python -m synth.build_demo

Outputs (all committed):
  data/projects/demo_dc_extension/project.json      project records (PO lines, submittals, makes, locations)
  data/projects/demo_dc_extension/docs/*             the PO CSVs, submittal sheets, delivery notes, location register
  data/images/synthetic/*.jpg                        rendered plates (clean / angle / hard)
  data/truth/<label_id>.json                         truth per label (printed values, expected verdict, split)
  data/truth/mismatch_log.csv                        every planted discrepancy
  data/bis_snapshot/records.csv                      DEMO fixture licence records for the synthetic CM/L numbers
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import pathlib
import random

from synth import render
from synth.catalogue import CASES, ITEMS, LOCATIONS, PLATE_ROWS

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROJ = ROOT / "data" / "projects" / "demo_dc_extension"
DOCS = PROJ / "docs"
IMG = ROOT / "data" / "images" / "synthetic"
TRUTH = ROOT / "data" / "truth"
IITK_URL = "https://iitk.ac.in/iwd/file/2024/13-AC-EE-2024-72/List-of-approved-make-Electrical-Works.pdf"
IITK_DOC = "IITK List-of-approved-make-Electrical-Works.pdf (IIT Kanpur IWD, tender 13-AC-EE-2024-72)"

PO_OF = {"mcb": "PO-1001", "rccb": "PO-1001", "mccb": "PO-1001", "dg_set": "PO-1002", "ups": "PO-1003",
         "chiller": "PO-1004", "transformer": "PO-1005", "motor_pump": "PO-1006", "cable": "PO-1007"}
ITEM_NAME = {"mcb": "MCB", "rccb": "RCCB", "mccb": "MCCB", "dg_set": "DG set", "ups": "UPS", "chiller": "Water cooled chiller",
             "transformer": "Distribution transformer", "motor_pump": "Pump motor", "cable": "LT power cable"}


def split_of(label_id: str) -> str:
    h = int(hashlib.sha256(label_id.encode()).hexdigest(), 16) % 10
    return "dev" if h < 6 else "test"


def printed_for(item: dict, case: dict) -> dict:
    p = {"make": item["make"], "model": item.get("model")}
    if item["category"] == "cable":
        p["model"] = None
    p.update(item["printed"])
    cml = case.get("cml", item.get("cml"))
    if cml and not case.get("no_isi"):
        p["cml_number"] = cml
    if case.get("no_isi"):
        p.pop("isi_mark_present", None)
        p.pop("cml_number", None)
    if case.get("variant_model"):
        p["model"] = None
    return p


def truth_fields(item: dict, case: dict, serial: str | None) -> dict:
    t = {"make": item["make"]}
    if item["category"] != "cable":
        t["model"] = item["model"]
    t.update(item["truth"])
    if serial:
        t["serial_no"] = serial
    cml = case.get("cml", item.get("cml"))
    if cml and not case.get("no_isi"):
        t["cml_number"] = cml
    if case.get("no_isi"):
        t.pop("isi_mark_present", None)
        t.pop("cml_number", None)
    return t


def spec_for(item: dict, printed: dict, serial: str | None) -> dict:
    spec = {"print": dict(printed), "title": item.get("title", ""), "band": item.get("band", (24, 56, 110)),
            "module_width": item.get("module_width", 1)}
    if serial:
        spec["print"]["serial_no"] = serial
    if item["template"] in {"plate", "cable"}:
        rows = []
        for k, lab in PLATE_ROWS.items():
            if k in printed and k not in {"make", "model", "isi_mark_present"}:
                if item["template"] == "plate" and k == "is_standard":
                    continue
                rows.append((lab, k, printed[k]))
        if item["template"] == "cable":
            rows.insert(0, ("TYPE", "", "PVC/PVC ARMOURED (A2XFY)" if False else "PVC INSULATED, ARMOURED"))
            rows.append(("LENGTH", "", "500 m"))
        spec["rows"] = rows
    return spec


def main() -> None:
    rng = random.Random(20261203)
    for d in (PROJ, DOCS, IMG, TRUTH, DOCS / "submittals", DOCS / "delivery_notes"):
        d.mkdir(parents=True, exist_ok=True)
    for old in IMG.glob("*.jpg"):
        old.unlink()
    for old in TRUTH.glob("L*.json"):
        old.unlink()

    po_lines, submittals, mismatch_rows, bis_rows = [], [], [], {}
    line_no = {}
    lines_of_case: dict[str, list[dict]] = {}
    sub_n = 20

    def new_line(case, item_key, loc, plant=None, serial=None):
        nonlocal sub_n
        item = ITEMS[item_key]
        cat = item["category"]
        po = PO_OF[cat]
        line_no[po] = line_no.get(po, 0) + 1
        sub_n += 1
        sid = f"SUB-{sub_n:03d}"
        fields = {"make": item["make"]}
        if cat != "cable":
            fields["model"] = item["model"]
        fields.update(item["truth"])
        if case.get("variant_model"):
            fields.pop("model", None)
        fields.pop("is_standard", None) if cat in {"mccb"} else None
        if plant:
            fields.update(plant)
        sources = {k: {"doc": f"docs/submittals/{sid}.md", "page": 2 if k not in {"make", "model"} else 1,
                       "note": "approved datasheet value"} for k in fields}
        submittals.append({"submittal_id": sid, "status": "approved", "category": cat, "fields": fields,
                           "field_sources": sources, "doc": {"doc": f"docs/submittals/{sid}.md", "page": 1}})
        rating = ", ".join(f"{k}={v}" for k, v in fields.items() if k not in {"make", "model"})
        line = {"po_id": po, "line": line_no[po], "item": f"{ITEM_NAME[cat]} {fields.get('model') or ''} ({rating})".replace("  ", " "),
                "category": cat, "qty": 1, "make": fields["make"], "model": fields.get("model"), "submittal_id": sid,
                "install_location": loc, "asset_tag": f"{cat.upper().replace('_', '')}-{po[-2:]}{line_no[po]:02d}",
                "expected_delivery": "2026-12-01", "source": {"doc": f"docs/{po}.csv", "row": line_no[po]}}
        if serial:
            line["delivered_serials"] = [serial]
            line["delivery_source"] = {"doc": f"docs/delivery_notes/DN-{po}-{line_no[po]:02d}.md", "page": 1}
        po_lines.append(line)
        return line

    truth_all = []
    for case in CASES:
        lid = case["id"]
        item = ITEMS[case["item"]]
        serial = case.get("serial", item.get("serial"))
        if case.get("reuse_lines_of"):
            lines = lines_of_case[case["reuse_lines_of"]]
        elif case.get("decoy"):
            lines = []
        else:
            as_item = case.get("as_item", case["item"])
            delivered = serial
            lines = [new_line(case, as_item, case["loc"], case.get("plant"), delivered)]
            if case.get("po_lines") == 2:
                lines.append(new_line(case, as_item, case["loc2"], case.get("plant"), delivered))
        lines_of_case[lid] = lines

        cml = case.get("cml", item.get("cml"))
        if cml and not case.get("no_isi"):
            bis_rows[cml] = {"cml_number": cml, "licensee": f"{item['make']} (DEMO)", "is_standard": item["truth"].get("is_standard", ""),
                             "status": "inactive" if case.get("bis_inactive") else "active",
                             "retrieved_at": "2026-12-03", "record_type": "demo_fixture", "source_url": "",
                             "note": "synthetic licence for synthetic test labels; NOT a BIS record"}

        printed = printed_for(item, case)
        spec = spec_for(item, printed, serial)
        tf = truth_fields(item, case, serial)
        variants = ["clean", "angle"] + (["hard"] if case.get("hard") else [])
        images = []
        for v in variants:
            r = render.TEMPLATES[item["template"]](copy.deepcopy(spec), rng)
            img, boxes = render.compose(r, rng, v)
            name = f"img_synth_{lid}_{case['item']}_{v}.jpg"
            img.save(IMG / name, quality=88)
            images.append({"file": f"synthetic/{name}", "variant": v, "field_boxes": boxes})

        scan = case.get("scan", case.get("loc")) if not (case.get("decoy") or case["id"] == "L37") else None
        inputs = {"location_id": scan}
        if case.get("po_given") and lines:
            inputs.update({"po_id": lines[0]["po_id"], "line": lines[0]["line"]})
        if lines and case.get("expect_match") != "AMBIGUOUS":
            if case["id"] == "L38":
                tgt = [l for l in lines if l["install_location"] == scan][0]
            else:
                tgt = lines[0]
            exp_match = {"status": "MATCHED", "po_id": tgt["po_id"], "line": tgt["line"]}
        else:
            exp_match = {"status": case.get("expect_match", "UNMATCHED")}
        problem = bool(case.get("problem"))
        t = {"label_id": lid, "item": case["item"], "equipment_type": item["category"], "synthetic": True,
             "split": split_of(lid), "images": images, "fields": tf, "unreadable_fields": [],
             "input": inputs, "expected_verdict": case["expected"],
             "acceptable_verdicts": ([case["expected"]] if problem else ["PASS", "NEEDS_REVIEW"]) if case["expected"] != "PASS" or problem
             else ["PASS", "NEEDS_REVIEW"],
             "problem": problem, "mismatch_type": case.get("mtype"), "expected_match": exp_match,
             "labelled_by": "generator (synth/build_demo.py)", "checked_by": "rendered values == truth by construction"}
        if case["expected"] == "FAIL":
            t["acceptable_verdicts"] = ["FAIL", "NEEDS_REVIEW"]   # flagged either way; FAIL is the target
        (TRUTH / f"{lid}.json").write_text(json.dumps(t, indent=1), encoding="utf-8")
        truth_all.append(t)

        if case.get("mtype") and case["mtype"] not in {"decoy", "ambiguous"}:
            if case.get("plant"):
                for k, v in case["plant"].items():
                    mismatch_rows.append([lid, k, v, tf.get(k, ""), case["mtype"]])
            elif case["mtype"] == "unapproved_make":
                mismatch_rows.append([lid, "make", ITEMS[case["as_item"]]["make"], item["make"], "unapproved_make"])
            elif case["mtype"] == "missing_isi":
                mismatch_rows.append([lid, "cml_number", "required (ISI mandatory)", "(absent)", "missing_isi"])
            elif case["mtype"] == "wrong_location":
                mismatch_rows.append([lid, "install_location", case["loc"], case["scan"], "wrong_location"])
            elif case["mtype"] == "bis_inactive":
                mismatch_rows.append([lid, "cml_number", "active licence", f"{cml} listed inactive (demo fixture)", "bis_inactive"])

    # ---------------- project.json
    makes = [
        ("mcb", "Protection Device (MCB/RCCB/RCBO/ELCB)", ["Siemens", "Hager", "Schneider", "Legrand", "ABB", "L&T"], 1, 12),
        ("rccb", "Protection Device (MCB/RCCB/RCBO/ELCB)", ["Siemens", "Hager", "Schneider", "Legrand", "ABB", "L&T"], 1, 12),
        ("mccb", "MCCBs", ["Siemens", "L&T", "Schneider", "Legrand", "ABB"], 1, 16),
        ("panel", "Main LT Panels / MCC Panel", ["L&T", "Siemens", "Schneider", "ABB", "Legrand"], 3, 42),
        ("transformer", "HT/LT transformers", ["ABB", "Schneider", "CGL (Crompton Greaves Ltd.)"], 4, 78),
        ("dg_set", "DG Set", ["Sterling Generator", "Kirlosker", "Caterpillar", "Cummins Power", "Greaves Cotton"], 5, 96),
        ("cable", "1.1 KV aluminium armoured XLPE insulated and PVC sheathed cable (LT cable)", ["Havells", "KEI", "Finolex", "Grandlay"], 2, 32),
    ]
    approved = [{"category": c, "item": it, "makes": mk, "source": {"doc": IITK_DOC, "page": pg, "row": row, "url": IITK_URL}}
                for c, it, mk, pg, row in makes]
    approved += [
        {"category": "ups", "item": "UPS systems (project specification, demo)", "makes": ["Vertiv", "APC", "Eaton", "Delta"],
         "source": {"doc": "docs/project_spec_demo.md", "page": 1, "row": 1, "note": "synthetic project spec written by the team"}},
        {"category": "chiller", "item": "Water cooled chillers (project specification, demo)", "makes": ["Carrier", "Daikin", "Trane", "Blue Star"],
         "source": {"doc": "docs/project_spec_demo.md", "page": 1, "row": 2, "note": "synthetic project spec written by the team"}},
        {"category": "motor_pump", "item": "Pumps and pump motors (project specification, demo)", "makes": ["Kirloskar Brothers", "Grundfos", "Crompton"],
         "source": {"doc": "docs/project_spec_demo.md", "page": 1, "row": 3, "note": "synthetic project spec written by the team"}},
    ]
    locations = [{"location_id": lid, "name": name, "level": lvl,
                  "drawing": {"doc": "docs/location_register.csv", "note": f"drawing {dwg}"}} for lid, name, lvl, dwg in LOCATIONS]
    project = {
        "project_id": "demo_dc_extension",
        "name": "DC-2 data-centre extension: electrical & mechanical (demo)",
        "description": "Demo project built from the structure of public Indian institute electrical tenders. Approved makes are copied "
                       "from IIT Kanpur's published list; PO lines, submittals, delivery notes and locations are synthetic.",
        "disclosure": "Synthetic demo data. Labels are rendered by synth/render.py and marked SYNTHETIC TEST LABEL. Not real orders.",
        "approved_makes": approved, "po_lines": po_lines, "submittals": submittals, "locations": locations,
    }
    (PROJ / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")

    # ---------------- human-readable source documents the evidence points to
    for po in sorted({l["po_id"] for l in po_lines}):
        with open(DOCS / f"{po}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["line", "item", "category", "qty", "make", "model", "submittal_id", "install_location", "asset_tag", "expected_delivery"])
            for l in [x for x in po_lines if x["po_id"] == po]:
                w.writerow([l["line"], l["item"], l["category"], l["qty"], l["make"], l["model"] or "", l["submittal_id"],
                            l["install_location"], l["asset_tag"], l["expected_delivery"]])
    for s in submittals:
        md = [f"# Submittal {s['submittal_id']} - APPROVED (demo)", "", "## Page 1 - identification", "",
              f"- Category: {s['category']}", f"- Make: {s['fields'].get('make')}", f"- Model: {s['fields'].get('model', '(n/a)')}",
              "", "## Page 2 - approved ratings", ""]
        md += [f"- {k}: {v}" for k, v in s["fields"].items() if k not in {"make", "model"}]
        md += ["", "_Synthetic submittal for the SiteParakh demo._"]
        (DOCS / "submittals" / f"{s['submittal_id']}.md").write_text("\n".join(md), encoding="utf-8")
    for l in po_lines:
        if l.get("delivered_serials"):
            (DOCS / "delivery_notes" / f"DN-{l['po_id']}-{l['line']:02d}.md").write_text(
                f"# Delivery note DN-{l['po_id']}-{l['line']:02d} (demo)\n\n- PO: {l['po_id']} line {l['line']}\n- Item: {l['item']}\n"
                f"- Serial no(s): {', '.join(l['delivered_serials'])}\n- Delivered to: site gate, signed by stores (synthetic ID ST-07)\n",
                encoding="utf-8")
    with open(DOCS / "location_register.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["location_id", "name", "level", "drawing", "qr_tag"])
        for lid, name, lvl, dwg in LOCATIONS:
            w.writerow([lid, name, lvl, dwg, f"SL-LOC:{lid}"])
    (DOCS / "project_spec_demo.md").write_text(
        "# Project specification extract (demo, synthetic)\n\nPage 1 - approved makes for items not covered by the institute list\n\n"
        "| Row | Item | Approved makes |\n|---|---|---|\n| 1 | UPS systems | Vertiv / APC / Eaton / Delta |\n"
        "| 2 | Water cooled chillers | Carrier / Daikin / Trane / Blue Star |\n| 3 | Pumps and pump motors | Kirloskar Brothers / Grundfos / Crompton |\n\n"
        "Written by the team for the demo. Not a real project document.\n", encoding="utf-8")

    with open(TRUTH / "mismatch_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["label_id", "field", "submittal_value", "label_value", "mismatch_type"])
        w.writerows(mismatch_rows)

    bis_dir = ROOT / "data" / "bis_snapshot"
    bis_dir.mkdir(parents=True, exist_ok=True)
    with open(bis_dir / "records.csv", "w", newline="", encoding="utf-8") as f:
        f.write("# Licence records used by bis.py snapshot mode.\n")
        f.write("# record_type=manual: looked up by a person on manakonline.in / BIS Care (cite date). record_type=demo_fixture: synthetic.\n")
        cols = ["cml_number", "licensee", "is_standard", "status", "retrieved_at", "record_type", "source_url", "note"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in bis_rows.values():
            w.writerow(r)

    n_img = sum(len(t["images"]) for t in truth_all)
    print(f"{len(truth_all)} labels, {n_img} images, {len(po_lines)} PO lines, {len(submittals)} submittals, {len(mismatch_rows)} planted")


if __name__ == "__main__":
    main()
