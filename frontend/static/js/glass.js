/* University Chaos — live smoked-glass shard field (three.js 0.169, vendored locally).
   5 cut cells that breathe, tilt with the cursor, lift/tip under the pointer and shatter on navigation. */
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const canvas = document.getElementById("glass-bg");
let renderer = null;
if (!reduce && canvas) {
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance" }); } catch (e) { renderer = null; }
}
if (renderer) boot();

function boot() {
  const tilt = window.__tilt || { nx: 0, ny: 0, ry: 0, rx: 0, inside: false, px: 0, py: 0 };
  renderer.setClearColor(0x050507, 1);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = envTex; scene.environmentIntensity = 0.42;
  const key = new THREE.DirectionalLight(0xdfe8ff, 1.1); key.position.set(-700, 900, 900); scene.add(key);

  const camera = new THREE.PerspectiveCamera(30, 1, 10, 20000);
  const slab = new THREE.Group(); scene.add(slab);

  let W = 1, H = 1, S = 1;
  function resize() {
    W = innerWidth; H = innerHeight; S = Math.min(1.25, Math.max(0.5, W / 1730));
    renderer.setSize(W, H, false);
    camera.aspect = W / H;
    camera.position.set(0, 0, (H / 2) / Math.tan(THREE.MathUtils.degToRad(15))); // 1 world unit = 1 css px at z = 0
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize); resize();

  // ---- cut pattern (panel-normalised, x right / y down) ----
  const BASE = {
    TL: [0, 0], TR: [1, 0], BR: [1, 1], BL: [0, 1],
    tAB: [.22, 0], tBC: [.515, 0], tCE: [.84, 0], bAD: [.34, 1], bDE: [.865, 1],
    J0: [.385, .72], J1: [.48, .62], J2: [.716, .49],
  };
  const EDGE = new Set(["tAB", "tBC", "tCE", "bAD", "bDE"]);
  const JUNC = new Set(["J0", "J1", "J2"]);
  const CELLS = {
    A: ["TL", "tAB", "J0", "bAD", "BL"], B: ["tAB", "tBC", "J1", "J0"], C: ["tBC", "tCE", "J2", "J1"],
    D: ["J0", "J1", "J2", "bDE", "bAD"], E: ["tCE", "TR", "BR", "bDE", "J2"],
  };
  const motion = {}; // own slow sine per point
  Object.keys(BASE).forEach((k) => { motion[k] = { px: Math.random() * 6.28, py: Math.random() * 6.28, tx: 10 + Math.random() * 10, ty: 10 + Math.random() * 10 }; });

  const pp = { u: .5, v: .5, on: 0 }; // smoothed pointer in panel coords (+ presence)
  function points(t) {
    const out = {};
    for (const k in BASE) {
      let [x, y] = BASE[k]; const m = motion[k];
      if (EDGE.has(k) || JUNC.has(k)) x += .03 * Math.sin(6.2832 * t / m.tx + m.px);
      if (JUNC.has(k)) y += .05 * Math.sin(6.2832 * t / m.ty + m.py);
      if ((EDGE.has(k) || JUNC.has(k)) && pp.on > .01) { // cursor push: the cell under the pointer grows
        const dx = x - pp.u, dy = y - pp.v, d = Math.hypot(dx, dy);
        if (d < .6 && d > 1e-4) {
          const f = .05 * (1 - d / .6) * pp.on;
          x += (dx / d) * f; if (JUNC.has(k)) y += (dy / d) * f;
        }
      }
      out[k] = [x, y];
    }
    return out;
  }

  // ---- geometry helpers ----
  function insetPoly(P, h) { // P: [{x,y}] ; inset by h with clamped miter
    const n = P.length; let area = 0;
    for (let i = 0; i < n; i++) { const a = P[i], b = P[(i + 1) % n]; area += a.x * b.y - b.x * a.y; }
    const s = area > 0 ? 1 : -1; // CCW (y-up) -> inward is left normal
    const nor = P.map((a, i) => { const b = P[(i + 1) % n]; const dx = b.x - a.x, dy = b.y - a.y, l = Math.hypot(dx, dy) || 1; return { x: -dy / l * s, y: dx / l * s }; });
    return P.map((v, i) => {
      const n1 = nor[(i - 1 + n) % n], n2 = nor[i]; const dot = n1.x * n2.x + n1.y * n2.y;
      let dx = (n1.x + n2.x) * h / (1 + dot), dy = (n1.y + n2.y) * h / (1 + dot);
      const l = Math.hypot(dx, dy), mx = 3.5 * h; if (l > mx) { dx *= mx / l; dy *= mx / l; }
      return { x: v.x + dx, y: v.y + dy };
    });
  }
  function roundedShape(P, r) {
    const sh = new THREE.Shape(), n = P.length;
    for (let i = 0; i < n; i++) {
      const v = P[i], a = P[(i - 1 + n) % n], b = P[(i + 1) % n];
      const la = Math.hypot(a.x - v.x, a.y - v.y), lb = Math.hypot(b.x - v.x, b.y - v.y), rr = Math.min(r, la * .45, lb * .45);
      const p1 = { x: v.x + (a.x - v.x) / la * rr, y: v.y + (a.y - v.y) / la * rr };
      const p2 = { x: v.x + (b.x - v.x) / lb * rr, y: v.y + (b.y - v.y) / lb * rr };
      if (i === 0) sh.moveTo(p1.x, p1.y); else sh.lineTo(p1.x, p1.y);
      sh.quadraticCurveTo(v.x, v.y, p2.x, p2.y);
    }
    sh.closePath(); return sh;
  }

  // ---- material (glow injected with onBeforeCompile) ----
  const glow = { uGlow: { value: new THREE.Vector4(0, 0, 0, 0) }, uGlowR: { value: 300 } };
  function makeMat() {
    const m = new THREE.MeshPhysicalMaterial({
      color: 0x17171b, roughness: .36, clearcoat: .7, clearcoatRoughness: .12, specularIntensity: .7,
      iridescence: .55, iridescenceIOR: 1.3, iridescenceThicknessRange: [250, 650], envMap: envTex, envMapIntensity: .55,
    });
    m.onBeforeCompile = (sh) => {
      sh.uniforms.uGlow = glow.uGlow; sh.uniforms.uGlowR = glow.uGlowR;
      sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vWPos;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvWPos = (modelMatrix * vec4(transformed, 1.0)).xyz;");
      sh.fragmentShader = sh.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec3 vWPos;\nuniform vec4 uGlow;\nuniform float uGlowR;")
        .replace("#include <opaque_fragment>", "float gd = length(vWPos.xy - uGlow.xy) / uGlowR;\noutgoingLight += vec3(.42,.37,.62) * .26 * uGlow.w * exp(-1.6 * gd * gd);\n#include <opaque_fragment>");
    };
    m.customProgramCacheKey = () => "uc-glass";
    return m;
  }

  // ---- pieces ----
  const ease = {
    inCubic: (u) => u * u * u,
    outBack: (u) => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2); },
  };
  const pieces = Object.keys(CELLS).map((id, i) => ({
    id, i, mesh: new THREE.Mesh(new THREE.BufferGeometry(), makeMat()),
    lift: 0, vl: 0, tx: 0, vtx: 0, ty: 0, vty: 0, h: 0, c: new THREE.Vector3(),
    fly: 1, anim: { dir: "in", t0: 0, delay: i * .03 },
    vel: new THREE.Vector3(), axis: new THREE.Vector3(Math.random() - .5, Math.random() - .5, Math.random() - .5).normalize(), spin: 2 + Math.random() * 1.6,
  }));
  pieces.forEach((p) => { p.mesh.userData.piece = p; slab.add(p.mesh); });
  pieces.forEach((p) => { p.anim.t0 = performance.now() / 1000 + .05; });

  function rebuild(t) {
    const portrait = W < H * .9;
    const mx = W * .03, my = H * .04, pw = W - 2 * mx, ph = H - 2 * my;
    const pts = points(t);
    for (const p of pieces) {
      const poly = CELLS[p.id].map((k) => {
        let [u, v] = pts[k]; if (portrait) [u, v] = [v, u];
        return { x: mx + u * pw - W / 2, y: -(my + v * ph - H / 2) };
      });
      const bev = 2.6 * S, inset = insetPoly(poly, 7 * S + bev);
      let cx = 0, cy = 0; inset.forEach((q) => { cx += q.x; cy += q.y; }); cx /= inset.length; cy /= inset.length;
      const local = inset.map((q) => ({ x: q.x - cx, y: q.y - cy }));
      const g = new THREE.ExtrudeGeometry(roundedShape(local, 20 * S), { depth: 13 * S, bevelEnabled: true, bevelThickness: bev, bevelSize: bev, bevelSegments: 3, curveSegments: 6 });
      g.translate(0, 0, -6.5 * S);
      p.mesh.geometry.dispose(); p.mesh.geometry = g;
      p.c.set(cx, cy, 0);
      p.half = Math.max(40, Math.sqrt(Math.abs(area(local))) / 2);
      if (!p.vel.lengthSq()) { // launch velocity: outward + downward + toward camera
        const o = new THREE.Vector2(cx, cy); if (o.lengthSq() < 1) o.set(Math.random() - .5, Math.random() - .5); o.normalize();
        p.vel.set(o.x * (300 + Math.random() * 400) * S, o.y * 250 * S - (200 + Math.random() * 300) * S, (420 + Math.random() * 380) * S);
      }
    }
  }
  function area(P) { let a = 0; for (let i = 0; i < P.length; i++) { const q = P[i], r = P[(i + 1) % P.length]; a += q.x * r.y - r.x * q.y; } return a / 2; }

  // ---- interaction ----
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0), hit = new THREE.Vector3();
  let hovered = null, ptrWorld = new THREE.Vector3(), presence = 0;
  const qa = new THREE.Quaternion(), qb = new THREE.Quaternion(), eu = new THREE.Euler();

  window.__glass = {
    shatter() { const now = performance.now() / 1000; pieces.forEach((p, i) => { p.anim = { dir: "out", t0: now, delay: i * .03 }; }); },
  };

  // ---- loop ----
  let last = performance.now() / 1000, acc = 1, T0 = last;
  function loop() {
    requestAnimationFrame(loop);
    if (document.hidden) return;
    const now = performance.now() / 1000, dt = Math.min(.05, now - last); last = now;
    const t = now - T0;

    // pointer in panel coords (smoothed) + presence fade
    const portrait = W < H * .9, mx = W * .03, my = H * .04;
    let u = (tilt.px - mx) / (W - 2 * mx), v = (tilt.py - my) / (H - 2 * my); if (portrait) [u, v] = [v, u];
    const k = 1 - Math.exp(-dt / .12);
    pp.u += (u - pp.u) * k; pp.v += (v - pp.v) * k;
    pp.on += ((tilt.inside ? 1 : 0) - pp.on) * (1 - Math.exp(-dt / .25));

    // global slab tilt (same smoothed angles as the DOM layer)
    slab.rotation.y = THREE.MathUtils.degToRad(tilt.ry);
    slab.rotation.x = THREE.MathUtils.degToRad(tilt.rx);
    slab.updateMatrixWorld(true);

    // hover pick
    ndc.set((tilt.px / W) * 2 - 1, -(tilt.py / H) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hits = tilt.inside ? ray.intersectObjects(pieces.map((p) => p.mesh), false) : [];
    hovered = hits.length ? hits[0].object.userData.piece : null;
    if (ray.ray.intersectPlane(plane, hit)) ptrWorld.copy(hit);
    glow.uGlow.value.set(ptrWorld.x, ptrWorld.y, 0, pp.on);
    glow.uGlowR.value = 300 * S;

    acc += dt; if (acc >= 1 / 45) { acc = 0; rebuild(t); } // geometry rebuilt ~45x/s

    for (const p of pieces) {
      // spring (k 170, c 19), substepped for stability
      let tl = 0, ttx = 0, tty = 0;
      if (p === hovered) {
        tl = 50 * S;
        const lp = p.mesh.worldToLocal(ptrWorld.clone()); // not used for tipping; use pointer vs centre in slab space
        const dx = THREE.MathUtils.clamp((ptrWorld.x - p.c.x) / p.half, -1, 1), dy = THREE.MathUtils.clamp((ptrWorld.y - p.c.y) / p.half, -1, 1);
        ttx = -dy * .24; tty = dx * .24; void lp;
      }
      const n = 4, h = dt / n;
      for (let s = 0; s < n; s++) {
        p.vl += (-170 * (p.lift - tl) - 19 * p.vl) * h; p.lift += p.vl * h;
        p.vtx += (-170 * (p.tx - ttx) - 19 * p.vtx) * h; p.tx += p.vtx * h;
        p.vty += (-170 * (p.ty - tty) - 19 * p.vty) * h; p.ty += p.vty * h;
      }
      p.h += ((p === hovered ? 1 : 0) - p.h) * (1 - Math.exp(-dt / .12));
      const m = p.mesh.material;
      m.iridescence = .55 + .45 * p.h; m.envMapIntensity = .55 + .95 * p.h;

      // fly state (load fly-in / shatter)
      const a = p.anim, u2 = Math.min(1, Math.max(0, (now - a.t0 - a.delay) / .72));
      p.fly = a.dir === "out" ? ease.inCubic(u2) : (now < a.t0 + a.delay ? 1 : 1 - ease.outBack(u2));
      const f = p.fly;
      p.mesh.position.set(p.c.x + p.vel.x * f, p.c.y + p.vel.y * f - 900 * S * f * f, p.lift + p.vel.z * f);
      eu.set(p.tx, p.ty, 0); qa.setFromEuler(eu);
      qb.setFromAxisAngle(p.axis, p.spin * f); p.mesh.quaternion.copy(qb).multiply(qa);
    }
    renderer.render(scene, camera);
  }
  rebuild(0); loop();
  document.documentElement.classList.add("has-gl");
}
