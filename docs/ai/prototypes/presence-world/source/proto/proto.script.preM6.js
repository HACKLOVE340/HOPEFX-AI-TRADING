import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
/* X Bot character, Mixamo (Adobe). Embedded as a data: URI because the published page may only load scripts from a CDN allowlist. */
const getB64 = (n) => document.getElementById('b64-' + n).textContent.trim(); /* model data lives in inert text/plain blocks at the end of the page, so the module stays small and parses at once */
/* Michelle (centre character): Mixamo-derived, from the three.js r170 examples. Cesium Man: (c) 2017 Cesium, CC BY 4.0, Khronos glTF-Sample-Assets. */
import { Reflector } from 'three/addons/objects/Reflector.js';

window.__protoBooted = true; /* the classic loader script below shows an error state if this module never starts, for example when unpkg is unreachable */
const PL = { t0: performance.now(), frame: 0, live: 0, fcp: 0, ready: false };
const Q = { level: 0, pr: 1.5, n: 0, start: 0, fps: 0, ctxLost: 0, loop: 'raf', renderer: '', gov: !navigator.webdriver || /q=auto/.test(location.hash), last: 0 };
try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') PL.fcp = e.startTime; }).observe({ type: 'paint', buffered: true }); } catch (e) { /* not supported */ }
/* ---------- tokens: the canvas is not the cascade, so they are read at runtime ---------- */
const rootCss = getComputedStyle(document.documentElement);
const tok = (n) => rootCss.getPropertyValue(n).trim();
const COL = { hue: tok('--presence-hue'), hi: tok('--presence-hue-hi'), glass: tok('--presence-glass'), text: tok('--text'), dim: tok('--dim'), ok: tok('--ok'), warn: tok('--warn'), bad: tok('--bad') };

const $ = (s) => document.querySelector(s);
const errors = [];
window.addEventListener('error', (e) => errors.push(String(e.message)));
window.addEventListener('unhandledrejection', (e) => errors.push('unhandled: ' + String(e.reason && e.reason.stack || e.reason)));
const live = $('#live');
const say = (t) => { live.textContent = ''; setTimeout(() => { live.textContent = t; }, 30); };
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);

/* ---------- model ---------- */
const S = {
  data: 'online', motion: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'reduced' : 'full',
  renderer: '3d', look: 'real', mode: 'world', hover: null, viewport: 'desktop', lastTrigger: null, openHouse: null, running: null, done: [],
};

const R = 7.0;
const rad = (d) => (d * Math.PI) / 180;
const PANELS = [
  { id: 'presence', title: 'PRESENCE', sub: 'REAL-TIME STATE', words: ['LISTEN', 'THINK', 'ROUTE', 'ACT'], active: 3, ndc: [-0.5, 0.545], fw: 0.176, fh: 0.156, d: 10.5, yaw: 0.36, tilt: 0, kind: 'spark', dest: 'AI Assist', unmeasured: 'No live signal reached the presence' },
  { id: 'route', title: 'MODEL ROUTE', sub: 'ORCHESTRATE INTELLIGENCE', words: ['FAST', 'BALANCED', 'DEEP', 'CUSTOM'], active: 1, ndc: [0.478, 0.56], fw: 0.19, fh: 0.19, d: 10.5, yaw: -0.36, tilt: 0, kind: 'curves', dest: 'AI Core, Model chain tab', unmeasured: 'No provider answered yet' },
  { id: 'agents', title: 'AGENTS', sub: 'DEPLOY & COORDINATE', words: ['SPECIALIZED', 'COLLABORATIVE', 'AUTONOMOUS', 'SCALABLE'], active: 0, ndc: [-0.504, -0.092], fw: 0.18, fh: 0.222, d: 9.5, yaw: 0.4, tilt: 0, kind: 'orbit', dest: 'AI Core, Control tab', unmeasured: 'The job pool is not observed' },
  { id: 'risk', title: 'RISK', sub: 'MONITOR & MITIGATE', words: ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'], active: 0, ndc: [0.51, -0.059], fw: 0.2, fh: 0.205, d: 9.5, yaw: -0.4, tilt: 0, kind: 'globe', dest: 'Risk Calculator', unmeasured: 'No headroom measured: account snapshot unavailable' },
  { id: 'market', title: 'MARKET', sub: 'SENSE & ACT', words: ['TRENDS', 'SIGNALS', 'OPPORTUNITIES', 'IMPACT'], active: 1, ndc: [-0.01, -0.45], fw: 0.296, fh: 0.15, d: 5.4, yaw: 0, tilt: -0.12, kind: 'terrain', dest: 'Research', unmeasured: 'No quote has arrived' },
];
const HOUSES = [
  { id: 'simulation', title: 'SIMULATION', sub: 'What-if rooms', x: -11, z: -12, dest: 'Simulation workspace' },
  { id: 'governance', title: 'MODEL GOVERNANCE', sub: 'Who may use which model', x: -15.5, z: -18, dest: 'Model governance workspace' },
  { id: 'transparency', title: 'TRANSPARENCY', sub: 'Why it answered', x: -20.5, z: -25, dest: 'Transparency workspace' },
  { id: 'operations', title: 'OPERATIONS', sub: 'Jobs and health', x: 11, z: -12, dest: 'Operations workspace' },
  { id: 'audit', title: 'AUDIT', sub: 'What it did and refused', x: 15.5, z: -18, dest: 'Audit workspace' },
];

/* What each behaviour is backed by in the repository. Taken from CLAUDE.md's routing table; not re-run here. */
const BACKED = {
  transform: 'Backed by: nothing in the backend, and that is deliberate. The form is a cosmetic presentation choice. It reads no data and grants nothing, so it cannot change permissions, data or what the assistant can do.',
  explain: 'Backed by (documented, not run here): ai/assistant/retrieval.py answers with numbered citations and abstains when unsure. The route names and figures in this prototype are mock.',
  display: 'Backed by (documented): hub/workspace.ts is the existing generative-surface engine, and GET /api/ai/presence/signals returns each block with a source and an age, or "absent". Every number here is mock.',
  build: 'Backed by (partly): ai/forecast and ai/creative label simulations and generated content as such. No 3D model generator exists. This chart is a formula drawn in the browser, not your account.',
  act: 'Backed by (documented): ai/automation GovernedActionRunner is dry-run by default, needs an approver who is not the proposer, and sends every step through ToolBus. The change shown is mock and nothing is written.',
  refuse: 'Backed by (documented): ai/agent/registry.py denies tools outside an agent’s spec, and ai/ledger/decisions.py records refusals as entries. The wording here is mock.',
  roam: 'Backed by: nothing in the backend. Walking and rooms are presentation only. Closest history is the October 2026 AI Hub scene (commit 9d2edcbf4). Destinations are existing pages.',
};

/* ---------- renderer ---------- */
const frame = $('#frame');
const canvas = $('#gl');
let renderer, composer, bloom, scene, camera, webglOk = true;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'default' });
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.96; renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
} catch (e) { webglOk = false; errors.push('webgl: ' + e.message); }

const world = new THREE.Group();
const interior = new THREE.Group();
interior.visible = false;
interior.position.set(0, -300, 0);
const clock = new THREE.Clock();

let zeroTries = 0;
function resize() {
  if (!webglOk) return; const w = frame.clientWidth, h = frame.clientHeight;
  if (!w || !h) { if (++zeroTries < 400) setTimeout(resize, 150); return; }   // a sandboxed iframe can report 0x0 at first: keep retrying until it has a size
  zeroTries = 0; const pr = Math.min(devicePixelRatio || 1, Q.pr);
  renderer.setPixelRatio(pr); renderer.setSize(w, h, false);
  camera.aspect = w / h;
  const baseFov = 46;
  camera.fov = camera.aspect < 1 ? Math.min(86, 2 * Math.atan(Math.tan(rad(baseFov / 2)) * 1.4 / camera.aspect) * 180 / Math.PI) : baseFov;
  camera.updateProjectionMatrix();
  composer.setPixelRatio(pr); composer.setSize(w, h);
  bloom.resolution.set(w / 2, h / 2);
}

if (webglOk) {
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x040406);
  scene.fog = new THREE.FogExp2(0x040406, 0.0085);
  scene.add(world, interior);
  camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.1, 400);
  composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  bloom = new UnrealBloomPass(new THREE.Vector2(512, 288), 0.11, 0.35, 0.74);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
}

/* ---------- small helpers ---------- */
function glowTexture(inner = '#ffffff', mid = COL.hi, size = 128) {
  const c = document.createElement('canvas'); c.width = c.height = size;
  const g = c.getContext('2d'); const gr = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gr.addColorStop(0, inner); gr.addColorStop(0.25, mid); gr.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = gr; g.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
const addMat = (color, opacity = 1) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false });
const lineMat = (color, opacity = 0.6) => new THREE.LineBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false });
function ring(radius, tube, y, color, opacity, scaleZ = 1, seg = 160) {
  const m = new THREE.Mesh(new THREE.TorusGeometry(radius, tube, 8, seg), addMat(color, opacity));
  m.rotation.x = Math.PI / 2; m.position.y = y; m.scale.y = scaleZ; return m;
}
const shortest = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/* ============================================================
   THE CHARACTER: a jointed, translucent humanoid built from primitives.
   Placeholder geometry. It exists to prove the BEHAVIOUR (walk, point,
   gesture, build, refuse), not to be the final model.
   Faces +z at rest, toward the viewer. Its right hand is world -x.
   ============================================================ */
