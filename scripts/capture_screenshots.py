"""Capture the README screenshots from a running SiteParakh (the live deployment by default).

    python -m pip install playwright          # uses the installed Google Chrome; no browser download
    python scripts/capture_screenshots.py [BASE_URL] [OUT_DIR]

Every check it runs uses the shipped synthetic demo labels. On the live site a repeated check returns the stored
result, so re-running this script costs little or nothing.
"""
from __future__ import annotations

import pathlib
import sys

from playwright.sync_api import Page, sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://dzmiyttaowyci.cloudfront.net").rstrip("/")
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else pathlib.Path(__file__).resolve().parents[1] / "docs" / "img")
W, H = 1440, 900
Q = 82  # JPEG quality


def shot(page: Page, name: str, **kw) -> None:
    path = OUT / name
    page.screenshot(path=str(path), type="jpeg", quality=Q, **kw)
    print(f"{path.name:34s} {path.stat().st_size // 1024:5d} KB")


def el(page: Page, sel: str, name: str) -> None:
    """Screenshot one page section. The sticky header and skip link are hidden so they never overlap it."""
    page.evaluate("""() => { const s = document.createElement('style'); s.id = 'shot-hide';
        s.textContent = '#top, .skip-link { display: none !important; }'; document.head.appendChild(s);
        if (document.activeElement) document.activeElement.blur(); }""")
    loc = page.locator(sel).first
    loc.scroll_into_view_if_needed()
    page.wait_for_timeout(900)
    loc.screenshot(path=str(OUT / name), type="jpeg", quality=Q)
    page.evaluate("() => document.getElementById('shot-hide')?.remove()")
    print(f"{name:34s} {(OUT / name).stat().st_size // 1024:5d} KB")


def to_tabs(page: Page) -> None:
    page.evaluate("""() => { document.documentElement.style.scrollBehavior = 'auto';
        window.scrollTo(0, document.querySelector('#tabs').getBoundingClientRect().top + window.scrollY - 110); }""")
    page.wait_for_timeout(400)


def check(page: Page, sample_button: str | None = None, sample_value: str | None = None, location: str | None = None) -> None:
    """Run one check from the console and wait for the verdict stamp to settle."""
    page.goto(f"{BASE}/?shot=1", wait_until="networkidle")
    page.wait_for_selector("#quick button")
    if location is not None:
        page.select_option("#location", location)
    if sample_button:
        page.click(f'#quick button:has-text("{sample_button}")')
    else:
        # the picker lists one photo per label; pick any shipped variant by its file name
        page.evaluate("""async name => { const r = await (await fetch('/v1/samples')).json();
            const i = String(r.findIndex(x => x.sample === name)); const s = document.querySelector('#sample');
            if (![...s.options].some(o => o.value === i)) s.add(new Option(name, i));
            s.value = i; s.onchange(); }""", sample_value)
        page.wait_for_timeout(800)
        page.click("#go")
    page.wait_for_selector("#result .verdict", timeout=90_000)
    page.wait_for_timeout(2600)
    page.evaluate("""() => { document.documentElement.style.scrollBehavior = 'auto';
        const top = document.querySelector('#result').getBoundingClientRect().top + window.scrollY;
        window.scrollTo(0, top - (window.innerWidth < 700 ? 16 : 120)); }""")
    page.wait_for_timeout(700)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        page = ctx.new_page()

        # Landing page and the explainer sections
        page.goto(f"{BASE}/?still=1", wait_until="networkidle")
        page.wait_for_timeout(2500)
        shot(page, "ui_hero.jpg")
        el(page, "#story", "ui_story.jpg")
        el(page, "#inside", "ui_how_it_works.jpg")
        el(page, "#trust", "ui_trust.jpg")
        el(page, "#mcp", "ui_mcp.jpg")

        # Checks: one per verdict, plus the injection label
        check(page, "Chiller on the wrong floor")
        shot(page, "ui_check_fail.jpg")
        page.click('#result button:has-text("View NCR draft"), #result a:has-text("View NCR draft")')
        page.wait_for_selector("#dlg[open]")
        page.wait_for_timeout(800)
        shot(page, "ui_ncr_draft.jpg")
        page.keyboard.press("Escape")

        check(page, "Approved DG set")
        shot(page, "ui_pass_dg.jpg")
        check(page, "Unapproved make")
        shot(page, "ui_fail_unapproved_make.jpg")
        check(page, "Suspicious text on a label")
        shot(page, "ui_injection.jpg")
        check(page, sample_value="synthetic/img_synth_L07_dg_kirloskar_62_hard.jpg")
        shot(page, "ui_review_hard_photo.jpg")

        # The other workspace tabs
        page.goto(f"{BASE}/?shot=1&tab=review", wait_until="networkidle")
        page.wait_for_timeout(1500)
        to_tabs(page)
        shot(page, "ui_review_queue.jpg")
        page.goto(f"{BASE}/?shot=1&room=L4-PLANT", wait_until="networkidle")
        page.wait_for_timeout(2000)
        to_tabs(page)
        shot(page, "ui_room_status.jpg")
        page.goto(f"{BASE}/?shot=1&tab=walk", wait_until="networkidle")
        page.wait_for_timeout(1200)
        page.click("#wgo")
        page.wait_for_selector("#wlog .dec", timeout=90_000)
        page.wait_for_timeout(1500)
        to_tabs(page)
        shot(page, "ui_site_walk.jpg")
        page.goto(f"{BASE}/?shot=1&tab=register", wait_until="networkidle")
        page.wait_for_timeout(1500)
        to_tabs(page)
        shot(page, "ui_asset_register.jpg")

        # API docs
        page.goto(f"{BASE}/docs", wait_until="networkidle")
        page.wait_for_timeout(1500)
        shot(page, "api_docs.jpg")

        # Phone
        m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2.5, is_mobile=True, has_touch=True)
        mp = m.new_page()
        page = mp
        check(page, "Chiller on the wrong floor")
        shot(page, "ui_mobile.jpg")
        b.close()


if __name__ == "__main__":
    main()
