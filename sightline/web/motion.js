// SiteParakh landing motion: the hero inspection sheet and the scroll scenes.
// Works without GSAP (or with reduced motion): everything is rendered in its finished state.
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const qs = new URLSearchParams(location.search);
  const STILL = qs.has("still") || qs.has("shot");
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const G = window.gsap;
  const ANIM = !!G && !STILL && !REDUCE;
  if (ANIM && window.ScrollTrigger) G.registerPlugin(window.ScrollTrigger);
  if (ANIM && qs.has("nolag")) G.ticker.lagSmoothing(0);   // for headless screenshot runs
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  // ------------------------------------------------------------ top bar
  const top = $("#top");
  const onScroll = () => top.classList.toggle("solid", scrollY > 30);
  addEventListener("scroll", onScroll, {passive: true}); onScroll();

  // ------------------------------------------------------------ revision cloud
  // A drafter's revision cloud: scalloped arcs walked clockwise round a box, bulging outwards.
  function cloudPath(w, h, r = 9) {
    const step = r * 1.5, pts = [];
    const edge = (x0, y0, x1, y1) => { const n = Math.max(1, Math.round(Math.hypot(x1 - x0, y1 - y0) / step));
      for (let i = 0; i < n; i++) pts.push([x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n]); };
    edge(0, 0, w, 0); edge(w, 0, w, h); edge(w, h, 0, h); edge(0, h, 0, 0);
    let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 1; i <= pts.length; i++) { const p = pts[i % pts.length]; d += `A${r} ${r} 0 0 1 ${p[0].toFixed(1)} ${p[1].toFixed(1)}`; }
    return d;
  }
  function cloudAround(el, host, pad = 8, cls = "cloud") {
    const a = el.getBoundingClientRect(), b = host.getBoundingClientRect();
    const w = a.width + pad * 2, h = a.height + pad * 2;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", cls); svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", w); svg.setAttribute("height", h);
    svg.style.cssText = `position:absolute;left:${a.left - b.left - pad}px;top:${a.top - b.top - pad}px;overflow:visible;pointer-events:none`;
    svg.innerHTML = `<path d="${cloudPath(w, h)}"/>`;
    host.appendChild(svg);
    return svg.firstChild;
  }
  // stroke "drawing" without plugins
  const drawFrom = path => { const L = path.getTotalLength(); return {strokeDasharray: L, strokeDashoffset: L}; };

  // ------------------------------------------------------------ hero scenarios (real SiteParakh output for each synthetic label)
  const SC = [
    {brand: "Carrier", kind: "Water cooled chiller", color: "#1F4E9A",
     fields: [["Model", "30XW-352"], ["Sr. no", "CAR-30XW-2609-0413", 0, "wide"], ["Voltage", "415 V"], ["Frequency", "50 Hz"], ["Phase", "3 PH"], ["Capacity", "100 TR"], ["Refrigerant", "R-134a"]],
     rec: [["ok", "Record", "PO-1004 line 2, submittal SUB-051"], ["ok", "Ratings", "8 of 8 fields match the submittal"],
           ["ok", "Make", "Carrier is on the approved list, row 2"], ["na", "ISI licence", "Not mandatory for this category"],
           ["bad", "Location", "Planned for the Level 4 plant room. Scanned on Level 3.", "wrong floor: hold it"]],
     stamp: ["fail", "FAIL", "Wrong place"]},
    {brand: "Kirloskar", kind: "Diesel generating set", color: "#A8231C",
     fields: [["Model", "KG1-62.5WS"], ["Sr. no", "KOEL-DG-26-104871", 0, "wide"], ["Output", "62.5 kVA"], ["Power", "50 kW"], ["Voltage", "415 V"], ["Current", "87 A"], ["Speed", "1500 RPM"], ["Power factor", "0.8 lag"]],
     rec: [["ok", "Record", "PO-1002 line 1, submittal SUB-027"], ["ok", "Ratings", "12 of 12 fields match the submittal"],
           ["ok", "Make", "Kirloskar is on the approved list, row 96"], ["na", "ISI licence", "Not mandatory for this category"],
           ["ok", "Location", "Ground floor DG yard, as planned"]],
     stamp: ["pass", "PASS", "OK to install"]},
    {brand: "Havells", kind: "Miniature circuit breaker", color: "#B5161C", brandBad: true,
     fields: [["Model", "DHMGCSPF016", 1], ["Rating", "C16"], ["Voltage", "240/415V~", 1], ["Breaking", "10000"], ["Poles", "SP"], ["Standard", "IS/IEC 60898-1", 0, "wide"]],
     rec: [["ok", "Record", "PO-1001 line 16, submittal SUB-045"], ["bad", "Ratings", "Model and voltage differ from the submittal"],
           ["bad", "Make", "Havells is not on the approved list for MCBs", "not an approved make"], ["ok", "ISI licence", "Listed active in the demo BIS snapshot"],
           ["ok", "Location", "Level 1 electrical room, as planned"]],
     stamp: ["fail", "FAIL", "Unapproved make"]},
  ];
  const MK = {ok: "M4 11.5l4.5 4.5L18 6", bad: "M5.5 5.5l11 11M16.5 5.5l-11 11", na: "M5 11h12"};
  const SAY = {ok: "matches", bad: "problem", na: "not applicable"};

  const plate = $("#plate"), records = $("#records"), stamp = $("#vstamp"), ret = $("#reticle"), stageL = $("#stagel"), bar = $("#scenbar");
  const buttons = $$(".scen button");
  let cur = 0, tl = null, auto = false, heroVisible = true;

  function build(i) {
    const s = SC[i];
    plate.style.setProperty("--brand", s.color);
    plate.innerHTML = `<span class="rv"></span><span class="rv"></span><span class="rv"></span><span class="rv"></span>
      <div class="plate-head"><span class="brand" data-r="2">${esc(s.brand)}<span class="ocr${s.brandBad ? " bad" : ""}"></span></span><span class="kind">${esc(s.kind)}</span></div>
      <dl class="plate-fields">${s.fields.map(f => `<div class="f ${f[3] || ""}" data-r="1"><dt>${esc(f[0])}</dt><dd>${esc(f[1])}<span class="ocr${f[2] ? " bad" : ""}"></span></dd></div>`).join("")}</dl>
      <div class="plate-foot">Synthetic test label</div>`;
    records.innerHTML = s.rec.map(r => `<li class="${r[0]}"><svg class="mk" viewBox="0 0 22 22" aria-hidden="true"><path d="${MK[r[0]]}"/></svg>
      <span class="k">${esc(r[1])} <span class="sr">(${SAY[r[0]]})</span></span><span class="v">${esc(r[2])}</span>${r[3] ? `<span class="hand">${esc(r[3])}</span>` : ""}</li>`).join("");
    stamp.className = "vstamp " + s.stamp[0];
    stamp.innerHTML = `${esc(s.stamp[1])}<small>${esc(s.stamp[2])}</small>`;
    stamp.setAttribute("aria-label", `Verdict: ${s.stamp[1]}, ${s.stamp[2]}`);
    buttons.forEach(b => b.setAttribute("aria-pressed", String(+b.dataset.s === i)));
    // hover a label field to light up the record it is checked against
    $$("[data-r]", plate).forEach(el => {
      const li = records.children[+el.dataset.r];
      el.addEventListener("mouseenter", () => li && li.classList.add("lit"));
      el.addEventListener("mouseleave", () => li && li.classList.remove("lit"));
    });
    // clouds go round the records that carry a reviewer's note
    return $$("li", records).filter(li => li.querySelector(".hand")).map(li => cloudAround(li, records, 7));
  }

  function play(i) {
    if (tl) { tl.kill(); tl = null; }
    cur = i;
    const clouds = build(i);
    if (!ANIM) return;
    const boxes = [plate.querySelector(".plate-head .ocr"), ...$$(".plate-fields .ocr", plate)];
    const lis = $$("li", records);
    const host = stageL.getBoundingClientRect();
    const at = el => { const r = el.getBoundingClientRect(); return {x: r.left - host.left + r.width / 2, y: r.top - host.top + r.height / 2}; };
    const pts = boxes.map(b => at(b.parentElement));   // measure before the entrance offsets anything
    G.set(bar, {scaleX: 0});
    tl = G.timeline({defaults: {ease: "power2.out"}});
    tl.from(plate, {y: 16, opacity: 0, duration: .45})
      .set(boxes, {opacity: 0}).set(lis, {opacity: 0, x: 14}).set(stamp, {opacity: 0})
      .set($$(".mk path", records), {opacity: 0});
    $$(".hand", records).forEach(h => tl.set(h, {clipPath: "inset(-20% 100% -20% 0)"}));
    clouds.forEach(c => tl.set(c, drawFrom(c)));
    // the reticle reads the label, leaving an OCR box on each value
    const p0 = pts[0];
    tl.set(ret, {x: p0.x, y: p0.y - 30, opacity: 0, scale: 1}).to(ret, {opacity: 1, y: p0.y, duration: .25});
    boxes.forEach((b, k) => { const p = pts[k];
      tl.to(ret, {x: p.x, y: p.y, duration: .2, ease: "power1.inOut"})
        .fromTo(b, {opacity: 0, scale: 1.5}, {opacity: 1, scale: 1, duration: .18}, "-=.06"); });
    tl.to(ret, {opacity: 0, scale: .6, duration: .2});
    // then each record is checked, ticked, or marked up
    lis.forEach(li => { const mk = li.querySelector(".mk path");
      tl.to(li, {opacity: 1, x: 0, duration: .26}, "-=.04")
        .set(mk, {opacity: 1}).fromTo(mk, drawFrom(mk), {strokeDashoffset: 0, duration: .22}, "<.08"); });
    clouds.forEach((c, k) => {
      const hand = $$(".hand", records)[k];
      tl.to(c, {strokeDashoffset: 0, duration: .75, ease: "power1.inOut"}, "+=.05");
      if (hand) tl.to(hand, {clipPath: "inset(-20% 0% -20% 0)", duration: .55, ease: "none"}, "-=.15");
    });
    // the stamp comes down
    tl.fromTo(stamp, {opacity: 0, scale: 2.6, rotation: -22}, {opacity: 1, scale: 1, rotation: -9, duration: .3, ease: "power4.in"}, "+=.1")
      .to(plate, {x: -4, duration: .05, yoyo: true, repeat: 3, ease: "none"})
      .set(plate, {x: 0});
    if (auto) tl.to(bar, {scaleX: 1, duration: 5.2, ease: "none"}).call(() => play((cur + 1) % SC.length));
    if (!heroVisible) tl.pause();
  }

  buttons.forEach(b => b.addEventListener("click", () => { auto = false; G && G.set(bar, {scaleX: 0}); play(+b.dataset.s); }));
  // pause the hero loop when it is off screen
  if (ANIM) new IntersectionObserver(es => es.forEach(e => { heroVisible = e.isIntersecting; if (tl) heroVisible ? tl.resume() : tl.pause(); }), {threshold: .05}).observe($("#stage"));

  // ------------------------------------------------------------ hero intro
  // The headline, lede and buttons are painted before this deferred script (and the GSAP CDN) arrive, so they are
  // never hidden again: fading them out and back in reads as a flash, and it kept the CTAs unusable for a second.
  // The figures count up only if they are still below the fold, never in front of the reader.
  if (ANIM) {
    const counters = $$(".tblock b[data-to]").filter(b => b.getBoundingClientRect().top > innerHeight);
    const count = new IntersectionObserver((es, ob) => es.forEach(e => {
      if (!e.isIntersecting) return; ob.unobserve(e.target);
      const b = e.target, to = +b.dataset.to, dec = +(b.dataset.dec || 0), suf = b.dataset.suf || "", o = {v: 0};
      G.to(o, {v: to, duration: 1.2, ease: "power2.out", onUpdate: () => { b.textContent = o.v.toFixed(dec) + suf; }});
    }), {threshold: .6});
    counters.forEach(b => count.observe(b));
  }
  const startHero = () => play(+(qs.get("hero") || 0) % SC.length);
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(() => setTimeout(startHero, ANIM ? 350 : 0));

  // ------------------------------------------------------------ the project timeline (problem)
  const tline = $("#tline"), gap = $("#gapstop");
  let tcloud = null;
  const placeTimelineCloud = () => { if (tcloud) tcloud.ownerSVGElement.remove(); tcloud = null;
    if (getComputedStyle($("#rail")).display === "none") return null;
    tcloud = cloudAround(gap, tline, 14, "cloudwrap"); return tcloud; };

  // ------------------------------------------------------------ scroll scenes
  function scenes() {
    placeTimelineCloud();
  }
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(scenes);

  // pins add scroll length above the console: re-aim deep links (?result=, ?tab=, ?sample=, #hash) that already scrolled
  function reaim() {
    if (!ANIM || !window.ScrollTrigger) return;
    window.ScrollTrigger.sort();      // the reveal triggers below the pins were made first: measure in page order
    window.ScrollTrigger.refresh();
    let target = null;
    if (qs.get("result") || qs.get("tab") || qs.get("sample")) target = $("#app");
    else if (location.hash.length > 1) { try { target = $(location.hash); } catch (e) { target = null; } }
    if (target) { document.documentElement.style.scrollBehavior = "auto"; target.scrollIntoView(); document.documentElement.style.scrollBehavior = ""; }
  }
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(() => { traceScene(); reaim(); });

  // ------------------------------------------------------------ how it works: one real check, traced step by step
  // Desktop: pinned and scrubbed. Phones: plays once in view. Without motion: the finished check is shown.
  const SVGNS = "http://www.w3.org/2000/svg";
  function placeWires() {
    const svg = $("#twires"), st = $("#tstage"); if (!svg || !st) return [];
    if (getComputedStyle(svg).display === "none") return [];
    const b = st.getBoundingClientRect(), old = $$("path", svg);
    return $$(".tbox", st).map((bx, i) => {
      const row = $(`.ttab tr[data-r="${bx.dataset.r}"]`, st), th = $("th", row);
      const a = bx.getBoundingClientRect(), r = th.getBoundingClientRect();
      const x1 = a.right - b.left, y1 = a.top + a.height / 2 - b.top, x2 = r.left - b.left - 6, y2 = r.top + r.height / 2 - b.top, mx = (x1 + x2) / 2;
      const p = old[i] || svg.appendChild(document.createElementNS(SVGNS, "path"));
      p.setAttribute("d", `M${x1.toFixed(1)} ${y1.toFixed(1)}C${mx.toFixed(1)} ${y1.toFixed(1)} ${mx.toFixed(1)} ${y2.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}`);
      p.dataset.bad = row.classList.contains("bad") || row.dataset.bad ? "1" : "";
      return p;
    });
  }
  const GL = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789/-~";
  function decode(el, v) {             // OCR-style: characters resolve left to right (monospace, so nothing shifts)
    const o = {p: 0};
    return G.to(o, {p: 1, duration: .5, ease: "none", onUpdate() {
      const n = Math.floor(o.p * v.length);
      el.textContent = v.slice(0, n) + [...v.slice(n)].map(c => c === " " ? " " : GL[(Math.random() * GL.length) | 0]).join("");
    }});
  }
  function traceScene() {
    const tr = $("#trace"); if (!tr) return;
    const wires = placeWires();
    wires.forEach(w => w.setAttribute("class", w.dataset.bad ? "bad" : ""));
    $$(".tbox").forEach(bx => bx.classList.toggle("bad", !!$(`.ttab tr.bad[data-r="${bx.dataset.r}"]`)));
    return; // Keep the full evidence trace visible; motion follows user actions.
    tr.classList.add("live");
    const st = $("#tstage"), rail = $$("#rail7 li:not(.grp)");
    const rows = $$(".ttab tbody tr", st), badRows = rows.filter(r => r.classList.contains("bad"));
    const badBoxes = $$(".tbox.bad", st), badWires = wires.filter(w => w.dataset.bad);
    badRows.forEach(r => { r.dataset.bad = "1"; r.classList.remove("bad"); });   // the reds arrive at "Check records"
    badBoxes.forEach(b => b.classList.remove("bad")); badWires.forEach(w => w.setAttribute("class", ""));
    const desk = innerWidth > 1100 && innerHeight >= 680;
    const L = ["s0", "s1", "s2", "s3", "s4", "s5", "s6"];
    const setStep = n => rail.forEach((li, k) => { li.classList.toggle("cur", k === n); li.classList.toggle("todo", k > n); });
    const sync = () => { const t = tl.time(); let n = 0; L.forEach((l, k) => { if (t >= tl.labels[l] - .001) n = k; }); setStep(n); };
    const tl = G.timeline({defaults: {ease: "none"}, onUpdate: sync,
      scrollTrigger: desk ? {trigger: tr, start: "center center", end: "+=2600", pin: true, scrub: .6, anticipatePin: 1, onUpdate: () => requestAnimationFrame(sync)}
                          : {trigger: tr, start: "top 65%"}});
    setStep(0);
    tl.addLabel("s0")
      .from(".tphoto img", {opacity: 0, scale: 1.06, duration: .5})
      .fromTo(".tscan", {top: "-22%", opacity: 1}, {top: "100%", duration: .9})
      .to(".tscan", {opacity: 0, duration: .1})
      .from(".tchip", {opacity: 0, y: 6, duration: .25})
      .addLabel("s1", "+=.2")
      .from(".tbox", {opacity: 0, scale: 1.7, transformOrigin: "50% 50%", stagger: .07, duration: .25}, "s1")
      .to(".tchip", {opacity: 0, duration: .2})
      .addLabel("s2", "+=.2")
      .from(".ttab thead", {opacity: 0, duration: .2}, "s2")
      .from(rows.map(r => $("th", r)), {opacity: 0, x: -8, stagger: .06, duration: .2}, "s2");
    wires.forEach((w, i) => tl.fromTo(w, drawFrom(w), {strokeDashoffset: 0, duration: .35}, `s2+=${.1 + i * .07}`));
    rows.forEach((r, i) => { const v = $(".v", r); tl.from(v, {opacity: 0, duration: .05}, `s2+=${.2 + i * .07}`).add(decode(v, v.dataset.v), `s2+=${.2 + i * .07}`); });
    tl.addLabel("s3", "+=.3")
      .from(".ttab .gd", {opacity: 0, scale: .4, stagger: .05, duration: .18}, "s3")
      .to(wires, {opacity: .25, duration: .3}, "s3+=.3")
      .addLabel("s4", "+=.3")
      .from(".tchecks div", {opacity: 0, y: 10, stagger: .1, duration: .25}, "s4")
      .from(".ttab thead th:nth-child(3), .ttab td.exp", {opacity: 0, x: -6, stagger: .04, duration: .18}, "s4+=.2")
      .from(".ttab td.res", {opacity: 0, stagger: .04, duration: .15}, "s4+=.4")
      .set(badRows, {attr: {class: "bad"}}, "s4+=.6")
      .set(badBoxes, {attr: {class: "tbox bad"}}, "s4+=.6")
      .set(badWires, {attr: {class: "bad"}}, "s4+=.6")
      .to(badWires, {opacity: .8, duration: .2}, "s4+=.6")
      .fromTo(badRows.map(r => $(".v", r)), {"--u": 0}, {"--u": 1, stagger: .1, duration: .25}, "s4+=.65")
      .addLabel("s5", "+=.3")
      .fromTo(".tstamp", {scale: 2.4, rotation: -20, opacity: 0}, {scale: 1, rotation: -8, opacity: 1, duration: .35, ease: "power4.in"}, "s5")
      .to(st, {x: 3, duration: .03, yoyo: true, repeat: 3})
      .addLabel("s6", "+=.3")
      .from(".tsign", {opacity: 0, y: 8, duration: .25}, "s6")
      .fromTo(".tsign b", {clipPath: "inset(-30% 100% -30% 0)"}, {clipPath: "inset(-30% 0% -30% 0)", duration: .6}, "s6+=.15")
      .to({}, {duration: .5});
    if (!desk) tl.timeScale(1.6);
  }

  // ------------------------------------------------------------ on site with SiteParakh ji: one scenario open at a time
  const acc = $("#acc");
  if (acc) {
    const pans = $$(".pan", acc);
    acc.dataset.active = String(Math.max(0, pans.findIndex(p => p.classList.contains("on"))));
    let ai = 0, cycling = false, timer = null;
    const open = (k, byUser) => {
      if (byUser) { cycling = false; clearInterval(timer); }
      if (k === ai && pans[k].classList.contains("on")) return;
      ai = k;
      acc.dataset.active = String(k);
      pans.forEach((p, j) => { p.classList.toggle("on", j === k); $(".pan-hit", p).setAttribute("aria-expanded", String(j === k)); $(".pan-card", p).setAttribute("aria-hidden", String(j !== k)); });
      if (!ANIM) return;
      const m = $(".mc", pans[k]), v = $(".sv", pans[k]);
      if (m) G.fromTo(m, {y: 0}, {y: -16, duration: .22, yoyo: true, repeat: 1, ease: "power2.out", delay: .45});
      if (v) G.fromTo(v, {scale: 2.2, opacity: 0, transformOrigin: "50% 50%"}, {scale: 1, opacity: 1, duration: .32, ease: "power4.in", delay: .6});
    };
    pans.forEach((p, k) => {
      const hit = $(".pan-hit", p);
      hit.setAttribute("aria-label", $(".vlab", p).textContent);
      $(".pan-card", p).setAttribute("aria-hidden", String(k !== 0));
      hit.addEventListener("click", () => open(k, true));
      hit.addEventListener("keydown", e => {
        let next = null;
        if (["ArrowRight", "ArrowDown"].includes(e.key)) next = (k + 1) % pans.length;
        if (["ArrowLeft", "ArrowUp"].includes(e.key)) next = (k + pans.length - 1) % pans.length;
        if (e.key === "Home") next = 0;
        if (e.key === "End") next = pans.length - 1;
        if (next !== null) { e.preventDefault(); open(next, true); $(".pan-hit", pans[next]).focus(); }
      });
      // Listen on the stable strip button. Moving panel boundaries must not
      // trigger a second activation while the pointer stays still.
      hit.addEventListener("pointerenter", e => { if (e.pointerType === "mouse" && matchMedia("(hover: hover)").matches) open(k, true); });
    });
    if (cycling) new IntersectionObserver(es => es.forEach(e => {
      clearInterval(timer);
      if (e.isIntersecting && cycling) timer = setInterval(() => open((ai + 1) % pans.length), 5200);
    }), {threshold: .45}).observe(acc);
  }

  // ------------------------------------------------------------ console: mark up a real result like a reviewer would
  const RED = ["MISMATCH", "FAIL", "UNAPPROVED_MAKE", "WRONG_PLACE", "LISTED_INACTIVE", "UNMATCHED", "INVALID_FORMAT"];
  const AMB = ["UNSURE", "NEEDS_REVIEW", "NOT_ON_LABEL", "AMBIGUOUS", "NOT_FOUND", "NOT_READ", "RESHOOT"];
  const NOTE = {PASS: "fine to fit", FAIL: "hold it", NEEDS_REVIEW: "over to a person"};
  let lastRes = null;
  function cloudChecks(el) {
    $$(".rcloud", el).forEach(n => n.parentNode.removeChild(n));
    return $$(".chk", el).map(c => {
      const p = $(".pill", c); if (!p) return null;
      const st = ([...p.classList].find(k => k.startsWith("p-")) || "").slice(2);
      const kind = RED.includes(st) ? "rcloud" : AMB.includes(st) ? "rcloud rev" : null;
      return kind && c.offsetWidth ? cloudAround(c, el, 3, kind) : null;
    }).filter(Boolean);
  }
  function result(el, r) {
    lastRes = el;
    if (getComputedStyle(el).position === "static") el.style.position = "relative";
    const v = $(".verdict", el), st = $(".stamp", el), verdict = r && r.overall && r.overall.verdict;
    if (st && NOTE[verdict]) { const n = document.createElement("span"); n.className = "vnote"; n.setAttribute("aria-hidden", "true");
      n.textContent = NOTE[verdict]; st.after(n); }
    $$("tr.fv-MISMATCH td.val:nth-child(2)", el).forEach(td => { td.innerHTML = `<span class="redu">${td.innerHTML}</span>`; });
    const chks = $$(".chk", el); chks.forEach(c => c.style.animation = "none");   // measure clouds without the CSS rise offset
    const clouds = cloudChecks(el);
    if (!ANIM || document.body.classList.contains("shot") || !st) return;
    st.style.animation = "none";
    const t = G.timeline();
    t.fromTo(st, {scale: 2.6, rotation: -16, opacity: 0}, {scale: 1, rotation: -4, opacity: 1, duration: .4, ease: "power4.in"})
      .add(() => {                                    // the ink spreads as the stamp lands
        const g = st.cloneNode(true); g.classList.add("stamp-ghost");
        g.style.cssText = `left:${st.offsetLeft}px;top:${st.offsetTop}px;animation:none;margin:0`;
        v.appendChild(g);
        G.fromTo(g, {scale: 1, rotation: -4, opacity: .4}, {scale: 1.3, opacity: 0, duration: .55, ease: "power2.out",
          onComplete: () => g.parentNode && g.parentNode.removeChild(g)});
      })
      .to(v, {x: 3, duration: .04, yoyo: true, repeat: 3, ease: "none", clearProps: "x"});
    const note = $(".vnote", el);
    if (note) t.fromTo(note, {clipPath: "inset(-40% 100% -40% 0)"}, {clipPath: "inset(-40% 0% -40% 0)", duration: .5, ease: "none"});
    t.from(chks, {y: 10, opacity: 0, stagger: .07, duration: .35, clearProps: "transform,opacity"}, "-=.35");
    clouds.forEach((c, i) => t.fromTo(c, drawFrom(c), {strokeDashoffset: 0, duration: .7, ease: "power1.inOut"}, i ? "<.15" : ">-.05"));
    const u = $$(".redu", el);
    if (u.length) t.fromTo(u, {"--u": 0}, {"--u": 1, stagger: .08, duration: .35, ease: "power1.out"}, "<");
  }
  window.SightlineMotion = {result};

  // re-measure clouds after a resize
  let rt;
  addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => {
    if (tl) { tl.progress(1); tl.kill(); tl = null; } auto = false; build(cur); G && G.set(bar, {scaleX: 0});
    const c = placeTimelineCloud(); if (c && G) G.set(c, {strokeDashoffset: 0});
    if (lastRes && lastRes.isConnected) cloudChecks(lastRes);
    placeWires(); }, 200); });
})();