const char = new THREE.Group();
const J = {};
const figUniforms = { uTime: { value: 0 }, uA: { value: new THREE.Color(COL.hue) }, uB: { value: new THREE.Color(COL.hi) }, uAmp: { value: 1 }, uLegMin: { value: 0.28 }, uCutLo: { value: -99 }, uCutHi: { value: 99 } };
const legUniforms = { uTime: figUniforms.uTime, uA: figUniforms.uA, uB: figUniforms.uB, uAmp: { value: 0.22 }, uCutLo: figUniforms.uCutLo, uCutHi: figUniforms.uCutHi };
const legLines = [];
const C = {
  mover: null, walk: 0, walkAmt: 0, phase: 0, yawT: 0, follow: false,
  aim: { N: null, P: null }, look: null, nod: 0, shake: 0, hand: 0, aura: 0, beam: null,
};
const beams = [];
/* ---- procedural loft: rings of elliptical cross-section along an axis, Catmull-Rom interpolated ---- */
const crs = (a, b, c, d, t) => 0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t * t * t);
function sampleKeys(keys, s) {
  const K = keys.length; const i = Math.min(K - 2, Math.max(0, Math.floor(s))); const f = s - i; const p = (j) => keys[clamp(j, 0, K - 1)];
  const a = p(i - 1), b = p(i), c = p(i + 1), d = p(i + 2);
  return b.map((_, m) => crs(a[m] ?? 0, b[m] ?? 0, c[m] ?? 0, d[m] ?? 0, f));
}
const smooth01 = (a, b, x) => { const u = clamp((x - a) / (b - a), 0, 1); return u * u * (3 - 2 * u); };
function constA(geo) { geo.setAttribute('aA', new THREE.Float32BufferAttribute(new Float32Array(geo.attributes.position.count).fill(1), 1)); return geo; }
function loft(keys, rings = 44, segs = 30, fade = [1, 1]) {
  const pos = [], idx = [], aA = []; const flip = keys[keys.length - 1][0] > keys[0][0];
  for (let r = 0; r < rings; r++) {
    const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, (r / (rings - 1)) * (keys.length - 1));
    const tt = r / (rings - 1); const al = Math.min(fade[0] ? smooth01(0, 0.13, tt) : 1, fade[1] ? smooth01(1, 0.87, tt) : 1);
    for (let s = 0; s < segs; s++) { const a = (s / segs) * Math.PI * 2; pos.push(cx + Math.cos(a) * rx, y, cz + Math.sin(a) * rz); aA.push(al); }
  }
  for (let r = 0; r < rings - 1; r++) for (let s = 0; s < segs; s++) {
    const a = r * segs + s, b = r * segs + ((s + 1) % segs), c = (r + 1) * segs + s, d = (r + 1) * segs + ((s + 1) % segs);
    if (flip) idx.push(a, c, b, b, c, d); else idx.push(a, b, c, b, d, c);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('aA', new THREE.Float32BufferAttribute(aA, 1)); g.setIndex(idx); g.computeVertexNormals(); return g;
}
function surfaceLine(keys, theta, twist = 0, lift = 1.012, t0 = 0, t1 = 1, n = 48) {
  const pts = [];
  for (let i = 0; i <= n; i++) { const t = t0 + (t1 - t0) * (i / n); const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, t * (keys.length - 1)); const a = theta + twist * (i / n); pts.push(V(cx + Math.cos(a) * rx * lift, y, cz + Math.sin(a) * rz * lift)); }
  return new THREE.BufferGeometry().setFromPoints(pts);
}
const BODY = {
  pelvis: [[-0.5, .17, .13, 0, 0], [-0.34, .31, .21, 0, -.01], [-0.1, .36, .235, 0, -.015], [0.12, .34, .225, 0, -.01], [0.32, .31, .21, 0, 0]],
  waist: [[-0.06, .32, .215, 0, 0], [0.1, .285, .2, 0, .005], [0.3, .32, .22, 0, .01], [0.5, .40, .25, 0, .01]],
  chest: [[-0.08, .40, .25, 0, .01], [0.12, .49, .29, 0, .02], [0.38, .54, .30, 0, .02], [0.57, .61, .27, 0, 0], [0.68, .44, .21, 0, -.01], [0.76, .19, .16, 0, -.01], [0.84, .125, .125, 0, 0]],
  neck: [[-0.08, .135, .13], [0.05, .115, .115], [0.16, .12, .12]],
  head: [[-0.1, .12, .13, 0, 0], [0.0, .15, .17, 0, .01], [0.07, .18, .21, 0, .03], [0.17, .235, .25, 0, .02], [0.3, .265, .285, 0, 0], [0.45, .275, .305, 0, -.02], [0.57, .24, .28, 0, -.03], [0.64, .16, .2, 0, -.03], [0.68, .06, .09, 0, -.03]],
  uarm: [[.22, .06, .06], [.18, .13, .13], [.09, .18, .18], [-.08, .185, .185], [-.28, .155, .17, 0, .012], [-.5, .125, .13], [-.7, .1, .105], [-.8, .095, .095]],
  farm: [[.06, .095, .1], [-.05, .108, .112], [-.22, .105, .1], [-.45, .082, .076], [-.65, .058, .052], [-.77, .05, .04]],
  palm: [[.02, .045, .03], [-.04, .07, .034], [-.16, .082, .03], [-.27, .078, .026]],
  thigh: [[.14, .2, .21, 0, -.005], [-.12, .21, .215], [-.45, .185, .195, 0, .012], [-.8, .145, .15], [-1.05, .115, .118], [-1.15, .1, .1]],
  calf: [[.06, .105, .11], [-.12, .115, .12, 0, -.012], [-.35, .103, .105], [-.65, .075, .078], [-.92, .058, .062], [-1.02, .056, .058]],
};
/* ---- pass 4 helpers: face placement, branching capillary networks, bones seen through skin ---- */
function headFrontZ(y) { let best = 1e9, z = 0.28; const keys = BODY.head; for (let i = 0; i <= 160; i++) { const [yy, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, (i / 160) * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); z = cz + rz; } } return z; }
function headWidth(y) { let best = 1e9, w = 0.25; const keys = BODY.head; for (let i = 0; i <= 160; i++) { const [yy, rx] = sampleKeys(keys, (i / 160) * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); w = rx; } } return w; }
function tOfY(keys, y) { let best = 1e9, tt = 0; for (let i = 0; i <= 200; i++) { const s = i / 200; const [yy] = sampleKeys(keys, s * (keys.length - 1)); if (Math.abs(yy - y) < best) { best = Math.abs(yy - y); tt = s; } } return tt; }
const rngSeed = (seed) => { let x = seed >>> 0; return () => ((x = (Math.imul(x, 1664525) + 1013904223) >>> 0) / 4294967296); };
function surfPt(keys, t, theta, lift = 1.012) { const [y, rx, rz, cx = 0, cz = 0] = sampleKeys(keys, clamp(t, 0, 1) * (keys.length - 1)); return V(cx + Math.cos(theta) * rx * lift, y, cz + Math.sin(theta) * rz * lift); }
/* branching vessels that crawl over the loft surface: start points grow, wander and fork (deterministic) */
function branchNet(parent, keys, { starts, depth = 3, life = 16, op = 0.4, color = COL.hi, seed = 1, step = 0.045, t0 = 0, t1 = 1, leg = false, aspect = 2.4 }) {
  const R = rngSeed(seed); const pos = [];
  const grow = (t, th, dT, dH, d, n) => {
    let p = surfPt(keys, t, th);
    for (let i = 0; i < n; i++) {
      dT += (R() - 0.5) * 0.7; dH += (R() - 0.5) * 0.7; const m = Math.hypot(dT, dH) || 1;
      const nt = clamp(t + (dT / m) * step * 0.5, t0, t1), nth = th + (dH / m) * step * aspect; const q = surfPt(keys, nt, nth);
      pos.push(p.x, p.y, p.z, q.x, q.y, q.z); p = q; t = nt; th = nth;
      if (d > 0 && R() < 0.2) grow(t, th, dT * 0.4 + (R() - 0.5) * 1.4, dH * -0.5 + (R() - 0.5) * 1.4, d - 1, Math.floor(n * 0.62));
    }
  };
  for (const [t, th, dT, dH] of starts) grow(t, th, dT, dH, depth, life);
  const ln = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)), lineMat(color, op));
  parent.add(ln); if (leg) legLines.push([ln, op]); return ln;
}
const boneMats = [];
function boneMat(op) { const m = new THREE.MeshBasicMaterial({ color: '#b8c4ff', transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false }); boneMats.push(m); return m; }
function bone(parent, a, b, r, op = 0.16) {
  const d = V(b[0] - a[0], b[1] - a[1], b[2] - a[2]); const len = d.length();
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 0.8, len, 8), boneMat(op)); m.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
  m.quaternion.setFromUnitVectors(V(0, 1, 0), d.normalize()); m.renderOrder = 3; parent.add(m);
  for (const e of [a, b]) { const k = new THREE.Mesh(new THREE.SphereGeometry(r * 1.7, 10, 8), boneMat(op)); k.position.set(e[0], e[1], e[2]); k.renderOrder = 3; parent.add(k); }
}
function irisTexture() { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'); const gr = g.createRadialGradient(32, 32, 0, 32, 32, 30); gr.addColorStop(0, 'rgba(20,16,60,0.9)'); gr.addColorStop(0.2, 'rgba(60,50,150,0.9)'); gr.addColorStop(0.55, 'rgba(190,200,255,1)'); gr.addColorStop(0.85, 'rgba(120,140,255,0.8)'); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fillRect(0, 0, 64, 64); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; }
const SKIN_V = 'attribute float aA; varying float vA; varying vec3 vN; varying vec3 vV; varying vec3 vW; varying vec3 vP; void main(){ vA=aA; vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; vW=(modelMatrix*vec4(position,1.)).xyz; vP=position; gl_Position=projectionMatrix*mv; }';
const SKIN_F = 'uniform float uTime; uniform vec3 uA; uniform vec3 uB; uniform vec3 uCore; uniform float uAmp; uniform float uLow; uniform float uLegMin; uniform float uCutLo; uniform float uCutHi; varying float vA; varying vec3 vN; varying vec3 vV; varying vec3 vW; varying vec3 vP;'
  + 'float h3(vec3 p){ return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453); }'
  + 'float vn(vec3 p){ vec3 i=floor(p); vec3 f=fract(p); f=f*f*(3.-2.*f); return mix(mix(mix(h3(i),h3(i+vec3(1,0,0)),f.x),mix(h3(i+vec3(0,1,0)),h3(i+vec3(1,1,0)),f.x),f.y),mix(mix(h3(i+vec3(0,0,1)),h3(i+vec3(1,0,1)),f.x),mix(h3(i+vec3(0,1,1)),h3(i+vec3(1,1,1)),f.x),f.y),f.z); }'
  + 'float vor(vec2 p){ vec2 g=floor(p); vec2 f=fract(p); float d1=8.; float d2=8.; for(int j=-1;j<=1;j++){ for(int i=-1;i<=1;i++){ vec2 o=vec2(float(i),float(j)); vec2 r=o+vec2(h3(vec3(g+o,1.)),h3(vec3(g+o,7.)))-f; float d=dot(r,r); if(d<d1){ d2=d1; d1=d; } else if(d<d2){ d2=d; } } } return sqrt(d2)-sqrt(d1); }'
  + 'void main(){ vec3 n=normalize(vN); vec3 v=normalize(vV); float ndv=abs(dot(n,v)); float f=pow(1.-ndv,2.2);'
  + ' float vein=0.42*pow(1.-abs(vn(vP*10.+vec3(0.,uTime*0.2,0.))*2.-1.),26.)+0.3*pow(1.-abs(vn(vP*22.)*2.-1.),30.);'
  + ' float d=distance(vW,uCore); float core=exp(-d*d*7.); float band=0.5+0.5*sin(vW.y*16.-uTime*1.6);'
  + ' float ang=atan(vP.z,vP.x); float fib=pow(1.-abs(sin(ang*13.+vn(vP*3.)*4.)),26.)*(0.5+0.5*vn(vP*5.)); float key=max(dot(n,normalize(vec3(-.45,.55,.7))),0.); float cap=1.-smoothstep(0.,0.1,vor(vec2(atan(vP.z,vP.x)*3.4,vP.y*17.))); float pore=vn(vP*85.); float sss=exp(-d*0.42); float spec=pow(max(dot(reflect(-v,n),normalize(vec3(-.4,.6,.7))),0.),48.)*.35; float fill=(0.11+0.14*(1.-ndv))*(0.85+0.3*pore); vec3 col=mix(uA*0.6,uB,clamp(f*1.2+0.2*band,0.,1.)); col+=vec3(0.5,0.38,1.)*core*0.9+uB*(vein*0.8+fib*0.45)+vec3(0.32,0.26,0.85)*pow(ndv,2.)*0.1+uB*key*0.1+uB*cap*0.3+vec3(0.45,0.32,1.)*sss*0.2+vec3(0.8,0.85,1.)*spec;'
  + ' float a=(f*0.95+fill+vein*0.3+fib*0.12+key*0.05+cap*0.06+sss*0.04+spec*0.3+core*0.22+0.05*band*f)*uAmp*vA*mix(1.,max(smoothstep(0.1,2.1,vW.y),uLegMin),uLow); float vis=step(uCutLo,vW.y)*step(vW.y,uCutHi); float edge=max((1.-smoothstep(0.,0.16,abs(vW.y-uCutLo)))*step(-90.,uCutLo),(1.-smoothstep(0.,0.16,abs(vW.y-uCutHi)))*step(uCutHi,90.)); a=a*vis+edge*0.5*vA; col=col+vec3(0.8,0.9,1.)*edge*1.5; gl_FragColor=vec4(col*a*1.35,a); }';
function buildCharacter() {
  figUniforms.uCore = { value: V(0, 3.3, 0.2) }; figUniforms.uLow = { value: 1 }; legUniforms.uLow = figUniforms.uLow;
  const mat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: figUniforms, vertexShader: SKIN_V, fragmentShader: SKIN_F });
  legUniforms.uCore = figUniforms.uCore;
  const legMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: legUniforms, vertexShader: SKIN_V, fragmentShader: SKIN_F });
  const softMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: Object.assign({}, figUniforms, { uAmp: { value: 0.42 } }), vertexShader: SKIN_V, fragmentShader: SKIN_F });
  const dark = new THREE.MeshBasicMaterial({ color: 0x080c26 }); // inner occluder so panels behind do not show through the body
  const joint = (parent, name, x, y, z) => { const g = new THREE.Group(); g.position.set(x, y, z); parent.add(g); J[name] = g; return g; };
  const body = (parent, key, { leg = false, shell = true, rings = 44, lines = 0, twist = 1.2, op = 0.3, artery = null, fade = [1, 1] } = {}) => {
    const keys = BODY[key]; const g = loft(keys, rings, 30, fade);
    if (shell) { const d = new THREE.Mesh(g, dark); d.scale.set(0.9, 1, 0.9); parent.add(d); }
    parent.add(new THREE.Mesh(g, leg ? legMat : mat));
    for (let k = 0; k < lines; k++) { const ln = new THREE.Line(surfaceLine(keys, (k / lines) * Math.PI * 2, twist), lineMat(k % 3 ? COL.hi : '#dfe6ff', op)); parent.add(ln); if (leg) legLines.push([ln, op]); }
    if (artery !== null) { const ln = new THREE.Line(surfaceLine(keys, artery, 0.15, 1.02), lineMat('#ffffff', 0.55)); parent.add(ln); if (leg) legLines.push([ln, 0.55]); }
    return keys;
  };
  const blob = (parent, r, x, y, z, sx, sy, sz, m = mat) => { const o = new THREE.Mesh(constA(new THREE.SphereGeometry(r, 18, 14)), m); o.position.set(x, y, z); o.scale.set(sx, sy, sz); parent.add(o); return o; };

  joint(char, 'hips', 0, 2.3, 0); body(J.hips, 'pelvis', { lines: 6, twist: 0.9 });
  joint(J.hips, 'spine', 0, 0.3, 0); body(J.spine, 'waist', { lines: 6, twist: 0.8 });
  joint(J.spine, 'chest', 0, 0.45, 0); body(J.chest, 'chest', { lines: 8, twist: 1.0, op: 0.22, artery: Math.PI * 0.5 });
  joint(J.chest, 'neck', 0, 0.75, 0); body(J.neck, 'neck', { lines: 3, shell: false, rings: 14 });
  joint(J.neck, 'head', 0, 0.12, 0); J.head.scale.setScalar(0.86); body(J.head, 'head', { lines: 9, twist: 0.9, op: 0.3, rings: 52, fade: [1, 0] }); J.head.userData.skinN = J.head.children.length;
  // face: smooth and featureless, with only the planes of a human head (brow, nose bridge, cheek, chin)
  blob(J.head, 0.05, 0, 0.385, 0.268, 3.0, 0.3, 0.8, softMat); blob(J.head, 0.035, 0, 0.27, 0.305, 0.5, 1.5, 0.8, softMat);
  blob(J.head, 0.05, 0.14, 0.2, 0.2, 1.0, 0.7, 0.6, softMat); blob(J.head, 0.05, -0.14, 0.2, 0.2, 1.0, 0.7, 0.6, softMat); blob(J.head, 0.05, 0, 0.03, 0.195, 1.5, 0.7, 0.7, softMat);
  for (const sx of [-1, 1]) { J.neck.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(sx * 0.1, 0.12, 0.02), V(sx * 0.1, -0.02, 0.08), V(sx * 0.06, -0.14, 0.12), V(sx * 0.03, -0.26, 0.14)]), lineMat('#dfe6ff', 0.4))); blob(J.head, 0.06, sx * 0.265, 0.24, -0.02, 0.5, 1.2, 0.8, softMat); }
  for (let k = 0; k < 3; k++) for (const sx of [-1, 1]) J.spine.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(sx * 0.02, 0.2 - k * 0.12, 0.225), V(sx * 0.1, 0.2 - k * 0.12 + 0.01, 0.215), V(sx * 0.17, 0.2 - k * 0.12, 0.185)]), lineMat(COL.hi, 0.3)));
  // ---- pass 4: a real face made of light (still indistinct and gender-neutral, but clearly a face) ----
  { const fz = headFrontZ; const irisTex = irisTexture(); const lipMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: Object.assign({}, figUniforms, { uAmp: { value: 0.95 } }), vertexShader: SKIN_V, fragmentShader: SKIN_F }); J.head.userData.irises = [];
    const eyeY = 0.365;
    for (const sx of [-1, 1]) {
      const ex = sx * 0.094, ez = fz(eyeY);
      blob(J.head, 0.054, ex, eyeY, ez - 0.014, 1.2, 0.7, 0.55, dark);                    // recessed eye socket (dark occluder reads as a hollow)
      const iris = new THREE.Mesh(new THREE.PlaneGeometry(0.07, 0.07), new THREE.MeshBasicMaterial({ map: irisTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.9 }));
      iris.position.set(ex, eyeY - 0.002, ez + 0.016); J.head.add(iris); J.head.userData.irises.push(iris);
      const lid = (y0, amp, op) => { const pts = []; for (let i = 0; i <= 18; i++) { const u = (i / 18) * 2 - 1; const yy = eyeY + y0 + amp * (1 - u * u); pts.push(V(ex + u * 0.062, yy, fz(yy) + 0.012 - Math.abs(u) * 0.01)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat('#dfe6ff', op))); };
      lid(0.006, 0.026, 0.55); lid(-0.012, -0.012, 0.3);                                  // upper lid with crease, lower lid
      const bw = []; for (let i = 0; i <= 14; i++) { const u = i / 14; const yy = eyeY + 0.052 + 0.014 * Math.sin(u * Math.PI) - 0.01 * u; bw.push(V(ex + sx * (u * 0.08 - 0.04), yy, fz(yy) + 0.008)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(bw), lineMat('#c9d3ff', 0.4))); // brow arch
      blob(J.head, 0.032, sx * 0.045, 0.2, fz(0.2) + 0.012, 1.1, 0.8, 0.8, softMat);       // alar wing of the nose
      blob(J.head, 0.014, sx * 0.022, 0.178, fz(0.18) + 0.034, 1, 1.4, 0.8, dark);         // nostril
      blob(J.head, 0.058, sx * 0.16, 0.235, fz(0.235) - 0.07, 1, 0.8, 0.5, softMat);      // cheekbone / zygoma
      const jaw = []; for (let i = 0; i <= 18; i++) { const u = i / 18; const yy = 0.17 - u * 0.17; const th = sx > 0 ? (0.05 + u * 1.45) : (Math.PI - 0.05 - u * 1.45); jaw.push(surfPt(BODY.head, tOfY(BODY.head, yy), th, 1.02)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(jaw), lineMat('#dfe6ff', 0.38))); // jawline
      const ear = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.006, 6, 18, Math.PI * 1.5), addMat('#c9d3ff', 0.5)); ear.position.set(sx * 0.274, 0.24, -0.02); ear.rotation.set(0, Math.PI / 2, sx * 0.4); J.head.add(ear); // ear rim
      const nf = []; for (let i = 0; i <= 10; i++) { const u = i / 10; const yy = 0.19 - u * 0.1; nf.push(V(sx * (0.05 + u * 0.035), yy, fz(yy) + 0.016 - u * 0.006)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(nf), lineMat('#c9d3ff', 0.4))); // nasolabial fold
      const nl = []; for (let i = 0; i <= 8; i++) { const u = i / 8; nl.push(V(sx * (0.008 + 0.006 * u), 0.168 - u * 0.065, fz(0.12) + 0.03 + 0.004 * u)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(nl), lineMat('#dfe6ff', 0.3))); // philtrum
    }
    blob(J.head, 0.03, 0, 0.215, fz(0.21) + 0.04, 0.9, 1.1, 1, lipMat);                    // nose tip
    for (let k = 0; k < 6; k++) blob(J.head, 0.02 - k * 0.001, 0, 0.255 + k * 0.012, fz(0.255 + k * 0.012) + 0.008, 0.55, 1, 0.6, lipMat); // nose bridge
    blob(J.head, 0.05, 0, 0.108, fz(0.108) + 0.012, 1.55, 0.42, 0.62, lipMat);              // upper lip
    blob(J.head, 0.05, 0, 0.074, fz(0.074) + 0.01, 1.35, 0.5, 0.62, lipMat);                // lower lip
    const mouth = []; for (let i = 0; i <= 12; i++) { const u = i / 12 * 2 - 1; mouth.push(V(u * 0.058, 0.09 + Math.abs(u) * 0.006, fz(0.09) + 0.024 - Math.abs(u) * 0.012)); } J.head.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(mouth), lineMat('#e8ecff', 0.45)));
    // skull and jaw seen faintly through the scalp
    const skull = new THREE.Mesh(new THREE.SphereGeometry(0.235, 18, 14), boneMat(0.07)); skull.position.set(0, 0.36, -0.03); skull.scale.set(0.95, 1.05, 1.05); skull.renderOrder = 3; J.head.add(skull); J.head.userData.skull = skull;
    bone(J.head, [-0.15, 0.08, 0.02], [0, 0.0, 0.17], 0.01, 0.14); bone(J.head, [0.15, 0.08, 0.02], [0, 0.0, 0.17], 0.01, 0.14);
    // vessels across scalp and face
    J.head.userData.vess0 = J.head.children.length;
    branchNet(J.head, BODY.head, { starts: [[0.1, Math.PI * 0.5, 1, 0.5], [0.1, Math.PI * 0.5, 1, -0.5], [0.15, 0.4, 1, 0.3], [0.15, Math.PI - 0.4, 1, -0.3], [0.5, Math.PI * 0.5, 1, 0.6], [0.5, Math.PI * 0.5, 1, -0.6]], life: 9, depth: 2, op: 0.13, seed: 11, t0: 0.05, t1: 0.95, step: 0.04 });
    J.head.userData.vess1 = J.head.children.length;
  }
  // deltoid and trapezius volume so the shoulder line reads as a human one
  blob(J.chest, 0.19, 0.63, 0.5, 0, 1, 0.95, 1, softMat); blob(J.chest, 0.19, -0.63, 0.5, 0, 1, 0.95, 1, softMat);
  // pectorals
  // faint inner skeleton: ribs, spine, clavicles
  for (let i = 0; i < 6; i++) { const rb = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.006, 6, 40), addMat(COL.hi, 0.2)); rb.rotation.x = Math.PI / 2; rb.position.y = 0.04 + i * 0.09; rb.scale.set(1.15 + 0.03 * i, 0.8, 1); J.chest.add(rb); }
  J.chest.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, -0.8, -0.1), V(0, -0.2, -0.12), V(0, 0.6, -0.1)]), lineMat(COL.hi, 0.22)));
  for (const s of [-1, 1]) J.chest.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, 0.5, 0.16), V(s * 0.3, 0.55, 0.12), V(s * 0.56, 0.54, 0)]), lineMat(COL.hi, 0.3)));

  // ---- pass 4: skeleton under the skin, collarbones, branching vessels ----
  { const sp = []; for (let i = 0; i < 14; i++) { const v = new THREE.Mesh(new THREE.SphereGeometry(0.03 + 0.004 * Math.min(i, 8), 8, 6), boneMat(0.1)); v.position.set(0, -0.78 + i * 0.1 + (i > 7 ? 0.0 : 0), -0.11 - (i > 8 ? 0.0 : 0.0)); v.renderOrder = 3; J.chest.add(v); }
    const pel = new THREE.Mesh(new THREE.TorusGeometry(0.28, 0.02, 6, 28), boneMat(0.08)); pel.rotation.x = Math.PI / 2; pel.scale.set(1.2, 0.7, 1); pel.position.set(0, -0.05, -0.02); pel.renderOrder = 3; J.hips.add(pel);
    for (const sx of [-1, 1]) { bone(J.chest, [sx * 0.05, 0.5, 0.17], [sx * 0.3, 0.55, 0.13], 0.014, 0.28); bone(J.chest, [sx * 0.3, 0.55, 0.13], [sx * 0.58, 0.52, 0.0], 0.014, 0.28); }
    bone(J.chest, [0, 0.5, 0.2], [0, 0.0, 0.25], 0.018, 0.2);                                  // sternum
    branchNet(J.chest, BODY.chest, { starts: [[0.42, Math.PI * 0.5, 1, 0.9], [0.42, Math.PI * 0.5, 1, -0.9], [0.42, Math.PI * 0.5, 0.2, 1], [0.42, Math.PI * 0.5, 0.2, -1], [0.42, Math.PI * 0.5, -1, 0.9], [0.42, Math.PI * 0.5, -1, -0.9], [0.42, Math.PI * 0.5, 1.2, 0], [0.42, Math.PI * 0.5, -1.2, 0]], life: 14, depth: 3, op: 0.2, seed: 5, t0: 0.02, t1: 0.98, step: 0.04 });
    branchNet(J.chest, BODY.chest, { starts: [[0.5, Math.PI * 1.5, 1, 0.9], [0.5, Math.PI * 1.5, -1, -0.9], [0.5, Math.PI * 1.5, 0.3, 1]], life: 12, op: 0.1, seed: 6 });
    branchNet(J.spine, BODY.waist, { starts: [[0.5, Math.PI * 0.5, -1, 0.7], [0.5, Math.PI * 0.5, -1, -0.7], [0.5, Math.PI * 0.5, -1.2, 0]], life: 12, op: 0.16, seed: 8 });
    branchNet(J.hips, BODY.pelvis, { starts: [[0.7, Math.PI * 0.5, -1, 0.7], [0.7, Math.PI * 0.5, -1, -0.7]], life: 10, op: 0.14, seed: 9 }); }
  for (const [side, sx] of [['N', -1], ['P', 1]]) {
    joint(J.chest, 'arm' + side, sx * 0.62, 0.55, 0); body(J['arm' + side], 'uarm', { lines: 5, twist: 1.2, artery: Math.PI * (sx < 0 ? 0.1 : 0.9) });
    joint(J['arm' + side], 'elb' + side, 0, -0.75, 0); blob(J['elb' + side], 0.1, 0, 0, 0, 1, 1, 1, softMat); body(J['elb' + side], 'farm', { lines: 4, twist: 1.2, artery: Math.PI * 0.5 });
    const hd = joint(J['elb' + side], 'hand' + side, 0, -0.74, 0); body(hd, 'palm', { shell: false, rings: 14, lines: 0 }); hd.rotation.x = -0.9; hd.scale.setScalar(1.12);
    // five separate tapered fingers, slightly curled, palms open
    const finger = (x, len, rad, curl, spread, thumb = false) => {
      const f0 = new THREE.Group(); f0.position.set(x, thumb ? -0.08 : -0.27, thumb ? 0.025 : 0); f0.rotation.z = spread; f0.rotation.x = curl * 0.4; hd.add(f0);
      let par = f0, r = rad; const segN = thumb ? 2 : 3;
      for (let k = 0; k < segN; k++) {
        const l = len * (k === 0 ? 0.45 : k === 1 ? 0.3 : 0.25) * (thumb ? 1.25 : 1); const cyl = new THREE.Mesh(constA(new THREE.CylinderGeometry(r, r * 0.86, l, 8)), mat); cyl.position.y = -l / 2; par.add(cyl);
        if (k === segN - 1) blob(par, r * 0.62, 0, -l * 0.55, -r * 0.92, 1, 1.5, 0.3, softMat); // fingernail
        const nx = new THREE.Group(); nx.position.y = -l; nx.rotation.x = curl * (0.5 + 0.35 * k); par.add(nx); blob(nx, r * 0.9, 0, 0, 0, 1, 1, 1); par = nx; r *= 0.86;
      }
    };
    const fo = [[-0.06, 0.2, 0.017, 0.35, -0.08], [-0.02, 0.23, 0.0175, 0.35, -0.02], [0.02, 0.215, 0.017, 0.35, 0.03], [0.06, 0.17, 0.015, 0.4, 0.08]];
    for (const [x, l, r, c, sp] of fo) finger(x * (sx < 0 ? -1 : 1), l, r, c, sp);
    // ---- pass 4: limbs: bones, tendons, branching vessels, knuckles, nails ----
    bone(J['arm' + side], [0, 0.1, 0], [0, -0.74, 0], 0.024, 0.15); bone(J['elb' + side], [0.012, 0.0, 0], [0.012, -0.72, 0], 0.016, 0.14); bone(J['elb' + side], [-0.02, 0.0, 0.01], [-0.02, -0.72, 0.01], 0.012, 0.12);
    branchNet(J['arm' + side], BODY.uarm, { starts: [[0.1, Math.PI * 0.5, 1, 0.5], [0.1, Math.PI * 1.5, 1, -0.5], [0.1, 0, 1, 0.3]], life: 12, op: 0.2, seed: 20 + sx });
    branchNet(J['elb' + side], BODY.farm, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4], [0.05, Math.PI, 1, 0.3]], life: 11, op: 0.2, seed: 30 + sx });
    for (const dth of [-0.35, 0, 0.35]) { J['elb' + side].add(new THREE.Line(surfaceLine(BODY.farm, Math.PI * 0.5 + dth, 0, 1.035, 0.4, 1, 24), lineMat('#e8ecff', 0.45))); hd.add(new THREE.Line(surfaceLine(BODY.palm, Math.PI * 0.5 + dth * 0.8, 0, 1.05, 0, 0.9, 12), lineMat('#e8ecff', 0.4))); }
    for (const [x] of fo) blob(hd, 0.02, x * (sx < 0 ? -1 : 1), -0.268, -0.018, 1.1, 0.9, 0.9, softMat);   // knuckles
    blob(hd, 0.045, -sx * 0.045, -0.1, 0.03, 1, 1.5, 0.6, softMat);                                   // thenar pad
    const th = new THREE.Group(); th.position.set(-sx * 0.075, -0.1, 0.03); th.rotation.z = sx * 0.3; th.rotation.x = 0.15; hd.add(th); const tcyl = new THREE.Mesh(constA(new THREE.CylinderGeometry(0.022, 0.017, 0.15, 8)), mat); tcyl.position.y = -0.075; th.add(tcyl);
    const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hi), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    g.scale.set(0.9, 0.9, 1); J['hand' + side].add(g); J['glow' + side] = g;
    // legs: translucent, they strengthen only while the figure walks
    joint(J.hips, 'leg' + side, sx * 0.2, -0.05, 0); body(J['leg' + side], 'thigh', { leg: true, shell: false, lines: 5, twist: 1.0, op: 0.4, artery: Math.PI * 0.5 });
    joint(J['leg' + side], 'kne' + side, 0, -1.1, 0); body(J['kne' + side], 'calf', { leg: true, shell: false, lines: 4, twist: 1.0, op: 0.4 });
    joint(J['kne' + side], 'foot' + side, 0, -1.0, 0);
    blob(J['foot' + side], 0.075, 0, -0.04, -0.03, 1, 1, 1.2, legMat); blob(J['foot' + side], 0.075, 0, -0.07, 0.12, 1, 0.65, 2.6, legMat); blob(J['foot' + side], 0.07, 0, -0.08, 0.28, 1.1, 0.5, 1, legMat);
    // ---- pass 4: legs: bones, kneecap, ankles, toes, vessels ----
    bone(J['leg' + side], [0, 0.05, 0], [0, -1.1, 0], 0.03, 0.12); bone(J['kne' + side], [0, 0.0, 0.01], [0, -1.0, 0.01], 0.022, 0.11);
    blob(J['kne' + side], 0.07, 0, 0.02, 0.11, 1, 1.1, 0.55, legMat);                                  // kneecap
    for (const m of [-1, 1]) blob(J['foot' + side], 0.032, m * 0.058, 0.0, 0.0, 1, 1.1, 1, legMat);   // ankle bones
    for (let k = -2; k <= 2; k++) blob(J['foot' + side], 0.019 - Math.abs(k) * 0.0015, k * 0.034, -0.085, 0.37 - Math.abs(k) * 0.012, 1, 0.8, 1.2, legMat); // toes
    branchNet(J['leg' + side], BODY.thigh, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4]], life: 14, op: 0.2, seed: 40 + sx, leg: true });
    branchNet(J['kne' + side], BODY.calf, { starts: [[0.05, Math.PI * 0.5, 1, 0.4], [0.05, Math.PI * 1.5, 1, -0.4]], life: 13, op: 0.2, seed: 50 + sx, leg: true });
  }
  // column of light the body dissolves into, and wisps
  const colMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color(COL.hue) }, uK: { value: 1 } },
    vertexShader: 'varying float vH; void main(){ vH=(position.y+1.2)/2.4; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; uniform float uK; varying float vH; void main(){ float a=(0.1+0.55*pow(1.-vH,1.5))*uK; gl_FragColor=vec4(mix(uC,vec3(1.),0.35*(1.-vH))*a*1.6,a); }' });
  const column = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.75, 2.4, 40, 1, true), colMat); column.position.y = 1.2; char.add(column); char.userData.column = colMat; char.userData.columnMesh = column;
  const wisps = new THREE.Group();
  for (let k = 0; k < 14; k++) { const pts = []; const ph = (k / 14) * Math.PI * 2; for (let i = 0; i <= 30; i++) { const t = i / 30; const rr = 0.18 + 0.5 * (1 - t) + 0.08 * Math.sin(t * 9 + k); pts.push(V(Math.cos(ph + t * 4) * rr, 0.05 + t * 2.15, Math.sin(ph + t * 4) * rr)); } wisps.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 2 ? COL.hi : '#dfe6ff', 0.28))); }
  char.add(wisps); char.userData.wisps = wisps;
  // heart core and glow at the sternum
  const core = new THREE.Mesh(new THREE.SphereGeometry(0.1, 24, 16), new THREE.MeshBasicMaterial({ color: '#d7dcff' }));
  core.position.set(0, 0.28, 0.22); J.chest.add(core); char.userData.core = core;
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hue), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.9 }));
  glow.scale.set(1.15, 1.15, 1); glow.position.copy(core.position).add(V(0, 0, 0.12));
  for (const [rr, op, tx] of [[0.2, 0.55, 0.5], [0.3, 0.34, -0.4], [0.42, 0.2, 0.9]]) { const cr2 = new THREE.Mesh(new THREE.TorusGeometry(rr, 0.006, 6, 60), addMat('#c9bdff', op)); cr2.position.copy(core.position).add(V(0, 0, 0.1)); cr2.rotation.set(tx, 0.4, tx * 0.7); J.chest.add(cr2); char.userData.swirl = (char.userData.swirl || []).concat(cr2); } J.chest.add(glow); char.userData.glow = glow;
  // flow lines around the whole figure, orbit rings at chest and hip height
  const lines = new THREE.Group();
  for (let k = 0; k < 10; k++) { const pts = []; const phase = (k / 10) * Math.PI * 2; const turns = 1.4 + (k % 5) * 0.3; for (let i = 0; i <= 90; i++) { const t = i / 90; const y = 0.2 + t * 4.0; const b = 0.5 + 0.2 * Math.sin(t * Math.PI) + 0.1 * Math.sin(t * 9 + k); const a = phase + t * Math.PI * 2 * turns; pts.push(V(Math.cos(a) * b * 1.25, y, Math.sin(a) * b * 0.8)); } lines.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 3 ? COL.hue : COL.hi, 0.1))); }
  char.add(lines); char.userData.lines = lines;
  const halo = new THREE.Mesh(new THREE.TorusGeometry(0.82, 0.014, 8, 120), addMat(COL.hi, 0.7)); halo.position.set(0, 4.3, -0.3); char.add(halo); char.userData.halo = halo;
  for (const [r, op] of [[1.1, 0.35], [1.45, 0.2]]) { const h2 = new THREE.Mesh(new THREE.TorusGeometry(r, 0.01, 8, 120), addMat(COL.hi, op)); h2.position.set(0, 4.3, -0.35); char.add(h2); (char.userData.halos = char.userData.halos || []).push(h2); }
  // particles drifting off the figure
  const NP = 240; const pp = new Float32Array(NP * 3); char.userData.pseed = [];
  for (let i = 0; i < NP; i++) { const a = Math.random() * 6.283, r = 0.3 + Math.random() * 0.9; pp[i * 3] = Math.cos(a) * r; pp[i * 3 + 1] = Math.random() * 4.6; pp[i * 3 + 2] = Math.sin(a) * r * 0.7; char.userData.pseed.push(0.15 + Math.random() * 0.4); }
  const motes = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(pp, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.09, map: glowTexture('#ffffff', '#9aa8ff', 64), transparent: true, opacity: 0.8, blending: THREE.AdditiveBlending, depthWrite: false })); char.add(motes); char.userData.motes = motes;
  for (let i = 0; i < 2; i++) {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(), V(0, 1, 0)]), lineMat(COL.hi, 0.9)); l.visible = false; l.frustumCulled = false; world.add(l); beams.push(l);
  }
  world.add(char);
}

/* ============================================================
   PASS 5: the presence is a SHAPE-SHIFTER. Four cosmetic forms share one rig interface: a cartoon woman (Michelle),
   a cartoon man (Cesium Man), a neutral mannequin (X Bot) and the procedural light being. Each GLB form is shaded as a
   translucent glass-skin hologram. Changing form never changes permissions, data or what the assistant can do.
   ============================================================ */
