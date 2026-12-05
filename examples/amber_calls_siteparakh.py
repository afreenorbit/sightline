"""An orchestrator agent (standing in for Kaya's Amber) calls SiteParakh over MCP, end to end.

The scenario from the Track 02 brief: a chiller is about to be installed in the Level 3 plant room, but the order
plans it for Level 4. The orchestrator does not decide anything itself; it calls SiteParakh's tools, reads the
structured JSON, and hands a person a cited summary.

    # against the live deployment (the sample photo's result is stored, so this repeat check is not re-billed)
    python -m examples.amber_calls_siteparakh

    # fully local and free: starts the MCP server over stdio with recorded model responses
    python -m examples.amber_calls_siteparakh --local

Steps: list tools -> verify_item -> get_ncr_draft (only for a FAIL) -> get_room_status for both plant rooms ->
get_decision_log for the site walk. Every response is saved to var/amber_run.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIVE_MCP = "https://dzmiyttaowyci.cloudfront.net/mcp"
PROJECT = "demo_dc_extension"
PHOTO = "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg"   # synthetic label, marked as demo data
SCANNED = "L3-PLANT"


def _payload(res: Any) -> Any:
    if getattr(res, "isError", False):
        raise RuntimeError(" ".join(getattr(c, "text", "") for c in res.content))
    if getattr(res, "structuredContent", None) is not None:
        sc = res.structuredContent
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    texts = [c.text for c in res.content if getattr(c, "text", None)]
    try:
        return json.loads(texts[0]) if len(texts) == 1 else [json.loads(t) for t in texts]
    except (ValueError, IndexError):
        return texts


async def run(session: ClientSession, photo: str) -> dict:
    log: dict[str, Any] = {}

    async def call(tool: str, **args: Any) -> Any:
        print(f"\n-> {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
        out = _payload(await session.call_tool(tool, args))
        log[tool if tool not in log else f"{tool}#{len(log)}"] = {"args": args, "result": out}
        return out

    await session.initialize()
    tools = await session.list_tools()
    print(f"Connected. SiteParakh offers {len(tools.tools)} tools: {', '.join(t.name for t in tools.tools)}")

    # 1. The check. The orchestrator passes the photo and the scanned room tag; it supplies no expected values.
    res = await call("verify_item", project_id=PROJECT, image_path=photo, location_id=SCANNED)
    ov = res["overall"]
    print(f"   verdict {ov['verdict']} at confidence {ov['confidence']:.2f}; matched {res['match']['po_id']} line {res['match']['line']}")
    for r in ov["reasons"][:3]:
        print(f"   reason: {r}")
    loc = res["location_check"]
    print(f"   location: {loc['status']} (planned {loc.get('planned_location')}, scanned {loc.get('scanned_location')})")
    for s in res.get("next_steps", [])[:3]:
        print(f"   next ({s.get('owner')}, {s.get('action')}): {s.get('instruction')}")

    # 2. A FAIL gets a non-conformance draft. It stays a draft until a person confirms the FAIL.
    if ov["verdict"] == "FAIL":
        ncr = await call("get_ncr_draft", result_id=res["result_id"])
        print(f"   {ncr.get('ncr_ref')} status {ncr.get('status')}")
        for d in ncr.get("non_conformances", [])[:3]:
            print(f"   non-conformance: {d.get('check')}: approved {d.get('approved')} / found {d.get('found')}")

    # 3. Where is it, and what is around it? Both rooms, from their scan tags.
    planned = loc.get("planned_location")
    for room in dict.fromkeys([SCANNED, planned]):
        if not room:
            continue
        rs = await call("get_room_status", project_id=PROJECT, location_id=room)
        counts: dict[str, int] = {}
        for item in rs.get("planned", []):
            counts[item.get("status", "?")] = counts.get(item.get("status", "?"), 0) + 1
        print(f"   {room}: planned items {counts}; belongs elsewhere: {len(rs.get('belongs_elsewhere', []))}")

    # 4. What was decided on the site walk about this item? Read the log; on a fresh store, extract it from the
    #    shipped synthetic recording first (one model call live; replayed from the cache with --local).
    dl = await call("get_decision_log", project_id=PROJECT)
    if not dl.get("decisions"):
        dl = await call("extract_site_decisions", project_id=PROJECT, recording_id="walk_01")
    decisions = dl.get("decisions", [])
    print(f"   decision log: {len(decisions)} decision(s)")
    for d in decisions:
        if any(lk.get("result_id") == res["result_id"] for lk in d.get("links", [])):
            print(f"   at {d.get('start_s')} s, {d.get('speaker')}: \"{d.get('quote')}\"")
            print(f"   -> {d.get('decision_type')} {d.get('resolution')} to this check; status {d.get('status')}")
    return log


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=LIVE_MCP, help="streamable-HTTP MCP endpoint (default: the live deployment)")
    ap.add_argument("--local", action="store_true", help="start the server over stdio with recorded responses (no keys, no cost)")
    a = ap.parse_args()

    if a.local:
        env = dict(os.environ, OFFLINE="1", PRIVACY_PROVIDER="opencv", PYTHONPATH=str(ROOT))
        params = StdioServerParameters(command=sys.executable, args=["-m", "sightline.mcp_server"], env=env, cwd=str(ROOT))
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            log = await run(s, str(ROOT / "data" / "images" / PHOTO))
    else:
        print(f"Connecting to {a.url}")
        async with streamable_http_client(a.url) as (r, w, *_), ClientSession(r, w) as s:
            log = await run(s, PHOTO)

    out = pathlib.Path(os.getenv("VAR_DIR", ROOT / "var")) / "amber_run.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(log, indent=1), encoding="utf-8")
    print(f"\nEvery tool response is saved in {out}. A person confirms the FAIL, the NCR and each decision.")


if __name__ == "__main__":
    asyncio.run(main())
