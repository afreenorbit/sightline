"""Record a draft demo video of SiteParakh from a local offline server, following docs/deck/video/scenes.json.

usage: python record_demo.py BASE_URL OUT_DIR
Writes OUT_DIR/raw.webm (screen, no audio) and OUT_DIR/timeline.json (scene start times in seconds from the
first video frame, and where the site-walk clip was played). build_demo.py then adds narration and captions.
"""
import json, pathlib, shutil, sys, time, wave
from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1].rstrip("/"), pathlib.Path(sys.argv[2])
HERE = pathlib.Path(__file__).parent
SCENES = json.loads((HERE / "scenes.json").read_text(encoding="utf-8"))
W, H = 1600, 900
CURSOR = """(() => { const c = document.createElement('div'); c.id = '__cur';
  c.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:rgba(242,201,76,.55);border:2px solid #172E38;z-index:2147483647;pointer-events:none;transition:transform .12s';
  document.addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  document.addEventListener('mousedown', () => c.style.transform = 'scale(.7)', true);
  document.addEventListener('mouseup', () => c.style.transform = '', true);
  (document.body || document.documentElement).appendChild(c); })()"""


def wav_len(p: pathlib.Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    ctx = b.new_context(viewport={"width": W, "height": H}, record_video_dir=str(OUT / "_v"), record_video_size={"width": W, "height": H})
    pg = ctx.new_page()
    t0 = time.monotonic()
    now = lambda: round(time.monotonic() - t0, 2)
    tl = {"scenes": [], "clip": None}

    def cursor():
        if not pg.evaluate("!!document.getElementById('__cur')"):
            pg.evaluate(CURSOR)

    def click(sel, nth=0):
        el = pg.locator(sel).nth(nth)
        el.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        bx = el.bounding_box()
        pg.mouse.move(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2, steps=25)
        pg.wait_for_timeout(250)
        pg.mouse.click(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2)

    def scroll_to(sel, block="start", wait=1400):
        pg.evaluate(f"document.querySelector({json.dumps(sel)}).scrollIntoView({{behavior:'smooth', block:'{block}'}})")
        pg.wait_for_timeout(wait)

    def glide(dy, steps=30, ms=60):
        for _ in range(steps):
            pg.mouse.wheel(0, dy / steps)
            pg.wait_for_timeout(ms)

    PICK = {"Approved DG set": ("L07", "clean"), "Chiller on the wrong floor": ("L31", "clean"),
            "Unapproved make": ("L25", "clean"), "Suspicious text on a label": ("A01_injection_mcb", "adversarial")}

    def quick(text):
        lid, var = PICK[text]
        i = pg.evaluate(f"SAMPLES.findIndex(s => s.label_id === '{lid}' and s.variant === '{var}')".replace(" and ", " && "))
        scroll_to("#app", wait=1200)
        sel = pg.locator("#sample")
        sel.scroll_into_view_if_needed()
        bx = sel.bounding_box()
        pg.mouse.move(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2, steps=20)
        pg.wait_for_timeout(300)
        sel.select_option(str(i))
        pg.wait_for_timeout(1200)
        pg.evaluate("document.getElementById('result').innerHTML = ''")
        click("#go")
        pg.wait_for_selector("#result .verdict", timeout=30000)
        pg.wait_for_timeout(1500)

    # actions per scene; each returns when its on-screen part is done
    def s01():
        pg.wait_for_timeout(9000)
        glide(260, steps=40, ms=70)

    def s02():
        pg.evaluate("window.scrollTo({top: document.querySelector('#why').getBoundingClientRect().top + scrollY - 40, behavior: 'smooth'})")
        pg.wait_for_timeout(5000)
        glide(420, steps=50, ms=90)

    def s03():
        quick("Approved DG set")
        scroll_to("#result .verdict", wait=7000)
        scroll_to("#result .checks", block="center", wait=6000)
        glide(700, steps=60, ms=80)

    def s04():
        click("#tabs button[data-tab='check']")
        quick("Chiller on the wrong floor")
        scroll_to("#result .verdict", wait=5000)
        scroll_to("#result .action-card", block="center", wait=3000)

    def s05():
        scroll_to("#result .checks", block="center", wait=1500)
        click("#result a[data-room='L3-PLANT']")
        pg.wait_for_selector("#rres table", timeout=15000)
        pg.wait_for_timeout(1200)
        pg.evaluate("window.scrollTo({top: document.querySelector('#tab-room').getBoundingClientRect().top + scrollY - 90, behavior: 'smooth'})")
        pg.wait_for_timeout(2000)

    def s06():
        scroll_to("#app", wait=1200)
        click("#tabs button[data-tab='check']")
        quick("Unapproved make")
        scroll_to("#result .verdict", wait=4500)
        click("#result [data-ncr]")
        pg.wait_for_selector("#dlg[open]", timeout=15000)
        pg.wait_for_timeout(3500)
        pg.evaluate("document.querySelector('#dlg-b').scrollBy({top: 420, behavior: 'smooth'})")
        pg.wait_for_timeout(4000)

    def s07():
        pg.evaluate("document.getElementById('dlg').close()")
        click("#tabs button[data-tab='walk']")
        pg.wait_for_timeout(800)
        click("#wgo")
        pg.wait_for_selector("#wlog article.dec", timeout=30000)
        pg.wait_for_timeout(1000)
        scroll_to("#tab-walk", wait=1500)

    def s07_clip(start, end):
        click("#wlog article.dec [data-play]")
        tl["clip"] = {"at": now(), "start": start, "end": end}
        pg.wait_for_timeout(int((end - start) * 1000) + 700)

    def s08():
        glide(500, steps=40, ms=90)
        pg.wait_for_timeout(1500)
        pump = pg.locator("#wlog article.dec", has_text="pump").first
        if pump.count():
            pump.scroll_into_view_if_needed()
            pg.evaluate("window.scrollBy({top: -120, behavior: 'smooth'})")
        pg.wait_for_timeout(2000)

    def s09():
        scroll_to("#app", wait=1000)
        click("#tabs button[data-tab='check']")
        quick("Suspicious text on a label")
        scroll_to("#result .verdict", wait=4000)
        scroll_to("#result .reasons", block="center", wait=3000)

    def s10():
        pg.evaluate("window.scrollTo({top: document.querySelector('#mcp').getBoundingClientRect().top + scrollY - 40, behavior: 'smooth'})")
        pg.wait_for_timeout(3000)

    def s11():
        scroll_to("#trust", wait=3000)
        glide(300, steps=40, ms=120)

    def s12():
        pg.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        pg.wait_for_timeout(2500)

    ACT = {"s01_problem": s01, "s02_what": s02, "s03_pass": s03, "s04_chiller": s04, "s05_room": s05, "s06_make": s06,
           "s07_walk": s07, "s08_walk2": s08, "s09_inject": s09, "s10_agents": s10, "s11_results": s11, "s12_close": s12}

    pg.goto(BASE + "/", wait_until="networkidle")
    # the page shows its own origin; show the public deployment's MCP endpoint instead of localhost
    pg.evaluate("document.querySelectorAll('#mcp-url').forEach(e => e.textContent = 'https://dzmiyttaowyci.cloudfront.net/mcp')")
    cursor()
    pg.mouse.move(W - 200, H - 160)
    for sc in SCENES:
        start = now()
        need = wav_len(HERE / "voice" / f"{sc['id']}.wav") + 0.8
        ACT[sc["id"]]()
        cursor()
        left = need - (now() - start)
        if left > 0:
            pg.wait_for_timeout(int(left * 1000))
        if sc.get("clip"):
            s07_clip(*sc["clip"])
        tl["scenes"].append({"id": sc["id"], "start": start, "end": now()})
        print(sc["id"], tl["scenes"][-1], flush=True)
    pg.wait_for_timeout(1500)
    tl["total"] = now()
    vid = pg.video.path()
    ctx.close()
    b.close()
shutil.move(vid, OUT / "raw.webm")
shutil.rmtree(OUT / "_v", ignore_errors=True)
(OUT / "timeline.json").write_text(json.dumps(tl, indent=1))
print("done", tl["total"])