const FORM_ORDER = ['woman', 'man', 'mannequin', 'light'];
const FORM_PAL = { woman: ['#e9b24c', '#8f9494', '#c4552d', '#2a1a14', '#5aa0cf', '#f2e9d8'], man: ['#d9e0ee', '#5b78a8', '#e8c9a3', '#33364a', '#9cb0d6'], mannequin: ['#f4a8a2', '#d17f78', '#ffd6d2', '#b3625b'], light: ['#c0c9ff', '#7c8cff', '#ffffff', '#9aa8ff'] };
const palOf = (id) => (S.look === 'real' ? FORM_PAL[id] : FORM_PAL.light).map((c) => new THREE.Color(c));
const dressingOn = () => S.look === 'hologram' || curForm === 'light';
/* The model's own PBR material, kept as built. Patched only to honour the clothing/hair mask and the transform's cut planes. */
function patchStd(m, fu) {
  const an = renderer.capabilities.getMaxAnisotropy(); for (const k of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap']) if (m[k]) m[k].anisotropy = an;
  m.envMapIntensity = 1.0;
  m.onBeforeCompile = (sh) => { sh.uniforms.uCutLo = fu.uCutLo; sh.uniforms.uCutHi = fu.uCutHi;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float aA; varying float vAm; varying float vWy;').replace('#include <skinning_vertex>', '#include <skinning_vertex>\nvAm=aA; vWy=(modelMatrix*vec4(transformed,1.0)).y;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uCutLo; uniform float uCutHi; varying float vAm; varying float vWy;').replace('void main() {', 'void main() {\n if (vAm < 0.5 || vWy < uCutLo || vWy > uCutHi) discard;').replace('#include <dithering_fragment>', '#include <dithering_fragment>\n float e = max((1.-smoothstep(0.,0.16,abs(vWy-uCutLo)))*step(-90.,uCutLo),(1.-smoothstep(0.,0.16,abs(vWy-uCutHi)))*step(uCutHi,90.)); gl_FragColor.rgb += vec3(0.8,0.9,1.)*e*1.6;'); };
  m.customProgramCacheKey = () => 'real-fu'; m.needsUpdate = true; return m;
}
function applyLook() { // swap cached materials live, no reload
  const real = S.look === 'real';
  for (const F of Object.values(forms)) for (const o of F.surf) { o.material = real ? o.userData.orig : o.userData.holo; o.userData.twin.visible = !real; o.castShadow = real; }
  const d = dressingOn(); const u = char.userData; if (u.columnMesh) { u.columnMesh.visible = d; u.lines.visible = d; u.halo.visible = d; (u.halos || []).forEach((h) => { h.visible = d; }); if (rigCore) rigCore.visible = d; }
  for (const b of document.querySelectorAll('#segLook button')) b.setAttribute('aria-pressed', String(b.dataset.v === S.look));
}
/* Lighting for the dark chamber: a cool key, violet and warm rims from behind, a soft fill, and a procedural environment map (no external HDR). */
let lightRig = null;
function buildLighting() {
  const pm = new THREE.PMREMGenerator(renderer); const es = new THREE.Scene();
  es.add(new THREE.Mesh(new THREE.SphereGeometry(30, 32, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, vertexShader: 'varying vec3 vP; void main(){ vP=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }', fragmentShader: 'varying vec3 vP; void main(){ float h=normalize(vP).y; vec3 hor=vec3(0.035,0.038,0.05); vec3 c=h>0.?mix(hor,vec3(0.11,0.12,0.16),pow(h,0.7)):mix(hor,vec3(0.012,0.012,0.016),pow(-h,0.6)); gl_FragColor=vec4(c,1.); }' })));
  const box = (w, h, col, k, x, y, z) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(col).multiplyScalar(k), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); es.add(m); };
  box(9, 6, '#bcd0ff', 7, -10, 9, 12); box(3, 12, '#8a6bff', 9, -12, 5, -10); box(3, 12, '#ff9a6a', 6, 12, 5, -10); box(14, 2, '#ffffff', 3.5, 0, 16, 2); box(6, 4, '#7c8cff', 3, 11, 3, 10);
  scene.environment = pm.fromScene(es, 0.03).texture; scene.environmentIntensity = 1.2; pm.dispose();
  lightRig = new THREE.Group(); world.add(lightRig);
  const key = new THREE.DirectionalLight(0xbfd0ff, 2.4); key.position.set(-3.5, 7.5, 7); key.target.position.set(0, 2, 0); key.castShadow = true; S.key = key; key.shadow.mapSize.set(1024, 1024); Object.assign(key.shadow.camera, { left: -4, right: 4, top: 6, bottom: -2, near: 1, far: 22 }); key.shadow.bias = -0.0005; key.shadow.radius = 5; lightRig.add(key, key.target);
  const rim = (col, k, x) => { const l = new THREE.SpotLight(col, k, 26, 0.7, 0.7, 1.4); l.position.set(x, 6, -6); l.target.position.set(0, 2.6, 0); lightRig.add(l, l.target); };
  rim(0x8f8cd8, 200, -4.8); rim(0xc8b8b0, 120, 4.8);
  lightRig.add(new THREE.HemisphereLight(0x6a7ab8, 0x07080f, 0.9));
  const sc = new THREE.Mesh(new THREE.CircleGeometry(7, 48), new THREE.ShadowMaterial({ opacity: 0.6 })); sc.rotation.x = -Math.PI / 2; sc.position.y = 0.06; sc.receiveShadow = true; lightRig.add(sc);
}
const FORMS = {
  woman: { label: 'Cartoon woman', target: 4.3 },
  man: { label: 'Cartoon man', target: 4.4 },
  mannequin: { label: 'Neutral mannequin', target: 4.45 },
  light: { label: 'Light being', target: 0 },
};
const forms = {}; const formLoad = {}; let curForm = 'light'; let rigCore = null; const PROC = {};
const G_FIT = {};
const GLB_V = 'attribute float aA; varying vec3 vN; varying vec3 vV; varying vec3 vW; varying vec3 vP; varying float vA;\n#include <common>\n#include <skinning_pars_vertex>\nvoid main(){\n#include <skinbase_vertex>\n#include <beginnormal_vertex>\n#include <skinnormal_vertex>\n#include <defaultnormal_vertex>\n#include <begin_vertex>\n#include <skinning_vertex>\nvA=aA; vN=normalize(transformedNormal); vec4 mv=modelViewMatrix*vec4(transformed,1.); vV=-mv.xyz; vW=(modelMatrix*vec4(transformed,1.)).xyz; vP=position*2.4; gl_Position=projectionMatrix*mv; }';
const DARK_F = 'uniform float uLow; uniform float uCutLo; uniform float uCutHi; varying float vA; varying vec3 vW; void main(){ float lg=mix(1.,smoothstep(0.1,2.1,vW.y),uLow); if(vA*lg<0.5||vW.y<uCutLo||vW.y>uCutHi) discard; gl_FragColor=vec4(0.028,0.04,0.13,1.); }';
function b64ToBuf(b64) { const bin = atob(b64); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u.buffer; }
const _p = V(), _p2 = V(), _cq = new THREE.Quaternion(), _qa = new THREE.Quaternion(), _qb = new THREE.Quaternion(), _qc = new THREE.Quaternion(), _q1 = new THREE.Quaternion();
function aimBone(bone, child, target, wgt) {
  bone.updateWorldMatrix(true, true);
  bone.getWorldPosition(_p); child.getWorldPosition(_p2);
  const d1 = _p2.sub(_p).normalize(); const d2 = _b.copy(target).sub(_p).normalize();
  _q1.setFromUnitVectors(d1, d2);
  bone.getWorldQuaternion(_qa).premultiply(_q1);
  bone.parent.getWorldQuaternion(_qb).invert(); _qb.multiply(_qa);
  bone.quaternion.slerp(_qb, wgt);
}
function rotWorld(bone, pitch, yaw) {
  _e.set(pitch, yaw, 0, 'YXZ'); _qa.setFromEuler(_e); _qc.copy(_cq).invert(); _qa.premultiply(_cq).multiply(_qc);
  bone.updateWorldMatrix(true, false); bone.getWorldQuaternion(_qb).premultiply(_qa);
  bone.parent.getWorldQuaternion(_qc).invert(); bone.quaternion.copy(_qc.multiply(_qb));
}
const restDir = (s, x, y, z) => V(s === 'N' ? -x : x, y, z).applyQuaternion(_cq).normalize();
const makeFU = () => ({ uTime: figUniforms.uTime, uA: figUniforms.uA, uB: figUniforms.uB, uCore: figUniforms.uCore, uLow: figUniforms.uLow, uLegMin: figUniforms.uLegMin, uAmp: { value: 1 }, uCutLo: { value: -99 }, uCutHi: { value: 99 } });
const RIGS = {
  mixamo: (root) => { const bn = (n) => root.getObjectByName('mixamorig' + n) || root.getObjectByName('mixamorig:' + n); return { hips: bn('Hips'), chest: bn('Spine2'), neck: bn('Neck'), head: bn('Head'), armN: bn('RightArm'), foreN: bn('RightForeArm'), handN: bn('RightHand'), armP: bn('LeftArm'), foreP: bn('LeftForeArm'), handP: bn('LeftHand') }; },
  cesium: (root) => { const g = (n) => root.getObjectByName(n); return { hips: g('Skeleton_torso_joint_1'), chest: g('torso_joint_3'), neck: g('Skeleton_neck_joint_1'), head: g('Skeleton_neck_joint_2'), armN: g('Skeleton_arm_joint_R'), foreN: g('Skeleton_arm_joint_R__2_'), handN: g('Skeleton_arm_joint_R__3_'), armP: g('Skeleton_arm_joint_L__4_'), foreP: g('Skeleton_arm_joint_L__3_'), handP: g('Skeleton_arm_joint_L__2_') }; },
};
let mixamoClips = null, mixamoSrcRoot = null;
/* Retarget a clip between two Mixamo skeletons whose bone axes and parent frames differ: convert each bone's animation delta
   from the source rest frame into the destination rest frame, rotations only (bone offsets are never copied). */
function retargetClip(src, dstRoot) {
  mixamoSrcRoot.updateMatrixWorld(true); dstRoot.updateMatrixWorld(true);
  const out = src.clone(); out.tracks = []; const wq = (o) => o.getWorldQuaternion(new THREE.Quaternion());
  for (const t of src.tracks) {
    const m = /^(.*)\.quaternion$/.exec(t.name); if (!m) continue;
    const sb = mixamoSrcRoot.getObjectByName(m[1]), db = dstRoot.getObjectByName(m[1]); if (!sb || !db || !sb.parent || !db.parent) continue;
    const M = wq(db.parent).invert().multiply(wq(sb.parent)), Mi = M.clone().invert(); const rs = sb.quaternion.clone().invert(), rd = db.quaternion.clone();
    const v = t.values.slice(); const q = new THREE.Quaternion();
    for (let i = 0; i < v.length; i += 4) { q.fromArray(v, i).multiply(rs); q.premultiply(M).multiply(Mi); q.multiply(rd); q.toArray(v, i); }
    out.tracks.push(new THREE.QuaternionKeyframeTrack(t.name, t.times, v));
  }
  return out;
} // Mixamo skeletons share bone names, so X Bot's idle and walk clips drive Michelle too
async function loadForm(id, b64, { rig, target, coreOff, clips, cls, yaw0 = 0, lookNeck = false }) {
  const gltf = await new GLTFLoader().parseAsync(b64ToBuf(b64), ''); const root = gltf.scene; const fu = makeFU();
  const holo = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: fu, vertexShader: GLB_V, fragmentShader: SKIN_F });
  const dark = new THREE.ShaderMaterial({ uniforms: { uLow: fu.uLow, uCutLo: fu.uCutLo, uCutHi: fu.uCutHi }, vertexShader: GLB_V, fragmentShader: DARK_F, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 });
  const surf = [];
  root.traverse((o) => {
    if (!o.isSkinnedMesh) return; o.frustumCulled = false;
    if (/joints/i.test(o.name)) { o.visible = false; return; }  // X Bot's ball joints are hidden: the surface alone reads as a smooth body
    o.geometry.setAttribute('aA', new THREE.Float32BufferAttribute(new Float32Array(o.geometry.attributes.position.count).fill(1), 1));
    const d = new THREE.SkinnedMesh(o.geometry, dark); d.bind(o.skeleton, o.bindMatrix); d.frustumCulled = false; d.renderOrder = 1; o.renderOrder = 2; o.userData.orig = patchStd(o.material, fu); o.userData.holo = holo; o.userData.twin = d; o.castShadow = true; o.material = S.look === 'real' ? o.userData.orig : holo; d.visible = S.look !== 'real'; o.parent.add(d); surf.push(o);
  });
  const B = RIGS[rig](root); for (const k of Object.keys(B)) if (!B[k]) throw new Error(id + ': missing bone ' + k);
  root.rotation.y = yaw0; char.add(root); root.visible = true; root.scale.setScalar(1); char.updateMatrixWorld(true);
  const bx = new THREE.Box3().setFromObject(root); const S0 = target / (bx.max.y - bx.min.y); root.scale.setScalar(S0); char.updateMatrixWorld(true);
  const bx2 = new THREE.Box3().setFromObject(root); root.position.y -= bx2.min.y - 0.03; char.updateMatrixWorld(true);
  const mixer = new THREE.AnimationMixer(root); let idleC, walkC;
  if (clips === 'mixamo') { idleC = retargetClip(mixamoClips.find((x) => x.name === 'idle'), root); walkC = retargetClip(mixamoClips.find((x) => x.name === 'walk'), root); }
  else if (clips === 'own') { idleC = gltf.animations.find((a) => a.name === 'idle'); walkC = gltf.animations.find((a) => a.name === 'walk'); }
  else { walkC = gltf.animations[0]; idleC = walkC.clone(); }
  if (clips === 'mixamo') { const tp = gltf.animations.find((x) => x.name === 'TPose'); if (tp) { const bc = tp.clone(); bc.tracks = bc.tracks.filter((t) => !/\.quaternion$/.test(t.name)); mixer.clipAction(bc).play(); } } /* her own TPose supplies bone offsets, Xbot supplies rotations */
  const idleA = mixer.clipAction(idleC).play(), walkA = mixer.clipAction(walkC).play();
  if (clips === 'cesium') { idleA.paused = true; idleA.time = 0.35; }
  idleA.setEffectiveWeight(1); walkA.setEffectiveWeight(0.0001); mixer.update(0); char.updateMatrixWorld(true);
  const sp = {}; for (const [s, hb] of [['N', B.handN], ['P', B.handP]]) { const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hi), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 })); const bs = hb.getWorldScale(V()).x; g.scale.set(0.9 / bs, 0.9 / bs, 1); hb.add(g); sp[s] = g; }
  const F = { id, lookNeck, root, fu, B, mixer, idleA, walkA, aw: { N: 0, P: 0 }, yaw: 0, pitch: 0, S0, coreOff, surf, cls: cls || null, glowN: sp.N, glowP: sp.P, handN: B.handN, handP: B.handP };
  root.visible = false; forms[id] = F; if (cls) applyMask(F); return F;
}
function applyMask(F) { if (!F || !F.cls) return; const a = F.surf[0].geometry.attributes.aA; for (let i = 0; i < F.cls.length; i++) a.setX(i, (F.cls[i] === 1 && S.hideAcc) || (F.cls[i] === 2 && S.hideCloth) ? 0 : 1); a.needsUpdate = true; }
function initCoreRig() { // the sternum core, glow and swirl rings leave the procedural chest and follow whichever form is active
  const core = char.userData.core; rigCore = new THREE.Group(); char.add(rigCore);
  for (const o of [core, char.userData.glow, ...(char.userData.swirl || [])]) { const off = o === core ? V() : o === char.userData.glow ? V(0, 0, 0.12) : V(0, 0, 0.1); rigCore.add(o); o.position.copy(off); }
  PROC.handN = J.handN; PROC.handP = J.handP; PROC.glowN = J.glowN; PROC.glowP = J.glowP;
}
function placeCore() {
  if (lightRig) { char.getWorldPosition(_p); lightRig.position.copy(_p); }
  if (!rigCore) return;
  if (C.glb) { C.glb.B.chest.getWorldPosition(_p); char.getWorldQuaternion(_cq); _p.add(V(0, C.glb.coreOff[0], C.glb.coreOff[1]).applyQuaternion(_cq)); rigCore.position.copy(char.worldToLocal(_p)); }
  else { rigCore.position.copy(char.worldToLocal(J.chest.localToWorld(V(0, 0.28, 0.22)))); }
}
function bindForm(id) { // point the rig, hands and core at a form
  curForm = id; S.form = id; const F = id === 'light' ? null : forms[id]; C.glb = F;
  J.handN = F ? F.handN : PROC.handN; J.handP = F ? F.handP : PROC.handP; J.glowN = F ? F.glowN : PROC.glowN; J.glowP = F ? F.glowP : PROC.glowP;
  const nm = FORMS[id].label; $('#formChip').textContent = 'AI presence form: ' + nm + ' · cosmetic only';
  for (const b of document.querySelectorAll('#segForm button')) b.setAttribute('aria-pressed', String(b.dataset.v === id));
  $('#formNote').textContent = id === 'woman' ? '' : 'Hair and clothing toggles apply to the cartoon woman only.';
  for (const b of document.querySelectorAll('#segAcc button, #segCloth button')) b.disabled = id !== 'woman';
  applyLook();
}
function showForm(id) { // instant swap
  for (const k of Object.keys(forms)) forms[k].root.visible = k === id; J.hips.visible = id === 'light';
  figUniforms.uCutLo.value = -99; figUniforms.uCutHi.value = 99; for (const k of Object.keys(forms)) { forms[k].fu.uCutLo.value = -99; forms[k].fu.uCutHi.value = 99; }
  bindForm(id);
}
async function ensureForm(id) { if (id === 'light') return; if (!formLoad[id]) formLoad[id] = loadFormById(id); await formLoad[id]; }
async function loadFormById(id) {
  if (!mixamoClips) { const xg = await new GLTFLoader().parseAsync(b64ToBuf(getB64('xbot')), ''); mixamoClips = xg.animations; mixamoSrcRoot = xg.scene; }
  if (id === 'mannequin') return loadForm('mannequin', getB64('xbot'), { rig: 'mixamo', target: FORMS.mannequin.target, coreOff: [0.06, 0.34], clips: 'own' });
  if (id === 'woman') { const cb = atob(getB64('michcls')); const cls = new Uint8Array(cb.length); for (let i = 0; i < cb.length; i++) cls[i] = cb.charCodeAt(i); return loadForm('woman', getB64('mich'), { rig: 'mixamo', target: FORMS.woman.target, coreOff: [0.06, 0.3], clips: 'mixamo', cls }); }
  if (id === 'man') return loadForm('man', getB64('ces'), { rig: 'cesium', target: FORMS.man.target, coreOff: [0.0, 0.3], clips: 'cesium', lookNeck: true });
}
async function attachGLB() { initCoreRig(); setProgress(35, 'Loading the cartoon woman...'); if (window.__DELAY_GLB) await new Promise((r) => setTimeout(r, window.__DELAY_GLB)); await new Promise((r) => setTimeout(r, 0)); await ensureForm('woman'); showForm('woman'); setProgress(75, 'Preparing the first frame...'); }
function loadOtherForms() { const go = async () => { for (const id of ['man', 'mannequin']) { try { await ensureForm(id); } catch (e) { errors.push('form ' + id + ': ' + String((e && e.message) || e)); } await new Promise((r) => setTimeout(r, 50)); } }; if (PL.live) go(); else PL.afterLive = go; }
function animateGLB(dt, t, w, k, reduced) {
  const G = C.glb, B = G.B;
  G.idleA.setEffectiveWeight(Math.max(0.0001, 1 - w)); G.walkA.setEffectiveWeight(Math.max(0.0001, w));
  if (reduced) { G.idleA.time = 0.5; G.walkA.time = 0.3; G.mixer.update(0); }
  else { G.walkA.timeScale = C.mover ? clamp(C.mover.speed / 3.2, 0.7, 2.2) : 1; G.mixer.update(dt); }
  char.updateMatrixWorld(true); char.getWorldQuaternion(_cq);
  for (const s of ['N', 'P']) {
    const aim = C.aim[s]; const tw = aim ? 1 : (1 - w) * 0.92;
    G.aw[s] = reduced ? tw : G.aw[s] + (tw - G.aw[s]) * k; if (G.aw[s] < 0.02) continue;
    const arm = B['arm' + s], fore = B['fore' + s], hand = B['hand' + s];
    let tA, tF;
    if (aim) { tA = aim; } else { arm.getWorldPosition(_p); tA = _p.clone().add(restDir(s, 0.72, -0.62, 0.28).multiplyScalar(5)); }
    aimBone(arm, fore, tA, G.aw[s]);
    if (aim) tF = aim; else { fore.getWorldPosition(_p); tF = _p.clone().add(restDir(s, 0.5, -0.3, 0.8).multiplyScalar(5)); }
    aimBone(fore, hand, tF, G.aw[s]);
  }
  let yaw = 0, pitch = 0;
  if (C.look) { B.head.getWorldPosition(_p); const lp = char.worldToLocal(_b.copy(C.look)); lp.sub(char.worldToLocal(_p2.copy(_p))); yaw = clamp(Math.atan2(lp.x, lp.z), -1, 1); pitch = clamp(-Math.atan2(lp.y, Math.hypot(lp.x, lp.z)), -0.5, 0.45); }
  else if (S.motion === 'full') yaw = Math.sin(t * 0.4) * 0.06;
  if (C.nod > 0) { C.nod -= dt; pitch += Math.sin(t * 11) * 0.22; }
  if (C.shake > 0) { C.shake -= dt; yaw += Math.sin(t * 13) * 0.45; }
  if (reduced) { G.yaw = yaw; G.pitch = pitch; } else { G.yaw += (yaw - G.yaw) * k; G.pitch += (pitch - G.pitch) * k; }
  if (G.lookNeck) rotWorld(B.neck, G.pitch * 0.8, G.yaw * 0.8); else { rotWorld(B.neck, G.pitch * 0.4, G.yaw * 0.4); rotWorld(B.head, G.pitch * 0.6, G.yaw * 0.6); }
}
/* ---- the transformation: a scan-line dissolve upward into particles that re-assemble as the new form ---- */
const XFX = { pts: null, ring: null, seeds: null, active: false };
function buildXFX() {
  const N = 420; const pos = new Float32Array(N * 3); XFX.seeds = []; for (let i = 0; i < N; i++) { XFX.seeds.push({ a: Math.random() * 6.283, r: 0.15 + Math.random() * 0.55, y: Math.random() * 4.5, rise: 1.2 + Math.random() * 2.2, ty: 0.3 + Math.random() * 4.1, ta: Math.random() * 6.283, tr: Math.random() * 0.5 }); }
  XFX.pts = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(pos, 3)).setAttribute('color', new THREE.BufferAttribute(new Float32Array(N * 3), 3)), new THREE.PointsMaterial({ color: 0xffffff, vertexColors: true, size: 0.13, map: glowTexture('#ffffff', '#9aa8ff', 64), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false })); XFX.pts.frustumCulled = false; XFX.pts.visible = false; char.add(XFX.pts);
  XFX.ring = new THREE.Mesh(new THREE.TorusGeometry(0.85, 0.012, 8, 100), addMat('#dfe6ff', 0.9)); XFX.ring.rotation.x = Math.PI / 2; XFX.ring.visible = false; char.add(XFX.ring);
}
const smooth = (a, b, x) => { const u = clamp((x - a) / (b - a), 0, 1); return u * u * (3 - 2 * u); };
function xfxUpdate(k) {
  const pa = XFX.pts.geometry.attributes.position; const up = smooth(0, 0.6, k), asm = smooth(0.4, 1, k);
  for (let i = 0; i < XFX.seeds.length; i++) { const d = XFX.seeds[i]; const bx = Math.cos(d.a) * d.r, bz = Math.sin(d.a) * d.r * 0.7; const by = d.y + d.rise * up * 1.2; const tx = Math.cos(d.ta) * d.tr * 0.8, tz = Math.sin(d.ta) * d.tr * 0.5;
    pa.setXYZ(i, bx + (tx - bx) * asm, by + (d.ty - by) * asm, bz + (tz - bz) * asm); }
  { const ca = XFX.pts.geometry.attributes.color; const po = XFX.palOld || [new THREE.Color(COL.hi)], pn = XFX.palNew || po; for (let i = 0; i < XFX.seeds.length; i++) { const a = po[i % po.length], b = pn[(i * 7) % pn.length]; ca.setXYZ(i, a.r + (b.r - a.r) * asm, a.g + (b.g - a.g) * asm, a.b + (b.b - a.b) * asm); } ca.needsUpdate = true; }
  pa.needsUpdate = true; XFX.pts.material.opacity = 0.9 * Math.sin(Math.PI * clamp(k, 0, 1)) + 0.05;
}
function xfxBegin(id) {
  const fromId = curForm, oldF = fromId === 'light' ? null : forms[fromId], newF = id === 'light' ? null : forms[id];
  const ctx = { id, fromId, oldF, newF, cutOld: oldF ? oldF.fu : figUniforms, cutNew: newF ? newF.fu : figUniforms };
  if (!XFX.pts) buildXFX(); XFX.palOld = palOf(fromId); XFX.palNew = palOf(id);
  if (oldF) oldF.root.visible = true; else J.hips.visible = true; if (newF) newF.root.visible = true; else J.hips.visible = true;
  bindForm(id);                                                    // the rig re-binds to the new skeleton at once
  ctx.cutOld.uCutLo.value = -99; ctx.cutOld.uCutHi.value = 99; ctx.cutNew.uCutLo.value = -99; ctx.cutNew.uCutHi.value = 0.0; XFX.pts.visible = true; XFX.ring.visible = true; xfxUpdate(0); return ctx;
}
function xfxStep(ctx, k) { const front = 4.9 * smooth(0, 0.55, k), nf = 4.9 * smooth(0.4, 1, k); ctx.cutOld.uCutLo.value = front; ctx.cutNew.uCutHi.value = k < 0.4 ? 0.0 : nf; XFX.ring.position.y = k < 0.5 ? front : nf; XFX.ring.material.opacity = 0.9 * Math.sin(Math.PI * clamp(k, 0, 1)); xfxUpdate(k); }
function xfxEnd(ctx) {
  if (ctx.oldF) ctx.oldF.root.visible = false; else J.hips.visible = false; if (ctx.newF) ctx.newF.root.visible = true; else J.hips.visible = true;
  for (const u of [ctx.cutOld, ctx.cutNew, figUniforms]) { u.uCutLo.value = -99; u.uCutHi.value = 99; } XFX.pts.visible = false; XFX.ring.visible = false;
}
async function performTransform(id) {
  if (id === curForm) return; await ensureForm(id);
  if (S.motion === 'reduced') { showForm(id); return; }          // reduced motion: an instant swap, no particles
  const ctx = xfxBegin(id);
  await new Promise((res, rej) => { const h = reg(0, rej); tween(1.2, (k) => xfxStep(ctx, k), () => { pend.delete(h); res(); }); });
  xfxEnd(ctx);
}
async function xfxPreview(a, c, k) { showForm(a); await ensureForm(c); const ctx = xfxBegin(c); xfxStep(ctx, k); return ctx; } // test hook: freeze the effect at progress k

const down = V(0, -1, 0);
const _a = V(), _b = V(), _q = new THREE.Quaternion(), _e = new THREE.Euler();
function pickArm(p) { char.updateMatrixWorld(true); return char.worldToLocal(_a.copy(p)).x < 0 ? 'N' : 'P'; }
function pointAt(p, both = false) {
  if (both) { C.aim.N = p.clone(); C.aim.P = p.clone(); } else { const s = pickArm(p); C.aim[s] = p.clone(); C.aim[s === 'N' ? 'P' : 'N'] = null; }
  C.look = p.clone();
}
function openArms(spread = 1.5, h = 3.0, fwd = 1.5) { char.updateMatrixWorld(true); C.aim.N = char.localToWorld(V(-spread, h, fwd)); C.aim.P = char.localToWorld(V(spread, h, fwd)); }
function relax() { C.aim.N = C.aim.P = null; C.look = null; C.hand = 0; C.beam = null; }

