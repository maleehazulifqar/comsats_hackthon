/* University Chaos — DOM motion layer (tilt, lift, fly-in, shatter-out, count-up).
   Works without WebGL. Respects prefers-reduced-motion. */
(function () {
  "use strict";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(pointer: fine)").matches;
  const page = document.body.dataset.page;
  const container = document.querySelector(".container");
  const root = document.getElementById("page-body");

  // shared pointer + smoothed tilt, also read by glass.js
  const st = (window.__tilt = { nx: 0, ny: 0, inside: false, ry: 0, rx: 0, px: 0, py: 0 });
  const calm = page === "exam"; // keep the exam page perfectly still
  let last = performance.now();

  addEventListener("pointermove", (e) => {
    st.px = e.clientX; st.py = e.clientY;
    st.nx = (e.clientX / innerWidth) * 2 - 1;
    st.ny = (e.clientY / innerHeight) * 2 - 1;
    st.inside = true;
  }, { passive: true });
  document.addEventListener("pointerleave", () => { st.inside = false; });

  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const k = 1 - Math.exp(-dt / 0.3); // 0.3 s exponential smoothing
    const tRy = st.inside ? st.nx * 7 - 1.2 : -1.2;   // deg, "pressed at the pointer"
    const tRx = st.inside ? -st.ny * 5.5 + 0.8 : 0.8;
    st.ry += (tRy - st.ry) * k;
    st.rx += (tRx - st.rx) * k;
    if (container && !reduce && fine && !calm) {
      // DOM content tilts gently (40%) so text stays readable
      container.style.transform = `perspective(1600px) rotateX(${(-st.rx * 0.4).toFixed(3)}deg) rotateY(${(st.ry * 0.4).toFixed(3)}deg)`;
    }
    requestAnimationFrame(frame);
  }
  if (!reduce) requestAnimationFrame(frame);

  // ---------- hover: lift + tip + lavender glow on glass cards ----------
  let hot = null;
  function clearHot() { if (hot) { hot.classList.remove("lifted"); hot.style.setProperty("--lz", "0px"); hot.style.setProperty("--rx", "0deg"); hot.style.setProperty("--ry", "0deg"); hot = null; } }
  document.addEventListener("pointermove", (e) => {
    if (reduce || !fine || calm) return;
    const el = e.target.closest && e.target.closest(".card");
    if (el !== hot) { clearHot(); hot = el; if (hot) hot.classList.add("lifted"); }
    if (!hot) return;
    const r = hot.getBoundingClientRect();
    const dx = Math.max(-1, Math.min(1, ((e.clientX - r.left) / r.width) * 2 - 1));
    const dy = Math.max(-1, Math.min(1, ((e.clientY - r.top) / r.height) * 2 - 1));
    const lim = Math.min(1, 460 / r.width) * 6; // big cards tip less
    hot.style.setProperty("--mx", e.clientX - r.left + "px");
    hot.style.setProperty("--my", e.clientY - r.top + "px");
    hot.style.setProperty("--ry", (dx * lim).toFixed(2) + "deg");   // edge near pointer dips away
    hot.style.setProperty("--rx", (-dy * lim).toFixed(2) + "deg");
    hot.style.setProperty("--lz", "26px");
  }, { passive: true });
  document.addEventListener("pointerleave", clearHot);
  document.addEventListener("scroll", clearHot, { passive: true });

  // ---------- fly-in (ease-out-back, nav first, staggered) ----------
  const BACK = "cubic-bezier(.34,1.56,.64,1)";
  const rnd = (a, b) => a + Math.random() * (b - a);
  function flyIn(el, i, full) {
    if (reduce || !el.animate) return;
    const from = full
      ? { opacity: 0, transform: `perspective(900px) translate3d(${rnd(-80, 80)}px, ${rnd(40, 110)}px, ${rnd(-260, -120)}px) rotateX(${rnd(-16, -6)}deg) rotateZ(${rnd(-4, 4)}deg)` }
      : { opacity: 0, transform: "translate3d(0,14px,0) scale(.985)" };
    el.animate([from, { opacity: 1, transform: el.style.transform || "none" }], { duration: full ? 720 : 360, delay: i * (full ? 75 : 30), easing: full ? BACK : "ease-out", fill: "backwards" });
  }
  const topbar = document.querySelector(".topbar");
  if (topbar) flyIn(topbar, 0, true);

  let firstRender = true;
  const SEL = ":scope > .card, :scope > .table-wrap, :scope > h2, :scope > p, :scope > .grid > .card, :scope > .form-inline, :scope > .pager, :scope > .hero > *, :scope > .hero > .hero-copy > *, :scope > div > .card";
  function animateRender() {
    const nodes = [...root.querySelectorAll(SEL)].filter((n, i, a) => a.indexOf(n) === i && !n.classList.contains("loading"));
    const full = firstRender && !root.querySelector(".loading");
    if (!root.querySelector(".loading")) firstRender = false;
    nodes.forEach((n, i) => flyIn(n, i, full));
    countUp();
  }
  function countUp() {
    root.querySelectorAll(".stat").forEach((el) => {
      if (reduce || el.dataset.counted) return;
      el.dataset.counted = "1";
      const m = el.textContent.trim().match(/^(\d+(?:\.\d+)?)(?:\s*\/\s*(\d+))?$/);
      if (!m) return;
      const dec = (m[1].split(".")[1] || "").length, a = parseFloat(m[1]), b = m[2] ? parseInt(m[2], 10) : null;
      const t0 = performance.now(), D = 900;
      (function step(t) {
        const u = Math.min(1, (t - t0) / D), e = 1 - Math.pow(1 - u, 3);
        el.textContent = (a * e).toFixed(dec) + (b !== null ? " / " + Math.round(b * e) : "");
        if (u < 1) requestAnimationFrame(step);
      })(t0);
    });
  }
  let pending = false;
  new MutationObserver(() => {
    if (pending) return; pending = true;
    requestAnimationFrame(() => { pending = false; animateRender(); });
  }).observe(root, { childList: true });

  // active nav link
  document.querySelectorAll(".topbar nav a").forEach((a) => { if (a.pathname === location.pathname) a.classList.add("active"); });

  // ---------- shatter-out navigation ----------
  let leaving = false;
  window.glassGo = function (url) {
    if (leaving) return; leaving = true;
    if (reduce) { location.href = url; return; }
    const parts = [topbar, ...root.querySelectorAll(":scope > .card, :scope > .table-wrap, :scope > h2, :scope > .grid > .card, :scope > .hero > *")].filter(Boolean);
    parts.forEach((el, i) => {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2 - innerWidth / 2, cy = r.top + r.height / 2 - innerHeight / 2;
      const out = Math.hypot(cx, cy) || 1;
      const tx = (cx / out) * rnd(120, 360), ty = (cy / out) * 160 + rnd(160, 420), tz = rnd(420, 800);
      el.style.transition = "none"; el.style.willChange = "transform, opacity";
      el.animate([
        { transform: el.style.transform || "none", opacity: 1 },
        { transform: `perspective(900px) translate3d(${tx}px, ${ty}px, ${tz}px) rotate3d(${rnd(-1, 1)}, ${rnd(-1, 1)}, ${rnd(-1, 1)}, ${rnd(2, 3.6)}rad)`, opacity: 0 },
      ], { duration: 720, delay: i * 28, easing: "cubic-bezier(.55,.05,.85,.4)", fill: "forwards" });
    });
    if (window.__glass) window.__glass.shatter();
    setTimeout(() => { location.href = url; }, 720 + Math.min(parts.length, 8) * 28);
  };
  // internal links shatter before navigating
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target === "_blank" || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    if (a.origin !== location.origin || a.getAttribute("href").startsWith("#") || a.hasAttribute("download")) return;
    if (a.pathname === location.pathname) return;
    e.preventDefault(); window.glassGo(a.href);
  });
})();