function animateChar(dt, t) {
  const m = C.mover;
  if (m) {
    const dx = m.x - char.position.x, dz = m.z - char.position.z, dist = Math.hypot(dx, dz);
    if (dist < 0.08) { char.position.x = m.x; char.position.z = m.z; C.mover = null; C.walk = 0; m.res(); }
    else { const step = Math.min(dist, m.speed * dt); char.position.x += (dx / dist) * step; char.position.z += (dz / dist) * step; C.yawT = Math.atan2(dx, dz); C.walk = 1; C.phase += step * 2.5; }
  }
  const reduced = S.motion === 'reduced';
  char.rotation.y = reduced ? C.yawT : char.rotation.y + shortest(C.yawT - char.rotation.y) * Math.min(1, dt * (m ? 9 : 5));
  C.walkAmt += (C.walk - C.walkAmt) * Math.min(1, dt * 9);
  const w = reduced ? 0 : C.walkAmt, ph = C.phase;
  const k = Math.min(1, dt * 10);
  if (C.glb) animateGLB(dt, t, w, k, reduced); else {
  // legs
  J.legN.rotation.x = Math.sin(ph) * 0.7 * w; J.legP.rotation.x = -Math.sin(ph) * 0.7 * w;
  J.kneN.rotation.x = Math.max(0, -Math.sin(ph)) * 1.0 * w; J.kneP.rotation.x = Math.max(0, Math.sin(ph)) * 1.0 * w;
  J.hips.position.y = 2.3 + Math.abs(Math.sin(ph)) * 0.07 * w;
  J.spine.rotation.y = Math.sin(ph) * 0.08 * w;
  // arms
  char.updateMatrixWorld(true);
  for (const s of ['N', 'P']) {
    const arm = J['arm' + s], elb = J['elb' + s]; const aim = C.aim[s]; let tq;
    if (aim) {
      const lp = J.chest.worldToLocal(_b.copy(aim)).sub(arm.position).normalize();
      tq = _q.setFromUnitVectors(down, lp);
    } else {
      const swing = (s === 'N' ? 1 : -1) * Math.sin(ph) * 0.55 * w;
      const breath = S.motion === 'full' ? Math.sin(t * 1.3) * 0.015 : 0;
      tq = _q.setFromEuler(_e.set(swing, 0, (s === 'N' ? -1 : 1) * (0.55 + breath)));
    }
    if (reduced) arm.quaternion.copy(tq); else arm.quaternion.slerp(tq, k);
    const eb = aim ? -0.35 : -0.12 - 0.4 * w * (s === 'N' ? Math.max(0, Math.sin(ph)) : Math.max(0, -Math.sin(ph)));
    elb.rotation.x += (eb - elb.rotation.x) * k;
  }
  // head
  let yaw = 0, pitch = 0;
  if (C.look) { const v = J.neck.worldToLocal(_b.copy(C.look)); yaw = clamp(Math.atan2(v.x, v.z), -1.0, 1.0); pitch = clamp(-Math.atan2(v.y - 0.3, Math.hypot(v.x, v.z)), -0.5, 0.45); }
  else if (S.motion === 'full') yaw = Math.sin(t * 0.4) * 0.06;
  if (C.nod > 0) { C.nod -= dt; pitch += Math.sin(t * 11) * 0.22; }
  if (C.shake > 0) { C.shake -= dt; yaw += Math.sin(t * 13) * 0.45; }
  J.head.rotation.y += (yaw - J.head.rotation.y) * k; J.head.rotation.x += (pitch - J.head.rotation.x) * k;
  }
  // legs appear only while walking; standing still the body is a column of light
  figUniforms.uLow.value = 1 - w; const lw = 0.25 + 0.75 * w; legUniforms.uAmp.value = lw; for (const [ln, op] of legLines) ln.material.opacity = op * lw * 1.3;
  char.userData.column.uniforms.uK.value = 0.6 - 0.5 * w; char.userData.wisps.visible = w < 0.5 && dressingOn();
  // hand light, aura, beams
  for (const s of ['N', 'P']) J['glow' + s].material.opacity += ((C.hand * (C.aim[s] ? 1 : 0.5)) - J['glow' + s].material.opacity) * k;
  C.aura += ((C.auraT || 0) - C.aura) * Math.min(1, dt * 4);
  figUniforms.uA.value.set(COL.hue).lerp(new THREE.Color(COL.bad), C.aura * 0.8);
  figUniforms.uB.value.set(COL.hi).lerp(new THREE.Color(COL.bad), C.aura * 0.6);
  const on = !!C.beam && C.hand > 0.2;
  beams.forEach((b, i) => {
    b.visible = on; if (!on) return;
    const s = i ? 'P' : 'N'; J['hand' + s].getWorldPosition(_a); const arr = b.geometry.attributes.position;
    arr.setXYZ(0, _a.x, _a.y, _a.z); arr.setXYZ(1, C.beam.x, C.beam.y, C.beam.z); arr.needsUpdate = true;
  });
  { const ir = J.head.userData.irises; if (ir) { const bl = S.motion === 'full' && ((t + 1.3) % 4.6) < 0.13 ? 0.05 : 1; for (const m of ir) m.material.opacity = 0.9 * bl; } }
  placeCore(); char.userData.core.getWorldPosition(figUniforms.uCore.value);
  if (S.motion === 'full') { const pa = char.userData.motes.geometry.attributes.position; for (let i = 0; i < pa.count; i++) { let y = pa.getY(i) + char.userData.pseed[i] * dt; if (y > 4.8) y = 0.1; pa.setY(i, y); } pa.needsUpdate = true; }
  // breathing and idle life
  if (S.motion === 'full') {
    J.chest.scale.setScalar(1 + Math.sin(t * 1.3) * 0.012); figUniforms.uTime.value = t;
    char.userData.lines.rotation.y = t * 0.15; char.userData.wisps.rotation.y = -t * 0.25; char.userData.halo.rotation.z = t * 0.3;
    const pulse = 0.85 + Math.sin(t * 2.0) * 0.12; char.userData.glow.material.opacity = pulse * 0.8; char.userData.glow.scale.setScalar((C.glb ? 0.72 : 1.15) + Math.sin(t * 2.0) * 0.06); char.userData.swirl.forEach((m, i) => { m.rotation.z += dt * (0.5 + i * 0.3); m.rotation.x += dt * 0.2; });
  }
}

/* ============================================================
   PLANET FACTORY (M3). One reusable, parametric planet: icosphere geometry with a displacement uniform, procedural shading only
   (no baked textures), an additive atmosphere shell and a soft halo. Interface (kept stable so a live-data planet can replace or feed it,
   and so the Risk panel globe can use the same object):
     createPlanet({ radius, seed, palette:{land,sea,cloud,rim,city}, atmosphere, cityLights, rotationSpeed, detail, displacement, light, fog })
       -> { group, mesh, atmo, halo, uniforms, update(dt), setData(values), dispose() }
     setData accepts any of: { lightDir:[x,y,z], cityLights:0..1, atmosphere:0..1, displacement:number, tint:'#hex',
                               marker:{ lat, lon, strength } }   (marker = a lit point, e.g. a risk hotspot; strength 0 hides it)
   It reads no data itself. The values passed to setData are whatever the caller measured; in this prototype they are constants.
   ============================================================ */
const planets = [];
const PLANET_NOISE = 'float ph(vec3 p){ return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453); }'
  + 'float pn(vec3 p){ vec3 i=floor(p); vec3 f=fract(p); f=f*f*(3.-2.*f); return mix(mix(mix(ph(i),ph(i+vec3(1,0,0)),f.x),mix(ph(i+vec3(0,1,0)),ph(i+vec3(1,1,0)),f.x),f.y),mix(mix(ph(i+vec3(0,0,1)),ph(i+vec3(1,0,1)),f.x),mix(ph(i+vec3(0,1,1)),ph(i+vec3(1,1,1)),f.x),f.y),f.z); }'
  + 'float pfbm(vec3 p){ float a=.5; float s=0.; for(int i=0;i<5;i++){ s+=a*pn(p); p*=2.03; a*=.5; } return s; }';
function createPlanet(o = {}) {
  const radius = o.radius ?? 1, pal = Object.assign({ land: '#6a7898', sea: '#0b0f1c', cloud: '#a8b2d8', rim: '#8fa0d8', city: '#c8d8ff' }, o.palette || {});
  const L = new THREE.Vector3(...(o.light || [0.5, 0.8, 0.4])).normalize();
  const uniforms = { uLand: { value: new THREE.Color(pal.land) }, uSea: { value: new THREE.Color(pal.sea) }, uCloud: { value: new THREE.Color(pal.cloud) }, uRim: { value: new THREE.Color(pal.rim) }, uCity: { value: new THREE.Color(pal.city) },
    uL: { value: L }, uSeed: { value: o.seed ?? 1 }, uCityK: { value: o.cityLights ?? 0.6 }, uAtmoK: { value: o.atmosphere ?? 0.7 }, uDisp: { value: o.displacement ?? 0.012 },
    uMark: { value: new THREE.Vector3(0, 0, 1) }, uMarkK: { value: 0 } };
  const geo = new THREE.IcosahedronGeometry(1, o.detail ?? 24);
  const mat = new THREE.ShaderMaterial({ uniforms, fog: !!o.fog,
    vertexShader: 'uniform float uDisp; uniform float uSeed; varying vec3 vN; varying vec3 vV; varying vec3 vP; ' + PLANET_NOISE + ' void main(){ vP=normalize(position); float h=pfbm(vP*3.2+uSeed); vec3 pos=position*(1.+uDisp*(h-0.5)); vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(pos,1.); vV=-mv.xyz; gl_Position=projectionMatrix*mv; }',
    fragmentShader: 'uniform vec3 uLand; uniform vec3 uSea; uniform vec3 uCloud; uniform vec3 uRim; uniform vec3 uCity; uniform vec3 uL; uniform float uSeed; uniform float uCityK; uniform float uAtmoK; uniform vec3 uMark; uniform float uMarkK; varying vec3 vN; varying vec3 vV; varying vec3 vP; ' + PLANET_NOISE
      + ' void main(){ vec3 N=normalize(vN); vec3 V=normalize(vV); vec3 q=vP; float ndv=abs(dot(N,V)); vec3 Lv=normalize((viewMatrix*vec4(uL,0.)).xyz);'
      + ' float ter=pfbm(q*3.2+uSeed); float cl=pfbm(q*6.+vec3(0.,ter*2.,uSeed)); float lit=smoothstep(-0.05,0.75,dot(N,Lv));'
      + ' vec3 land=mix(uSea,uLand*.75,smoothstep(.4,.7,ter)); vec3 clouds=uCloud*smoothstep(.58,.82,cl)*.32; vec3 day=(land+clouds)*lit*1.25;'
      + ' float city=step(.8,ph(floor(q*110.+uSeed)))*smoothstep(.5,.62,ter)*(1.-smoothstep(-0.05,0.2,dot(N,Lv))); vec3 col=day+uCity*city*uCityK+vec3(.012,.016,.035);'
      + ' float rim=pow(1.-ndv,3.); col+=uRim*rim*(0.18+0.6*lit)*uAtmoK+vec3(.55,.65,1.)*pow(1.-ndv,6.)*lit*0.7*uAtmoK;'
      + ' float mk=smoothstep(0.985,0.998,dot(q,normalize(uMark)))*uMarkK; col+=vec3(0.8,1.,0.85)*mk*2.;'
      + ' gl_FragColor=vec4(col,1.); }' });
  const mesh = new THREE.Mesh(geo, mat);
  const atmoMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.BackSide, blending: THREE.AdditiveBlending, fog: false, uniforms: { uT: uniforms.uRim, uK: uniforms.uAtmoK },
    vertexShader: 'varying vec3 vN; varying vec3 vV; void main(){ vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; gl_Position=projectionMatrix*mv; }',
    fragmentShader: 'uniform vec3 uT; uniform float uK; varying vec3 vN; varying vec3 vV; void main(){ float a=pow(max(0.,0.72-abs(dot(normalize(vN),normalize(vV)))),2.4)*2.2*uK; gl_FragColor=vec4(uT*a*1.2+vec3(.2,.3,.6)*a*.4,a); }' });
  const atmo = new THREE.Mesh(new THREE.IcosahedronGeometry(1.045, 12), atmoMat);
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hue, 128), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.08, fog: false })); halo.scale.set(3.2, 3.6, 1); halo.position.z = -1 / radius;
  const spin = new THREE.Group(); spin.add(mesh); const group = new THREE.Group(); group.add(spin, atmo, halo); group.scale.setScalar(radius);
  const rotationSpeed = o.rotationSpeed ?? 0.01;
  const latLon = (lat, lon) => new THREE.Vector3(Math.cos(lat) * Math.sin(lon), Math.sin(lat), Math.cos(lat) * Math.cos(lon));
  return { group, mesh, atmo, halo, uniforms,
    update(dt) { spin.rotation.y += rotationSpeed * dt; },
    setData(v = {}) { if (v.lightDir) uniforms.uL.value.set(...v.lightDir).normalize(); if (v.cityLights != null) uniforms.uCityK.value = v.cityLights; if (v.atmosphere != null) uniforms.uAtmoK.value = v.atmosphere; if (v.displacement != null) uniforms.uDisp.value = v.displacement; if (v.tint) uniforms.uLand.value.set(v.tint); if (v.marker) { uniforms.uMark.value.copy(latLon(v.marker.lat, v.marker.lon)); uniforms.uMarkK.value = v.marker.strength ?? 1; } },
    dispose() { geo.dispose(); mat.dispose(); atmoMat.dispose(); atmo.geometry.dispose(); halo.material.dispose(); } };
}
/* ---------- stage: platform, rings, ceiling, planets, towers ---------- */
const spinners = [];
function buildStage() {
  /* M1 FLOOR: one glossy black disc. A real planar reflection (three Reflector, reduced resolution) seen through a fresnel term and a
     9-tap blur, with the concentric rings and the stepped dais drawn analytically in the same shader (no additive line tori). */
  const FLOOR_SH = { name: 'GlossFloor', uniforms: { color: { value: null }, tDiffuse: { value: null }, textureMatrix: { value: null }, uRefl: { value: 1 }, uTime: { value: 0 }, uTexel: { value: new THREE.Vector2(1 / 640, 1 / 360) } },
    vertexShader: 'uniform mat4 textureMatrix; varying vec4 vUv; varying vec3 vW; void main(){ vUv=textureMatrix*vec4(position,1.); vW=(modelMatrix*vec4(position,1.)).xyz; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 color; uniform sampler2D tDiffuse; uniform float uRefl; uniform float uTime; uniform vec2 uTexel; varying vec4 vUv; varying vec3 vW;'
      + 'float band(float r, float r0, float w){ float ww=max(w, fwidth(r)*0.9); return exp(-pow((r-r0)/ww,2.))*(w/ww); }'
      + 'float h1(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5); }'
      + 'void main(){ float r=length(vW.xz); vec3 V=normalize(cameraPosition-vW); float ndv=clamp(V.y,0.,1.);'
      + ' vec2 uv=vUv.xy/vUv.w; float bl=1.2+r*0.18; vec3 refl=vec3(0.);'
      + ' for(int i=-1;i<=1;i++){ for(int j=-1;j<=1;j++){ refl+=texture2D(tDiffuse, uv+vec2(float(i),float(j))*uTexel*bl).rgb; } } refl/=9.;'
      + ' float fres=0.06+0.6*pow(1.-ndv,4.); float edge=1.-smoothstep(12.5,16.,r);'
      + ' vec3 base=vec3(0.0016,0.0018,0.0024)+vec3(0.022,0.023,0.032)*exp(-r*r/14.)+vec3(0.0035,0.0037,0.005)*exp(-r*r/90.);'
      + ' float dais=smoothstep(3.08,3.0,r)*0.010+smoothstep(4.68,4.6,r)*smoothstep(3.0,3.08,r)*0.006+smoothstep(6.5,6.42,r)*smoothstep(4.6,4.68,r)*0.003;'
      + ' base+=vec3(0.75,0.8,1.)*dais; base*=1.+0.12*sin(r*55.)*smoothstep(0.08,0.02,fwidth(r));'
      + ' float rg=band(r,2.95,0.035)*1.0+band(r,3.35,0.02)*0.22+band(r,4.62,0.025)*0.3+band(r,5.15,0.018)*0.1+band(r,6.45,0.025)*0.2+band(r,8.4,0.03)*0.2+band(r,10.4,0.03)*0.12+band(r,12.4,0.035)*0.08+band(r,14.5,0.045)*0.1;'
      + ' float glowIn=exp(-pow((r-2.95)/0.35,2.))*0.10+exp(-pow((r-4.62)/0.4,2.))*0.04+exp(-pow((r-6.45)/0.5,2.))*0.03;'
      + ' float ang=atan(vW.z,vW.x); float ticks=step(0.82,fract(ang*36./6.2832))*band(r,5.6,0.06)*0.25+step(0.9,fract(ang*72./6.2832))*band(r,9.4,0.07)*0.15;'
      + ' vec3 ringC=vec3(0.86,0.89,1.0); vec3 col=base+ringC*(rg+ticks)*0.6+vec3(0.55,0.6,1.)*glowIn*0.45;'
      + ' col+=refl*color*fres*uRefl*0.6*(0.35+0.65*exp(-r*r/70.)); col*=edge*0.9+0.1;'
      + ' col+=vec3(0.02,0.022,0.03)*(h1(floor(vW.xz*3.))-0.5)*0.08;'
      + ' gl_FragColor=vec4(col,1.); }' };
  const mirror = new Reflector(new THREE.CircleGeometry(16, 128), { textureWidth: 640, textureHeight: 360, color: 0xc2c5cf, clipBias: 0.003, shader: FLOOR_SH, multisample: 0 });
  mirror.material.extensions = { derivatives: true }; mirror.rotation.x = -Math.PI / 2; world.add(mirror); mirror.userData.obr = mirror.onBeforeRender;
  S.mirror = mirror; S.gloss = null;
  // the dais: three low step faces whose top lip glows, so the platform reads as raised discs in perspective
  const lipMat = (k) => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uK: { value: k } },
    vertexShader: 'varying float vH; void main(){ vH=uv.y; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform float uK; varying float vH; void main(){ float a=(pow(vH,6.)*0.9+0.08)*uK; gl_FragColor=vec4(vec3(0.72,0.78,1.)*a,a); }' });
  for (const [r, h, k] of [[2.98, 0.16, 0.6], [4.62, 0.11, 0.32], [6.46, 0.07, 0.2]]) { const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 160, 1, true), lipMat(k)); m.position.y = h / 2; world.add(m); }
  const floor = new THREE.Mesh(new THREE.CircleGeometry(60, 64), new THREE.MeshBasicMaterial({ color: 0x020203 })); floor.rotation.x = -Math.PI / 2; floor.position.y = -0.05; world.add(floor);
  for (const [r, y, op, sz] of [[4.7, 3.0, 0.2, 0.3], [3.4, 1.55, 0.18, 0.26]]) {
    const g = new THREE.Group(); g.position.y = y; g.scale.z = sz; g.rotation.x = 0.1;
    const t = new THREE.Mesh(new THREE.TorusGeometry(r, 0.014, 8, 240), addMat(COL.hi, op)); t.rotation.x = Math.PI / 2; g.add(t);
    const bead = new THREE.Mesh(new THREE.SphereGeometry(0.04, 12, 8), new THREE.MeshBasicMaterial({ color: COL.hi })); g.add(bead);
    world.add(g); spinners.push({ bead, r, speed: 0.25 + r * 0.02, g });
  }
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 1.5, 6.4, 40, 1, true), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color(COL.hue) } },
    vertexShader: 'varying float vH; void main(){ vH=(position.y+3.2)/6.4; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; varying float vH; void main(){ float a=pow(1.-vH,1.6)*0.07; gl_FragColor=vec4(uC*a*2.,a); }',
  }));
  shaft.position.y = 3.2; world.add(shaft);
  /* M4 LIGHT AND ATMOSPHERE: a light column falling from the oculus onto the figure, a soft haze glow behind her, lamp posts round the
     dais, floating orbs, all in desaturated steel blue (the picture's palette is navy, charcoal and black, not saturated blue). */
  { const colMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, fog: false,
      vertexShader: 'varying vec2 vU; varying vec3 vN; varying vec3 vV; void main(){ vU=uv; vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; gl_Position=projectionMatrix*mv; }',
      fragmentShader: 'varying vec2 vU; varying vec3 vN; varying vec3 vV; void main(){ float side=pow(abs(dot(normalize(vN),normalize(vV))),1.5); float a=(0.018+0.035*pow(vU.y,1.6))*side; gl_FragColor=vec4(vec3(0.7,0.75,0.9)*a,a); }' });
    const col = new THREE.Mesh(new THREE.CylinderGeometry(4.2, 2.6, 5.8, 64, 1, true), colMat); col.position.y = 2.9; world.add(col);
    const back = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#c8d0ec', '#3c4258', 256), transparent: true, opacity: 0.09, blending: THREE.AdditiveBlending, depthWrite: false, fog: false })); back.scale.set(9, 12, 1); back.position.set(0, 3.6, -5); world.add(back);
    const lampMat = new THREE.MeshStandardMaterial({ color: 0x15171d, metalness: 0.8, roughness: 0.35 }), bulb = new THREE.MeshBasicMaterial({ color: new THREE.Color(0xe6ebff).multiplyScalar(1.4) });
    const glowT = glowTexture('#ffffff', '#8890b0', 64);
    for (let i = 0; i < 10; i++) { const a = Math.PI + (i - 4.5) * 0.36; const r = i % 2 ? 7.1 : 6.75; const x = Math.sin(a) * r, z = Math.cos(a) * r; if (z > 3) continue;
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.11, 0.7, 10), lampMat); post.position.set(x, 0.35, z); world.add(post);
      const b = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 8), bulb); b.position.set(x, 0.75, z); world.add(b);
      const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowT, transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false })); g.scale.set(0.7, 0.7, 1); g.position.copy(b.position); world.add(g); }
    S.orbs = [];
    for (const [x, y, z, r] of [[-4.6, 3.5, -1.2, 0.09], [-2.9, 2.4, -0.6, 0.07], [3.1, 2.9, -1.4, 0.08], [4.8, 1.6, -1.8, 0.06], [-5.6, 1.4, -2.6, 0.06], [1.9, 4.1, -2.2, 0.05], [-1.6, 4.6, -2.8, 0.05], [5.9, 3.8, -3.2, 0.07]]) {
      const o = new THREE.Mesh(new THREE.SphereGeometry(r, 14, 10), new THREE.MeshBasicMaterial({ color: new THREE.Color(0xdde3ff).multiplyScalar(1.3) })); o.position.set(x, y, z); world.add(o);
      const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowT, transparent: true, opacity: 0.45, blending: THREE.AdditiveBlending, depthWrite: false })); g.scale.setScalar(r * 9); o.add(g); S.orbs.push({ o, y0: y, ph: x * 1.7 }); }
  }
  { /* M2 CEILING: one lathe-turned dark metal canopy seen from below (lit by the env map and the point lights, so it has specular
       highlights, not outlines), curved ribs following the profile, coffer rings, recessed light slits between the ribs and a bright oculus. */
    const prof = [[4.9, 5.95], [5.6, 6.15], [7.5, 6.65], [10, 7.3], [13, 7.95], [17, 8.55], [22, 8.9], [30, 9.1]];
    const metal = new THREE.MeshStandardMaterial({ color: 0x212226, metalness: 0.8, roughness: 0.32, envMapIntensity: 1.0, side: THREE.DoubleSide });
    const canopy = new THREE.Mesh(new THREE.LatheGeometry(prof.map(([r, y]) => new THREE.Vector2(r, y)), 160), metal); world.add(canopy);
    const curve = new THREE.CatmullRomCurve3(prof.slice(0, 7).map(([r, y]) => V(r, y - 0.12, 0)));
    const ribMat = new THREE.MeshStandardMaterial({ color: 0x252a38, metalness: 0.9, roughness: 0.26, envMapIntensity: 1.4 });
    const ribGeo = new THREE.TubeGeometry(curve, 48, 0.13, 6, false);
    const ribs = new THREE.InstancedMesh(ribGeo, ribMat, 28); const rm = new THREE.Matrix4();
    for (let i = 0; i < 28; i++) { rm.makeRotationY((i / 28) * Math.PI * 2); ribs.setMatrixAt(i, rm); } world.add(ribs);
    const yAt = (r) => { for (let i = 0; i < prof.length - 1; i++) if (r <= prof[i + 1][0]) { const [r0, y0] = prof[i], [r1, y1] = prof[i + 1]; return y0 + (y1 - y0) * (r - r0) / (r1 - r0); } return 9.1; };
    for (const [r, tube] of [[4.95, 0.32], [7.5, 0.16], [10, 0.2], [13, 0.18], [17, 0.25]]) { const m = new THREE.Mesh(new THREE.TorusGeometry(r, tube, 16, 200), ribMat); m.rotation.x = Math.PI / 2; m.position.y = yAt(r) - 0.1; world.add(m); }
    // recessed light slits: short bright arcs between the ribs, two courses
    const slitMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(0xdfe6ff).multiplyScalar(1.25) });
    for (const [r, n, arcK] of [[6.4, 28, 0.55], [11.4, 28, 0.35]]) {
      const arc = (Math.PI * 2 / n) * arcK; const g = new THREE.TorusGeometry(r, 0.035, 6, 24, arc); g.rotateX(Math.PI / 2);
      const im = new THREE.InstancedMesh(g, slitMat, n); for (let i = 0; i < n; i++) { rm.makeRotationY((i / n) * Math.PI * 2 + (Math.PI * 2 / n) * (1 - arcK) / 2); rm.setPosition(0, yAt(r) - 0.16, 0); im.setMatrixAt(i, rm); } world.add(im);
    }
    // the oculus: a bright rim ring and a soft glow beyond it, the brightest thing above the figure as in the picture
    const ocu = new THREE.Mesh(new THREE.TorusGeometry(4.75, 0.08, 8, 220), new THREE.MeshBasicMaterial({ color: new THREE.Color(0xeef2ff).multiplyScalar(2.4) })); ocu.rotation.x = Math.PI / 2; ocu.position.y = 5.82; world.add(ocu);
    const ocu2 = new THREE.Mesh(new THREE.TorusGeometry(4.45, 0.025, 6, 220), new THREE.MeshBasicMaterial({ color: 0x9aa6d8 })); ocu2.rotation.x = Math.PI / 2; ocu2.position.y = 5.7; world.add(ocu2);
    const sky = new THREE.Mesh(new THREE.CircleGeometry(4.9, 64), new THREE.MeshBasicMaterial({ map: glowTexture('#dfe6ff', '#2e3550', 256), transparent: true, opacity: 0.4, depthWrite: false, side: THREE.DoubleSide })); sky.rotation.x = Math.PI / 2; sky.position.y = 6.6; world.add(sky);
  }
  { const pl = (c, k, x, y, z, d) => { const l = new THREE.PointLight(c, k, d, 1.6); l.position.set(x, y, z); world.add(l); }; pl(0xc4cadc, 55, 0, 5.2, -3, 30); pl(0x8e96c8, 14, -8, 5.0, -2, 18); pl(0x9aa4c8, 14, 8, 5.0, -2, 18); pl(0xd4d8e4, 18, 0, 6.8, 5, 26); }
  { // the picture's glowing ring arcs framing the head, and a soft glow behind the figure
    for (const [r, y, z, tilt, op, tube] of []) { const m = new THREE.Mesh(new THREE.TorusGeometry(r, tube, 8, 240), addMat('#dfe6ff', op)); m.position.set(0, y, z); m.rotation.x = Math.PI / 2 - tilt; world.add(m); }
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', '#5a64b0', 256), transparent: true, opacity: 0.075, blending: THREE.AdditiveBlending, depthWrite: false, fog: false })); glow.scale.set(11, 11, 1); glow.position.set(0, 3.6, -3.5); world.add(glow);
  }
  const mtx = new THREE.Matrix4();
  const sp = new Float32Array(2600 * 3);
  for (let i = 0; i < 2600; i++) { const u = Math.random() * 2 - 1, a = Math.random() * Math.PI * 2, r = 120 + Math.random() * 60; const s = Math.sqrt(1 - u * u); sp[i * 3] = r * s * Math.cos(a); sp[i * 3 + 1] = Math.abs(r * u) * 0.9 + 6; sp[i * 3 + 2] = -Math.abs(r * s * Math.sin(a)) - 20; }
  world.add(new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(sp, 3)), new THREE.PointsMaterial({ color: 0xaab6ff, size: 0.55, map: glowTexture('#ffffff', '#8896e8', 32), sizeAttenuation: true, transparent: true, opacity: 0.8, fog: false, depthWrite: false })));
  const planet = (r, x, y, z, tint, lx, ly = 0.45, lz = 0.75) => { const P = createPlanet({ radius: r, seed: Math.abs(x * 7 + z) % 97, palette: { land: tint }, light: [lx, ly, lz] }); P.group.position.set(x, y, z); world.add(P.group); planets.push(P); return P; };
  /* M3 WINDOWS AND BACKGROUND. Two planets placed where the picture has them (left ~34 deg, right ~33 deg off the view axis, just above
     the horizon, about 10 deg across), lit from above with city lights on the night side; a curved dark wall at R 26 with two floor-to-ceiling
     panoramic openings (the houses stand in those openings, so the roam walk passes through them); ruined spires in three depth layers
     with haze between the layers. */
  planet(14, -44.7, 5.5, -57.1, 0x6a7898, 0.55, 0.8, 0.35); planet(13.4, 43.9, 3.9, -57.7, 0x6a7898, -0.55, 0.8, 0.35); planet(0.5, 3.6, 1.9, -5.5, 0x55607f, -0.4, 0.7, 0.6);
  { const WR = 26, wallMat = new THREE.MeshStandardMaterial({ color: 0x0d0f15, metalness: 0.7, roughness: 0.45, envMapIntensity: 0.8, side: THREE.DoubleSide });
    const seg = (a0, a1, y0, y1) => { const g = new THREE.CylinderGeometry(WR, WR, y1 - y0, 48, 1, true, a0, a1 - a0); const m = new THREE.Mesh(g, wallMat); m.position.y = (y0 + y1) / 2; world.add(m); };
    // three.js cylinder theta 0 points at +z; the view axis is -z (theta = PI). Openings span 23..73 deg either side of -z.
    const d = (x) => x * Math.PI / 180;
    seg(d(180 - 23), d(180 + 23), -0.1, 9.2);          // back wall behind the figure
    seg(d(180 + 73), d(360 + 180 - 73), -0.1, 9.2);    // front and sides
    seg(d(180 - 73), d(180 - 23), 7.6, 9.2); seg(d(180 + 23), d(180 + 73), 7.6, 9.2); // lintels over the openings
    seg(d(180 - 73), d(180 - 23), -0.1, 0.25); seg(d(180 + 23), d(180 + 73), -0.1, 0.25); // sills
    const mull = new THREE.BoxGeometry(0.45, 7.8, 0.55);
    for (const side of [-1, 1]) for (const deg of [23, 64, 73]) { const a = d(180 + side * deg); const m = new THREE.Mesh(mull, wallMat); m.position.set(Math.sin(a) * WR, 3.8, Math.cos(a) * WR); m.rotation.y = a; world.add(m); }
    // a thin lit edge where each opening meets the lintel, so the windows read as openings
    for (const side of [-1, 1]) { const g = new THREE.TorusGeometry(WR - 0.3, 0.025, 6, 64, d(50)); g.rotateX(Math.PI / 2); const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: 0x8e98c0 })); m.rotation.y = side > 0 ? d(-90 - 23) + 0 : d(90 - 73 + 0); m.position.y = 7.55; m.rotation.y = side > 0 ? d(90 + 23 - 180) : d(90 - 73 - 180 + 360); world.add(m); }
  }
  { // ruined spires: three layers, darker in front, each layer a little hazier behind it
    let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const shapes = [new THREE.CylinderGeometry(0.15, 1.0, 1, 5), new THREE.ConeGeometry(0.9, 1, 4), new THREE.CylinderGeometry(0.55, 0.75, 1, 6), new THREE.CylinderGeometry(0.05, 0.6, 1, 4)];
    for (const [rMin, rMax, hMin, hMax, n, col] of [[30, 38, 4, 14, 16, 0x030407], [40, 52, 5, 20, 22, 0x070910], [55, 70, 7, 24, 28, 0x0c0f18]]) {
      for (let k = 0; k < shapes.length; k++) {
        const im = new THREE.InstancedMesh(shapes[k], new THREE.MeshBasicMaterial({ color: col, fog: false }), n); let c = 0;
        for (let i = 0; i < n; i++) { const side = rnd() < 0.5 ? -1 : 1; const deg = 14 + rnd() * 66; const a = Math.PI + side * deg * Math.PI / 180; const rr = rMin + rnd() * (rMax - rMin); const h = hMin + Math.pow(rnd(), 1.5) * (hMax - hMin); const w = 0.25 + rnd() * 0.7;
          if ((i % shapes.length) !== k) continue; mtx.compose(V(Math.sin(a) * rr, h / 2 - 0.3, Math.cos(a) * rr), new THREE.Quaternion().setFromEuler(new THREE.Euler((rnd() - 0.5) * 0.12, rnd() * 3, (rnd() - 0.5) * 0.14)), V(w, h, w)); im.setMatrixAt(c++, mtx); }
        im.count = c; world.add(im);
      }
      // haze card behind this layer: a soft horizontal band brightest at the horizon
      for (const side of [-1, 1]) { const hz = new THREE.Mesh(new THREE.PlaneGeometry(rMax * 1.4, 26), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, fog: false, blending: THREE.AdditiveBlending, uniforms: { uK: { value: rMin > 50 ? 0.05 : rMin > 35 ? 0.035 : 0.025 } },
        vertexShader: 'varying vec2 vU; void main(){ vU=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
        fragmentShader: 'uniform float uK; varying vec2 vU; void main(){ float a=exp(-pow((vU.y-0.22)/0.16,2.))*smoothstep(0.,0.25,vU.x)*smoothstep(1.,0.75,vU.x)*uK; gl_FragColor=vec4(vec3(0.55,0.6,0.78)*a,a); }' }));
        const a = Math.PI + side * 48 * Math.PI / 180; hz.position.set(Math.sin(a) * (rMax + 2), 10, Math.cos(a) * (rMax + 2)); hz.lookAt(0, 10, 9); world.add(hz); }
    }
  }
  // volumetric haze: layered soft sprites at several depths, so the far room falls into shadow
  const hz = glowTexture('#ffffff', '#2b2e38', 256);
  for (const [x, y, z, w, h, op] of [[0, 3.2, -12, 34, 14, 0.041], [-14, 1.4, -18, 26, 10, 0.035], [14, 1.4, -18, 26, 10, 0.035], [0, 0.6, -6, 30, 4, 0.031], [0, 5.2, -22, 40, 12, 0.027], [0, 3.4, -3.5, 15, 11, 0.035], [0, 1.2, -2, 22, 5, 0.029]]) { const sp2 = new THREE.Sprite(new THREE.SpriteMaterial({ map: hz, transparent: true, opacity: op * 0.3, blending: THREE.AdditiveBlending, depthWrite: false, fog: false })); sp2.scale.set(w, h, 1); sp2.position.set(x, y, z); world.add(sp2); }
  // god-rays: soft slanted shafts from the ceiling ring toward the platform
  const RAY_TILT = 0.22;
  const rayMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color('#9aa2c4') } },
    vertexShader: 'varying vec2 vU; void main(){ vU=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; varying vec2 vU; void main(){ float a=pow(1.-vU.y,1.25)*smoothstep(0.,.5,vU.x)*smoothstep(1.,.5,vU.x)*0.11; gl_FragColor=vec4(uC*a*2.,a); }' });
  for (let i = 0; i < 22; i++) { const a = Math.PI * 0.92 + (i / 21) * Math.PI * 1.16; const rr = 9.4; const ray = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 7.6), rayMat); ray.position.set(Math.cos(a) * rr, 3.55, Math.sin(a) * rr); ray.rotation.set(0, -a + Math.PI / 2, 0); ray.rotateX(RAY_TILT); world.add(ray); }
}

/* ---------- houses: enterable, each with a lit arched door ---------- */
const houseObjs = [];
function buildHouses() {
  const arch = new THREE.Shape(); arch.moveTo(-0.5, 0); arch.lineTo(-0.5, 0.85); arch.absarc(0, 0.85, 0.5, Math.PI, 0, true); arch.lineTo(0.5, 0); arch.lineTo(-0.5, 0);
  const archGeo = new THREE.ShapeGeometry(arch, 24);
  const dark = new THREE.MeshBasicMaterial({ color: 0x070918 });
  const solid = (g, geo, x, y, z, rz = 0, ry = 0) => { const m = new THREE.Mesh(geo, dark); m.position.set(x, y, z); m.rotation.set(0, ry, rz); g.add(m); const e = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 25), lineMat(COL.hi, 0.08)); e.position.copy(m.position); e.rotation.copy(m.rotation); g.add(e); return m; };
  for (const h of HOUSES) {
    const g = new THREE.Group(); g.position.set(h.x, 0, h.z); g.lookAt(0, 0, 8); g.scale.setScalar(1.0);
    solid(g, new THREE.LatheGeometry([[2.5, 0], [2.3, 0.35], [1.9, 0.9], [1.45, 1.5], [1.1, 1.95], [0.01, 2.0]].map(([x, y]) => new THREE.Vector2(x, y)), 28), 0, 0, 0); // rounded mound
    solid(g, new THREE.BoxGeometry(1.0, 1.3, 1.0), -2.0, 0.55, 0.3, 0.12, 0.3);   // fallen masonry
    solid(g, new THREE.BoxGeometry(0.8, 0.9, 0.8), 2.1, 0.4, 0.5, -0.2, -0.4);
    solid(g, new THREE.ConeGeometry(0.95, 6.5, 6), 0, 1.9 + 3.25, -0.2);           // main spire
    solid(g, new THREE.ConeGeometry(0.5, 4.2, 5), -1.3, 1.9 + 2.1, -0.6, 0.08);   // lesser spires
    solid(g, new THREE.ConeGeometry(0.36, 3.0, 5), 1.4, 1.9 + 1.5, -0.4, -0.1);
    solid(g, new THREE.CylinderGeometry(0.12, 0.3, 5.2, 5), 0.5, 1.9 + 2.6, 1.0);   // needle
    for (let k = 0; k < 4; k++) { const w = new THREE.Mesh(new THREE.PlaneGeometry(0.1, 0.5), addMat(COL.hi, 0.75)); w.position.set(0, 2.9 + k * 0.95, 0.5 - k * 0.07); g.add(w); }
    const door = new THREE.Mesh(archGeo, new THREE.MeshBasicMaterial({ color: COL.hi, transparent: true, opacity: 0.38, blending: THREE.AdditiveBlending, depthWrite: false }));
    door.scale.set(0.8, 0.95, 1); door.position.set(0, 0, 1.53); g.add(door);
    const base = new THREE.Mesh(new THREE.TorusGeometry(2.4, 0.02, 8, 80), addMat(COL.hi, 0.4)); base.rotation.x = Math.PI / 2; base.position.y = 0.03; g.add(base);
    const hit = new THREE.Mesh(new THREE.BoxGeometry(3.8, 9, 3.4), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 4.5; hit.userData = { kind: 'house', id: h.id }; g.add(hit);
    world.add(g); g.updateMatrixWorld(true);
    houseObjs.push({ def: h, group: g, door, base, hit, front: g.localToWorld(V(0, 0, 3.0)), step: g.localToWorld(V(0, 0, 1.8)), label: mkLabel(h.title, h.sub, V(h.x, 10.6, h.z)) });
  }
}

/* ---------- panels: curved glass, content on a canvas ---------- */
const PX = 240;
const panelObjs = [];
function arcGeometry(radius, thetaCentre, arc, y, h) {
  const t0 = rad(thetaCentre - arc / 2), t1 = rad(thetaCentre + arc / 2);
  const xs = (t) => radius * Math.sin(t);
  const [a0, a1] = xs(t0) <= xs(t1) ? [t0, t1] : [t1, t0];
  const segU = 56, segV = 12, pos = [], uv = [], idx = [];
  for (let j = 0; j <= segV; j++) for (let i = 0; i <= segU; i++) {
    const t = a0 + (a1 - a0) * (i / segU);
    pos.push(radius * Math.sin(t), y + h * (j / segV), -radius * Math.cos(t)); uv.push(i / segU, j / segV);
  }
  for (let j = 0; j < segV; j++) for (let i = 0; i < segU; i++) { const a = j * (segU + 1) + i, b = a + 1, c = a + segU + 1, d = c + 1; idx.push(a, b, c, b, d, c); }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx);
  return { geometry: g, width: Math.abs(a1 - a0) * radius, a0, a1 };
}
function buildPanels() {
  // each glass slab is placed where the approved picture has it, then turned inward a little
  const pcam = new THREE.PerspectiveCamera(46, 16 / 9, 0.1, 400); pcam.position.copy(HOME.pos); pcam.lookAt(HOME.look); pcam.updateMatrixWorld(true);
  const fwd = V(0, 0, -1).transformDirection(pcam.matrixWorld); const half = Math.tan(rad(23));
  for (const p of PANELS) {
    const dir = V(p.ndc[0], p.ndc[1], 0.5).unproject(pcam).sub(pcam.position).normalize();
    const pos = pcam.position.clone().add(dir.multiplyScalar(p.d / dir.dot(fwd)));
    const w = p.fw * 2 * half * (16 / 9) * p.d, h = p.fh * 2 * half * p.d;
    const geometry = new THREE.PlaneGeometry(w, h, 24, 4); const pa = geometry.attributes.position;
    for (let i = 0; i < pa.count; i++) { const x = pa.getX(i); pa.setZ(i, (x * x) / (w * 3.5)); }
    const cvs = document.createElement('canvas'); cvs.width = Math.round(w * PX); cvs.height = Math.round(h * PX);
    const tex = new THREE.CanvasTexture(cvs); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
    const backdrop = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x10131b, transparent: true, opacity: 0.62, side: THREE.DoubleSide, depthWrite: false }));
    const face = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
    face.userData = { kind: 'panel', id: p.id }; face.renderOrder = 4; backdrop.renderOrder = 3;
    const border = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 30), lineMat(COL.hi, 0.5));
    const grp = new THREE.Group(); grp.add(backdrop, face, border); grp.position.copy(pos); grp.rotation.set(p.tilt, p.yaw, 0, 'YXZ'); world.add(grp); grp.updateMatrixWorld(true);
    // M5: glass thickness (a second, darker sheet behind) so each slab reads as a solid pane, not a wire frame
    const slab = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x020203, transparent: true, opacity: 0.5, side: THREE.DoubleSide, depthWrite: false })); slab.position.z = -0.07; slab.renderOrder = 2; grp.add(slab);
    let globe = null;
    if (p.kind === 'globe') { // the Risk globe is the same createPlanet object as the background planets (M3 interface), with a hotspot marker
      const u = (W0 => (W0 * 0.06 + W0 * 0.28) / W0)(1), v = 0.42 + 0.23; const gr = Math.min(0.56 * w, 0.46 * h) * 0.42;
      globe = createPlanet({ radius: gr, seed: 11, palette: { land: '#7d8ab0', cloud: '#9aa4c8', rim: '#9fb0e8' }, atmosphere: 0.8, cityLights: 0.6, rotationSpeed: 0.12, detail: 12, light: [-0.4, 0.6, 0.7] });
      const lx = (u - 0.5) * w, ly = (0.5 - v) * h; globe.group.position.set(lx, ly, (lx * lx) / (w * 3.5) + gr * 1.1); globe.halo.visible = false; grp.add(globe.group); planets.push(globe);
    }
    panelObjs.push({ def: p, face, backdrop, border, cvs, tex, group: grp, lp: pos.clone(), target: pos.clone(), glow: 0, width: w, labelEl: null, globe });
  }
}

/* ---------- panel content ---------- */
function roundRect(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
const STATE_LABEL = { online: ['●', 'ONLINE', COL.ok], degraded: ['▲', 'DEGRADED', COL.warn], offline: ['■', 'OFFLINE', COL.dim], unmeasured: ['—', 'UNMEASURED', COL.dim], denied: ['◆', 'RESTRICTED', COL.bad], loading: ['◌', 'READING', COL.dim] };
function chartFor(g, kind, x, y, w, h, t, alpha) {
  g.save(); g.globalAlpha = alpha; g.lineWidth = Math.max(2, h * 0.014);
  if (kind === 'spark') { g.strokeStyle = COL.hi; g.beginPath(); for (let i = 0; i <= 60; i++) { const u = i / 60; const v = 0.5 + 0.28 * Math.sin(u * 9 + t) * Math.sin(u * 3) + 0.1 * Math.sin(u * 23); i ? g.lineTo(x + u * w, y + h * (1 - v)) : g.moveTo(x + u * w, y + h * (1 - v)); } g.stroke(); }
  if (kind === 'curves') { for (let k = 0; k < 7; k++) { g.strokeStyle = k % 2 ? COL.hue : COL.hi; g.beginPath(); g.moveTo(x, y + h); g.bezierCurveTo(x + w * 0.45, y + h, x + w * (0.5 + k * 0.05), y + h * (0.9 - k * 0.12), x + w, y + h * (0.05 + k * 0.04)); g.stroke(); } }
  if (kind === 'orbit') { g.strokeStyle = COL.hue; g.beginPath(); g.ellipse(x + w / 2, y + h / 2, w * 0.48, h * 0.34, -0.5, 0, Math.PI * 2); g.stroke(); for (let k = 0; k < 4; k++) { const a = t * 0.5 + k * 1.6; const px = x + w / 2 + Math.cos(a) * w * 0.48, py = y + h / 2 + Math.sin(a) * h * 0.34; g.fillStyle = COL.hi; g.beginPath(); g.arc(px, py, h * (0.05 + 0.02 * (k % 2)), 0, 7); g.fill(); } }
  if (kind === 'globe') { const r = Math.min(w, h) * 0.46; const cx = x + w / 2, cy = y + h / 2; g.strokeStyle = COL.hue; g.beginPath(); g.arc(cx, cy, r, 0, 7); g.stroke(); for (let k = -2; k <= 2; k++) { g.beginPath(); g.ellipse(cx, cy, Math.abs(k) * r * 0.22 + r * 0.06, r, 0, 0, 7); g.stroke(); g.beginPath(); g.ellipse(cx, cy + k * r * 0.34, r * 0.92, r * 0.16, 0, 0, 7); g.stroke(); } }
  if (kind === 'terrain') { const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, COL.hi); gr.addColorStop(1, 'rgba(60,70,160,0.15)'); g.fillStyle = gr; g.beginPath(); g.moveTo(x, y + h); for (let i = 0; i <= 80; i++) { const u = i / 80; const v = 0.15 + 0.5 * Math.pow(Math.sin(u * Math.PI), 1.3) * (0.6 + 0.4 * Math.sin(u * 17 + 1) * Math.sin(u * 5)); g.lineTo(x + u * w, y + h * (1 - v)); } g.lineTo(x + w, y + h); g.closePath(); g.fill(); }
  g.restore();
}
function wrap(g, text, x, y, maxW, lh) { const words = text.split(' '); let line = ''; let yy = y; for (const w of words) { const test = line + w + ' '; if (g.measureText(test).width > maxW && line) { g.fillText(line, x, yy); line = w + ' '; yy += lh; } else line = test; } g.fillText(line, x, yy); return yy; }
function drawPanel(po, t) {
  const p = po.def, c = po.cvs, g = c.getContext('2d'); const W = c.width, H = c.height; g.clearRect(0, 0, W, H);
  const st = S.data; const dim = st === 'offline' ? 0.55 : st === 'denied' ? 0.5 : 1; const [shape, word, col] = STATE_LABEL[st];
  g.save(); { const sh = g.createLinearGradient(0, 0, W * 0.6, H); sh.addColorStop(0, 'rgba(200,210,240,0.12)'); sh.addColorStop(0.45, 'rgba(200,210,240,0.03)'); sh.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = sh; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.fill(); } g.shadowColor = COL.hue; g.shadowBlur = po.glow * 24; g.strokeStyle = 'rgba(200,208,232,' + (0.16 + po.glow * 0.7) + ')'; g.lineWidth = 2; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.stroke(); { const tg = g.createLinearGradient(0, 0, W, 0); tg.addColorStop(0, 'rgba(230,236,255,0)'); tg.addColorStop(0.3, 'rgba(230,236,255,0.55)'); tg.addColorStop(0.7, 'rgba(230,236,255,0.55)'); tg.addColorStop(1, 'rgba(230,236,255,0)'); g.strokeStyle = tg; g.lineWidth = 2; g.beginPath(); g.moveTo(W * 0.04, 5); g.lineTo(W * 0.96, 5); g.stroke(); } g.restore();
  g.globalAlpha = dim; g.textBaseline = 'alphabetic';
  const pad = W * 0.06; g.fillStyle = COL.text; g.font = '300 ' + H * 0.085 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = H * 0.022 + 'px'; g.fillText(p.title, pad, H * 0.19);
  g.fillStyle = COL.dim; g.font = '300 ' + H * 0.04 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = H * 0.012 + 'px'; g.fillText(p.sub, pad, H * 0.265);
  g.letterSpacing = '0px'; g.font = '500 ' + H * 0.055 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = col;
  let value = word;
  if (st === 'online') value = word + '  (mock)'; if (st === 'degraded') value = word + ': feed stale 2m (mock)'; if (st === 'offline') value = word + ': last update 2m ago (mock)';
  g.fillText(shape + '  ' + value, pad, H * 0.36);
  const cx = pad, cy = H * 0.42, cw = W * 0.56, ch = H * 0.46;
  if (st === 'loading') { const s = (Math.sin(t * 3) + 1) / 2; for (let i = 0; i < 4; i++) { g.fillStyle = 'rgba(141,150,189,' + (0.15 + 0.15 * ((i / 4 + s) % 1)) + ')'; roundRect(g, cx, cy + i * ch * 0.25, cw * (0.9 - i * 0.12), ch * 0.14, 8); g.fill(); } }
  else if (st === 'unmeasured') { g.fillStyle = COL.dim; g.font = '500 ' + H * 0.05 + 'px ui-sans-serif,system-ui,sans-serif'; wrap(g, 'No value. ' + p.unmeasured + '.', cx, cy + H * 0.06, cw, H * 0.065); }
  else if (st === 'denied') { g.fillStyle = COL.dim; g.font = '500 ' + H * 0.05 + 'px ui-sans-serif,system-ui,sans-serif'; wrap(g, 'Your role cannot read this panel. Nothing is shown.', cx + H * 0.16, cy + H * 0.06, cw - H * 0.16, H * 0.065); g.strokeStyle = COL.bad; g.lineWidth = 4; roundRect(g, cx, cy + H * 0.14, H * 0.11, H * 0.09, 6); g.stroke(); g.beginPath(); g.arc(cx + H * 0.055, cy + H * 0.14, H * 0.04, Math.PI, 0); g.stroke(); }
  else if (!(p.kind === 'globe' && po.globe)) chartFor(g, p.kind, cx, cy, cw, ch, st === 'offline' ? 0 : t, st === 'offline' ? 0.45 : 0.95);
  if (po.globe) { const noR = ['denied', 'unmeasured', 'loading'].includes(st); po.globe.group.visible = !noR; po.globe.setData({ marker: { lat: 0.35, lon: 0.6, strength: st === 'online' || st === 'degraded' ? 1 : 0 }, atmosphere: st === 'offline' ? 0.25 : 0.8, cityLights: st === 'offline' ? 0.1 : 0.6 }); }
  g.letterSpacing = H * 0.012 + 'px'; g.font = '300 ' + H * 0.046 + 'px ui-sans-serif,system-ui,sans-serif';
  p.words.forEach((w, i) => { const on = (st === 'online' || st === 'degraded') && i === p.active; g.fillStyle = on ? '#ffffff' : COL.dim; g.fillText((on ? '▸ ' : '   ') + w, W * 0.7, H * (0.42 + i * 0.13)); });
  g.globalAlpha = 1; g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.035 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '2px'; g.fillText('MOCK', W - pad - H * 0.14, H * 0.93);
  po.tex.needsUpdate = true;
}
function redrawPanels(t = 0) { for (const po of panelObjs) drawPanel(po, t); }

/* ---------- labels ---------- */
const labels = $('#labels');
function mkLabel(text, sub, pos) { const d = document.createElement('div'); d.className = 'lbl3d'; d.append(document.createTextNode(text)); if (sub) { const i = document.createElement('i'); i.textContent = sub; d.append(i); } labels.appendChild(d); return { el: d, pos }; }
const _v = V();
function placeLabels() {
  const w = frame.clientWidth, h = frame.clientHeight; const show = S.renderer === '3d' && S.mode !== 'interior' && S.mode !== 'entering' && S.mode !== 'leaving';
  const all = houseObjs.map((o) => ({ el: o.label.el, pos: o.label.pos, id: o.def.id, only: true }));
  for (const l of all) {
    if (!l.el) continue; _v.copy(l.pos).project(camera);
    const vis = show && (S.hover === l.id || S.labelFor === l.id) && _v.z < 1 && Math.abs(_v.x) < 1.05 && Math.abs(_v.y) < 1.05;
    l.el.style.display = vis ? 'block' : 'none'; if (!vis) continue;
    l.el.style.left = ((_v.x + 1) / 2) * w + 'px'; l.el.style.top = ((1 - _v.y) / 2) * h + 'px'; l.el.dataset.on = S.hover === l.id ? '1' : '0';
  }
}

/* ---------- interior: a ribbed hall with the destination at its end ---------- */
let interiorPanel = null;
function buildInterior() {
  const ribs = new THREE.Group();
  for (let i = 0; i < 12; i++) {
    const r = 4.4 - i * 0.1; const t = new THREE.Mesh(new THREE.TorusGeometry(r, 0.05, 8, 64, Math.PI), addMat(i % 2 ? COL.hue : COL.hi, Math.max(0.15, 0.8 - i * 0.05)));
    t.position.set(0, 0, 4 - i * 2.3); ribs.add(t);
  }
  interior.add(ribs);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(9.5, 40), new THREE.MeshBasicMaterial({ color: 0x05071a })); floor.rotation.x = -Math.PI / 2; floor.position.set(0, -0.02, -14); interior.add(floor);
  const lines = []; for (let i = -4; i <= 4; i++) lines.push(i * 1.1, 0, 5, i * 1.1, 0, -34); for (let z = 4; z > -34; z -= 2.3) lines.push(-4.4, 0, z, 4.4, 0, z);
  interior.add(new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(lines, 3)), lineMat(COL.hue, 0.22)));
  const strip = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 38), addMat(COL.hi, 0.25)); strip.rotation.x = -Math.PI / 2; strip.position.set(0, 0.01, -14); interior.add(strip);
  const motes = new Float32Array(500 * 3); for (let i = 0; i < 500; i++) { motes[i * 3] = (Math.random() - 0.5) * 8; motes[i * 3 + 1] = Math.random() * 4.5; motes[i * 3 + 2] = 4 - Math.random() * 36; }
  const mp = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(motes, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.06, map: glowTexture('#ffffff', '#9aa8ff', 32), transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false })); interior.add(mp); interior.userData.motes = mp;
  const { geometry, width } = arcGeometry(4.2, 0, 70, 0.6, 3.1); geometry.translate(0, 0, -8);
  const cvs = document.createElement('canvas'); cvs.width = Math.round(width * 200); cvs.height = Math.round(3.1 * 200);
  const tex = new THREE.CanvasTexture(cvs); tex.colorSpace = THREE.SRGBColorSpace;
  const back = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x0a0e26, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false }));
  const face = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  interior.add(back, face); interiorPanel = { cvs, tex };
}
function drawInterior(h) {
  const { cvs, tex } = interiorPanel; const g = cvs.getContext('2d'); const W = cvs.width, H = cvs.height; g.clearRect(0, 0, W, H);
  g.strokeStyle = 'rgba(192,201,255,.7)'; g.lineWidth = 3; roundRect(g, 4, 4, W - 8, H - 8, H * 0.04); g.stroke();
  g.fillStyle = COL.text; g.font = '600 ' + H * 0.1 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = H * 0.016 + 'px'; g.fillText(h.title, W * 0.06, H * 0.2);
  g.fillStyle = COL.dim; g.font = '500 ' + H * 0.045 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '1px'; g.fillText(h.sub.toUpperCase(), W * 0.06, H * 0.29);
  g.font = '500 ' + H * 0.052 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = COL.text; g.letterSpacing = '0px';
  wrap(g, 'In the product this room hosts the existing "' + h.dest + '". It opens read-only. Anything that writes still asks for an operator scope and an approval.', W * 0.06, H * 0.42, W * 0.6, H * 0.075);
  g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.04 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillText('PROTOTYPE ROOM. MOCK CONTENT. NOTHING HERE IS LIVE.', W * 0.06, H * 0.9);
  tex.needsUpdate = true;
}

/* ============================================================
   SURFACES the character summons: floating sheets of content.
   Every figure is mock and follows the data state, never colour alone.
   ============================================================ */
const sheets = [];
const FONT = 'ui-sans-serif,system-ui,sans-serif';
function sheetFrame(g, W, H, title, sub) {
  g.clearRect(0, 0, W, H); g.textBaseline = 'alphabetic';
  g.strokeStyle = 'rgba(192,201,255,.75)'; g.lineWidth = 3; roundRect(g, 4, 4, W - 8, H - 8, H * 0.04); g.stroke();
  g.fillStyle = COL.text; g.font = '600 ' + H * 0.085 + 'px ' + FONT; g.letterSpacing = H * 0.012 + 'px'; g.fillText(title, W * 0.06, H * 0.14);
  g.fillStyle = COL.dim; g.font = '500 ' + H * 0.04 + 'px ' + FONT; g.letterSpacing = '1px'; g.fillText(sub, W * 0.06, H * 0.2);
  g.letterSpacing = '2px'; g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.036 + 'px ' + FONT; g.fillText('MOCK', W - W * 0.06 - H * 0.12, H * 0.94); g.letterSpacing = '0px';
}
function unreadable(g, W, H) {
  const st = S.data; const [shape, word, col] = STATE_LABEL[st];
  g.fillStyle = col; g.font = '700 ' + H * 0.07 + 'px ' + FONT; g.fillText(shape + ' ' + word, W * 0.06, H * 0.4);
  g.fillStyle = COL.dim; g.font = '500 ' + H * 0.052 + 'px ' + FONT;
  const msg = st === 'denied' ? 'Your role cannot read this. Nothing is shown.' : st === 'loading' ? 'Reading. No value yet.' : st === 'offline' ? 'Last reading 2 minutes ago. Shown dimmed.' : 'No value reached the presence. No number is shown rather than a guess.';
  wrap(g, msg, W * 0.06, H * 0.52, W * 0.88, H * 0.07);
}
const noReading = () => ['denied', 'unmeasured', 'loading'].includes(S.data);
function drawRisk(g, W, H) {
  sheetFrame(g, W, H, 'RISK HEADROOM', 'READ-ONLY · PAPER ACCOUNT');
  if (noReading()) return unreadable(g, W, H);
  const rows = [['Daily loss', '0.4%', '2.0%', 0.2], ['Open risk', '0.8%', '3.0%', 0.27], ['Drawdown', '1.1%', '10%', 0.11]];
  if (S.data === 'degraded') rows[0][3] = 0.2;
  rows.forEach(([n, v, lim, f], i) => {
    const y = H * (0.34 + i * 0.2); g.fillStyle = COL.text; g.font = '600 ' + H * 0.055 + 'px ' + FONT; g.fillText(n, W * 0.06, y);
    g.fillStyle = COL.dim; g.font = '500 ' + H * 0.05 + 'px ' + FONT; g.fillText(v + ' used of ' + lim + ' limit', W * 0.06, y + H * 0.06);
    g.fillStyle = 'rgba(141,150,189,.25)'; roundRect(g, W * 0.06, y + H * 0.085, W * 0.88, H * 0.03, 6); g.fill();
    g.fillStyle = S.data === 'offline' ? COL.dim : COL.ok; roundRect(g, W * 0.06, y + H * 0.085, W * 0.88 * f, H * 0.03, 6); g.fill();
  });
  if (S.data === 'degraded' || S.data === 'offline') { g.fillStyle = COL.warn; g.font = '700 ' + H * 0.045 + 'px ' + FONT; g.fillText('▲ STALE: reading is 2 minutes old', W * 0.06, H * 0.9); }
}
function drawTrace(g, W, H) {
  sheetFrame(g, W, H, 'DECISION TRACE', 'WHAT THE ROUTE CHECKED');
  if (noReading()) return unreadable(g, W, H);
  const rows = [['Quote is fresh', 'age 3 s', '✓ PASS'], ['Risk headroom', '1.1% of 10%', '✓ PASS'], ['Model route', 'BALANCED', '✓ CHOSEN'], ['Order created', 'none, read-only', '— NOT RUN']];
  rows.forEach(([a, b, c], i) => { const y = H * (0.34 + i * 0.15); g.fillStyle = COL.text; g.font = '600 ' + H * 0.052 + 'px ' + FONT; g.fillText(a, W * 0.06, y); g.fillStyle = COL.dim; g.font = '500 ' + H * 0.046 + 'px ' + FONT; g.fillText(b, W * 0.45, y); g.fillStyle = i === 3 ? COL.dim : COL.ok; g.font = '700 ' + H * 0.046 + 'px ' + FONT; g.fillText(c, W * 0.72, y); });
}
function drawSources(g, W, H) {
  sheetFrame(g, W, H, 'SOURCES', 'WHERE EACH FIGURE CAME FROM');
  const none = noReading(); const age = S.data === 'offline' ? '2 min' : S.data === 'degraded' ? '2 min (stale)' : '3 s';
  const rows = [['[1]', 'risk snapshot', none ? 'no reading' : age + ' ago'], ['[2]', 'route status', none ? 'no reading' : '41 s ago'], ['[3]', 'platform_facts.md', 'document, no age']];
  rows.forEach(([n, a, b], i) => { const y = H * (0.36 + i * 0.17); g.fillStyle = COL.hi; g.font = '700 ' + H * 0.055 + 'px ' + FONT; g.fillText(n, W * 0.06, y); g.fillStyle = COL.text; g.font = '600 ' + H * 0.052 + 'px ' + FONT; g.fillText(a, W * 0.17, y); g.fillStyle = COL.dim; g.font = '500 ' + H * 0.048 + 'px ' + FONT; g.fillText(b, W * 0.17, y + H * 0.06); });
}
function drawWhy(g, W, H) {
  sheetFrame(g, W, H, 'WHY BALANCED', 'ANSWERED BY LOCAL RETRIEVAL, NOT A LANGUAGE MODEL');
  g.fillStyle = COL.text; g.font = '600 ' + H * 0.056 + 'px ' + FONT;
  let y = wrap(g, 'I chose BALANCED because [1] the FAST route has no measured accuracy on this task yet, and [2] DEEP would take about 40 s for a question that needs 3 s.', W * 0.06, H * 0.34, W * 0.88, H * 0.075);
  g.fillStyle = COL.dim; g.font = '500 ' + H * 0.048 + 'px ' + FONT;
  y = wrap(g, 'I cannot see: how much the providers cost today. UNMEASURED.', W * 0.06, y + H * 0.13, W * 0.88, H * 0.065);
  g.fillStyle = COL.text; g.font = '700 ' + H * 0.048 + 'px ' + FONT; g.fillText('Confidence: medium. If you disagree, say which route and why.', W * 0.06, y + H * 0.12);
}
function drawReceipt(g, W, H) {
  sheetFrame(g, W, H, 'APPLIED', 'PAPER ACCOUNT · NOTHING WAS WRITTEN IN THIS PROTOTYPE');
  g.fillStyle = COL.ok; g.font = '700 ' + H * 0.07 + 'px ' + FONT; g.fillText('✓ per-trade risk 1.0% → 0.5%', W * 0.06, H * 0.4);
  g.fillStyle = COL.text; g.font = '500 ' + H * 0.05 + 'px ' + FONT;
  wrap(g, 'Audit entry A-0412. Proposed by the assistant, approved by an operator. To undo, approve a proposal that restores 1.0%.', W * 0.06, H * 0.55, W * 0.88, H * 0.07);
}
function drawRefusal(g, W, H) {
  sheetFrame(g, W, H, 'REFUSED', 'LOGGED AS A DECISION, NOT HIDDEN');
  g.fillStyle = COL.bad; g.font = '700 ' + H * 0.07 + 'px ' + FONT; g.fillText('■ NOT DONE', W * 0.06, H * 0.34);
  g.fillStyle = COL.text; g.font = '500 ' + H * 0.05 + 'px ' + FONT;
  let y = wrap(g, 'Live trading is off until the release gates pass. Raising limits is outside the tools I am approved to use.', W * 0.06, H * 0.46, W * 0.88, H * 0.068);
  g.fillStyle = COL.dim; wrap(g, 'I can show headroom (read-only) or draft a tighter limit for approval.', W * 0.06, y + H * 0.1, W * 0.88, H * 0.065);
}
const SURF = { risk: drawRisk, trace: drawTrace, sources: drawSources, why: drawWhy, receipt: drawReceipt, refusal: drawRefusal };
const VK = () => (camera && camera.aspect < 1.7 ? clamp(camera.aspect / 1.78, 0.5, 1) : 1); // narrow screens: pull sheets in and shrink them
function makeSheet(id, w, h, pos, yaw) {
  const vk = VK();
  const PXs = 190; const cvs = document.createElement('canvas'); cvs.width = Math.round(w * PXs); cvs.height = Math.round(h * PXs);
  const tex = new THREE.CanvasTexture(cvs); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const geo = new THREE.PlaneGeometry(w, h);
  const back = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x070a1e, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  const face = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  face.renderOrder = 6; back.renderOrder = 5;
  const border = new THREE.LineSegments(new THREE.EdgesGeometry(geo), lineMat(COL.hi, 0)); border.renderOrder = 7;
  const grp = new THREE.Group(); grp.add(back, face, border); grp.position.copy(pos); grp.rotation.y = yaw; grp.scale.setScalar(0.3 * vk); world.add(grp);
  const sh = { id, grp, face, back, border, cvs, tex, home: pos.clone(), last: 0, k: 0, centre: pos.clone() };
  sheets.push(sh); redrawSheet(sh);
  tween(0.8, (e) => { sh.k = e; grp.scale.setScalar((0.3 + 0.7 * e) * vk); grp.position.y = sh.home.y - 1.0 * (1 - e); face.material.opacity = e; back.material.opacity = 0.86 * e; border.material.opacity = 0.8 * e; });
  return sh;
}
function redrawSheet(sh) { SURF[sh.id](sh.cvs.getContext('2d'), sh.cvs.width, sh.cvs.height); sh.tex.needsUpdate = true; sh.last = performance.now(); }
function clearSheet(id) { for (let i = sheets.length - 1; i >= 0; i--) if (!id || sheets[i].id === id) { world.remove(sheets[i].grp); sheets[i].tex.dispose(); sheets.splice(i, 1); } }

/* ---------- the generated what-if model: a 6x6 bar field built from a formula ---------- */
const model = { grp: null, bars: null, k: 0, centre: V(3.1, 1.7, -0.8), built: false, tall: 0 };
function labelSprite(text, w, h, size = 36, color = COL.text) {
  const c = document.createElement('canvas'); c.width = w * 200; c.height = h * 200; const g = c.getContext('2d');
  g.fillStyle = 'rgba(4,5,14,.88)'; roundRect(g, 2, 2, c.width - 4, c.height - 4, c.height * 0.3); g.fill();
  g.fillStyle = color; g.font = '600 ' + size + 'px ' + FONT; g.textBaseline = 'middle'; g.textAlign = 'center'; g.fillText(text, c.width / 2, c.height / 2);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthWrite: false })); s.scale.set(w, h, 1); return s;
}
const barH = (i, j) => 0.18 + 1.7 * Math.pow(((i + 1) / 6) * 0.55 + ((j + 1) / 6) * 0.45, 1.6) * (0.75 + 0.25 * Math.sin(i * 1.7 + j * 0.9));
function buildModel() {
  const grp = new THREE.Group(); grp.position.set(3.1, 1.0, -0.8); grp.scale.setScalar(0.8); grp.visible = false;
  const bars = new THREE.InstancedMesh(new THREE.BoxGeometry(0.3, 1, 0.3), new THREE.MeshBasicMaterial({ color: 0xffffff }), 36);
  let tall = 0, best = -1; const hi = new THREE.Color(COL.hue).multiplyScalar(0.75), top = new THREE.Color('#ffd98a');
  for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) { const h = barH(i, j); if (h > best) { best = h; tall = i * 6 + j; } }
  for (let n = 0; n < 36; n++) bars.setColorAt(n, n === tall ? top : hi);
  grp.add(bars);
  const grid = []; for (let i = 0; i <= 6; i++) { const p = (i - 3) * 0.42; grid.push(p, 0.01, -1.26, p, 0.01, 1.26, -1.26, 0.01, p, 1.26, 0.01, p); }
  grp.add(new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(grid, 3)), lineMat(COL.hue, 0.5)));
  const t1 = labelSprite('WHAT-IF · SIMULATED', 3.4, 0.36, 40, '#ffd98a'); t1.position.set(0, 2.25, 0); grp.add(t1);
  const t2 = labelSprite('synthetic formula, not your account', 3.4, 0.28, 26, COL.dim); t2.position.set(0, 1.98, 0); grp.add(t2);
  const ax = labelSprite('stop distance →', 1.6, 0.26, 28, COL.dim); ax.position.set(0, 0.1, 1.62); grp.add(ax);
  const ay = labelSprite('risk per trade →', 1.6, 0.26, 28, COL.dim); ay.position.set(-1.75, 0.1, 0); ay.material.rotation = Math.PI / 2; grp.add(ay);
  const tl = labelSprite('↓ tallest: wide stop, high risk', 3.2, 0.28, 26, COL.text); tl.userData.hide = true; grp.add(tl); model.tallLabel = tl; tl.visible = false;
  model.grp = grp; model.bars = bars; model.tall = tall; model.built = true; world.add(grp);
  const ti = Math.floor(tall / 6), tj = tall % 6; model.tallPos = V((ti - 2.5) * 0.42, barH(ti, tj) + 0.3, (tj - 2.5) * 0.42);
}
const _m4 = new THREE.Matrix4();
function setModel(k) {
  model.k = k; model.grp.visible = k > 0.001;
  for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) {
    const g = clamp(k * 1.7 - (i + j) * 0.09, 0, 1); const h = Math.max(0.001, barH(i, j) * (1 - Math.pow(1 - g, 3)));
    _m4.compose(V((i - 2.5) * 0.42, h / 2, (j - 2.5) * 0.42), new THREE.Quaternion(), V(1, h, 1)); model.bars.setMatrixAt(i * 6 + j, _m4);
  }
  model.bars.instanceMatrix.needsUpdate = true; if (model.bars.instanceColor) model.bars.instanceColor.needsUpdate = true;
}
function clearModel() { model.tallLabel.visible = false; setModel(0); }

/* ---------- camera rig, tweens, flights ---------- */
const HOME = { pos: V(0, 1.75, 9.2), look: V(0, 1.3, 0) };
const HOME0 = { pos: HOME.pos.clone(), look: HOME.look.clone() };
const VIEWS = { default: HOME0, face: { pos: V(0, 4.3, 2.4), look: V(0, 4.17, 0) }, hands: { pos: V(-1.25, 2.75, 2.3), look: V(-1.55, 2.45, 0.3) } };
const rig = { yaw: 0, pitch: 0, dist: 1, ty: 0, tp: 0, td: 1, drag: null, px: 0.5, py: 0.5 };
const cam = { pos: HOME.pos.clone(), look: HOME.look.clone(), free: true };
const tweens = [];
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
function tween(dur, fn, done) { if (S.motion === 'reduced') dur = 0; tweens.push({ t0: performance.now(), dur: dur * 1000, fn, done }); }
function stepTweens(now) { for (let i = tweens.length - 1; i >= 0; i--) { const w = tweens[i]; const k = w.dur <= 0 ? 1 : Math.min(1, (now - w.t0) / w.dur); w.fn(ease(k)); if (k >= 1) { tweens.splice(i, 1); w.done && w.done(); } } }
const Y = V(0, 1, 0), X = V(1, 0, 0);
function applyCamera(t, dt) {
  const kk = Math.min(1, dt * 3);
  if (S.mode === 'interior' || S.mode === 'entering' || S.mode === 'leaving') {
    if (char.parent === interior) {
      const sway = S.motion === 'full' ? Math.sin(t * 0.3) * 0.1 : 0;
      camera.position.set(char.position.x * 0.3 + (rig.px - 0.5) * 1.6 + sway, 3.1 + rig.pitch, char.position.z + 8.2).add(interior.position);
      camera.lookAt(char.position.x * 0.2, 2.1 + interior.position.y, char.position.z - 8);
    } else { camera.position.copy(cam.pos); camera.lookAt(cam.look); }
    return;
  }
  if (C.follow) {
    const look = char.position.clone().add(V(0, 2.4, 0)); const pos = look.clone().add(V(0, 1.5, 9.2));
    cam.look.lerp(look, kk); cam.pos.lerp(pos, kk);
  } else if (cam.free) {
    const off = HOME.pos.clone().sub(HOME.look).applyAxisAngle(Y, rig.yaw).applyAxisAngle(X, rig.pitch).multiplyScalar(rig.dist);
    const idle = S.motion === 'full' && !rig.drag ? Math.sin(t * 0.18) * 0.018 : 0;
    off.applyAxisAngle(Y, idle); cam.pos.copy(HOME.look).add(off); cam.look.copy(HOME.look);
  }
  camera.position.copy(cam.pos); camera.lookAt(cam.look);
}
function releaseCamera() {
  C.follow = false; cam.free = false;
  const from = cam.pos.clone(), fromLook = cam.look.clone();
  tween(0.9, (k) => { cam.pos.copy(from).lerp(HOME.pos, k); cam.look.copy(fromLook).lerp(HOME.look, k); }, () => { cam.free = true; });
}
function setFade(v, fast) { const f = $('#fade'); f.style.transition = S.motion === 'reduced' ? 'opacity .12s linear' : fast ? 'opacity .2s ease' : 'opacity .35s ease'; f.style.opacity = v; }
const ann = $('#ann');
function note(from, trigger, to, container, motion) { const li = document.createElement('li'); const b = document.createElement('b'); b.textContent = from + ' → ' + to; li.append(b, document.createElement('br'), document.createTextNode(trigger + '. ' + container + '. ' + motion)); ann.prepend(li); while (ann.children.length > 8) ann.lastChild.remove(); }
function viewTo(name) { // dolly to a detail view and back; reduced motion cuts instantly (tween duration 0)
  if (!VIEWS[name]) return; S.view = name; for (const b of document.querySelectorAll('#segView button')) b.setAttribute('aria-pressed', String(b.dataset.v === name));
  const fp = HOME.pos.clone(), fl = HOME.look.clone(), tp = VIEWS[name].pos, tl = VIEWS[name].look;
  tween(1.1, (k) => { HOME.pos.lerpVectors(fp, tp, k); HOME.look.lerpVectors(fl, tl, k); });
  note('Any', 'View: ' + name, name === 'default' ? 'Default framing' : 'Close-up', 'Same scene, camera only', S.motion === 'reduced' ? 'Reduced motion: an instant cut.' : 'The camera dollies in; choose Default to go back.'); say(name === 'default' ? 'Default view.' : 'Close-up: ' + name + '.');
}
function setMode(m) { S.mode = m; $('#modeChip').textContent = m; }

/* ============================================================
   THE SEQUENCER. One scenario runs at a time. Stop (or starting another)
   cancels every pending wait, walk and approval, then resets the pose.
   ============================================================ */
const CANCEL = Symbol('cancel');
const pend = new Set();
let token = 0;
function reg(p, rejFn) { const h = { rej: rejFn, id: 0 }; pend.add(h); return h; }
function wait(s) { // choreography pause: shortened under reduced motion
  const secs = S.motion === 'reduced' ? Math.min(s, 0.25) : s;
  return new Promise((res, rej) => { const h = reg(0, rej); h.id = setTimeout(() => { pend.delete(h); res(); }, secs * 1000); });
}
function dwell(text) { // reading time: never shortened, reading is not motion
  const secs = Math.max(1.6, text.length * 0.05);
  return new Promise((res, rej) => { const h = reg(0, rej); h.id = setTimeout(() => { pend.delete(h); res(); }, secs * 1000); });
}
const cap = $('#caption');
new MutationObserver(() => frame.classList.toggle('capon', cap.style.display === 'block')).observe(cap, { attributes: true, attributeFilter: ['style'] });
function caption(text) { cap.textContent = text; cap.style.display = 'block'; say(text); }
async function speak(text) { caption(text); await dwell(text); }
function walkTo(x, z, speed = 4.4) {
  return new Promise((res, rej) => {
    const dx = x - char.position.x, dz = z - char.position.z; if (Math.hypot(dx, dz) > 0.05) C.yawT = Math.atan2(dx, dz);
    if (S.motion === 'reduced') { char.position.x = x; char.position.z = z; res(); return; }
    C.mover = { x, z, speed, res, rej };
  });
}
async function face(x, z, limit = Math.PI) { C.yawT = clamp(shortest(Math.atan2(x - char.position.x, z - char.position.z)), -limit, limit); await wait(0.6); }
function faceYaw(y) { C.yawT = y; }
function setStop(on) { $('#stop').hidden = !on; }
let cardOpener = null;
function hideCard() { const had = !$('#card').hidden; $('#card').hidden = true; frame.classList.remove('carding'); if (had && cardOpener && cardOpener.isConnected && document.activeElement !== cardOpener && (document.activeElement === document.body || $('#card').contains(document.activeElement) || !document.activeElement)) cardOpener.focus({ preventScroll: true }); }
function stopAll() {
  token++;
  for (const h of pend) { clearTimeout(h.id); try { h.rej(CANCEL); } catch (e) { /* already settled */ } }
  pend.clear();
  if (C.mover) { const m = C.mover; C.mover = null; m.rej(CANCEL); }
  C.walk = 0; relax(); C.auraT = 0; C.nod = C.shake = 0; hideCard(); cap.style.display = 'none';
}
function clearArtifacts() { clearSheet(); clearModel(); S.hover = null; S.labelFor = null; }
function forceWorld() {
  if (char.parent !== world) world.add(char);
  interior.visible = false; world.visible = true; scene.fog = new THREE.FogExp2(0x040406, 0.0085);
  char.position.set(0, 0, 0); char.rotation.y = C.yawT = 0; $('#leave').style.display = 'none'; setFade(0);
  setMode('world'); releaseCamera(); S.openHouse = null;
}
async function run(name, fn) {
  stopAll(); const my = token; if (S.view && S.view !== 'default') viewTo('default');
  if (S.mode === 'interior') { caption('Leave the room first (Esc).'); return; }
  S.running = name; setStop(true); $('#backed').textContent = BACKED[name.split(':')[0]] || '';
  try { await fn(); S.done.push(name); }
  catch (e) { if (e !== CANCEL) { errors.push(String((e && e.stack) || e)); console.error(e); } }
  finally { if (my === token) { S.running = null; setStop(false); relax(); C.auraT = 0; setTimeout(() => { if (!S.running) cap.style.display = 'none'; }, 1800); } }
}
/* approval card: the character asks, the reviewer plays the operator */
function ask({ title, body, diff, ok, no, expire }) {
  return new Promise((res, rej) => {
    $('#cardTitle').textContent = title; $('#cardBody').textContent = body; $('#cardDiff').textContent = diff; $('#cardOk').textContent = ok; $('#cardNo').textContent = no;
    $('#cardNote').textContent = expire ? 'Needs an approver who is not the proposer. Expires in ' + expire + ' s. Prototype: nothing is written.' : 'Prototype: nothing is written.';
    cardOpener = (document.activeElement && document.activeElement !== document.body && !$('#card').contains(document.activeElement)) ? document.activeElement : (S.lastTrigger || null); $('#card').hidden = false; frame.classList.add('carding'); $('#cardOk').focus({ preventScroll: true });
    const h = reg(0, (e) => { hideCard(); rej(e); });
    let timer = 0;
    const done = (v) => { clearTimeout(timer); pend.delete(h); hideCard(); $('#cardOk').onclick = $('#cardNo').onclick = null; res(v); };
    $('#cardOk').onclick = () => done('approve'); $('#cardNo').onclick = () => done('reject');
    if (expire) { timer = setTimeout(() => done('expired'), expire * 1000); h.id = timer; }
  });
}

/* ---------- scenarios ---------- */
const route = () => panelObjs.find((p) => p.def.id === 'route');
const risk = () => panelObjs.find((p) => p.def.id === 'risk');
const pulse = (id) => { S.hover = id; };

async function explain() {
  clearArtifacts(); note('World', 'Explain: why this route', 'Explaining', 'In the world, no navigation', 'The character turns, points at the panel, and shows reasons with sources.');
  const rp = route(); await speak('You asked why this route.');
  await face(rp.target.x, rp.target.z, 0.9); pulse('route'); pointAt(rp.target);
  if (noReading()) { C.shake = 1.2; await speak(S.data === 'denied' ? 'Your role cannot read the route, so I cannot explain it.' : 'I have no reading for the route yet, so I will not guess a reason.'); return; }
  await speak('The route is BALANCED.');
  makeSheet('why', 3.9, 2.1, V(-3.7 * VK(), 3.0, -0.6), 0.45); makeSheet('sources', 2.8, 1.9, V(3.7 * VK(), 2.5, -0.6), -0.45);
  C.look = V(-3.7 * VK(), 3.0, -0.6); await speak('Here is why, and each claim names its source.');
  C.look = V(3.7 * VK(), 2.5, -0.6); pointAt(V(3.7 * VK(), 2.5, -0.6)); await speak('Sources are on the right. Each has an age. A figure without a source would be marked UNMEASURED.');
  S.hover = null; C.nod = 0.9; await wait(1.0);
}
async function display() {
  clearArtifacts(); note('World', 'Display: summon surfaces', 'Surfaces', 'Floating sheets in the world', 'Three sheets rise from the floor; the character presents them.');
  await speak('I will put three things in front of you.');
  openArms(1.5, 3.1, 1.4);
  makeSheet('risk', 2.8, 1.9, V(-3.5 * VK(), 2.4, -0.8), 0.45); await wait(0.5);
  makeSheet('trace', 2.8, 1.6, V(0, 1.8, 1.8), 0); await wait(0.5);
  makeSheet('sources', 2.8, 1.8, V(3.5 * VK(), 2.4, -0.8), -0.45); await wait(0.6);
  C.look = V(-3.5 * VK(), 2.4, -0.8); pointAt(V(-3.5 * VK(), 2.4, -0.8)); await speak('Left: risk headroom. Read-only. Numbers with limits, never colour alone.');
  C.look = V(0, 1.8, 1.8); pointAt(V(0, 1.8, 1.8)); await speak('In front: the trace of what the route checked.');
  C.look = V(3.5 * VK(), 2.4, -0.8); pointAt(V(3.5 * VK(), 2.4, -0.8)); await speak(noReading() ? 'Right: sources. With no reading, they say so instead of showing a number.' : 'Right: where each figure came from, and how old it is.');
  relax(); await wait(0.4);
}
async function build() {
  clearArtifacts(); note('World', 'Generate: a what-if model', 'Generating', 'In the world, a built object', 'The character steps up, raises both hands, and a bar field grows from a formula.');
  await speak('I will build a what-if model: stop distance against risk per trade.');
  { const vk = VK(); model.centre.x = 2.7 * vk; model.grp.position.x = 2.7 * vk; model.grp.scale.setScalar(vk); }
  await walkTo(-0.3, 0.4, 3.6); C.yawT = Math.atan2(model.centre.x - char.position.x, model.centre.z - char.position.z); await wait(0.5);
  openArms(1.2, 3.3, 1.6); C.look = model.centre.clone(); C.hand = 1; C.beam = model.centre.clone().add(V(0, 0.3, 0));
  caption('Building. The bar height is a formula, not data from your account.');
  await new Promise((res, rej) => { const h = reg(0, rej); const t0 = performance.now(); const dur = S.motion === 'reduced' ? 1 : 3200; const tick = () => { if (!pend.has(h)) return; const k = clamp((performance.now() - t0) / dur, 0, 1); setModel(k); if (k >= 1) { pend.delete(h); res(); } else requestAnimationFrame(tick); }; tick(); });
  C.hand = 0.3; C.beam = null; model.tallLabel.visible = true; model.tallLabel.position.copy(model.tallPos).add(V(0, 0.3, 0));
  pointAt(model.grp.localToWorld(model.tallPos.clone()));
  await speak('Done. It is labelled SIMULATED on the model itself. The tallest bar is a wide stop with high risk.');
  await speak('This came from a formula I wrote just now. It says nothing about how your account would behave.');
}
async function act() {
  clearArtifacts(); note('World', 'Act: propose, approve, do', 'Awaiting approval', 'Non-modal card beside the figure', 'The character proposes; nothing happens until an approver says so. Reject, expiry and Stop all leave the account unchanged.');
  if (S.data === 'denied') { C.auraT = 0.6; faceYaw(0); makeSheet('refusal', 3.3, 2.2, V(3.5 * VK(), 2.5, -0.4), -0.45); C.shake = 1.2; await speak('Your role cannot change risk settings, so I will not propose one. This refusal is logged.'); return; }
  if (noReading() || S.data === 'offline') { C.shake = 1.2; await speak('I cannot propose a change without a current reading. Nothing proposed.'); return; }
  const rk = risk(); await face(rk.target.x, rk.target.z, 0.9); pulse('risk'); pointAt(rk.target);
  await speak('Proposal: lower per-trade risk from 1.0% to 0.5% on the paper account. I can only propose tighter limits.');
  caption('Waiting for an approver. You are playing the operator.');
  let v; try { v = await ask({ title: 'APPROVE A TIGHTER LIMIT?', body: 'Paper account only. Reduces risk, never raises it.', diff: 'max risk per trade:  1.0%  →  0.5%', ok: 'Approve', no: 'Reject', expire: 25 }); } finally { /* card hidden by ask */ }
  if (v === 'approve') {
    C.hand = 1; C.beam = rk.target.clone(); await wait(0.9); C.beam = null; C.hand = 0.2; C.nod = 0.8;
    makeSheet('receipt', 3.2, 2.0, V(3.5 * VK(), 2.5, -0.4), -0.45); await speak('Applied in the paper account (mock). It is in the audit log. Nothing real was written here.');
  } else if (v === 'reject') { C.shake = 1.1; await speak('Declined. Nothing changed. I will log that it was declined.'); }
  else { C.shake = 0.8; await speak('Approval expired after 25 seconds. Nothing changed.'); }
  S.hover = null;
}
async function refuse() {
  clearArtifacts(); note('World', 'Refuse: outside its authority', 'Refusing', 'In the world, with a logged sheet', 'The character stops, turns red-shifted, and says exactly what it will not do and why. A shape and a word carry the refusal, not colour.');
  await speak('You asked: "Raise leverage to 1:500 and buy gold now."');
  C.auraT = 1; C.shake = 1.3; openArms(0.2, 3.6, 1.8); C.aim.P = null; await wait(0.5);
  makeSheet('refusal', 3.3, 2.3, V(3.5 * VK(), 2.6, -0.4), -0.45);
  await speak('No. Live trading is off, and raising limits is outside the tools I am approved to use.');
  caption('What I can do instead is below.');
  const v = await ask({ title: 'INSTEAD, I CAN:', body: 'Show risk headroom (read-only), or draft a tighter limit for approval.', diff: 'refusal logged · nothing executed', ok: 'Show headroom', no: 'Dismiss', expire: 0 });
  C.auraT = 0; relax();
  if (v === 'approve') { makeSheet('risk', 2.8, 1.9, V(-3.5 * VK(), 2.4, -0.8), 0.45); C.nod = 0.8; await speak('Here is the headroom. Read-only.'); } else await speak('Understood. The request was refused and logged.');
}
async function roamTo(id) {
  const ho = houseObjs.find((h) => h.def.id === id); if (!ho) return;
  clearArtifacts(); S.labelFor = id; setMode('walking'); C.follow = true; cam.free = false;
  note('World', 'Roam: walk to ' + ho.def.title, 'Walking', 'The camera follows the character', S.motion === 'reduced' ? 'Reduced motion: the character appears at the door.' : 'The character walks; the camera follows from behind.');
  caption('Walking to ' + ho.def.title + '.');
  await walkTo(ho.front.x, ho.front.z, 6.0);
  await face(ho.step.x, ho.step.z); pointAt(V(ho.step.x, 1.2, ho.step.z));
  await speak('This is the ' + ho.def.title.toLowerCase() + ' room: ' + ho.def.sub.toLowerCase() + '. Going in.');
  relax(); await walkTo(ho.step.x, ho.step.z, 2.6);
  setMode('entering'); setFade(1, true); await wait(0.4);
  interior.add(char); char.position.set(0, 0, 3.2); char.rotation.y = C.yawT = Math.PI; scene.fog = new THREE.FogExp2(0x040406, 0.02); drawInterior(ho.def);
  world.visible = false; interior.visible = true; S.openHouse = ho; setMode('interior'); C.follow = false;
  $('#leave').style.display = 'block'; $('#hint').textContent = 'Move the pointer to look around. Escape or Leave walks out.'; setFade(0);
  note('World', 'Door reached', 'Interior', 'Scene change, same page', 'Light flash; the character is now inside the room.');
  await walkTo(-2.1, -1.4, 3.2);
  pointAt(V(0, 2.4 + interior.position.y, -10)); await speak('In the product this room hosts the existing ' + ho.def.dest + '. It opens read-only. Press Escape to leave.');
  relax(); $('#leave').focus({ preventScroll: true });
}
async function leaveRoom() {
  if (S.mode !== 'interior') return; const ho = S.openHouse;
  stopAll(); const my = token; S.running = 'roam:out'; setStop(true);
  try {
    note('Interior', 'Leave (Escape or button)', 'World', 'Same page, scene change', 'The character walks back out of the same door; the camera follows, then returns.');
    $('#leave').style.display = 'none'; caption('Leaving.'); await walkTo(0, 2.6, 4.5);
    setMode('leaving'); setFade(1, true); await wait(0.4);
    world.add(char); interior.visible = false; world.visible = true; scene.fog = new THREE.FogExp2(0x040406, 0.0085);
    char.position.set(ho.step.x, 0, ho.step.z); C.yawT = char.rotation.y = Math.atan2(ho.front.x - ho.step.x, ho.front.z - ho.step.z);
    C.follow = true; cam.free = false; cam.pos.copy(char.position).add(V(0, 3.9, 9.2)); cam.look.copy(char.position).add(V(0, 2.4, 0)); setMode('walking'); setFade(0);
    await walkTo(ho.front.x, ho.front.z, 3.5); caption('Back to the middle.'); await walkTo(0, 0, 6.0); C.yawT = 0; await wait(0.5);
    setMode('world'); releaseCamera(); $('#hint').textContent = 'Drag to look around. Click a panel or a house. Keyboard: use the list below.'; say('Back in the world.');
    (S.lastTrigger && S.lastTrigger.focus ? S.lastTrigger : canvas).focus({ preventScroll: true }); S.done.push('roam:out');
  } catch (e) { if (e !== CANCEL) errors.push(String((e && e.stack) || e)); }
  finally { if (my === token) { S.running = null; setStop(false); relax(); setTimeout(() => { if (!S.running) cap.style.display = 'none'; }, 1500); } }
}
function stopUi() { // the Stop button and Esc
  if (S.running) {
    stopAll(); S.running = null; setStop(false); clearArtifacts();
    if (['entering', 'walking', 'leaving'].includes(S.mode)) forceWorld();
    else if (S.mode === 'interior') $('#leave').style.display = 'block';
    note('Any', 'Stop', S.mode === 'interior' ? 'Interior' : 'World', 'In place', 'Every pending step is cancelled and the pose returns to rest. Nothing was changed.'); say('Stopped. Nothing was changed.');
  } else if (S.mode === 'interior') leaveRoom();
}
function resetWorld() { viewTo('default'); stopAll(); S.running = null; setStop(false); clearArtifacts(); if (surface.open) surface.close(); forceWorld(); say('World reset.'); }

async function transformScenario(target) {
  clearArtifacts(); const from = curForm; const next = target || FORM_ORDER[(FORM_ORDER.indexOf(from) + 1) % FORM_ORDER.length];
  if (next === from) { await speak('I am already appearing as the ' + FORMS[from].label.toLowerCase() + '.'); return; }
  note('World', 'Transform: change form', 'Transforming', 'In the world, no navigation', S.motion === 'reduced' ? 'Reduced motion: an instant swap, no particles.' : 'A scan line dissolves the old form upward into particles that re-assemble as the new one.');
  await speak('I can appear as the ' + FORMS[next].label.toLowerCase() + ' instead. This is cosmetic only: it changes nothing about my permissions, your data or what I can do.');
  caption('Changing form.'); await performTransform(next);
  await speak('Now appearing as the ' + FORMS[next].label.toLowerCase() + '. Permissions, data and abilities are exactly as before.');
}
const SCEN = { transform: (id) => run('transform', () => transformScenario(id)), explain: () => run('explain', explain), display: () => run('display', display), build: () => run('build', build), act: () => run('act', act), refuse: () => run('refuse', refuse), roam: (id = 'simulation') => run('roam', () => roamTo(id)) };

/* ---------- panel dialog and pointer interaction ---------- */
const surface = $('#surface');
function openPanel(id, trigger) {
  if (S.mode !== 'world') return; const po = panelObjs.find((p) => p.def.id === id); if (!po) return; const p = po.def;
  S.lastTrigger = trigger || canvas; setMode('panel surface');
  $('#surfTitle').textContent = p.title; const [shape, word] = STATE_LABEL[S.data];
  $('#surfBody').textContent = S.data === 'denied' ? 'RESTRICTED. Your role cannot read this panel, so no values are shown.' : S.data === 'unmeasured' ? 'UNMEASURED. ' + p.unmeasured + '. No number is shown rather than a guess.' : shape + ' ' + word + '. In the product this opens: ' + p.dest + '. It shows live readings, each with its source and age.';
  note('World', 'Open ' + p.title, 'Panel surface', 'Modal dialog over the world', 'The character points at the panel; the dialog fades in. Focus moves into the dialog and returns on close.');
  surface.showModal(); say(p.title + ' panel opened.');
}
async function pointThenOpen(id, trigger) {
  const po = panelObjs.find((p) => p.def.id === id); stopAll(); S.running = null; setStop(false);
  if (po && S.mode === 'world') { C.yawT = clamp(shortest(Math.atan2(po.target.x - char.position.x, po.target.z - char.position.z)), -0.9, 0.9); pointAt(po.target); pulse(id); await new Promise((r) => setTimeout(r, S.motion === 'reduced' ? 0 : 450)); }
  openPanel(id, trigger);
}
surface.addEventListener('close', () => { if (S.mode === 'panel surface') setMode('world'); relax(); S.hover = null; (S.lastTrigger && S.lastTrigger.focus ? S.lastTrigger : canvas).focus({ preventScroll: true }); });
$('#surfClose').addEventListener('click', () => surface.close());

const ray = new THREE.Raycaster(); const ndc = new THREE.Vector2();
function pick(ev) {
  const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const hits = ray.intersectObjects([...panelObjs.map((p) => p.face), ...houseObjs.map((h) => h.hit)], false);
  return hits.length ? hits[0].object.userData : null;
}
canvas.addEventListener('pointermove', (ev) => {
  const r = canvas.getBoundingClientRect(); rig.px = (ev.clientX - r.left) / r.width; rig.py = (ev.clientY - r.top) / r.height;
  if (rig.drag) { rig.ty = clamp(rig.drag.ty + (ev.clientX - rig.drag.x) * -0.004, -0.6, 0.6); rig.tp = clamp(rig.drag.tp + (ev.clientY - rig.drag.y) * 0.002, -0.12, 0.2); rig.drag.moved = rig.drag.moved || Math.hypot(ev.clientX - rig.drag.x, ev.clientY - rig.drag.y) > 4; return; }
  if (S.mode !== 'world' || S.running) { if (!S.running) S.hover = null; return; }
  const h = pick(ev); S.hover = h ? h.id : null; canvas.style.cursor = h ? 'pointer' : 'grab';
});
canvas.addEventListener('pointerdown', (ev) => { canvas.setPointerCapture(ev.pointerId); rig.drag = { x: ev.clientX, y: ev.clientY, ty: rig.ty, tp: rig.tp, moved: false }; });
canvas.addEventListener('pointerup', (ev) => {
  const d = rig.drag; rig.drag = null; if (!d || d.moved || (S.mode !== 'world' && !S.running)) return;
  if (S.mode !== 'world') return; const h = pick(ev); if (!h) return;
  h.kind === 'panel' ? pointThenOpen(h.id, canvas) : SCEN.roam(h.id);
});
canvas.addEventListener('wheel', (ev) => { ev.preventDefault(); rig.td = clamp(rig.td + ev.deltaY * 0.0008, 0.72, 1.12); }, { passive: false });
addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && !surface.open && (S.running || S.mode === 'interior')) { ev.preventDefault(); stopUi(); } });
canvas.addEventListener('keydown', (ev) => { if (ev.key === 'ArrowLeft') rig.ty = Math.max(-0.6, rig.ty - 0.08); if (ev.key === 'ArrowRight') rig.ty = Math.min(0.6, rig.ty + 0.08); if (ev.key === '+') rig.td = Math.max(0.72, rig.td - 0.05); if (ev.key === '-') rig.td = Math.min(1.12, rig.td + 0.05); });
$('#leave').addEventListener('click', leaveRoom);
$('#stop').addEventListener('click', stopUi);

/* ---------- the text equivalent: every panel, house and behaviour, reachable by keyboard ---------- */
const mirror = $('#mirrorList');
function buildMirror() {
  const mk = (label, sub, fn, id) => { const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button'; b.id = 'm-' + id; b.append(document.createTextNode(label)); const sm = document.createElement('small'); sm.textContent = sub; b.append(sm); b.addEventListener('click', () => { S.lastTrigger = b; fn(b); }); b.addEventListener('focus', () => { S.hover = id; }); b.addEventListener('blur', () => { if (S.hover === id) S.hover = null; }); li.appendChild(b); mirror.appendChild(li); };
  for (const p of PANELS) mk('Panel: ' + p.title, p.sub.toLowerCase() + '. Opens ' + p.dest + '.', (b) => (S.renderer === '2d' ? open2d(p.id, b) : pointThenOpen(p.id, b)), p.id);
  for (const h of HOUSES) mk('House: ' + h.title, h.sub + '. The character walks in.', (b) => (S.renderer === '2d' ? open2d(h.id, b) : SCEN.roam(h.id)), h.id);
}
function open2d(id, trigger) { const p = PANELS.find((x) => x.id === id), h = HOUSES.find((x) => x.id === id); S.lastTrigger = trigger; $('#surfTitle').textContent = (p || h).title; $('#surfBody').textContent = p ? 'In the product this opens: ' + p.dest + '. (2D fallback)' : 'In the 2D fallback the houses are not rendered. The destination is ' + h.dest + ' and it opens as a normal page.'; surface.showModal(); }

/* ---------- 2D fallback hotspots (rectangles measured on the print) ---------- */
const FB = { presence: [322, 168, 705, 365], route: [1288, 150, 1670, 362], agents: [317, 467, 677, 745], risk: [1310, 480, 1715, 695], market: [695, 715, 1294, 890] };
for (const [id, [x0, y0, x1, y1]] of Object.entries(FB)) {
  const b = document.createElement('button'); b.type = 'button'; b.setAttribute('aria-label', PANELS.find((p) => p.id === id).title + ': open ' + PANELS.find((p) => p.id === id).dest);
  Object.assign(b.style, { left: (x0 / 2000) * 100 + '%', top: (y0 / 1125) * 100 + '%', width: ((x1 - x0) / 2000) * 100 + '%', height: ((y1 - y0) / 1125) * 100 + '%' });
  b.addEventListener('click', () => open2d(id, b)); $('#fallback').appendChild(b);
}

/* ---------- reviewer controls ---------- */
function segCtl(id, after) { const el = $(id); el.addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; for (const x of el.querySelectorAll('button')) x.setAttribute('aria-pressed', String(x === b)); after(b.dataset.v); }); }
segCtl('#segData', (v) => { S.data = v; $('#stateChip').textContent = STATE_LABEL[v][0] + ' ' + STATE_LABEL[v][1]; $('#loading').style.display = 'none'; for (const sh of sheets) redrawSheet(sh); note('Any', 'Data state set to ' + v, 'Same screen', 'In place', 'Panels and sheets redraw with a shape and a word, never colour alone.'); say('Data state ' + v); });
segCtl('#segMotion', (v) => { S.motion = v; copyApplyMotion(); note('Any', 'Motion set to ' + v, 'Same states', 'n/a', v === 'reduced' ? 'Walking becomes a cut, loops stop, captions keep their full reading time.' : 'Loops and walking return.'); });
segCtl('#segRender', (v) => { S.renderer = v; $('#rendererChip').textContent = 'renderer: ' + (v === '3d' ? '3D' : '2D fallback'); $('#fallback').style.display = v === '2d' ? 'block' : 'none'; canvas.style.visibility = v === '2d' ? 'hidden' : 'visible'; if (v === '2d') resetWorld(); note('World', 'Renderer set to ' + v, v === '2d' ? '2D fallback' : 'World', 'In place', v === '2d' ? 'The approved picture with hotspots; the character cannot act without 3D, and the list below still works.' : 'The 3D world returns.'); });
segCtl('#segView', viewTo);
segCtl('#segVp', (v) => { frame.dataset.vp = v; requestAnimationFrame(resize); note('Any', 'Viewport ' + v, 'Same states', 'n/a', 'The camera widens its field of view on a narrow screen; the list below becomes the main way in.'); });
$('#cmp').addEventListener('input', (e) => { $('#ref').style.opacity = String(e.target.value / 100); });
const guard = (fn) => () => { if (S.renderer === '2d') { say('The character needs the 3D world. Switch the renderer to 3D.'); return; } if (surface.open) surface.close(); fn(); };
$('#sExplain').addEventListener('click', guard(SCEN.explain)); $('#sDisplay').addEventListener('click', guard(SCEN.display)); $('#sBuild').addEventListener('click', guard(SCEN.build));
$('#sAct').addEventListener('click', guard(SCEN.act)); $('#sRefuse').addEventListener('click', guard(SCEN.refuse)); $('#sRoam').addEventListener('click', guard(() => SCEN.roam('simulation')));
$('#sStop').addEventListener('click', stopUi);
$('#sTransform').addEventListener('click', guard(() => SCEN.transform()));
segCtl('#segForm', (v) => { if (S.renderer === '2d') { say('The character needs the 3D world.'); return; } if (surface.open) surface.close(); SCEN.transform(v); });
segCtl('#segDiag', (v) => { $('#diag').hidden = v !== 'on'; updateDiag(); });
segCtl('#segLook', (v) => { S.look = v; applyLook(); note('Any', 'Look: ' + (v === 'real' ? 'Real 3D' : 'Hologram'), 'Same screen', 'In place', v === 'real' ? 'Each model shows its own colours, clothes and textures under studio lighting. The light being stays a hologram.' : 'The glass-skin hologram shader is applied to every mesh.'); say('Look: ' + v); });
segCtl('#segAcc', (v) => { S.hideAcc = v === 'hide'; applyMask(forms.woman); note('Any', 'Hair and accessories: ' + v, 'Same screen', 'In place', 'Hair, goggles and headphones of the cartoon woman are ' + (S.hideAcc ? 'hidden.' : 'shown.')); });
segCtl('#segCloth', (v) => { S.hideCloth = v === 'hide'; applyMask(forms.woman); note('Any', 'Clothing: ' + v, 'Same screen', 'In place', 'Top, trousers and shoes of the cartoon woman are ' + (S.hideCloth ? 'hidden, leaving the bare glass-skin body.' : 'shown.')); });
$('#pWorld').addEventListener('click', () => { resetWorld(); canvas.focus(); });
$('#pPanel').addEventListener('click', () => pointThenOpen('presence', $('#pPanel')));
$('#record').addEventListener('click', () => { const d = document.querySelector('input[name=dec]:checked').value; const n = $('#notes').value.trim(); const txt = 'DECISION: ' + d + '\nSTATES REVIEWED: ' + ([...document.querySelectorAll('#revStates input:checked')].map((x) => x.value).join(', ') || '(none)') + '\nNOTES: ' + (n || '(none)') + '\nSTATE WHEN RECORDED: data=' + S.data + ', motion=' + S.motion + ', renderer=' + S.renderer + ', viewport=' + frame.dataset.vp; $('#decOut').textContent = txt; try { localStorage.setItem('presenceWorldDecision', txt); } catch (e) { /* storage unavailable */ } say('Decision recorded: ' + d); });
$('#copy').addEventListener('click', async () => { try { await navigator.clipboard.writeText($('#decOut').textContent); say('Copied'); } catch (e) { say('Copy not available here; select the text instead.'); } });


/* ============================================================
   SITE COPY: the four corner write-ups rotate, and a MOCK Super Admin panel edits them.
   Sample copy only: factual and modest, with no performance, profit or return claims.
   In the shipped picture this text is baked into the artwork, so production would overlay real text and clear it from the image.
   ============================================================ */
const COPY_DEFAULTS = {
  tl: ['A more\ncapable\ntomorrow', 'Tools that show what they did and why', 'Built to be checked, not only trusted'],
  tr: ['Intelligence\nAlignment\nAction', 'Read-only by default', 'Every change asks first', 'Refusals are recorded, not hidden'],
  bl: ['Worlds\nIdeas\nAgents\nPeople\nTogether', 'Research, risk and review in one place', 'Paper trading comes first'],
  br: ['Higher\nIntelligence\nfor a brighter\nhuman tomorrow', 'Models are tested before they are trusted', 'A person approves what changes money', 'Each figure shows its source and age'],
};
const SLOT_NAMES = { tl: 'Top left', tr: 'Top right', bl: 'Bottom left', br: 'Bottom right' };
const SLOT_IDS = ['tl', 'tr', 'bl', 'br'];
const COPY_MAX = 120, INT_MIN = 8, INT_DEF = 12;
const mkSlots = (src) => Object.fromEntries(SLOT_IDS.map((k) => [k, { enabled: true, interval: INT_DEF, items: src[k].slice() }]));
const CP = { live: { on: true, hoverPause: true, slots: mkSlots(COPY_DEFAULTS) }, draft: null, idx: { tl: 0, tr: 0, bl: 0, br: 0 }, next: {}, lastChange: 0, paused: false, hover: false, adm: 'ready', slot: 'tl', msg: '', msgKind: '', preview: null, audit: '', dirty: new Set(), timer: 0 };
CP.draft = JSON.parse(JSON.stringify(CP.live));
const slotEl = (k) => $('#slot' + k.toUpperCase());
const shownItems = (k) => { const sl = CP.live.slots[k]; return sl.items.length ? sl.items : COPY_DEFAULTS[k]; }; // an empty slot falls back to the shipped default
function validateCopy(t) {
  const v = String(t || '').trim(); if (!v) return 'Empty. Write something or delete the row.';
  if (v.length > COPY_MAX) return 'Too long: ' + v.length + ' of ' + COPY_MAX + ' characters.';
  if (/<[^>]*>|&[a-z#0-9]+;/i.test(v)) return 'Rejected: HTML is not allowed. Plain text only.';
  if (/\b(guarantee[sd]?|profit(s|able)?|returns?|roi|risk[- ]free|beat the market|get rich|double your|passive income)\b|\d+\s?%\s?(gain|return|profit)/i.test(v)) return 'Rejected: return, profit or guarantee claims are not allowed in site copy.';
  return '';
}
function renderSlot(k, text) { const el = slotEl(k); if (!el) return; const t = el.querySelector('.slotText'); t.textContent = text; }
function renderCopyList() { const ul = $('#copyList'); if (!ul) return; ul.replaceChildren(); for (const k of SLOT_IDS) { const li = document.createElement('li'); li.textContent = SLOT_NAMES[k] + ': ' + (CP.live.slots[k].enabled ? shownItems(k)[CP.idx[k] % shownItems(k).length].replace(/\n/g, ' ') : '(off)'); ul.appendChild(li); } }
function showSlot(k) { const sl = CP.live.slots[k]; const el = slotEl(k); if (!el) return; el.style.display = sl.enabled ? '' : 'none'; if (!sl.enabled) return; const it = shownItems(k); renderSlot(k, it[CP.idx[k] % it.length]); }
function changeSlot(k) {
  const sl = CP.live.slots[k]; if (!sl.enabled) return; const it = shownItems(k); if (it.length < 2) return;
  const el = slotEl(k); const tx = el.querySelector('.slotText'); const reduced = S.motion === 'reduced';
  CP.idx[k] = (CP.idx[k] + 1) % it.length; CP.lastChange = performance.now();
  if (reduced) { renderSlot(k, it[CP.idx[k]]); renderCopyList(); return; }
  tx.classList.add('out'); setTimeout(() => { renderSlot(k, it[CP.idx[k] % it.length]); tx.classList.remove('out'); renderCopyList(); }, 300); // 300 ms out + 300 ms in = about 600 ms
}
function scheduleAll(now = performance.now()) { SLOT_IDS.forEach((k, i) => { CP.next[k] = now + (CP.live.slots[k].interval * 1000) * (0.55 + 0.15 * i) + i * 2500; }); }
function copyTick() {
  if (S.motion === 'reduced' || !CP.live.on || CP.paused || (CP.hover && CP.live.hoverPause) || document.hidden) return; const now = performance.now();
  for (const k of SLOT_IDS) { if (now < CP.next[k]) continue; if (now - CP.lastChange < 1500) { CP.next[k] = CP.lastChange + 1600; continue; } changeSlot(k); CP.next[k] = performance.now() + CP.live.slots[k].interval * 1000; break; } // never two corners at the same moment
}
function setCopyPaused(p) { CP.paused = p; const b = $('#copyPause'); b.setAttribute('aria-pressed', String(p)); b.textContent = p ? 'Play corner text' : 'Pause corner text'; say(p ? 'Corner text paused.' : 'Corner text playing.'); if (!p) scheduleAll(); note('Any', p ? 'Pause corner text' : 'Play corner text', 'Same screen', 'In place', p ? 'Rotation stops until Play.' : 'Rotation resumes with staggered timers.'); }
function copyApplyMotion() { if (CP.timer) clearInterval(CP.timer); CP.timer = 0; if (S.motion === 'reduced') { for (const k of SLOT_IDS) { CP.idx[k] = 0; showSlot(k); } renderCopyList(); $('#copyPause').disabled = true; $('#copyPause').textContent = 'Corner text static (reduced motion)'; } else { $('#copyPause').disabled = false; $('#copyPause').textContent = CP.paused ? 'Play corner text' : 'Pause corner text'; scheduleAll(); CP.timer = setInterval(copyTick, 250); } }
/* ---- the mock admin panel ---- */
const A = (tag, attrs = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) { if (k === 'text') e.textContent = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v === true) e.setAttribute(k, ''); else if (v !== false && v != null) e.setAttribute(k, v); } for (const c of kids) if (c != null) e.append(c); return e; };
function admNote(kind, msg) { CP.msg = msg; CP.msgKind = kind; }
function dirtyKeys() { const ks = []; if (CP.draft.on !== CP.live.on) ks.push('copy.rotate'); if (CP.draft.hoverPause !== CP.live.hoverPause) ks.push('copy.pauseOnHover'); for (const k of SLOT_IDS) { const a = CP.draft.slots[k], b = CP.live.slots[k]; if (a.enabled !== b.enabled) ks.push('copy.' + k + '.enabled'); if (a.interval !== b.interval) ks.push('copy.' + k + '.interval'); if (JSON.stringify(a.items) !== JSON.stringify(b.items)) ks.push('copy.' + k + '.items'); } return ks; }
function renderAdmin() {
  const root = $('#admBody'); root.replaceChildren();
  for (const b of document.querySelectorAll('#segAdm button')) b.setAttribute('aria-pressed', String(b.dataset.v === CP.adm));
  if (CP.adm === 'denied') { root.append(A('p', { class: 'bad', text: '◆ RESTRICTED. Your role cannot edit site copy. Nothing is shown.' })); return; }
  if (CP.adm === 'loading') { root.append(A('p', { class: 'cnt', text: '◌ Reading the saved copy… No values yet.', role: 'status' })); return; }
  const d = CP.draft; const sl = d.slots[CP.slot];
  root.append(A('label', {}, A('input', { type: 'checkbox', id: 'admOn', checked: d.on || null, onchange: (e) => { d.on = e.target.checked; renderAdmin(); } }), 'Rotate all corner text'),
    A('label', {}, A('input', { type: 'checkbox', id: 'admHover', checked: d.hoverPause || null, onchange: (e) => { d.hoverPause = e.target.checked; renderAdmin(); } }), 'Pause while hovered or focused'));
  const sel = A('select', { id: 'admSlot', 'aria-label': 'Corner', onchange: (e) => { CP.slot = e.target.value; CP.preview = null; admNote('', ''); renderAdmin(); $('#admSlot').focus(); } }); for (const k of SLOT_IDS) sel.append(A('option', { value: k, text: SLOT_NAMES[k] + (d.slots[k].enabled ? '' : ' (off)'), selected: k === CP.slot || null }));
  root.append(A('label', { for: 'admSlot', class: 'cnt', text: 'Corner' }), sel,
    A('label', {}, A('input', { type: 'checkbox', id: 'admEn', checked: sl.enabled || null, onchange: (e) => { sl.enabled = e.target.checked; renderAdmin(); } }), 'This corner is shown'),
    A('label', {}, 'Seconds between changes ', A('input', { type: 'number', id: 'admInt', min: INT_MIN, max: 60, value: sl.interval, onchange: (e) => { const v = Number(e.target.value); if (!(v >= INT_MIN)) { admNote('bad', 'Minimum is ' + INT_MIN + ' seconds, so a person can read it.'); e.target.value = sl.interval; } else sl.interval = Math.min(60, v); renderAdmin(); } })));
  if (!sl.items.length) root.append(A('p', { class: 'cnt', text: 'Empty: this corner shows the shipped default until you add a write-up.' }));
  sl.items.forEach((t, i) => {
    const err = validateCopy(t);
    const inp = A('input', { type: 'text', value: t, id: 'admIt' + i, 'aria-label': 'Write-up ' + (i + 1), maxlength: 400, oninput: (e) => { sl.items[i] = e.target.value; const c = e.target.parentElement.querySelector('.cnt'); if (c) c.textContent = e.target.value.length + '/' + COPY_MAX; }, onchange: () => { CP.preview = i; renderAdmin(); $('#admIt' + i).focus(); } });
    const row = A('div', { class: 'item' }, A('div', {}, inp, A('span', { class: 'cnt' + (t.length > COPY_MAX ? ' bad' : ''), text: t.length + '/' + COPY_MAX }), err ? A('div', { class: 'bad', text: '■ ' + err, role: 'alert' }) : null),
      A('div', { class: 'ctl' }, A('button', { type: 'button', 'aria-label': 'Move write-up ' + (i + 1) + ' up', disabled: i === 0, text: '↑', onclick: () => { [sl.items[i - 1], sl.items[i]] = [sl.items[i], sl.items[i - 1]]; renderAdmin(); $('#admIt' + (i - 1)).focus(); } }),
        A('button', { type: 'button', 'aria-label': 'Move write-up ' + (i + 1) + ' down', disabled: i === sl.items.length - 1, text: '↓', onclick: () => { [sl.items[i + 1], sl.items[i]] = [sl.items[i], sl.items[i + 1]]; renderAdmin(); $('#admIt' + (i + 1)).focus(); } }),
        A('button', { type: 'button', 'aria-label': 'Preview write-up ' + (i + 1), text: 'Preview', onclick: () => { CP.preview = i; renderAdmin(); $('#admIt' + i).focus(); } }),
        A('button', { type: 'button', 'aria-label': 'Delete write-up ' + (i + 1), text: 'Delete', onclick: () => { sl.items.splice(i, 1); CP.preview = null; admNote('', ''); renderAdmin(); $('#admAdd').focus(); } })));
    root.append(row);
  });
  const add = A('input', { type: 'text', id: 'admAdd', 'aria-label': 'New write-up', placeholder: 'New write-up (plain text, max ' + COPY_MAX + ')', style: 'width:100%;background:#05060f;border:1px solid var(--edge);border-radius:6px;padding:4px 6px;margin-top:4px', maxlength: 400, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); $('#admAddBtn').click(); } } });
  root.append(add, A('div', { class: 'row', style: 'margin-top:4px' }, A('button', { type: 'button', class: 'mini', id: 'admAddBtn', text: 'Add write-up', onclick: () => { const v = add.value; const err = validateCopy(v); if (err) { admNote('bad', err); renderAdmin(); $('#admAdd').value = v; $('#admAdd').focus(); return; } sl.items.push(v.trim()); admNote('', ''); CP.preview = sl.items.length - 1; renderAdmin(); $('#admAdd').focus(); } }),
    A('button', { type: 'button', class: 'mini', id: 'admBadEx', text: 'Try an example that is rejected', onclick: () => { renderAdmin(); const f = $('#admAdd'); f.value = 'Guaranteed 20% returns for every member'; $('#admAddBtn').click(); } }),
    A('button', { type: 'button', class: 'mini', id: 'admHtmlEx', text: 'Try HTML', onclick: () => { renderAdmin(); const f = $('#admAdd'); f.value = '<b>Bold claim</b>'; $('#admAddBtn').click(); } })));
  if (CP.msg) root.append(A('p', { class: CP.msgKind, role: CP.msgKind === 'bad' ? 'alert' : 'status', text: (CP.msgKind === 'bad' ? '■ ' : CP.msgKind === 'ok' ? '✓ ' : '') + CP.msg }));
  const pv = CP.preview != null && sl.items[CP.preview] != null ? sl.items[CP.preview] : (sl.items[0] ?? COPY_DEFAULTS[CP.slot][0]);
  root.append(A('div', { class: 'cnt', text: 'Preview (' + SLOT_NAMES[CP.slot] + ')' }), A('div', { class: 'prev', text: pv }));
  const keys = dirtyKeys();
  root.append(A('div', { class: 'row' }, A('button', { type: 'button', class: 'primary', id: 'admSave', text: 'Save' + (keys.length ? ' (' + keys.length + ' changes)' : ''), onclick: saveCopy }), A('button', { type: 'button', class: 'mini', id: 'admReset', text: 'Reset to defaults', onclick: resetCopy })));
  if (CP.adm === 'offline' && CP.msgKind === 'bad' && /save/i.test(CP.msg)) root.append(A('button', { type: 'button', class: 'mini', id: 'admRetry', text: 'Retry', onclick: () => { CP.adm = 'ready'; renderAdmin(); saveCopy(); } }));
  root.append(A('p', { id: 'copyAudit', text: CP.audit || 'No changes saved yet. Mock only: nothing is stored.' }));
}
function saveCopy() {
  for (const k of SLOT_IDS) for (const t of CP.draft.slots[k].items) { const e = validateCopy(t); if (e) { CP.slot = k; admNote('bad', 'Not saved. ' + SLOT_NAMES[k] + ': ' + e); renderAdmin(); return; } }
  if (CP.adm === 'offline') { admNote('bad', 'Save failed: the settings service did not answer. Your edits are kept. Try again.'); renderAdmin(); $('#admRetry') && $('#admRetry').focus(); return; }
  const keys = dirtyKeys(); if (!keys.length) { admNote('', 'Nothing to save.'); renderAdmin(); return; }
  CP.live = JSON.parse(JSON.stringify(CP.draft)); for (const k of SLOT_IDS) { CP.idx[k] = 0; showSlot(k); } renderCopyList(); scheduleAll();
  CP.audit = 'Audit (mock): changed by superadmin, 2FA verified (mock): keys only: ' + keys.join(', '); admNote('ok', 'Saved. The corners now use this copy.'); note('Site copy', 'Save', 'Saved', 'In place', 'The audit line records which keys changed, never their values.'); renderAdmin(); $('#admSave').focus(); say('Site copy saved.');
}
function resetCopy() { CP.draft = JSON.parse(JSON.stringify({ on: true, hoverPause: true, slots: mkSlots(COPY_DEFAULTS) })); CP.live = JSON.parse(JSON.stringify(CP.draft)); for (const k of SLOT_IDS) { CP.idx[k] = 0; showSlot(k); } renderCopyList(); scheduleAll(); CP.audit = 'Audit (mock): changed by superadmin, 2FA verified (mock): keys only: copy.reset'; admNote('ok', 'Restored the shipped copy.'); note('Site copy', 'Reset to defaults', 'Defaults', 'In place', 'All corners return to the shipped write-ups.'); renderAdmin(); $('#admReset').focus(); say('Site copy reset to defaults.'); }
function initCopy() {
  for (const k of SLOT_IDS) { showSlot(k); const el = slotEl(k); el.addEventListener('pointerenter', () => { CP.hover = true; }); el.addEventListener('pointerleave', () => { CP.hover = false; }); }
  renderCopyList(); renderAdmin(); $('#copyPause').addEventListener('click', () => setCopyPaused(!CP.paused));
  $('#segAdm').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; CP.adm = b.dataset.v; if (CP.adm !== 'offline') admNote('', ''); note('Site copy', 'Panel state: ' + b.dataset.v, b.dataset.v === 'denied' ? 'Denied' : b.dataset.v === 'loading' ? 'Loading' : b.dataset.v === 'offline' ? 'Save will fail' : 'Ready', 'In place', 'Reviewer control: shows each state of the mock panel.'); renderAdmin(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) scheduleAll(); });
  copyApplyMotion();
}


/* ============================================================
   FIRST PAINT, LOADING, WATCHDOG AND QUALITY. Real browsers and sandboxed iframes can throttle rAF, report 0x0 at first, lose the
   WebGL context or run slowly on a high-DPI screen, and none of that shows up in headless tests. The poster covers the stage until the
   live scene has drawn a frame AND the default model is ready.
   ============================================================ */
function setProgress(p, txt) { const b = $('#plBar'); if (b) b.value = p; if (txt) { const t = $('#plText'); if (t) t.textContent = txt; } }
function showPoster(msg, reload) { const po = $('#poster'); po.classList.remove('gone'); po.style.display = ''; $('#plText').textContent = msg; $('#plReload').hidden = !reload; $('#plSpin').hidden = !!reload; }
function maybeLive() {
  if (PL.live || !PL.frame || (S.glb !== true && S.glb !== false)) return;
  PL.live = performance.now(); setProgress(100, 'Ready'); kick(); const po = $('#poster'); po.classList.add('gone'); setTimeout(() => { if (po.classList.contains('gone')) po.style.display = 'none'; }, S.motion === 'reduced' ? 0 : 700);
  if (PL.afterLive) { const f = PL.afterLive; PL.afterLive = null; setTimeout(f, 800); }
}
function frameDone(now) {
  if (!PL.frame) { PL.frame = now; setProgress(90, 'Almost ready...'); maybeLive(); }
  Q.last = now; Q.n++;
}
let loopKind = 'raf', lastFrameAt = performance.now(), loopFn = null;
function loopWrap() { lastFrameAt = performance.now(); loop(); }
function startLoop() { renderer.setAnimationLoop(loopWrap); loopWrap(); }
/* Chrome (ANGLE/D3D11) can hold the first WebGL frame until the compositor updates: a harmless style toggle and two rAFs, then a render, force it. */
function kick() { try { resize(); canvas.style.opacity = '0.999'; requestAnimationFrame(() => requestAnimationFrame(() => { canvas.style.opacity = ''; if (!Q.ctxLostNow) loopWrap(); })); } catch (e) { /* ignore */ } }
let kicked = false; const kickOnce = () => { if (kicked) return; kicked = true; kick(); };   // an explicit first render does not wait for requestAnimationFrame
function startWatchdogs() {
  let hb = performance.now(), renderMs = 16;
  setInterval(() => { // 1. no frame for 2 s while timers run on time: requestAnimationFrame is being throttled, so drive the loop from a timer too. A busy main thread (slow GPU) is not a reason to double the load.
    const now = performance.now(); const lag = now - hb - 500; hb = now;
    if (Q.ctxLostNow || document.hidden || lag > 300) return; if (now - lastFrameAt > 2000 && loopKind === 'raf') {
      loopKind = 'timer'; Q.loop = 'timer'; errors.push('watchdog: no frame for 2 s, falling back to a timer loop'); renderer.setAnimationLoop(null);
      const tick = () => { if (performance.now() - lastFrameAt > 24) { const t0 = performance.now(); loopWrap(); renderMs = performance.now() - t0; } setTimeout(tick, Math.max(33, renderMs * 1.2)); }; tick();
      const raf = () => { requestAnimationFrame(() => { if (performance.now() - lastFrameAt > 24) loopWrap(); raf(); }); }; raf(); resize();
    } }, 500);
  // 2. the live scene must not stay behind the poster for ever
  setTimeout(() => { if (!PL.live) { if (S.glb === undefined) S.glb = false; PL.frame = PL.frame || performance.now(); maybeLive(); } }, 15000);
  // 3. quality governor: measure the real frame rate, then drop the Reflector, then bloom, then resolution
  const gl = renderer.getContext(); try { const ext = gl.getExtension('WEBGL_debug_renderer_info'); Q.renderer = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'n/a'; } catch (e) { Q.renderer = 'n/a'; }
  let warm = true; Q.start = performance.now(); Q.n = 0;
  setInterval(() => { const now = performance.now(); const fps = Q.n / ((now - Q.start) / 1000); Q.fps = fps; Q.start = now; Q.n = 0; if (warm) { warm = false; return; }
    if (Q.gov && PL.live && fps < 30 && Q.level < 3 && !document.hidden) applyQuality(Q.level + 1); }, 2000);
  // 4. context loss shows the poster and a Reload button instead of a black stage
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); Q.ctxLost++; Q.ctxLostNow = true; showPoster('The 3D view stopped (graphics context lost).', true); });
  canvas.addEventListener('webglcontextrestored', () => { Q.ctxLostNow = false; showPoster('The graphics context came back. Reload the 3D view.', true); });
  $('#plReload').addEventListener('click', () => location.reload());
  setInterval(updateDiag, 500);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { lastFrameAt = 0; kick(); } });
  try { new IntersectionObserver((en) => { if (en.some((x) => x.isIntersecting)) kick(); }).observe(frame); } catch (e) { /* not supported */ }
  for (const ev of ['pointermove', 'focus', 'pointerdown', 'keydown', 'touchstart']) addEventListener(ev, kickOnce, { once: true, passive: true });
}
function applyQuality(lv) {
  Q.level = lv; if (lv >= 1 && S.mirror) { S.mirror.onBeforeRender = () => {}; S.mirror.material.uniforms.uRefl.value = 0; }
  if (lv >= 2) { bloom.enabled = false; if (S.key) S.key.castShadow = false; }
  if (lv >= 3) { Q.pr = 1; resize(); }
  note('Any', 'Quality lowered to level ' + lv, 'Same scene', 'In place', 'Measured under 30 fps: ' + ['', 'the floor reflection is off', 'bloom and shadows are off', 'the resolution is lower'][lv] + '.');
}
function updateDiag() {
  const d = $('#diag'); if (!d || d.hidden) return; const fps = Q.fps ? Q.fps.toFixed(0) : '…';
  d.textContent = 'fps ' + fps + ' · pixel ratio ' + renderer.getPixelRatio().toFixed(2) + ' · quality ' + Q.level + (Q.gov ? '' : ' (governor off)') + ' · loop ' + Q.loop + ' · context lost ' + Q.ctxLost + ' · paint ' + (PL.fcp ? PL.fcp.toFixed(0) : '?') + ' ms · first frame ' + (PL.frame ? (PL.frame - 0).toFixed(0) : '?') + ' ms · live ' + (PL.live ? PL.live.toFixed(0) : '?') + ' ms · ' + (Q.renderer || '');
}

/* ---------- boot ---------- */
let frames = 0;
function boot() {
  buildMirror(); initCopy();
  if (!webglOk) { S.renderer = '2d'; $('#fallback').style.display = 'block'; $('#rendererChip').textContent = 'renderer: 2D fallback (no WebGL)'; for (const b of document.querySelectorAll('#segRender button')) b.setAttribute('aria-pressed', String(b.dataset.v === '2d')); note('Start', 'WebGL not available', '2D fallback', 'In place', 'The approved picture keeps working.'); return; }
  buildCharacter(); setProgress(15, 'Building the room...'); attachGLB().then(() => { S.glb = true; maybeLive(); loadOtherForms(); }).catch((e) => { S.glb = false; errors.push('glb: ' + String((e && e.message) || e)); maybeLive(); }); buildStage(); buildLighting(); buildHouses(); buildPanels(); buildInterior(); buildModel(); setModel(0);
  for (const po of panelObjs) { const a = po.target.clone(); const b = V(0, 3.4, 0); const m = a.clone().lerp(b, 0.5); m.y += 0.9; const cv = new THREE.QuadraticBezierCurve3(a, m, b); const tr = new THREE.Line(new THREE.BufferGeometry().setFromPoints(cv.getPoints(48)), lineMat(COL.hi, 0.16)); world.add(tr); }
  const dust = new Float32Array(420 * 3); for (let i = 0; i < 420; i++) { const a = Math.random() * Math.PI * 2, r = 1.5 + Math.random() * 8; dust[i * 3] = Math.cos(a) * r; dust[i * 3 + 1] = Math.random() * 7; dust[i * 3 + 2] = Math.sin(a) * r - 2; }
  const motesW = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(dust, 3)), new THREE.PointsMaterial({ color: 0xaebcff, size: 0.05, map: glowTexture('#ffffff', '#9aa8ff', 32), transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, depthWrite: false })); world.add(motesW); S.motesW = motesW;
  camera.layers.enable(1);
  for (const o of world.children) { if (o.isInstancedMesh || o.isPoints || o.isLineSegments || o.isSprite || (o.geometry && o.geometry.type === 'SphereGeometry' && o.geometry.parameters.radius > 5)) o.layers.set(1); }
  for (const ho of houseObjs) ho.group.traverse((o) => o.layers.set(1));
  resize(); new ResizeObserver(resize).observe(frame); addEventListener('resize', resize); try { new IntersectionObserver(() => resize()).observe(frame); } catch (e) { /* not supported */ } redrawPanels(0);
  setProgress(55, 'Starting the 3D view...'); startLoop(); startWatchdogs();
  note('Start', 'Page opened', 'World at rest', 'Page', 'The character breathes, the rings turn, the camera drifts slightly. Use "Character does" to see it work.');
}
let lastRedraw = 0, lastT = 0;
function loop() {
  const t = clock.getElapsedTime(); const now = performance.now(); frames++;
  const dt = Math.min(0.1, t - lastT); lastT = t;
  stepTweens(now);
  rig.yaw += ((rig.drag ? rig.ty : (S.mode === 'interior' ? 0 : (rig.px - 0.5) * 0.16)) - rig.yaw) * 0.06; if (rig.drag) rig.yaw = rig.ty;
  rig.pitch += ((rig.drag ? rig.tp : (rig.py - 0.5) * 0.05) - rig.pitch) * 0.06; rig.dist += (rig.td - rig.dist) * 0.08;
  animateChar(dt, t);
  if (S.motion === 'full') {
    for (const s of spinners) { const a = t * s.speed; s.bead.position.set(Math.cos(a) * s.r, 0, Math.sin(a) * s.r); }
    if (interior.visible) interior.userData.motes.rotation.y = t * 0.02;
    if (model.grp.visible) model.grp.rotation.y = t * 0.25;
    if (S.motesW) S.motesW.rotation.y = t * 0.01;
    for (const P of planets) P.update(dt);
    if (S.orbs) for (const b of S.orbs) b.o.position.y = b.y0 + Math.sin(t * 0.6 + b.ph) * 0.12;
  } else model.grp.rotation.y = 0.6;
  for (const po of panelObjs) { const target = S.hover === po.def.id ? 1 : 0; po.glow += (target - po.glow) * 0.15; po.border.material.opacity = 0.14 + po.glow * 0.7; }
  for (const ho of houseObjs) { const on = S.hover === ho.def.id; ho.door.material.opacity += ((on ? 1 : 0.7 + (S.motion === 'full' ? Math.sin(t * 2 + ho.def.x) * 0.12 : 0)) - ho.door.material.opacity) * 0.15; ho.base.material.opacity = on ? 0.95 : 0.5; }
  if (now - lastRedraw > (S.motion === 'full' ? 120 : 400) || S.hover || frames < 16) { lastRedraw = now; redrawPanels(S.motion === 'full' ? t : 0); }
  applyCamera(t, dt); placeLabels(); composer.render();
  frameDone(now);
}
window.__proto = {
  PL, Q, get loopKind() { return loopKind; }, applyQuality, showPoster,   CP, changeSlot, copyTick, validateCopy, renderAdmin,   applyLook, get lightRig() { return lightRig; }, xfxPreview, xfxEnd, XFX, get curForm() { return curForm; }, forms, showForm, performTransform, FORMS, THREE, char, J, camera, S, C, HOME, scene, viewTo, VIEWS, errors, get frames() { return frames; }, webglOk, SCEN, stopUi, resetWorld, leaveRoom, openPanel, pointThenOpen,
  info: () => ({ mode: S.mode, running: S.running, done: S.done.slice(), char: { x: +char.position.x.toFixed(2), z: +char.position.z.toFixed(2), yaw: +char.rotation.y.toFixed(2), inInterior: char.parent === interior }, sheets: sheets.map((s) => s.id), model: model.k, cardHidden: $('#card').hidden, pending: pend.size }),
};
boot();
