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
  renderer: '3d', look: 'real', residentsOn: true, mode: 'world', hover: null, viewport: 'desktop', lastTrigger: null, openHouse: null, running: null, done: [],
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
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.88; renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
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
const figUniforms = { uTime: { value: 0 }, uA: { value: new THREE.Color(COL.hue) }, uB: { value: new THREE.Color(COL.hi) }, uAmp: { value: 1 }, uLegMin: { value: 0.28 }, uCutLo: { value: -1e4 }, uCutHi: { value: 1e4 } };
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

/* ---- SECONDARY MOTION (inlined from proto/physics/secondary_motion.js, wired per physics/INTEGRATION.md) ---- */
/*
 * secondary_motion.js: secondary motion (hair, cords, loose cloth) for skinned characters.
 *
 * Our own implementation, written from a short design description (Verlet particles pinned to the animated pose,
 * fixed substeps, length lock, angle limit, simple colliders). The idea of "pose-following bone chains with damping,
 * stiffness and collision" is inspired by KawaiiPhysics (https://github.com/pafuhana1213/KawaiiPhysics, MIT):
 *   Copyright (c) 2019-2026 pafuhana1213
 * No source text was copied or translated. If a legal reviewer judges any substantial portion to be derived,
 * the MIT notice above must travel with it. The owner or a legal reviewer decides.
 *
 * No dependency except THREE, which the caller passes in.
 *
 * Per-frame order (the caller owns this): AnimationMixer.update -> aim/look/pose bone logic -> sm.update(dt) -> render.
 * Reduced motion: call sm.setEnabled(false). Bones then keep the animated pose and the module does no work.
 */

const DEG = Math.PI / 180;

/* ---------------- presets: values are fractions or per-second, independent of model scale ---------------- */
const PRESETS = {
  pigtails: { damping: 0.10, stiffness: 0.10, stiffnessTail: 0.6, worldFollow: 0.30, gravity: 0.22, angleLimitDeg: 70, stretch: 0.02, radius: 0.012 },
  hair: { damping: 0.12, stiffness: 0.10, stiffnessTail: 0.5, worldFollow: 0.30, gravity: 0.45, angleLimitDeg: 60, stretch: 0.02, radius: 0.010 },
  tail: { damping: 0.08, stiffness: 0.06, stiffnessTail: 0.6, worldFollow: 0.35, gravity: 0.40, angleLimitDeg: 80, stretch: 0.02, radius: 0.015 },
  cord: { damping: 0.07, stiffness: 0.035, stiffnessTail: 0.7, worldFollow: 0.30, gravity: 0.9, angleLimitDeg: 90, stretch: 0.03, radius: 0.006 },
  looseCloth: { damping: 0.14, stiffness: 0.12, stiffnessTail: 0.5, worldFollow: 0.25, gravity: 0.5, angleLimitDeg: 45, stretch: 0.03, radius: 0.02 },
  ribbon: { damping: 0.06, stiffness: 0.05, stiffnessTail: 0.6, worldFollow: 0.35, gravity: 0.35, angleLimitDeg: 85, stretch: 0.02, radius: 0.008 },
};
/* name pattern -> preset. First match wins. */
const NAME_RULES = [
  [/pig(tail)?|ponytail|braid/i, 'pigtails'], [/hair/i, 'hair'], [/tail/i, 'tail'], [/cord|cable|strap/i, 'cord'],
  [/ribbon|scarf|cape/i, 'ribbon'], [/skirt|hem|cloth/i, 'looseCloth'],
];
/* per-form: which chains to expect. 'auto' builds chains from bone names; [] means this form has no suitable bones. */
const FORM_PRESETS = {
  woman: { chains: 'auto', colliders: 'mixamo' },
  man: { chains: [], colliders: null },        // Cesium Man has 19 joints and no loose parts
  mannequin: { chains: [], colliders: null },  // X Bot has 67 joints and no loose parts
  light: { chains: [], colliders: null },
};

/* ---------------- synthetic chain bones: for meshes whose loose parts are skinned rigidly to one bone ---------------- */
/*
 * Michelle's pigtails are 580 vertices each, skinned 100 percent to the Head bone, and her skeleton has no secondary bones.
 * addSyntheticChains() creates a short chain of bones under a parent bone and re-skins the selected vertices by distance
 * weighting along the chain axis (at most the parent bone plus two neighbouring chain bones per vertex, so the 4 skin slots suffice).
 * Call it right after the glTF is parsed, before the first mixer update and before any twin mesh is bound to the skeleton.
 *   selection: Uint8Array per vertex, 0 = untouched, k = belongs to chain k (1-based)
 *   returns { bones, chains: [{ name, bones }] } and rebinds `mesh` to a new Skeleton that includes the new bones.
 */
function addSyntheticChains({ THREE, mesh, parentBone, selection, boneCount = 4, namePrefix = 'pig', headWeightUntil = 0.12 }) {
  mesh.updateWorldMatrix(true, true);
  const geo = mesh.geometry, pos = geo.attributes.position, si = geo.attributes.skinIndex, sw = geo.attributes.skinWeight;
  const oldSkel = mesh.skeleton, oldBones = oldSkel.bones.slice(), parentIdx = oldBones.indexOf(parentBone);
  if (parentIdx < 0) throw new Error('parent bone is not part of the mesh skeleton');
  const kinds = new Set(); for (let i = 0; i < selection.length; i++) if (selection[i]) kinds.add(selection[i]);
  const newBones = [], chains = [], v = new THREE.Vector3();
  mesh.skeleton.update();                                                  // vertex coordinates of a skinned mesh live in bind space: ask three for the skinned world position instead of using matrixWorld
  const toWorld = (i) => { mesh.getVertexPosition(i, v); return v.applyMatrix4(mesh.matrixWorld).clone(); };
  for (const k of [...kinds].sort()) {
    const ids = []; for (let i = 0; i < selection.length; i++) if (selection[i] === k) ids.push(i);
    const pts = ids.map(toWorld); const head = parentBone.getWorldPosition(new THREE.Vector3());
    let anchor = pts[0], best = Infinity; for (const p of pts) { const d = p.distanceToSquared(head); if (d < best) { best = d; anchor = p.clone(); } }
    let tip = pts[0], far = -1; for (const p of pts) { const d = p.distanceToSquared(anchor); if (d > far) { far = d; tip = p.clone(); } }
    const axis = tip.clone().sub(anchor), len = axis.length(); axis.divideScalar(len || 1);
    const bones = [], names = [];
    for (let b = 0; b < boneCount; b++) {
      const bone = new THREE.Bone(); bone.name = namePrefix + '_' + k + '_' + b; bone.userData.synthetic = true;
      const wp = anchor.clone().addScaledVector(axis, len * (b / (boneCount - 1)) * 0.96);
      (b === 0 ? parentBone : bones[b - 1]).add(bone);
      parentBone.updateWorldMatrix(true, false); if (b > 0) bones[b - 1].updateWorldMatrix(true, false);
      bone.position.copy(bone.parent.worldToLocal(wp.clone())); bone.updateMatrixWorld(true);
      bones.push(bone); names.push(bone.name);
    }
    newBones.push(...bones); chains.push({ name: namePrefix + '_' + k, bones });
    // re-skin by distance along the axis: hat functions over the chain, head share near the root
    const base = oldBones.length + newBones.length - boneCount;
    for (let n = 0; n < ids.length; n++) {
      const t = Math.min(1, Math.max(0, pts[n].clone().sub(anchor).dot(axis) / (len || 1))) * (boneCount - 1);
      const lo = Math.min(boneCount - 2, Math.floor(t)), f = t - lo;
      const hs = t < headWeightUntil * (boneCount - 1) ? 1 - t / (headWeightUntil * (boneCount - 1)) : 0;
      const wlo = (1 - f) * (1 - hs), whi = f * (1 - hs);
      const i = ids[n];
      si.setXYZW(i, parentIdx, base + lo, base + lo + 1, 0); sw.setXYZW(i, hs, wlo, whi, 0);
    }
  }
  si.needsUpdate = sw.needsUpdate = true;
  const bones = oldBones.concat(newBones); const inv = oldSkel.boneInverses.slice();
  mesh.updateWorldMatrix(true, true);
  const headM = parentBone.matrixWorld.clone().multiply(oldSkel.boneInverses[parentIdx]);   // skin matrix of the parent at bind
  for (const b of newBones) { b.updateWorldMatrix(true, false); inv.push(b.matrixWorld.clone().invert().multiply(headM)); }   // a vertex weighted only to a new bone looks the same as one on the parent at bind
  mesh.bind(new THREE.Skeleton(bones, inv), mesh.bindMatrix);
  return { bones: newBones, chains };
}

/* ---------------- the module ---------------- */
function createSecondaryMotion({ THREE, skeleton, config = {} }) {
  const { Vector3, Quaternion, Matrix4 } = THREE;
  const cfg = Object.assign({ form: 'woman', unitsPerMeter: 1, substep: 1 / 60, maxSubsteps: 3, jumpThreshold: 0.5, teleportDistance: 0.6, teleportAngleDeg: 100, enabled: true, mapBoneName: null }, config);
  const form = FORM_PRESETS[cfg.form] || { chains: [], colliders: null };
  const G = 9.8 * cfg.unitsPerMeter;
  const user = { wind: 0, stiffness: null };                    // wind in 0..1, stiffness override (null = preset)
  const S = { frames: 0, msLast: 0, msSum: 0, msMax: 0, stretch: 0, nan: 0, jump: 0, teleports: 0, nodes: 0, chains: 0 };
  let enabled = cfg.enabled, acc = 0, time = 0, dbg = null;

  // scratch objects: nothing is allocated in update()
  const tp = new Vector3(), tq = new Quaternion(), ts = new Vector3(), d1 = new Vector3(), d2 = new Vector3(), qa = new Quaternion(), qb = new Quaternion(), qc = new Quaternion(), vv = new Vector3(), tgt = new Vector3(), wind = new Vector3(), m4 = new Matrix4(), qs = new Quaternion();

  /* ---- chains ---- */
  const chains = [];
  const bones = skeleton.bones;
  function presetFor(name) { for (const [re, p] of NAME_RULES) if (re.test(name)) return p; return 'hair'; }
  function buildChain(path, presetName) {
    const P = Object.assign({}, PRESETS[presetName]);
    const nodes = path.map((bone, i) => ({ bone, parent: i ? null : null, i, restQ: bone.quaternion.clone(), restLen: 0, pos: new Vector3(), prev: new Vector3(), pose: new Vector3(), poseQ: new Quaternion(), lastPose: new Vector3(), radius: P.radius * cfg.unitsPerMeter, ik: 0 }));
    for (let i = 1; i < nodes.length; i++) nodes[i].parent = nodes[i - 1];
    return { name: path[0].name, preset: presetName, P, nodes, synthetic: !!path[0].userData.synthetic, ready: false, lastRoot: new Vector3(), lastRootQ: new Quaternion(), length: 0 };
  }
  function autoChains() {
    const matched = new Set(); const isMatch = (b) => b.isBone && NAME_RULES.some(([re]) => re.test(b.name)) && !/^(mixamorig)?.*(Head|Neck|Spine|Hips|Arm|Hand|Leg|Foot|Toe|Shoulder)/i.test(b.name.replace(/^mixamorig:?/i, '')) || (b.userData && b.userData.synthetic);
    for (const b of bones) if (isMatch(b)) matched.add(b);
    const out = [];
    for (const b of matched) { if (matched.has(b.parent)) continue; // chain roots only
      let best = [b]; const dfs = (n, path) => { const kids = n.children.filter((c) => matched.has(c)); if (!kids.length) { if (path.length > best.length) best = path.slice(); return; } for (const k of kids) { path.push(k); dfs(k, path); path.pop(); } };
      dfs(b, [b]); if (best.length >= 2) out.push(buildChain(best, presetFor(b.name)));
    }
    return out;
  }
  if (form.chains === 'auto') chains.push(...autoChains());
  S.chains = chains.length; S.nodes = chains.reduce((a, c) => a + c.nodes.length, 0);

  /* ---- colliders: head sphere, torso capsule, shoulder spheres, found by Mixamo bone names ---- */
  const colliders = [];
  function findBone(re) { return bones.find((b) => re.test(b.name.replace(/^mixamorig:?/i, ''))); }
  if (form.colliders === 'mixamo') {
    const head = findBone(/^Head$/), top = findBone(/^HeadTop_End$/), neck = findBone(/^Neck$/), sp1 = findBone(/^Spine1$/), sp2 = findBone(/^Spine2$/), la = findBone(/^LeftArm$/), ra = findBone(/^RightArm$/);
    const w = (b) => b.getWorldPosition(new Vector3());
    if (head && top) { head.updateWorldMatrix(true, true); const hl = w(head).distanceTo(w(top)); colliders.push({ type: 'sphere', a: head, b: top, radius: hl * 0.30, k: 0.5, name: 'head' }); }
    if (sp1 && sp2 && neck) { const sl = w(sp1).distanceTo(w(neck)); colliders.push({ type: 'capsule', a: sp1, b: neck, radius: sl * 0.36, name: 'torso' }); }
    if (la) colliders.push({ type: 'sphere', a: la, b: null, radius: (head && top ? w(head).distanceTo(w(top)) : 0.2) * 0.22, name: 'shoulderL' });
    if (ra) colliders.push({ type: 'sphere', a: ra, b: null, radius: (head && top ? w(head).distanceTo(w(top)) : 0.2) * 0.22, name: 'shoulderR' });
    for (const c of colliders) { c.pa = new Vector3(); c.pb = new Vector3(); }
  }
  function updateColliders() { for (const c of colliders) { c.a.updateWorldMatrix(true, false); c.a.getWorldPosition(c.pa); if (c.b) { c.b.updateWorldMatrix(true, false); c.b.getWorldPosition(c.pb); } else c.pb.copy(c.pa); if (c.k !== undefined) c.pa.lerp(c.pb, c.k); } } // k: sphere sits part of the way along a..b
  function collide(p, r) {
    for (const c of colliders) {
      if (c.type === 'sphere') { vv.copy(p).sub(c.pa); const L = vv.length(), R = c.radius + r; if (L < R && L > 1e-6) p.copy(c.pa).addScaledVector(vv, R / L); }
      else { d1.copy(c.pb).sub(c.pa); const t = Math.max(0, Math.min(1, vv.copy(p).sub(c.pa).dot(d1) / (d1.lengthSq() || 1))); d2.copy(c.pa).addScaledVector(d1, t); vv.copy(p).sub(d2); const L = vv.length(), R = c.radius + r; if (L < R && L > 1e-6) p.copy(d2).addScaledVector(vv, R / L); }
    }
  }

  /* ---- pose sampling and state ---- */
  function samplePose(ch) {
    const n0 = ch.nodes[0].bone; n0.parent.updateWorldMatrix(true, false);
    let parentM = n0.parent.matrixWorld;
    for (const nd of ch.nodes) { nd.bone.updateMatrix(); nd.bone.matrixWorld.multiplyMatrices(parentM, nd.bone.matrix); parentM = nd.bone.matrixWorld; m4.copy(parentM).decompose(nd.pose, nd.poseQ, ts); }
  }
  function resetChain(ch) { for (const nd of ch.nodes) { nd.pos.copy(nd.pose); nd.prev.copy(nd.pose); nd.lastPose.copy(nd.pose); } ch.lastRoot.copy(ch.nodes[0].pose); ch.lastRootQ.copy(ch.nodes[0].poseQ); ch.ready = true;
    ch.length = 0; for (let i = 1; i < ch.nodes.length; i++) { ch.nodes[i].restLen = ch.nodes[i].pose.distanceTo(ch.nodes[i - 1].pose); ch.length += ch.nodes[i].restLen; } }

  function reset() { acc = 0; for (const ch of chains) { for (const nd of ch.nodes) if (ch.synthetic) nd.bone.quaternion.copy(nd.restQ); ch.ready = false; } S.teleports++; }
  function setEnabled(on) { if (on && !enabled) reset(); if (!on && enabled) for (const ch of chains) for (const nd of ch.nodes) if (ch.synthetic) nd.bone.quaternion.copy(nd.restQ); enabled = !!on; }
  function setParams(p = {}) { if (p.wind !== undefined) user.wind = Math.max(0, Math.min(1, p.wind)); if (p.stiffness !== undefined) user.stiffness = p.stiffness === null ? null : Math.max(0, Math.min(1, p.stiffness)); }

  function step(ch, h, t) {
    const P = ch.P, n = ch.nodes.length, g = G * P.gravity * h * h;
    wind.set(1, 0.15, 0.35).normalize().multiplyScalar(user.wind * G * 0.9 * h * h);
    for (let i = 1; i < n; i++) {
      const nd = ch.nodes[i], par = nd.parent, u = i / (n - 1);
      const gust = 0.65 + 0.35 * Math.sin(t * 1.9 + i * 0.7);
      vv.copy(nd.pos).sub(nd.prev).multiplyScalar(1 - P.damping); nd.prev.copy(nd.pos); nd.pos.add(vv); nd.pos.y -= g; nd.pos.addScaledVector(wind, gust);
      // spring toward the animated pose, measured from the simulated parent
      tgt.copy(nd.pose).sub(par.pose).add(i === 1 ? par.pose : par.pos); const k = (user.stiffness ?? P.stiffness) * (1 - (1 - P.stiffnessTail) * u); nd.pos.lerp(tgt, k);
      // angle limit around the animated direction
      d1.copy(nd.pose).sub(par.pose); const base = i === 1 ? par.pose : par.pos; d2.copy(nd.pos).sub(base);
      const l1 = d1.length(), l2 = d2.length();
      if (l1 > 1e-6 && l2 > 1e-6) { const cos = Math.max(-1, Math.min(1, d1.dot(d2) / (l1 * l2))), ang = Math.acos(cos), lim = P.angleLimitDeg * DEG; if (ang > lim) { qa.setFromUnitVectors(d1.divideScalar(l1), d2.divideScalar(l2)); qb.identity().slerp(qa, lim / ang); d1.multiplyScalar(l1).applyQuaternion(qb); nd.pos.copy(base).addScaledVector(d1, l2 / l1); } }
      collide(nd.pos, nd.radius);
      // length lock with a small soft stretch
      d2.copy(nd.pos).sub(base); const L = d2.length(), lo = nd.restLen * (1 - P.stretch), hi = nd.restLen * (1 + P.stretch);
      if (L > 1e-9) { const L2 = Math.max(lo, Math.min(hi, L)); nd.pos.copy(base).addScaledVector(d2, L2 / L); }
    }
  }

  function writeBack(ch) {
    const n = ch.nodes.length; ch.nodes[0].bone.parent.getWorldQuaternion(qc);        // world rotation of the chain's parent
    qs.identity();
    for (let i = 0; i < n; i++) {
      const nd = ch.nodes[i];
      if (i < n - 1) {                                                                  // swing that takes the animated segment direction to the simulated one
        const nx = ch.nodes[i + 1]; d1.copy(nx.pose).sub(nd.pose); d2.copy(nx.pos).sub(i === 0 ? nd.pose : nd.pos);
        if (d1.lengthSq() > 1e-12 && d2.lengthSq() > 1e-12) qs.setFromUnitVectors(d1.normalize(), d2.normalize()); else qs.identity();
      }                                                                                 // the tip keeps its parent's swing
      qb.copy(qs).multiply(nd.poseQ);                                                   // desired world rotation
      qa.copy(qc).invert().multiply(qb); nd.bone.quaternion.copy(qa); qc.copy(qb);      // local = inverse(parent world) * desired world
    }
    let pm = ch.nodes[0].bone.parent.matrixWorld;                                        // refresh the chain's matrices so skinning sees the result
    for (const nd of ch.nodes) { nd.bone.updateMatrix(); nd.bone.matrixWorld.multiplyMatrices(pm, nd.bone.matrix); pm = nd.bone.matrixWorld; }
  }

  function update(dt, ctx = {}) {
    if (!enabled || !chains.length) return; const t0 = performance.now(); time += dt;
    dt = Math.min(dt, 0.1); acc += dt; updateColliders();
    for (const ch of chains) {
      if (ch.synthetic) for (const nd of ch.nodes) nd.bone.quaternion.copy(nd.restQ);   // undo last frame's write: synthetic bones are not animated
      samplePose(ch);
      const r = ch.nodes[0];
      if (!ch.ready || ctx.teleport) { resetChain(ch); if (ctx.teleport) S.teleports++; continue; }
      d1.copy(r.pose).sub(ch.lastRoot); const dist = d1.length(); const rot = ch.lastRootQ.angleTo(r.poseQ);
      if (dist > cfg.teleportDistance * cfg.unitsPerMeter * 1.0 + ch.length * 0.8 || rot > cfg.teleportAngleDeg * DEG) { resetChain(ch); S.teleports++; continue; }
      for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i]; nd.pos.addScaledVector(d1, ch.P.worldFollow); nd.prev.addScaledVector(d1, ch.P.worldFollow); }
      ch.lastRoot.copy(r.pose); ch.lastRootQ.copy(r.poseQ);
    }
    let steps = 0; const h = cfg.substep;
    while (acc >= h && steps < cfg.maxSubsteps) { for (const ch of chains) if (ch.ready) step(ch, h, time); acc -= h; steps++; }
    if (steps === cfg.maxSubsteps) acc = 0;
    for (const ch of chains) {
      if (!ch.ready) continue;
      // invariants
      for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i], p = nd.pos;
        if (!(Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.z))) { S.nan++; resetChain(ch); break; }
        const base = i === 1 ? nd.parent.pose : nd.parent.pos; if (Math.abs(p.distanceTo(base) / (nd.restLen || 1) - 1) > 0.05) S.stretch++;
        if (nd.lastPose.lengthSq() && p.distanceTo(nd.lastPose) > cfg.jumpThreshold * cfg.unitsPerMeter) S.jump++; nd.lastPose.copy(p); }
      writeBack(ch);
    }
    if (dbg && dbg.group.visible) dbg.refresh();
    const ms = performance.now() - t0; S.frames++; S.msLast = ms; S.msSum += ms; if (ms > S.msMax) S.msMax = ms;
  }

  /* ---- debug overlay: chains, collider spheres, rest vs simulated ---- */
  function debug(scene) {
    const g = new THREE.Group(); g.name = 'secondaryMotionDebug'; g.renderOrder = 999; scene.add(g);
    const lines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x66ffcc, depthTest: false, transparent: true }));
    const rest = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xffaa44, depthTest: false, transparent: true, opacity: 0.6 }));
    const spheres = colliders.map((c) => { const m = new THREE.Mesh(new THREE.SphereGeometry(c.radius, 12, 8), new THREE.MeshBasicMaterial({ color: 0xff5577, wireframe: true, depthTest: false, transparent: true, opacity: 0.6 })); g.add(m); return m; });
    g.add(lines, rest); lines.frustumCulled = rest.frustumCulled = false;
    dbg = { group: g, refresh() {
      const a = [], b = []; for (const ch of chains) for (let i = 1; i < ch.nodes.length; i++) { const nd = ch.nodes[i]; const p0 = i === 1 ? nd.parent.pose : nd.parent.pos; a.push(p0.x, p0.y, p0.z, nd.pos.x, nd.pos.y, nd.pos.z); b.push(nd.parent.pose.x, nd.parent.pose.y, nd.parent.pose.z, nd.pose.x, nd.pose.y, nd.pose.z); }
      lines.geometry.setAttribute('position', new THREE.Float32BufferAttribute(a, 3)); rest.geometry.setAttribute('position', new THREE.Float32BufferAttribute(b, 3));
      colliders.forEach((c, i) => { spheres[i].position.copy(c.pa); });
    } };
    return dbg.group;
  }
  function stats() { return { enabled, chains: S.chains, nodes: S.nodes, frames: S.frames, msLast: +S.msLast.toFixed(3), msAvg: S.frames ? +(S.msSum / S.frames).toFixed(3) : 0, msMax: +S.msMax.toFixed(3), violations: { stretchOver5pct: S.stretch, nan: S.nan, jumps: S.jump }, teleports: S.teleports, chainNames: chains.map((c) => c.name + ':' + c.preset) }; }
  return { update, reset, setEnabled, setParams, debug, stats, get enabled() { return enabled; }, chains, colliders };
}

const SM = { on: true, kick: false };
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
  box(9, 6, '#bcd0ff', 7, -10, 9, 12); box(3, 12, '#8a6bff', 9, -12, 5, -10); box(3, 12, '#a8aec4', 5, 12, 5, -10); box(14, 2, '#ffffff', 3.5, 0, 16, 2); box(6, 4, '#7c8cff', 3, 11, 3, 10);
  scene.environment = pm.fromScene(es, 0.03).texture; scene.environmentIntensity = 1.2; pm.dispose();
  lightRig = new THREE.Group(); world.add(lightRig);
  const key = new THREE.DirectionalLight(0xd6deef, 2.15); key.position.set(-3.5, 7.5, 7); key.target.position.set(0, 2, 0); key.castShadow = true; S.key = key; key.shadow.mapSize.set(1024, 1024); Object.assign(key.shadow.camera, { left: -4, right: 4, top: 6, bottom: -2, near: 1, far: 22 }); key.shadow.bias = -0.0005; key.shadow.radius = 5; lightRig.add(key, key.target);
  const rim = (col, k, x) => { const l = new THREE.SpotLight(col, k, 26, 0.7, 0.7, 1.4); l.position.set(x, 6, -6); l.target.position.set(0, 2.6, 0); lightRig.add(l, l.target); };
  rim(0x8f8cd8, 200, -4.8); rim(0xc8b8b0, 120, 4.8);
  lightRig.add(new THREE.HemisphereLight(0x7480a8, 0x1c1f28, 0.85)); // ground colour = bounce from the glossy floor and its rings
  { const top = new THREE.SpotLight(0xe2e8f8, 45, 14, 0.5, 0.8, 1.3); top.position.set(0, 7.5, -0.6); top.target.position.set(0, 2.2, 0); lightRig.add(top, top.target); // the oculus light falling on the figure
    const fill = new THREE.PointLight(0xc6ccdc, 7, 12, 1.6); fill.position.set(0, 1.0, 4.5); lightRig.add(fill); }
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
const makeFU = () => ({ uTime: figUniforms.uTime, uA: figUniforms.uA, uB: figUniforms.uB, uCore: figUniforms.uCore, uLow: figUniforms.uLow, uLegMin: figUniforms.uLegMin, uAmp: { value: 1 }, uCutLo: { value: -1e4 }, uCutHi: { value: 1e4 } });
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
  if (id === 'woman') { try { let skm; root.traverse((o) => { if (o.isSkinnedMesh && !skm) skm = o; }); const sel = Uint8Array.from(atob(getB64('michpig')), (c) => c.charCodeAt(0));
    if (skm && sel.length === skm.geometry.attributes.position.count) { const head = root.getObjectByName('mixamorigHead') || root.getObjectByName('mixamorig:Head'); addSyntheticChains({ THREE, mesh: skm, parentBone: head, selection: sel }); } } catch (e) { errors.push('secondary motion chains: ' + e.message); } }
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
  try { F.sm = createSecondaryMotion({ THREE, skeleton: F.surf[0].skeleton, config: { form: id, unitsPerMeter: S0 } }); F.sm.setEnabled(false); } catch (e) { errors.push('secondary motion: ' + e.message); F.sm = null; }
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
  for (const Fx of Object.values(forms)) Fx.sm && Fx.sm.setEnabled(false); if (F && F.sm) F.sm.setEnabled(SM.on && S.motion !== 'reduced' && Q.level < 1); if ($('#smNote')) smApply();
  J.handN = F ? F.handN : PROC.handN; J.handP = F ? F.handP : PROC.handP; J.glowN = F ? F.glowN : PROC.glowN; J.glowP = F ? F.glowP : PROC.glowP;
  const nm = FORMS[id].label; $('#formChip').textContent = 'AI presence form: ' + nm + ' · cosmetic only';
  for (const b of document.querySelectorAll('#segForm button')) b.setAttribute('aria-pressed', String(b.dataset.v === id));
  $('#formNote').textContent = id === 'woman' ? '' : 'Hair and clothing toggles apply to the cartoon woman only.';
  for (const b of document.querySelectorAll('#segAcc button, #segCloth button')) b.disabled = id !== 'woman';
  applyLook();
}
function showForm(id) { // instant swap
  for (const k of Object.keys(forms)) forms[k].root.visible = k === id; J.hips.visible = id === 'light';
  figUniforms.uCutLo.value = -1e4; figUniforms.uCutHi.value = 1e4; for (const k of Object.keys(forms)) { forms[k].fu.uCutLo.value = -1e4; forms[k].fu.uCutHi.value = 1e4; }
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
  if (G.sm && SM.on && !reduced) G.sm.update(dt, { teleport: SM.kick }); SM.kick = false; // secondary motion runs after the aim/look bone logic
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
  ctx.cutOld.uCutLo.value = -1e4; ctx.cutOld.uCutHi.value = 1e4; ctx.cutNew.uCutLo.value = -1e4; ctx.cutNew.uCutHi.value = 0.0; XFX.pts.visible = true; XFX.ring.visible = true; xfxUpdate(0); return ctx;
}
function xfxStep(ctx, k) { const front = 4.9 * smooth(0, 0.55, k), nf = 4.9 * smooth(0.4, 1, k); ctx.cutOld.uCutLo.value = front; ctx.cutNew.uCutHi.value = k < 0.4 ? 0.0 : nf; XFX.ring.position.y = k < 0.5 ? front : nf; XFX.ring.material.opacity = 0.9 * Math.sin(Math.PI * clamp(k, 0, 1)); xfxUpdate(k); }
function xfxEnd(ctx) {
  if (ctx.oldF) ctx.oldF.root.visible = false; else J.hips.visible = false; if (ctx.newF) ctx.newF.root.visible = true; else J.hips.visible = true;
  SM.kick = true;
  for (const u of [ctx.cutOld, ctx.cutNew, figUniforms]) { u.uCutLo.value = -1e4; u.uCutHi.value = 1e4; } XFX.pts.visible = false; XFX.ring.visible = false;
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
/* ---------- M26: planets as geospatial globes. Land outlines are Natural Earth 1:110m (public domain) via world-atlas 2.0.2 (ISC),
   simplified to ~0.8 deg and embedded (no tiles, no network). Events are MOCK fixtures: "MOCK: geo-enrichment not implemented in the app".
   Mapping: lat/lon -> unit sphere x = cos(lat) sin(lon), y = sin(lat), z = cos(lat) cos(lon) (same function as the Risk globe marker). ---------- */
let LAND_RINGS = []; try { LAND_RINGS = JSON.parse(document.getElementById('land-data').textContent).map((r) => { const o = []; for (let i = 0; i < r.length; i += 2) o.push([r[i] / 2, r[i + 1] / 2]); return o; }); } catch (e) { errors.push('land: ' + e.message); }
const geoV = (latDeg, lonDeg, r = 1) => { const la = latDeg * Math.PI / 180, lo = lonDeg * Math.PI / 180; return new THREE.Vector3(r * Math.cos(la) * Math.sin(lo), r * Math.sin(la), r * Math.cos(la) * Math.cos(lo)); };
let LAND_TEX = null;
function landTexture() { if (LAND_TEX) return LAND_TEX; const c = document.createElement('canvas'); c.width = 1024; c.height = 512; const g = c.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, 1024, 512); g.fillStyle = '#fff';
  for (const ring of LAND_RINGS) { g.beginPath(); ring.forEach(([lo, la], i) => { const x = (lo + 180) / 360 * 1024, y = (90 - la) / 180 * 512; i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill('evenodd'); }
  LAND_TEX = new THREE.CanvasTexture(c); LAND_TEX.wrapS = THREE.RepeatWrapping; return LAND_TEX; }
let GEO_LINES = null;
function geoLineGeometries() { if (GEO_LINES) return GEO_LINES; const coast = [], grat = [];
  for (const ring of LAND_RINGS) for (let i = 0; i < ring.length; i++) { const a = ring[i], b = ring[(i + 1) % ring.length]; if (Math.abs(a[0] - b[0]) > 90) continue; const p = geoV(a[1], a[0], 1.004), q = geoV(b[1], b[0], 1.004); coast.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  for (let la = -60; la <= 60; la += 30) for (let lo = -180; lo < 180; lo += 6) { const p = geoV(la, lo, 1.003), q = geoV(la, lo + 6, 1.003); grat.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  for (let lo = -180; lo < 180; lo += 30) for (let la = -84; la < 84; la += 6) { const p = geoV(la, lo, 1.003), q = geoV(la + 6, lo, 1.003); grat.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  const mk = (arr) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); g.computeBoundingSphere(); return g; };
  GEO_LINES = { coast: mk(coast), grat: mk(grat) }; return GEO_LINES; }
// MOCK event fixtures. Categories follow the owner's examples; the security category mirrors the attack-map intents (documentation-range IPs).
const GEO_CATS = { rate: { word: 'Rate decision', col: '#9fb4ff', shape: 'diamond' }, supply: { word: 'Supply disruption', col: '#ffd98a', shape: 'diamond' }, conflict: { word: 'Conflict alert', col: '#ff9a9a', shape: 'diamond' }, attack: { word: 'Attack origin', col: '#ffb27a', shape: 'diamond' } };
const GEO_POOL = [
  ['rate', 'MOCK rate decision fixture', 'North America', 38.9, -77.0, 0.6], ['rate', 'MOCK rate decision fixture', 'Europe', 50.1, 8.7, 0.5], ['rate', 'MOCK rate decision fixture', 'East Asia', 35.7, 139.7, 0.4],
  ['supply', 'MOCK mine output disruption fixture', 'Southern Africa', -26.2, 28.0, 0.7], ['supply', 'MOCK shipping lane disruption fixture', 'Middle East', 26.6, 56.3, 0.8], ['supply', 'MOCK refinery outage fixture', 'South America', -23.5, -46.6, 0.45],
  ['conflict', 'MOCK conflict alert fixture', 'Eastern Europe', 48.5, 35.0, 0.85], ['conflict', 'MOCK conflict alert fixture', 'Horn of Africa', 9.0, 40.0, 0.6], ['conflict', 'MOCK unrest alert fixture', 'South Asia', 28.6, 77.2, 0.5],
  ['attack', 'MOCK probe from 192.0.2.x', 'Western Europe', 52.4, 4.9, 0.55], ['attack', 'MOCK bruteforce from 198.51.100.x', 'South East Asia', 1.35, 103.8, 0.75], ['attack', 'MOCK probe from 203.0.113.x', 'North America', 37.8, -122.4, 0.4],
  ['rate', 'MOCK rate decision fixture', 'Oceania', -33.9, 151.2, 0.35], ['supply', 'MOCK gold vault audit delay fixture', 'Europe', 51.5, -0.1, 0.5], ['conflict', 'MOCK maritime alert fixture', 'East Asia', 22.3, 114.2, 0.65], ['attack', 'MOCK exfil attempt from 198.51.100.x', 'Eastern Europe', 55.8, 37.6, 0.9],
];
const GEO = { events: [], fetchedAt: 0, polls: 0, timer: 0, newIds: new Set(), filter: new Set(Object.keys(GEO_CATS)), windowMin: 0, POLL_S: 15, target: { label: 'platform (mock)', lat: 51.5, lon: -0.1 } };
function geoState() { const st = S.data; if (st === 'denied') return { state: 'denied', reason: 'presence is super admin only (PRESENCE_ROLE); refused, no data' }; if (st === 'unmeasured') return { state: 'not_configured', reason: 'geo feed not configured: geo-enrichment not implemented in the app (MOCK)' }; if (st === 'loading') return { state: 'loading', reason: 'Loading event data...' }; if (st === 'offline') return { state: 'unavailable', reason: 'feed error - retrying in 15 s; last good markers kept and dimmed' };
  const age = (performance.now() - GEO.fetchedAt) / 1000; return age > 3 * GEO.POLL_S || st === 'degraded' ? { state: 'stale', reason: 'last update ' + Math.round(age) + ' s ago (older than 3 polls)' } : { state: 'live', reason: '' }; }
function geoPoll() { // mock poll: same diff as the attack map's marker sync (add / keep / drop), deterministic
  if (S.data === 'offline' || S.data === 'denied' || S.data === 'unmeasured') { geoChanged(); return; }
  const n = Math.min(GEO_POOL.length, 8 + (GEO.polls % 9)); const t0 = Date.now(); const prev = new Set(GEO.events.map((e) => e.id)); const next = [];
  for (let i = 0; i < n; i++) { const k = (i + GEO.polls * 3) % GEO_POOL.length; const [cat, title, region, lat, lon, sev] = GEO_POOL[k]; const id = 'mock-' + k; const old = GEO.events.find((e) => e.id === id);
    next.push(old || { id, cat, title, region, lat, lon, severity: sev, ts: t0 - ((k * 137) % 900) * 1000, source: 'MOCK', mock: true }); }
  GEO.newIds = new Set(next.filter((e) => !prev.has(e.id)).map((e) => e.id)); GEO.events = next; GEO.fetchedAt = performance.now(); GEO.polls++; geoChanged(); }
function geoVisible() { const now = Date.now(); return GEO.events.filter((e) => GEO.filter.has(e.cat) && (!GEO.windowMin || now - e.ts <= GEO.windowMin * 60000)); }
const GEO_LISTENERS = []; function geoChanged() { const st = geoState(); for (const P of planets) if (P.setEvents) P.setEvents(st.state === 'live' || st.state === 'stale' || st.state === 'unavailable' ? geoVisible() : [], st, GEO.newIds); for (const f of GEO_LISTENERS) f(st); }
function geoAgeText() { if (!GEO.fetchedAt) return 'not yet updated'; const s = Math.round((performance.now() - GEO.fetchedAt) / 1000); return 'updated ' + s + ' s ago'; }
function attachGeo(P, o) { // adds land, coastline, graticule and an instanced marker layer to a createPlanet object
  P.uniforms.uGeo.value = 1; P.uniforms.uLandTex.value = landTexture();
  const L = geoLineGeometries(); const coastMat = new THREE.LineBasicMaterial({ color: 0xc9d2ff, transparent: true, opacity: o.coast ?? 0.32, depthWrite: false, fog: false }); const gratMat = new THREE.LineBasicMaterial({ color: 0x8e9ad0, transparent: true, opacity: o.grat ?? 0.12, depthWrite: false, fog: false });
  const coast = new THREE.LineSegments(L.coast, coastMat), grat = new THREE.LineSegments(L.grat, gratMat); coast.raycast = grat.raycast = () => {}; P.spin.add(coast, grat);
  const MAXM = 32; const mk = new THREE.InstancedMesh(new THREE.OctahedronGeometry(o.markR ?? 0.035, 0), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, depthWrite: false, fog: false }), MAXM); mk.count = 0; mk.raycast = () => {}; P.spin.add(mk);
  const ringGeo = new THREE.RingGeometry(0.9, 1, 24); const pulses = []; const tmpM = new THREE.Matrix4(), q = new THREE.Quaternion(), col = new THREE.Color();
  P.geo = { coast, grat, mk, events: [], state: 'loading' };
  P.setEvents = (list, st, newIds) => { const dimAll = st.state === 'unavailable' ? 0.4 : 1; mk.count = Math.min(MAXM, list.length); P.geo.events = list.slice(0, MAXM); P.geo.state = st.state;
    coastMat.opacity = (o.coast ?? 0.32) * (st.state === 'denied' ? 0.3 : 1);
    list.slice(0, MAXM).forEach((e, i) => { const p = geoV(e.lat, e.lon, 1.02); q.setFromUnitVectors(new THREE.Vector3(0, 1, 0), p.clone().normalize()); const s = 0.8 + e.severity * 0.9; tmpM.compose(p, q, new THREE.Vector3(s, s * 1.4, s));
      mk.setMatrixAt(i, tmpM); const age = (Date.now() - e.ts) / 60000; const fade = Math.max(0.25, Math.min(1, 1 - Math.max(0, age - 0.5) / 10)) * dimAll; col.set(GEO_CATS[e.cat].col).multiplyScalar(fade); mk.setColorAt(i, col);
      if (newIds && newIds.has(e.id) && S.motion === 'full' && pulses.length < 8) { const r = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: GEO_CATS[e.cat].col, transparent: true, opacity: 0.8, side: THREE.DoubleSide, depthWrite: false, fog: false })); r.position.copy(geoV(e.lat, e.lon, 1.022)); r.lookAt(r.position.clone().multiplyScalar(2)); r.scale.setScalar(0.04); r.raycast = () => {}; P.spin.add(r); pulses.push({ r, t: 0 }); } });
    mk.instanceMatrix.needsUpdate = true; if (mk.instanceColor) mk.instanceColor.needsUpdate = true; };
  const up0 = P.update; P.update = (dt) => { up0(dt); for (let i = pulses.length - 1; i >= 0; i--) { const pu = pulses[i]; pu.t += dt; const k = pu.t / 1.2; pu.r.scale.setScalar(0.04 * (1 + 2 * k)); pu.r.material.opacity = 0.8 * (1 - k); if (k >= 1) { P.spin.remove(pu.r); pu.r.material.dispose(); pulses.splice(i, 1); } } };
  return P; }
function initGeoPanel() { const box = $('#geoCats'); if (!box) return;
  for (const [k, c] of Object.entries(GEO_CATS)) { const lab = document.createElement('label'); lab.className = 'inl'; const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = true; cb.value = k; cb.addEventListener('change', () => { cb.checked ? GEO.filter.add(k) : GEO.filter.delete(k); geoChanged(); }); const sw = document.createElement('span'); sw.textContent = '\u25c6 '; sw.style.color = c.col; sw.setAttribute('aria-hidden', 'true'); lab.append(cb, ' ', sw, c.word); box.append(lab); }
  $('#geoWin').addEventListener('change', (e) => { GEO.windowMin = +e.target.value; geoChanged(); });
  GEO_LISTENERS.push(renderGeoList); renderGeoList(geoState()); }
function renderGeoList(st) { const se = $('#geoState'); if (!se) return; se.dataset.s = st.state; se.textContent = 'state: ' + st.state.toUpperCase().replace('_', ' ') + (st.reason ? ' (' + st.reason + ')' : ''); const tb = $('#geoRows'); tb.replaceChildren();
  const rows = st.state === 'live' || st.state === 'stale' || st.state === 'unavailable' ? geoVisible() : [];
  if (!rows.length) { const tr = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = 7; td.textContent = st.state === 'live' || st.state === 'stale' ? 'No events in this filter (MOCK feed active).' : 'Unavailable: ' + st.reason; tr.append(td); tb.append(tr); return; }
  for (const e of rows.slice().sort((a, b) => b.ts - a.ts)) { const tr = document.createElement('tr'); tr.dataset.id = e.id; for (const v of [GEO_CATS[e.cat].word, e.title, e.region, Math.round(e.severity * 100) + '%', Math.round((Date.now() - e.ts) / 60000) + ' min', 'MOCK']) { const td = document.createElement('td'); td.textContent = v; tr.append(td); }
    const td = document.createElement('td'); const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = 'Show'; b.setAttribute('aria-label', 'Show ' + GEO_CATS[e.cat].word + ' in ' + e.region + ' on the world map'); b.addEventListener('click', () => { if (!WMAP.view && WMAP.mode !== 'forward') mapTravel(true); mapSelect(e.id); }); td.append(b); tr.append(td); tb.append(tr); } if (typeof renderMapSel === 'function') renderMapSel(); }
function initGeo() { geoPoll(); GEO.timer = setInterval(geoPoll, GEO.POLL_S * 1000); setInterval(() => { const el = $('#geoAge'); if (el) el.textContent = geoAgeText(); const st = geoState(); const se = $('#geoState'); if (se && se.dataset.s !== st.state) { geoChanged(); } }, 1000); }

/* ---------- M27: world map layer behind the AI. A flat equirectangular map (same embedded Natural Earth land, same MOCK events as the
   globes) stands behind the figure, faint until visited. The camera can travel to it; the presence can summon it forward as a panel and send
   it back. Click or Enter selects an event; the HTML table is the text equivalent. MOCK: geo-enrichment not implemented in the app. ---------- */
const WMAP = { mesh: null, cvs: null, tex: null, mode: 'back', view: false, sel: null, hover: null, BACK: { pos: V(0, 5.0, -21.5), scale: 1, op: 0.14 }, FWD: { pos: V(1.85, 2.05, 4.7), scale: 0.2, op: 0.97, yaw: -0.3 }, W: 16, H: 8, k: 0 };
const mapXY = (lat, lon, w, h) => [(lon + 180) / 360 * w, (90 - lat) / 180 * h];
function gcPoints(a, b, n = 48) { const A = geoV(a.lat, a.lon), B = geoV(b.lat, b.lon); const om = Math.acos(Math.max(-1, Math.min(1, A.dot(B)))); const out = [];
  for (let i = 0; i <= n; i++) { const t = i / n; const s = Math.sin(om) || 1; const p = A.clone().multiplyScalar(Math.sin((1 - t) * om) / s).add(B.clone().multiplyScalar(Math.sin(t * om) / s)); out.push([Math.asin(p.y) * 180 / Math.PI, Math.atan2(p.x, p.z) * 180 / Math.PI]); } return out; }
function drawWorldMap() { if (!WMAP.cvs) return; const c = WMAP.cvs, g = c.getContext('2d'), W = c.width, H = c.height; const st = geoState();
  g.clearRect(0, 0, W, H); g.fillStyle = 'rgba(8,10,20,0.92)'; g.fillRect(0, 0, W, H);
  g.strokeStyle = 'rgba(142,154,208,0.18)'; g.lineWidth = 1; for (let lo = -180; lo <= 180; lo += 30) { const [x] = mapXY(0, lo, W, H); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); } for (let la = -60; la <= 60; la += 30) { const [, y] = mapXY(la, 0, W, H); g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
  g.strokeStyle = 'rgba(142,154,208,0.32)'; { const [x] = mapXY(0, 0, W, H); const [, y] = mapXY(0, 0, W, H); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
  g.fillStyle = 'rgba(122,136,180,0.38)'; g.strokeStyle = 'rgba(201,210,255,0.55)'; g.lineWidth = 1.5;
  for (const ring of LAND_RINGS) { g.beginPath(); let prev = null; ring.forEach(([lo, la], i) => { const [x, y] = mapXY(la, lo, W, H); if (!i || (prev && Math.abs(prev - lo) > 180)) g.moveTo(x, y); else g.lineTo(x, y); prev = lo; }); g.closePath(); g.fill('evenodd'); g.stroke(); }
  const show = st.state === 'live' || st.state === 'stale' || st.state === 'unavailable'; const ev = show ? geoVisible() : []; const dim = st.state === 'unavailable' ? 0.4 : 1;
  // arcs: attack origin -> platform target (great circle, capped at 40), then markers
  let arcs = 0; for (const e of ev) { if (e.cat !== 'attack' || arcs >= 40) continue; arcs++; g.strokeStyle = GEO_CATS.attack.col; g.globalAlpha = 0.5 * dim; g.lineWidth = 2.5; g.beginPath(); let pl = null; for (const [la, lo] of gcPoints(e, GEO.target)) { const [x, y] = mapXY(la, lo, W, H); if (pl === null || Math.abs(pl - lo) > 180) g.moveTo(x, y); else g.lineTo(x, y); pl = lo; } g.stroke(); }
  g.globalAlpha = 1; { const [x, y] = mapXY(GEO.target.lat, GEO.target.lon, W, H); g.strokeStyle = '#eef1fa'; g.lineWidth = 3; g.strokeRect(x - 9, y - 9, 18, 18); g.fillStyle = '#eef1fa'; g.font = '600 22px ui-sans-serif,system-ui,sans-serif'; g.fillText(GEO.target.label, x + 14, y + 8); }
  for (const e of ev) { const [x, y] = mapXY(e.lat, e.lon, W, H); const s = 10 + e.severity * 12; const age = (Date.now() - e.ts) / 60000; const fade = Math.max(0.25, Math.min(1, 1 - Math.max(0, age - 0.5) / 10)) * dim;
    g.globalAlpha = fade; g.fillStyle = GEO_CATS[e.cat].col; g.beginPath(); g.moveTo(x, y - s); g.lineTo(x + s * 0.7, y); g.lineTo(x, y + s); g.lineTo(x - s * 0.7, y); g.closePath(); g.fill();
    if (e.severity >= 0.7) { g.strokeStyle = GEO_CATS[e.cat].col; g.lineWidth = 3; g.beginPath(); g.arc(x, y, s + 8, 0, 7); g.stroke(); }
    if (WMAP.sel === e.id) { g.globalAlpha = 1; g.strokeStyle = '#ffffff'; g.lineWidth = 4; g.beginPath(); g.arc(x, y, s + 16, 0, 7); g.stroke(); g.fillStyle = '#ffffff'; g.font = '600 26px ui-sans-serif,system-ui,sans-serif'; g.fillText(GEO_CATS[e.cat].word + ': ' + e.region, x + s + 20, y - 6); } }
  g.globalAlpha = 1; g.fillStyle = 'rgba(5,6,15,0.85)'; g.fillRect(0, 0, W, 64); g.fillStyle = '#eef1fa'; g.font = '600 30px ui-sans-serif,system-ui,sans-serif'; g.fillText('WORLD MAP', 24, 42); g.font = '500 22px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = st.state === 'live' ? '#9fe8c0' : '#ffd98a';
  g.fillText(st.state.toUpperCase().replace('_', ' ') + ' · ' + ev.length + ' events · ' + geoAgeText() + (st.reason ? ' · ' + st.reason : ''), 230, 40); g.fillStyle = '#ffd98a'; g.textAlign = 'right'; g.fillText('MOCK: geo-enrichment not implemented in the app', W - 24, 40); g.textAlign = 'left';
  g.fillStyle = '#8d96bd'; g.font = '500 18px ui-sans-serif,system-ui,sans-serif'; g.fillText('Land: Natural Earth 1:110m (public domain) via world-atlas (ISC). SOURCE GET /api/security/attacks + /api/news/geopolitical/events (not bound) · MOCK', 24, H - 16);
  if (!show) { g.fillStyle = 'rgba(5,6,15,0.7)'; g.fillRect(W * 0.25, H * 0.42, W * 0.5, 120); g.fillStyle = '#eef1fa'; g.font = '600 30px ui-sans-serif,system-ui,sans-serif'; g.textAlign = 'center'; g.fillText('Unavailable', W / 2, H * 0.42 + 48); g.font = '500 22px ui-sans-serif,system-ui,sans-serif'; g.fillText(st.reason, W / 2, H * 0.42 + 88); g.textAlign = 'left'; }
  WMAP.tex.needsUpdate = true; const lab = $('#gl'); }
function buildWorldMap() { const c = document.createElement('canvas'); c.width = 2048; c.height = 1024; WMAP.cvs = c; WMAP.tex = new THREE.CanvasTexture(c); WMAP.tex.colorSpace = THREE.SRGBColorSpace; WMAP.tex.anisotropy = 8;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(WMAP.W, WMAP.H), new THREE.MeshBasicMaterial({ map: WMAP.tex, transparent: true, opacity: WMAP.BACK.op, depthWrite: false, side: THREE.FrontSide, fog: false }));
  m.position.copy(WMAP.BACK.pos); m.renderOrder = 1; m.userData = { kind: 'worldmap' }; world.add(m); WMAP.mesh = m;
  const frameM = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(WMAP.W, WMAP.H)), new THREE.LineBasicMaterial({ color: 0x8e98c0, transparent: true, opacity: 0.25 })); frameM.raycast = () => {}; m.add(frameM); WMAP.frame = frameM;
  GEO_LISTENERS.push(() => { drawWorldMap(); renderMapSel(); }); drawWorldMap(); }
function mapSetMode(mode) { if (!WMAP.mesh || WMAP.mode === mode) return; WMAP.mode = mode; const from = WMAP.k, to = mode === 'forward' ? 1 : 0; tween(0.8, (k) => { WMAP.k = from + (to - from) * k; }, () => { WMAP.k = to; });
  say(mode === 'forward' ? 'World map summoned forward as a panel.' : 'World map sent back behind the presence.'); note('World', mode === 'forward' ? 'Summon world map' : 'Send map back', 'Same page', 'In place', 'The map moves between the layer behind the AI and a panel in front.'); renderMapCtl(); }
function mapTravel(on) { WMAP.view = on; if (on && WMAP.mode === 'forward') mapSetMode('back'); say(on ? 'Travelled to the world map. Arrow keys or Tab through the list to choose an event; Return to the AI goes back.' : 'Back with the presence.'); renderMapCtl(); }
function mapSelect(id) { WMAP.sel = id; drawWorldMap(); renderMapSel(); if (WMAP.view || WMAP.mode === 'forward') incidentOpen(id, 'map'); const e = GEO.events.find((x) => x.id === id); if (e) say('Selected ' + GEO_CATS[e.cat].word + ', ' + e.region + ', severity ' + Math.round(e.severity * 100) + ' percent, MOCK.'); }
function mapStep(d) { const ev = geoVisible(); if (!ev.length) return; const i = ev.findIndex((e) => e.id === WMAP.sel); mapSelect(ev[(i + d + ev.length) % ev.length].id); }
function renderMapSel() { const el = $('#mapSel'); if (!el) return; const e = GEO.events.find((x) => x.id === WMAP.sel); el.textContent = e ? 'Selected: ' + GEO_CATS[e.cat].word + ' · ' + e.title + ' · ' + e.region + ' · lat ' + e.lat + ', lon ' + e.lon + ' · severity ' + Math.round(e.severity * 100) + '% · ' + Math.round((Date.now() - e.ts) / 60000) + ' min ago · source MOCK' : 'No event selected.';
  document.querySelectorAll('#geoRows tr').forEach((tr) => tr.classList.toggle('sel', tr.dataset.id === WMAP.sel)); }
function renderMapCtl() { const a = $('#mapTravel'); if (!a) return; a.textContent = WMAP.view ? 'Return to the AI' : 'Travel to the world map'; a.setAttribute('aria-pressed', String(WMAP.view)); const b = $('#mapFwd'); b.textContent = WMAP.mode === 'forward' ? 'Send the map back' : 'Summon the map forward'; b.setAttribute('aria-pressed', String(WMAP.mode === 'forward')); }
function updateWorldMap() { if (!WMAP.mesh) return; const k = ease(WMAP.k); WMAP.mesh.position.lerpVectors(WMAP.BACK.pos, WMAP.FWD.pos, k); WMAP.mesh.scale.setScalar(WMAP.BACK.scale + (WMAP.FWD.scale - WMAP.BACK.scale) * k); WMAP.mesh.rotation.y = WMAP.FWD.yaw * k;
  WMAP.mesh.material.opacity = WMAP.view ? 0.97 : WMAP.BACK.op + (WMAP.FWD.op - WMAP.BACK.op) * k; WMAP.frame.material.opacity = WMAP.view || k > 0.5 ? 0.6 : 0.25; const front = k > 0.5; WMAP.mesh.material.depthWrite = front; WMAP.mesh.renderOrder = front ? 12 : 1; }
function mapPick(ev) { if (!WMAP.mesh || (!WMAP.view && WMAP.mode !== 'forward')) return null; const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera);
  const hit = ray.intersectObject(WMAP.mesh, false)[0]; if (!hit || !hit.uv) return null; const lon = hit.uv.x * 360 - 180, lat = hit.uv.y * 180 - 90; let best = null, bd = 1e9;
  for (const e of geoVisible()) { const d = Math.hypot(e.lon - lon, (e.lat - lat) * 2); if (d < bd) { bd = d; best = e; } } return best && bd < 14 ? best : { none: true }; }
function initWorldMap() { buildWorldMap(); const t = $('#mapTravel'); if (!t) return; t.addEventListener('click', () => mapTravel(!WMAP.view)); $('#mapFwd').addEventListener('click', () => mapSetMode(WMAP.mode === 'forward' ? 'back' : 'forward'));
  $('#mapPrev').addEventListener('click', () => mapStep(-1)); $('#mapNext').addEventListener('click', () => mapStep(1)); renderMapCtl(); renderMapSel(); }

/* ---------- M28: swappable, sizeable cards. Each world panel is a card SLOT; any slot can show any card type from the catalogue below,
   can be brought closer (focus mode: pulled toward the camera, the rest dimmed), sized S/M/L/XL (+ / - on its controls), and explained
   (SOURCE route, the rule that turns a reading into what is drawn, one sentence). All values are MOCK. ---------- */
const CARD_TYPES = {
  presence: { title: 'PRESENCE', sub: 'REAL-TIME STATE', words: ['LISTEN', 'THINK', 'ROUTE', 'ACT'], kind: 'spark', source: 'GET /api/ai/presence/signals', rule: 'the active word is the presence machine state; each block shows its source and age; an absent block shows its reason', explain: 'Shows what the presence is doing right now, from the presence signals route.', unmeasured: 'No live signal reached the presence' },
  route: { title: 'MODEL ROUTE', sub: 'ORCHESTRATE INTELLIGENCE', words: ['FAST', 'BALANCED', 'DEEP', 'CUSTOM'], kind: 'curves', source: 'GET /api/chat/status', rule: 'the highlighted tier is the route the gateway chain would pick; "why not" reasons are listed, never hidden', explain: 'Shows which model route would answer and why the others would not.', unmeasured: 'Chat status not readable' },
  agents: { title: 'AGENTS', sub: 'DEPLOY & COORDINATE', words: ['SPECIALIZED', 'COLLABORATIVE', 'AUTONOMOUS', 'SCALABLE'], kind: 'orbit', source: 'ai.agent.registry (no route yet)', rule: 'only registered, approved agents count; the 262 plugin agents are MOCK and have no HOPEFX tool access', explain: 'Shows registered agents; today only the chat orchestrator is registered in HOPEFX.', unmeasured: 'No registry route exists yet' },
  risk: { title: 'RISK', sub: 'MONITOR & MITIGATE', words: ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'], kind: 'globe', source: 'presence signals risk block', rule: 'the band comes from drawdown headroom against the risk manager limit; no reading means no band', explain: 'Shows risk headroom against the configured limits; it never changes a limit.', unmeasured: 'No risk reading arrived' },
  market: { title: 'MARKET', sub: 'SENSE & ACT', words: ['TRENDS', 'SIGNALS', 'OPPORTUNITIES', 'IMPACT'], kind: 'terrain', source: 'none (no presence market feed)', rule: 'a figure is drawn only from a quote with a timestamp; the mountain is a MOCK shape', explain: 'Would show the market shape from a timestamped quote; the presence has no market feed yet.', unmeasured: 'No quote has arrived' },
  news: { title: 'NEWS', sub: 'SENTIMENT & EVENTS', words: ['HEADLINES', 'SENTIMENT', 'CALENDAR', 'SOURCES'], kind: 'spark', source: 'GET /api/news (not bound)', rule: 'headlines are quoted with their source; sentiment is a score with its model, never advice', explain: 'Would list headlines with their sources and a labelled sentiment score.', unmeasured: 'News feed not bound to the presence' },
  signals: { title: 'SIGNALS', sub: 'MODEL VIEWS', words: ['DIRECTION', 'SKILL', 'AGE', 'GATED'], kind: 'curves', source: 'ml.component_skill ledger (not bound)', rule: 'a component counts only with measured out-of-sample skill; weight 0 until it passes', explain: 'Would show each model view with its measured skill; today no component passes, so weights are 0.', unmeasured: 'No component has measured skill' },
  alerts: { title: 'ALERTS', sub: 'WATCH & NOTIFY', words: ['WATCHING', 'FIRED', 'ACKED', 'QUIET'], kind: 'spark', source: 'GET /api/chat/notices (not bound)', rule: 'an alert shows its threshold, time and who acknowledged it; text is composed from figures, not generated', explain: 'Would show alerts the risk manager raised and who acknowledged them.', unmeasured: 'No alert feed bound' },
  worldmap: { title: 'WORLD EVENTS', sub: 'MAP & GLOBE', words: ['RATES', 'SUPPLY', 'CONFLICT', 'ATTACKS'], kind: 'globe', source: '/api/security/attacks + /api/news/geopolitical/events (not bound)', rule: 'a marker needs coordinates from the record; events without geo are listed, never plotted', explain: 'Shows MOCK world events; geo-enrichment is not implemented in the app.', unmeasured: 'geo feed not configured' },
};
const SIZES = { S: 0.8, M: 1, L: 1.25, XL: 1.5 }; const SIZE_ORDER = ['S', 'M', 'L', 'XL'];
const CARDS = { focus: null, k: {}, slots: {} };
function initCardSlots() { for (const po of panelObjs) { CARDS.slots[po.def.id] = { type: po.def.id, size: 'M', basePos: po.group.position.clone(), baseQuat: po.group.quaternion.clone(), f: 0, s: 1 }; } renderCardCtl(); }
function swapCard(slot, type) { const po = panelObjs.find((p) => p.def.id === slot); const T = CARD_TYPES[type]; if (!po || !T) return false; const sl = CARDS.slots[slot]; sl.type = type;
  Object.assign(po.def, { title: T.title, sub: T.sub, words: T.words, unmeasured: T.unmeasured }); po.def.kind = (T.kind === 'globe' && !po.globe) || (T.kind === 'terrain' && !po.mount) ? (T.kind === 'globe' ? 'globe' : 'spark') : T.kind; // 3D globe / mountain only in slots that have one; otherwise the 2D chart
  drawPanel(po, 0); renderCardCtl(); say(slot + ' card now shows ' + T.title + ' (MOCK).'); note('World', 'Swap card', 'Same page', 'In place', 'A card slot shows another catalogue card; its source and rule change with it.'); return true; }
function sizeCard(slot, size) { const sl = CARDS.slots[slot]; if (!sl || !SIZES[size]) return false; sl.size = size; renderCardCtl(); say(slot + ' card size ' + size + '.'); return true; }
function stepSize(slot, d) { const sl = CARDS.slots[slot]; const i = SIZE_ORDER.indexOf(sl.size); return sizeCard(slot, SIZE_ORDER[Math.max(0, Math.min(3, i + d))]); }
function focusCard(slot) { CARDS.focus = CARDS.focus === slot ? null : slot; renderCardCtl(); say(CARDS.focus ? 'Focused the ' + slot + ' card; the rest are dimmed. Escape or Focus again returns it.' : 'Focus ended.'); }
function explainCard(slot) { const sl = CARDS.slots[slot]; const T = CARD_TYPES[sl.type]; const r = readingFor(sl.type in ADAPTER_SOURCES ? sl.type : slot); const box = $('#cardExplain');
  box.hidden = false; $('#ceTitle').textContent = 'How ' + T.title + ' surfaces its figures'; $('#ceBody').replaceChildren(...[['SOURCE', T.source + ' · MOCK'], ['Rule', T.rule], ['In one sentence', T.explain], ['State now', r.state + (r.reason ? ' (' + r.reason + ')' : '')]].map(([k, v]) => { const p = document.createElement('p'); const b = document.createElement('b'); b.textContent = k + ': '; p.append(b, v); return p; }));
  $('#ceClose').focus(); return { source: T.source, rule: T.rule, explain: T.explain }; }
function updateCards(dt) { if (!panelObjs.length || !CARDS.slots[panelObjs[0].def.id]) return; const red = S.motion === 'reduced'; const fwd = new THREE.Vector3(); camera.getWorldDirection(fwd);
  for (const po of panelObjs) { const sl = CARDS.slots[po.def.id]; const want = CARDS.focus === po.def.id ? 1 : 0; sl.f += red ? (want - sl.f) : (want - sl.f) * Math.min(1, dt * 4); const ws = SIZES[sl.size]; sl.s += red ? (ws - sl.s) : (ws - sl.s) * Math.min(1, dt * 5);
    const fp = camera.position.clone().add(fwd.clone().multiplyScalar(3.1)); const par = red ? 0 : (rig.px - 0.5) * 0.12 * (1 - sl.f); // parallax: slots slide a little against the pointer
    po.group.position.lerpVectors(sl.basePos, fp, sl.f).add(_v.set(par, 0, 0)); const q = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(camera.position, fp, camera.up)); po.group.quaternion.copy(sl.baseQuat).slerp(q, sl.f); // Matrix4.lookAt(eye=camera, target) puts +z toward the camera, so the front-side face is seen
    const fs = sl.f > 0 ? Math.min(1.6, 2.6 / Math.max(1.4, po.width)) : 1; po.group.scale.setScalar(sl.s * (1 + (fs - 1) * sl.f));
    const dimmed = CARDS.focus && CARDS.focus !== po.def.id; const op = dimmed ? 0.25 : 1; po.face.material.opacity += (op - po.face.material.opacity) * (red ? 1 : 0.2); po.backdrop.material.opacity = 0.62 + 0.33 * sl.f; po.face.renderOrder = sl.f > 0.5 ? 20 : 4; po.backdrop.renderOrder = sl.f > 0.5 ? 19 : 3; po.face.material.depthTest = sl.f < 0.5; po.backdrop.material.depthTest = sl.f < 0.5; }
  const dimEl = $('#cardDim'); if (dimEl) dimEl.style.opacity = CARDS.focus ? '1' : '0'; }
function renderCardCtl() { const box = $('#cardRows'); if (!box) return; box.replaceChildren();
  for (const po of panelObjs) { const id = po.def.id; const sl = CARDS.slots[id]; if (!sl) continue; const li = document.createElement('li'); li.dataset.slot = id; const h = document.createElement('b'); h.textContent = id + ' slot: ' + CARD_TYPES[sl.type].title + ' '; li.append(h);
    const sel = document.createElement('select'); sel.setAttribute('aria-label', 'Swap the ' + id + ' card for another card'); for (const [k, T] of Object.entries(CARD_TYPES)) { const o = document.createElement('option'); o.value = k; o.textContent = T.title.charAt(0) + T.title.slice(1).toLowerCase(); if (k === sl.type) o.selected = true; sel.append(o); } sel.addEventListener('change', () => swapCard(id, sel.value)); li.append(sel);
    const grp = document.createElement('span'); grp.setAttribute('role', 'radiogroup'); grp.setAttribute('aria-label', 'Size of the ' + id + ' card (plus and minus keys change it)'); grp.className = 'sizes';
    for (const z of SIZE_ORDER) { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = z; b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(sl.size === z)); b.addEventListener('click', () => sizeCard(id, z)); grp.append(b); }
    grp.addEventListener('keydown', (e) => { if (e.key === '+' || e.key === '=') { e.preventDefault(); stepSize(id, 1); focusSizeBtn(id); } else if (e.key === '-' || e.key === '_') { e.preventDefault(); stepSize(id, -1); focusSizeBtn(id); } }); li.append(grp);
    const f = document.createElement('button'); f.type = 'button'; f.className = 'mini'; f.textContent = CARDS.focus === id ? 'Unfocus' : 'Focus'; f.setAttribute('aria-pressed', String(CARDS.focus === id)); f.setAttribute('aria-label', (CARDS.focus === id ? 'End focus on the ' : 'Bring closer: focus the ') + id + ' card'); f.addEventListener('click', () => focusCard(id)); li.append(f);
    const x = document.createElement('button'); x.type = 'button'; x.className = 'mini'; x.textContent = 'Explain'; x.setAttribute('aria-label', 'Explain how the ' + id + ' card surfaces its figures'); x.addEventListener('click', () => explainCard(id)); li.append(x); box.append(li); } }
function focusSizeBtn(id) { const b = document.querySelector('#cardRows li[data-slot="' + id + '"] .sizes button[aria-checked="true"]'); if (b) b.focus(); }
function initCards() { initCardSlots(); const c = $('#ceClose'); if (c) c.addEventListener('click', () => { $('#cardExplain').hidden = true; });
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && CARDS.focus && !PAL.open) { focusCard(CARDS.focus); } if (e.key === 'Escape' && $('#cardExplain') && !$('#cardExplain').hidden) $('#cardExplain').hidden = true; }); }

/* ---------- M29b: INCIDENT VIEW - the map and camera tiles as one bound view. MOCK ONLY: tiles are an animated test pattern, never
   video; no webcam access, no face or person identification, no tracking of people (tracked things are mock assets, devices and system
   events). Each camera carries a mock authorisation state; "recording: off" always. Super admin only. ---------- */
const CAMS = [
  { id: 'cam-vault', label: 'Vault door camera (mock)', place: 'London', lat: 51.5, lon: -0.1, auth: true, asset: 'vault door sensor (mock asset)', events: ['mock-13'] },
  { id: 'cam-rack', label: 'Server rack camera (mock)', place: 'London', lat: 51.52, lon: -0.08, auth: true, asset: 'rack 3 power state (mock device)', events: ['mock-13'] },
  { id: 'cam-gate', label: 'Mine gate camera (mock)', place: 'Southern Africa', lat: -26.2, lon: 28.0, auth: true, asset: 'shipment crate 17 (mock asset)', events: ['mock-3'] },
  { id: 'cam-bay', label: 'Loading bay camera (mock)', place: 'Southern Africa', lat: -26.25, lon: 28.05, auth: false, asset: 'loading bay door (mock device)', events: ['mock-3'] },
  { id: 'cam-edge', label: 'Edge node camera (mock)', place: 'South East Asia', lat: 1.35, lon: 103.8, auth: true, asset: 'edge node 2 (mock device)', events: ['mock-10'], offline: 'device offline since the last poll (mock)' },
  { id: 'cam-port', label: 'Port terminal camera (mock)', place: 'Middle East', lat: 26.6, lon: 56.3, auth: true, asset: 'container gantry (mock device)', events: ['mock-4'] },
];
const INC = { open: false, event: null, cams: [], hl: null, timer: 0, opened: 0, prompt: null, log: [] };
function eventById(id) { const e = GEO.events.find((x) => x.id === id); if (e) return e; const k = +String(id).replace('mock-', ''); const r = GEO_POOL[k]; return r ? { id, cat: r[0], title: r[1], region: r[2], lat: r[3], lon: r[4], severity: r[5], ts: Date.now(), source: 'MOCK', mock: true } : null; }
function camsFor(ev) { if (!ev) return []; return CAMS.filter((c) => c.events.includes(ev.id) || (Math.abs(c.lat - ev.lat) < 3 && Math.abs(c.lon - ev.lon) < 3)); }
function incidentOpen(evId, why) { const host = $('#incident'); if (!host) return null;
  if (S.data === 'denied') { host.hidden = false; INC.open = true; $('#incBody').replaceChildren(para('Refused: the incident view is super admin only (PRESENCE_ROLE). Nothing is shown.', 'refused')); $('#incTitle').textContent = 'Incident view'; INC.log.push('refused: role'); return { refused: true }; }
  const ev = eventById(evId) || GEO.events[0]; INC.event = ev; INC.mapClosed = false; INC.cams = camsFor(ev).map((c) => c.id); INC.open = true; INC.opened = performance.now(); INC.hl = null; INC.prompt = null; host.hidden = false; renderIncident();
  if (WMAP && ev) { WMAP.sel = ev.id; drawWorldMap(); renderMapSel(); }
  clearInterval(INC.timer); INC.timer = setInterval(() => { if (!INC.open) return; drawTiles(); const a = $('#incAge'); if (a) a.textContent = 'Opened ' + Math.round((performance.now() - INC.opened) / 1000) + ' s ago · events ' + geoAgeText(); }, S.motion === 'reduced' ? 1000 : 250);
  INC.log.push('open ' + (ev ? ev.id : 'none') + ' via ' + (why || 'select')); say('Incident view: map and ' + INC.cams.length + ' camera tile' + (INC.cams.length === 1 ? '' : 's') + ' for ' + (ev ? ev.region : 'this place') + '. MOCK test patterns, no video.');
  note('World', 'Incident view', 'Same page', 'In place', 'The map and the matching mock camera tiles open together and highlight each other.'); return { event: ev && ev.id, cams: INC.cams.slice() }; }
function incidentClose(part) { // closing one part offers to close the other
  if (part === 'all') { INC.open = false; clearInterval(INC.timer); $('#incident').hidden = true; INC.log.push('close all'); say('Incident view closed.'); return 'closed'; }
  if (part === 'map') { INC.mapClosed = true; INC.prompt = { other: 'cameras', text: 'Map closed. Also close the camera tiles?' }; }
  else { INC.cams = INC.cams.filter((c) => c !== part); if (!INC.cams.length) INC.prompt = { other: 'map', text: 'Last camera tile closed. Also close the map?' }; }
  renderIncident(); const y = $('#incYes'); if (y) y.focus(); return INC.prompt ? 'offered' : 'closed-tile'; }
function incidentHighlight(id) { INC.hl = id; renderIncHighlights(); drawIncMap(); }
function renderIncHighlights() { document.querySelectorAll('#incTiles .camtile').forEach((t) => t.classList.toggle('hl', t.dataset.cam === INC.hl || (INC.hl === 'event' && INC.event && camsFor(INC.event).some((c) => c.id === t.dataset.cam)))); const m = $('#incMapBox'); if (m) m.classList.toggle('hl', INC.hl === 'event' || !!(INC.hl && INC.hl.startsWith('cam'))); }
function drawIncMap() { const c = $('#incMap'); if (!c || !INC.event) return; const g = c.getContext('2d'), W = c.width, H = c.height, e = INC.event; const span = 40, lo0 = e.lon - span, la0 = e.lat + span / 2;
  const xy = (la, lo) => [(lo - lo0) / (2 * span) * W, (la0 - la) / span * H]; g.fillStyle = '#0b0d18'; g.fillRect(0, 0, W, H); g.strokeStyle = 'rgba(142,154,208,0.25)'; g.lineWidth = 1;
  for (let k = -180; k <= 180; k += 10) { const [x] = xy(0, k); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); } for (let k = -80; k <= 80; k += 10) { const [, y] = xy(k, 0); g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
  g.fillStyle = 'rgba(122,136,180,0.45)'; g.strokeStyle = 'rgba(201,210,255,0.7)'; for (const ring of LAND_RINGS) { if (ring.some(([, la]) => la < -60)) continue; g.beginPath(); ring.forEach(([lo, la], i) => { const [x, y] = xy(la, lo); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill('evenodd'); g.stroke(); } // Antarctica's ring spans the antimeridian; it is out of every crop here
  { const [x, y] = xy(e.lat, e.lon); const s = 9; g.fillStyle = GEO_CATS[e.cat].col; g.beginPath(); g.moveTo(x, y - s); g.lineTo(x + s * 0.7, y); g.lineTo(x, y + s); g.lineTo(x - s * 0.7, y); g.closePath(); g.fill(); if (INC.hl === 'event') { g.strokeStyle = '#fff'; g.lineWidth = 3; g.beginPath(); g.arc(x, y, 16, 0, 7); g.stroke(); } }
  for (const id of INC.cams) { const cam = CAMS.find((q) => q.id === id); const [x, y] = xy(cam.lat, cam.lon); g.strokeStyle = INC.hl === id ? '#ffffff' : '#9fe8c0'; g.lineWidth = INC.hl === id ? 3 : 2; g.strokeRect(x - 6 + (INC.cams.indexOf(id) * 7), y - 6 + (INC.cams.indexOf(id) * 7), 12, 12); }
  g.fillStyle = '#ffd98a'; g.font = '600 12px ui-sans-serif,system-ui,sans-serif'; g.fillText('MOCK: geo-enrichment not implemented in the app', 8, H - 8); }
function drawTiles() { const t = performance.now() / 1000; const moving = S.motion !== 'reduced';
  for (const cv of document.querySelectorAll('#incTiles canvas')) { const cam = CAMS.find((q) => q.id === cv.dataset.cam); const g = cv.getContext('2d'), W = cv.width, H = cv.height;
    if (!cam.auth || cam.offline) { g.fillStyle = '#0b0d18'; g.fillRect(0, 0, W, H); g.fillStyle = cam.auth ? '#ffd98a' : '#ff9a9a'; g.font = '600 15px ui-sans-serif,system-ui,sans-serif'; g.fillText(cam.auth ? 'Unavailable' : 'Refused: not authorised', 12, H / 2 - 6); g.fillStyle = '#aab3d0'; g.font = '500 12px ui-sans-serif,system-ui,sans-serif'; g.fillText(cam.auth ? cam.offline : 'the owner has not authorised this camera (mock)', 12, H / 2 + 14); continue; }
    const bars = ['#c0c0c0', '#c0c000', '#00c0c0', '#00c000', '#c000c0', '#c00000', '#0000c0']; for (let i = 0; i < 7; i++) { g.fillStyle = bars[i]; g.fillRect(i * W / 7, 0, W / 7 + 1, H * 0.66); }
    g.fillStyle = '#101010'; g.fillRect(0, H * 0.66, W, H * 0.34); const sx = moving ? ((t * 60) % W) : W * 0.3; g.fillStyle = 'rgba(255,255,255,0.55)'; g.fillRect(sx, 0, 6, H * 0.66);
    g.fillStyle = '#ffffff'; g.font = '700 13px ui-monospace,monospace'; g.fillText('MOCK FEED · TEST PATTERN · NO VIDEO', 8, H * 0.66 + 18); g.fillStyle = '#aab3d0'; g.font = '500 12px ui-monospace,monospace'; g.fillText(new Date().toISOString().slice(11, 19) + ' UTC · recording: off', 8, H * 0.66 + 36); } }
function renderIncident() { const ev = INC.event; $('#incTitle').textContent = 'Incident view' + (ev ? ': ' + GEO_CATS[ev.cat].word + ', ' + ev.region : '') + ' (MOCK)';
  const body = $('#incBody'); body.replaceChildren(); const wrap = document.createElement('div'); wrap.className = 'incgrid';
  if (!INC.mapClosed) { const mb = document.createElement('figure'); mb.id = 'incMapBox'; mb.className = 'incmap'; mb.tabIndex = 0; mb.setAttribute('aria-label', 'Map of ' + (ev ? ev.region : 'the place') + ' with the event and ' + INC.cams.length + ' cameras. Focus highlights the matching camera tiles.');
    const c = document.createElement('canvas'); c.id = 'incMap'; c.width = 320; c.height = 200; c.setAttribute('role', 'img'); c.setAttribute('aria-label', ev ? GEO_CATS[ev.cat].word + ' at ' + ev.region + ', severity ' + Math.round(ev.severity * 100) + '%, MOCK' : 'no event'); const cap = document.createElement('figcaption'); cap.textContent = ev ? ev.title + ' · ' + ev.region + ' · source MOCK' : 'No event';
    const x = document.createElement('button'); x.type = 'button'; x.className = 'mini'; x.textContent = 'Close map'; x.id = 'incCloseMap'; x.addEventListener('click', () => incidentClose('map'));
    for (const evn of ['mouseenter', 'focus']) mb.addEventListener(evn, () => incidentHighlight('event')); for (const evn of ['mouseleave', 'blur']) mb.addEventListener(evn, () => incidentHighlight(null));
    mb.append(c, cap, x); wrap.append(mb); }
  const tiles = document.createElement('div'); tiles.id = 'incTiles'; tiles.className = 'inctiles';
  if (!INC.cams.length && !INC.prompt) { tiles.append(para('Unavailable: no camera is registered at this place (MOCK).')); }
  for (const id of INC.cams) { const cam = CAMS.find((q) => q.id === id); const tile = document.createElement('figure'); tile.className = 'camtile'; tile.dataset.cam = id; tile.tabIndex = 0; tile.setAttribute('aria-label', cam.label + '. ' + (cam.auth ? 'Authorised by owner (mock).' : 'Not authorised: refused.') + (cam.offline ? ' Unavailable: ' + cam.offline + '.' : '') + ' Recording off. Tracking ' + cam.asset + '; no people.');
    const cv = document.createElement('canvas'); cv.width = 260; cv.height = 146; cv.dataset.cam = id; cv.setAttribute('aria-hidden', 'true');
    const cap = document.createElement('figcaption'); const auth = document.createElement('span'); auth.className = 'chip ' + (cam.auth ? 'ok' : 'bad'); auth.textContent = cam.auth ? 'Authorised by owner (mock)' : 'Not authorised: refused'; const rec = document.createElement('span'); rec.className = 'chip'; rec.textContent = 'Recording: off';
    const tr = document.createElement('span'); tr.className = 'muted'; tr.textContent = ' ' + cam.label + ' · tracking ' + cam.asset + ' · no people';
    const x = document.createElement('button'); x.type = 'button'; x.className = 'mini'; x.textContent = 'Close'; x.setAttribute('aria-label', 'Close ' + cam.label); x.addEventListener('click', () => incidentClose(id));
    cap.append(auth, ' ', rec, tr, ' ', x); tile.append(cv, cap); for (const evn of ['mouseenter', 'focus']) tile.addEventListener(evn, () => incidentHighlight(id)); for (const evn of ['mouseleave', 'blur']) tile.addEventListener(evn, () => incidentHighlight(null)); tiles.append(tile); }
  wrap.append(tiles); body.append(wrap);
  const tl = document.createElement('p'); tl.id = 'incAge'; tl.className = 'muted'; tl.textContent = 'Opened 0 s ago · events ' + geoAgeText(); body.append(tl);
  if (INC.prompt) { const pr = document.createElement('div'); pr.className = 'row'; pr.setAttribute('role', 'alertdialog'); pr.setAttribute('aria-label', INC.prompt.text); const tx = document.createElement('span'); tx.textContent = INC.prompt.text + ' ';
    const y = document.createElement('button'); y.type = 'button'; y.id = 'incYes'; y.textContent = 'Close both'; y.addEventListener('click', () => incidentClose('all')); const n = document.createElement('button'); n.type = 'button'; n.id = 'incNo'; n.textContent = INC.prompt.other === 'map' ? 'Keep the map' : 'Keep the cameras'; n.addEventListener('click', () => { INC.prompt = null; if (INC.mapClosed && !INC.cams.length) incidentClose('all'); else renderIncident(); });
    pr.append(tx, y, n); body.append(pr); }
  drawIncMap(); drawTiles(); renderIncHighlights(); }
function initIncident() { const c = $('#incCloseAll'); if (!c) return; c.addEventListener('click', () => incidentClose('all')); $('#incident').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); incidentClose('all'); } });
  const o = $('#incOpen'); if (o) o.addEventListener('click', () => incidentOpen(WMAP.sel || 'mock-3', 'button'));
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && INC.open && !PAL.open && !e.defaultPrevented) { e.preventDefault(); incidentClose('all'); } }); }

const BLANK_TEX = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1); BLANK_TEX.needsUpdate = true;
function createPlanet(o = {}) {
  const radius = o.radius ?? 1, pal = Object.assign({ land: '#6a7898', sea: '#0b0f1c', cloud: '#a8b2d8', rim: '#8fa0d8', city: '#c8d8ff' }, o.palette || {});
  const L = new THREE.Vector3(...(o.light || [0.5, 0.8, 0.4])).normalize();
  const uniforms = { uLand: { value: new THREE.Color(pal.land) }, uSea: { value: new THREE.Color(pal.sea) }, uCloud: { value: new THREE.Color(pal.cloud) }, uRim: { value: new THREE.Color(pal.rim) }, uCity: { value: new THREE.Color(pal.city) },
    uL: { value: L }, uSeed: { value: o.seed ?? 1 }, uCityK: { value: o.cityLights ?? 0.6 }, uAtmoK: { value: o.atmosphere ?? 0.7 }, uDisp: { value: o.displacement ?? 0.012 },
    uMark: { value: new THREE.Vector3(0, 0, 1) }, uMarkK: { value: 0 }, uGeo: { value: 0 }, uLandTex: { value: BLANK_TEX } };
  const geo = new THREE.IcosahedronGeometry(1, o.detail ?? 24);
  const mat = new THREE.ShaderMaterial({ uniforms, fog: !!o.fog,
    vertexShader: 'uniform float uDisp; uniform float uSeed; varying vec3 vN; varying vec3 vV; varying vec3 vP; ' + PLANET_NOISE + ' void main(){ vP=normalize(position); float h=pfbm(vP*3.2+uSeed); vec3 pos=position*(1.+uDisp*(h-0.5)); vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(pos,1.); vV=-mv.xyz; gl_Position=projectionMatrix*mv; }',
    fragmentShader: 'uniform float uGeo; uniform sampler2D uLandTex; uniform vec3 uLand; uniform vec3 uSea; uniform vec3 uCloud; uniform vec3 uRim; uniform vec3 uCity; uniform vec3 uL; uniform float uSeed; uniform float uCityK; uniform float uAtmoK; uniform vec3 uMark; uniform float uMarkK; varying vec3 vN; varying vec3 vV; varying vec3 vP; ' + PLANET_NOISE
      + ' void main(){ vec3 N=normalize(vN); vec3 V=normalize(vV); vec3 q=vP; float ndv=abs(dot(N,V)); vec3 Lv=normalize((viewMatrix*vec4(uL,0.)).xyz);'
      + ' float ter=pfbm(q*3.2+uSeed); if (uGeo>0.5) { float lon=atan(q.x,q.z); float lat=asin(clamp(q.y,-1.,1.)); float lm=texture2D(uLandTex,vec2((lon+3.14159265)/6.2831853,(lat+1.5707963)/3.14159265)).r; ter=0.22+0.55*lm+0.18*(ter-0.5); } float cl=pfbm(q*6.+vec3(0.,ter*2.,uSeed)); float lit=smoothstep(-0.05,0.75,dot(N,Lv));'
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
  return { group, mesh, atmo, halo, uniforms, spin,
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
  for (let i = 0; i < 2600; i++) { const u = Math.random() * 2 - 1, a = Math.random() * Math.PI * 2, r = 120 + Math.random() * 60; const s = Math.sqrt(1 - u * u); sp[i * 3] = r * s * Math.cos(a); sp[i * 3 + 1] = Math.abs(r * u) * 0.9 + 6; sp[i * 3 + 2] = r * s * Math.sin(a); } // M23b: stars all round, not only in front
  world.add(new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(sp, 3)), new THREE.PointsMaterial({ color: 0xaab6ff, size: 0.55, map: glowTexture('#ffffff', '#8896e8', 32), sizeAttenuation: true, transparent: true, opacity: 0.8, fog: false, depthWrite: false })));
  const planet = (r, x, y, z, tint, lx, ly = 0.45, lz = 0.75) => { const P = createPlanet({ radius: r, seed: Math.abs(x * 7 + z) % 97, palette: { land: tint }, light: [lx, ly, lz] }); if (r >= 5) { attachGeo(P, { markR: 0.03 }); P.spin.rotation.y = (x * 13 + z) % 6.28; } P.group.position.set(x, y, z); world.add(P.group); planets.push(P); return P; }; // M26: large planets are geospatial globes
  /* M3 WINDOWS AND BACKGROUND. Two planets placed where the picture has them (left ~34 deg, right ~33 deg off the view axis, just above
     the horizon, about 10 deg across), lit from above with city lights on the night side; a curved dark wall at R 26 with two floor-to-ceiling
     panoramic openings (the houses stand in those openings, so the roam walk passes through them); ruined spires in three depth layers
     with haze between the layers. */
  planet(14, -42.5, 7.5, -57.1, 0x7a88aa, 0.7, 0.6, 0.5); planet(13.4, 41.7, 6.0, -57.7, 0x7a88aa, -0.7, 0.6, 0.5); planet(11, 34, 8.5, 56, 0x7a88aa, 0.6, 0.6, -0.5); planet(7.5, -38, 5.5, 60, 0x8a7f9a, -0.6, 0.5, -0.6); /* M23b: two planets behind the viewer */ planet(0.5, 3.6, 1.9, -5.5, 0x55607f, -0.4, 0.7, 0.6); // M22: the two large planets nudged inward/up and lit from the outer edge
  { const WR = 26, wallMat = new THREE.MeshStandardMaterial({ color: 0x0d0f15, metalness: 0.7, roughness: 0.45, envMapIntensity: 0.8, side: THREE.DoubleSide });
    const seg = (a0, a1, y0, y1) => { const g = new THREE.CylinderGeometry(WR, WR, y1 - y0, 48, 1, true, a0, a1 - a0); const m = new THREE.Mesh(g, wallMat); m.position.y = (y0 + y1) / 2; world.add(m); };
    // three.js cylinder theta 0 points at +z; the view axis is -z (theta = PI). Openings span 23..73 deg either side of -z.
    const d = (x) => x * Math.PI / 180;
    seg(d(180 - 23), d(180 + 23), -0.1, 9.2);          // back wall behind the figure
    seg(d(253), d(305), -0.1, 9.2); seg(d(415), d(467), -0.1, 9.2); // sides (M23b: the wall behind the viewer now has its own panoramic opening)
    seg(d(305), d(415), 7.6, 9.2); seg(d(305), d(415), -0.1, 0.25); // lintel and sill over the back opening
    for (const deg of [305, 342, 378, 415]) { const a = d(deg); const m = new THREE.Mesh(new THREE.BoxGeometry(0.45, 7.8, 0.55), wallMat); m.position.set(Math.sin(a) * WR, 3.8, Math.cos(a) * WR); m.rotation.y = a; world.add(m); }
    seg(d(180 - 73), d(180 - 23), 7.6, 9.2); seg(d(180 + 23), d(180 + 73), 7.6, 9.2); // lintels over the openings
    seg(d(180 - 73), d(180 - 23), -0.1, 0.25); seg(d(180 + 23), d(180 + 73), -0.1, 0.25); // sills
    const mull = new THREE.BoxGeometry(0.45, 7.8, 0.55);
    for (const side of [-1, 1]) for (const deg of [23, 64, 73]) { const a = d(180 + side * deg); const m = new THREE.Mesh(mull, wallMat); m.position.set(Math.sin(a) * WR, 3.8, Math.cos(a) * WR); m.rotation.y = a; world.add(m); }
    // a thin lit edge where each opening meets the lintel, so the windows read as openings
    for (const side of [-1, 1]) { const g = new THREE.TorusGeometry(WR - 0.3, 0.025, 6, 64, d(50)); g.rotateX(Math.PI / 2); const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: 0x8e98c0 })); m.rotation.y = side > 0 ? d(-90 - 23) + 0 : d(90 - 73 + 0); m.position.y = 7.55; m.rotation.y = side > 0 ? d(90 + 23 - 180) : d(90 - 73 - 180 + 360); world.add(m); }
  }
  for (const [base, seed0] of [[Math.PI, 7], [0, 1234567]]) { // ruined spires: three layers, darker in front, each layer a little hazier behind it (M23b: repeated behind the viewer with its own seed, so turning round finds a skyline)
    let seed = seed0; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const shapes = [new THREE.CylinderGeometry(0.15, 1.0, 1, 5), new THREE.ConeGeometry(0.9, 1, 4), new THREE.CylinderGeometry(0.55, 0.75, 1, 6), new THREE.CylinderGeometry(0.05, 0.6, 1, 4)];
    for (const [rMin, rMax, hMin, hMax, n, col] of [[30, 38, 4, 14, 16, 0x030407], [40, 52, 5, 20, 22, 0x070910], [55, 70, 7, 24, 28, 0x0c0f18]]) {
      for (let k = 0; k < shapes.length; k++) {
        const im = new THREE.InstancedMesh(shapes[k], new THREE.MeshBasicMaterial({ color: col, fog: false }), n); let c = 0;
        for (let i = 0; i < n; i++) { const side = rnd() < 0.5 ? -1 : 1; const deg = 14 + rnd() * 66; const a = base + side * deg * Math.PI / 180; const rr = rMin + rnd() * (rMax - rMin); const h = hMin + Math.pow(rnd(), 1.5) * (hMax - hMin); const w = 0.25 + rnd() * 0.7;
          if ((i % shapes.length) !== k) continue; mtx.compose(V(Math.sin(a) * rr, h / 2 - 0.3, Math.cos(a) * rr), new THREE.Quaternion().setFromEuler(new THREE.Euler((rnd() - 0.5) * 0.12, rnd() * 3, (rnd() - 0.5) * 0.14)), V(w, h, w)); im.setMatrixAt(c++, mtx); }
        im.count = c; world.add(im);
      }
      // haze card behind this layer: a soft horizontal band brightest at the horizon
      for (const side of [-1, 1]) { const hz = new THREE.Mesh(new THREE.PlaneGeometry(rMax * 1.4, 26), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, fog: false, blending: THREE.AdditiveBlending, uniforms: { uK: { value: rMin > 50 ? 0.05 : rMin > 35 ? 0.035 : 0.025 } },
        vertexShader: 'varying vec2 vU; void main(){ vU=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
        fragmentShader: 'uniform float uK; varying vec2 vU; void main(){ float a=exp(-pow((vU.y-0.22)/0.16,2.))*smoothstep(0.,0.25,vU.x)*smoothstep(1.,0.75,vU.x)*uK; gl_FragColor=vec4(vec3(0.55,0.6,0.78)*a,a); }' }));
        const a = base + side * 48 * Math.PI / 180; hz.position.set(Math.sin(a) * (rMax + 2), 10, Math.cos(a) * (rMax + 2)); hz.lookAt(0, 10, 9); world.add(hz); }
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

/* ============================================================
   DEPARTMENTS, HOUSES, ROOMS, RESIDENTS AND THE AGENT ROSTER (M11-M16).
   - Departments are houses. Five exist at start; Summon adds more (one house + one world panel per capability).
   - Agents are NOT invented. Every agent shown comes from proto/roster (roster.min.js: external plugin agents found in the installed
     plugins, MOCK here, with no HOPEFX tool access), except hopefx.assistant.chat, the one agent really registered in HOPEFX
     (ai/agent/specs/chat.py). Only a few bodies are animated; everyone else is in the searchable roster with per-department counts.
   - Everything an operator does in a room is MOCK: nothing reaches money, orders, risk limits or live trading.
   ============================================================ */
const U = 2.45; // world units per metre inside rooms: the visitor is 4.3 units, i.e. a 1.75 m person
const ACT_WORD = { type: 'working at the console', read: 'reading a document', point: 'pointing at the board', stamp: 'marking an entry', inspect: 'inspecting', give: 'handing over a document', open: 'presenting', walk: 'walking', wave: 'greeting the visitor', idle: 'waiting', sit: 'resting in the lounge', refuse: 'refusing' };
const STATE_BADGE = { idle: ['○', 'IDLE'], working: ['▶', 'WORKING'], waiting: ['⏸', 'WAITING FOR APPROVAL'], refused: ['■', 'REFUSED'], resting: ['–', 'RESTING'], moving: ['→', 'MOVING'] };
const CHAT_AGENT = { id: 'hopefx.assistant.chat', name: 'Chat Assistant', dept: 'Transparency', real: true, desc: "Answer a signed-in user's chat turn, looking things up with read-only tools." };
/* the five starting houses and the capabilities that Summon can add. 'roster' names the roster department(s) that live there. */
const DEPT_DEFS = {
  simulation: { word: 'SIMULATION', kind: 'sim', glyph: 'bars', accent: '#8fa6e0', roster: ['Simulation'], repo: 'research_intelligence', dest: 'Simulation workspace',
    duty: 'Runs what-if models on synthetic inputs and labels every result SIMULATED.', sentence: 'We run what-if models on synthetic inputs; every result is labelled a simulation, never your account.' },
  governance: { word: 'MODEL GOVERNANCE', kind: 'matrix', glyph: 'shield', accent: '#b2a8e2', roster: ['Model Governance'], repo: 'risk_compliance + system_ops', dest: 'Model governance workspace',
    duty: 'Reviews who may use which model; it can check and report, a person grants.', sentence: 'We review who may use which model; we can check and report, and a person grants access.' },
  transparency: { word: 'TRANSPARENCY', kind: 'graph', glyph: 'eye', accent: '#9fd2e4', roster: ['Transparency'], repo: 'assistant + memory_ops', dest: 'Transparency workspace',
    duty: 'Explains why the assistant answered: the trace it followed and the sources it cited.', sentence: 'We show why an answer was given: the steps it took and the source behind each claim.' },
  operations: { word: 'OPERATIONS', kind: 'status', glyph: 'pulse', accent: '#8fcdb6', roster: ['Operations'], repo: 'system_ops + data_ops', dest: 'Operations workspace',
    duty: 'Monitors jobs and health: host resources, vendor reachability and feed freshness.', sentence: 'We watch jobs and health: host resources, which vendors answer, and how fresh each feed is.' },
  audit: { word: 'AUDIT', kind: 'ledger', glyph: 'chain', accent: '#d2c4a6', roster: ['Audit'], repo: 'platform_engineering + data_ops', dest: 'Audit workspace',
    duty: 'Records what was done and what was refused, in an append-only hash-chained ledger.', sentence: 'We record what was done and what was refused; refusals are entries, never hidden.' },
};
const CAPABILITIES = [
  ['research', 'RESEARCH', 'graph', 'arrow', ['Research'], 'Gathers and cites research notes; it publishes and trades nothing.'],
  ['security', 'SECURITY', 'ledger', 'lock', ['Security'], 'Records security findings from read-only scans; it fixes nothing on its own.'],
  ['data_quality', 'DATA QUALITY', 'status', 'grid', ['Data Quality'], 'Checks feed freshness and data contracts; stale sources are listed, not hidden.'],
  ['compliance', 'COMPLIANCE', 'matrix', 'scales', ['Compliance'], 'Reviews policy boundaries; it can flag and propose, a person decides.'],
  ['design', 'DESIGN', 'graph', 'eye', ['Design'], 'Traces design decisions to their references; it changes no production page.'],
  ['engineering', 'ENGINEERING', 'status', 'gear', ['Engineering'], 'Tracks build and test jobs; it proposes changes for human review only.'],
  ['growth', 'GROWTH', 'graph', 'pen', ['Growth'], 'Maps research notes for growth questions; it publishes nothing.'],
  ['finance_ops', 'FINANCE OPS', 'ledger', 'doc', ['Finance Ops'], 'Reviews mock finance-operations paperwork; it cannot move or touch money.'],
  ['integrations', 'INTEGRATIONS', 'status', 'plug', ['Integrations'], 'Watches connector health; it does not connect or call any service.'],
  ['alerts', 'ALERTS', 'status', 'bell', [], 'Shows mock alert states with a shape and a word; it pages nobody.'],
  ['backtesting', 'BACKTESTING', 'sim', 'bars', [], 'Runs mock what-if backtests on synthetic data; results are SIMULATED.'],
  ['execution_review', 'EXECUTION REVIEW', 'ledger', 'doc', [], 'Reviews mock records of past order handling; it places and changes no orders.'],
  ['model_registry', 'MODEL REGISTRY', 'matrix', 'shield', [], 'Lists models and their review state; promotion needs a person.'],
  ['incident_response', 'INCIDENT RESPONSE', 'ledger', 'bell', [], 'Logs mock incidents and who acknowledged them; it restarts nothing.'],
].map(([id, word, kind, glyph, roster, duty], i) => ({ id, word, kind, glyph, roster, duty, sentence: duty, accent: ['#9aa9d6', '#a6b4c8', '#b6aedc', '#a4c6d8', '#9cc4b4', '#c6bca6', '#b0b8cc'][i % 7], repo: 'none (prototype capability)', dest: word.charAt(0) + word.slice(1).toLowerCase() + ' workspace (mock)' }));
const DEPTS = {}; for (const [id, d] of Object.entries(DEPT_DEFS)) DEPTS[id] = Object.assign({ id }, d);
/* the department glyph: a SHAPE that carries the meaning without colour */
function drawGlyph(g, kind, x, y, s, col) {
  g.save(); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = Math.max(2, s * 0.09); g.lineCap = 'round'; g.lineJoin = 'round';
  if (kind === 'bars') { for (let i = 0; i < 4; i++) { const h = s * (0.3 + 0.17 * i); g.fillRect(x - s / 2 + i * s * 0.27, y + s / 2 - h, s * 0.18, h); } }
  else if (kind === 'shield') { g.beginPath(); g.moveTo(x, y - s / 2); g.lineTo(x + s * 0.42, y - s * 0.3); g.lineTo(x + s * 0.36, y + s * 0.15); g.quadraticCurveTo(x, y + s * 0.55, x, y + s * 0.55); g.quadraticCurveTo(x, y + s * 0.55, x - s * 0.36, y + s * 0.15); g.lineTo(x - s * 0.42, y - s * 0.3); g.closePath(); g.stroke(); g.beginPath(); g.moveTo(x - s * 0.16, y); g.lineTo(x - s * 0.02, y + s * 0.14); g.lineTo(x + s * 0.2, y - s * 0.12); g.stroke(); }
  else if (kind === 'eye') { g.beginPath(); g.moveTo(x - s / 2, y); g.quadraticCurveTo(x, y - s * 0.45, x + s / 2, y); g.quadraticCurveTo(x, y + s * 0.45, x - s / 2, y); g.stroke(); g.beginPath(); g.arc(x, y, s * 0.14, 0, 7); g.fill(); }
  else if (kind === 'pulse') { g.beginPath(); g.moveTo(x - s / 2, y); g.lineTo(x - s * 0.2, y); g.lineTo(x - s * 0.08, y - s * 0.38); g.lineTo(x + s * 0.06, y + s * 0.34); g.lineTo(x + s * 0.18, y); g.lineTo(x + s / 2, y); g.stroke(); }
  else if (kind === 'chain') { for (let i = 0; i < 3; i++) { g.beginPath(); g.ellipse(x - s * 0.3 + i * s * 0.3, y, s * 0.2, s * 0.12, 0, 0, 7); g.stroke(); } }
  else if (kind === 'lock') { g.strokeRect(x - s * 0.3, y - s * 0.05, s * 0.6, s * 0.45); g.beginPath(); g.arc(x, y - s * 0.05, s * 0.2, Math.PI, 0); g.stroke(); }
  else if (kind === 'gear') { g.beginPath(); g.arc(x, y, s * 0.24, 0, 7); g.stroke(); for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4; g.beginPath(); g.moveTo(x + Math.cos(a) * s * 0.3, y + Math.sin(a) * s * 0.3); g.lineTo(x + Math.cos(a) * s * 0.44, y + Math.sin(a) * s * 0.44); g.stroke(); } }
  else if (kind === 'bell') { g.beginPath(); g.moveTo(x - s * 0.32, y + s * 0.25); g.quadraticCurveTo(x - s * 0.28, y - s * 0.4, x, y - s * 0.4); g.quadraticCurveTo(x + s * 0.28, y - s * 0.4, x + s * 0.32, y + s * 0.25); g.closePath(); g.stroke(); g.beginPath(); g.arc(x, y + s * 0.34, s * 0.07, 0, 7); g.fill(); }
  else if (kind === 'arrow') { g.beginPath(); g.moveTo(x - s * 0.4, y + s * 0.3); g.lineTo(x + s * 0.3, y - s * 0.3); g.moveTo(x + s * 0.02, y - s * 0.32); g.lineTo(x + s * 0.32, y - s * 0.32); g.lineTo(x + s * 0.32, y - s * 0.02); g.stroke(); }
  else if (kind === 'plug') { g.strokeRect(x - s * 0.22, y - s * 0.1, s * 0.44, s * 0.32); for (const dx of [-0.1, 0.1]) { g.beginPath(); g.moveTo(x + dx * s, y - s * 0.1); g.lineTo(x + dx * s, y - s * 0.38); g.stroke(); } g.beginPath(); g.moveTo(x, y + s * 0.22); g.lineTo(x, y + s * 0.42); g.stroke(); }
  else if (kind === 'doc') { g.strokeRect(x - s * 0.28, y - s * 0.4, s * 0.56, s * 0.8); for (let i = 0; i < 3; i++) { g.beginPath(); g.moveTo(x - s * 0.16, y - s * 0.18 + i * s * 0.18); g.lineTo(x + s * 0.16, y - s * 0.18 + i * s * 0.18); g.stroke(); } }
  else if (kind === 'pen') { g.beginPath(); g.moveTo(x - s * 0.35, y + s * 0.35); g.lineTo(x + s * 0.25, y - s * 0.25); g.lineTo(x + s * 0.35, y - s * 0.15); g.lineTo(x - s * 0.25, y + s * 0.45); g.closePath(); g.stroke(); }
  else if (kind === 'scales') { g.beginPath(); g.moveTo(x, y - s * 0.4); g.lineTo(x, y + s * 0.4); g.moveTo(x - s * 0.4, y - s * 0.25); g.lineTo(x + s * 0.4, y - s * 0.25); g.stroke(); for (const dx of [-0.32, 0.32]) { g.beginPath(); g.arc(x + dx * s, y, s * 0.12, 0, Math.PI); g.stroke(); } }
  else { for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) g.strokeRect(x - s * 0.36 + i * s * 0.25, y - s * 0.36 + j * s * 0.25, s * 0.2, s * 0.2); }
  g.restore();
}
function signTexture(d, w = 768, h = 192) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
  g.fillStyle = 'rgba(6,7,11,0.92)'; roundRect(g, 2, 2, w - 4, h - 4, 18); g.fill(); g.strokeStyle = d.accent; g.lineWidth = 3; roundRect(g, 2, 2, w - 4, h - 4, 18); g.stroke();
  drawGlyph(g, d.glyph, h * 0.5, h * 0.5, h * 0.55, '#e8ecf8');
  const fs = d.word.length > 12 ? 0.22 : 0.3; g.fillStyle = '#eef1fa'; g.font = '600 ' + h * fs + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = h * 0.03 + 'px'; g.textBaseline = 'middle'; g.fillText(d.word, h * 0.95, h * 0.42);
  g.fillStyle = '#ffd98a'; g.font = '600 ' + h * 0.13 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '2px'; g.fillText('DEPARTMENT · MOCK', h * 0.95, h * 0.76);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function silhouetteTexture() {
  const c = document.createElement('canvas'); c.width = 64; c.height = 128; const g = c.getContext('2d'); g.fillStyle = 'rgba(4,5,8,0.95)';
  g.beginPath(); g.arc(32, 22, 11, 0, 7); g.fill(); roundRect(g, 18, 36, 28, 46, 9); g.fill(); g.fillRect(20, 78, 10, 46); g.fillRect(34, 78, 10, 46); g.fillRect(9, 40, 8, 36); g.fillRect(47, 40, 8, 36);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

/* ---------- the house factory: one silhouette per room kind, varied procedurally by a seed ---------- */
const houseObjs = []; let houseShared = null;
const SHAPE_OF = { sim: 'lab', matrix: 'ziggurat', graph: 'prism', status: 'towers', ledger: 'vault' };
function makeHouse(h, d, seed = 0) {
  if (!houseShared) { const arch = new THREE.Shape(); arch.moveTo(-0.5, 0); arch.lineTo(-0.5, 0.85); arch.absarc(0, 0.85, 0.5, Math.PI, 0, true); arch.lineTo(0.5, 0); arch.lineTo(-0.5, 0);
    houseShared = { archGeo: new THREE.ShapeGeometry(arch, 24), silT: silhouetteTexture(), metal: new THREE.MeshStandardMaterial({ color: 0x15171d, metalness: 0.75, roughness: 0.4, envMapIntensity: 0.9 }), metal2: new THREE.MeshStandardMaterial({ color: 0x1d2028, metalness: 0.8, roughness: 0.32, envMapIntensity: 1.1 }) }; }
  const { archGeo, silT, metal, metal2 } = houseShared; const R = rngSeed(seed * 7919 + 13); const v = (a, b) => (seed ? a + (b - a) * R() : (a + b) / 2);
  const acc = new THREE.Color(d.accent); const trim = new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.85) });
  const g = new THREE.Group(); g.position.set(h.x, 0, h.z); g.lookAt(0, 0, 8);
  const M = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); g.add(m); return m; };
  const windows = [];
  const win = (x, y, z, w = 0.45, hh = 0.8) => { const wm = M(new THREE.PlaneGeometry(w, hh), new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.35).multiplyScalar(0.55) }), x, y, z); const sil = new THREE.Mesh(new THREE.PlaneGeometry(hh * 0.32, hh * 0.64), new THREE.MeshBasicMaterial({ map: silT, transparent: true, depthWrite: false })); sil.position.set(0, -hh * 0.17, 0.01); wm.add(sil); windows.push({ sil, w, ph: x * 3 + y }); return wm; };
  const shape = SHAPE_OF[d.kind] || 'lab'; let signY = 2.95, front = 1.52;
  if (shape === 'lab') { const w = v(3.6, 4.4), hh = v(2.3, 3.0);
    M(new THREE.BoxGeometry(w, hh, 3.0), metal, 0, hh / 2, 0); M(new THREE.BoxGeometry(w * 0.7, 1.2, 2.4), metal2, -0.5, hh + 0.6, -0.2, 0, 0.12); M(new THREE.BoxGeometry(1.8, 0.9, 1.8), metal, 0.7, hh + 1.6, -0.3, 0, -0.2);
    M(new THREE.SphereGeometry(v(1.0, 1.4), 32, 16, 0, Math.PI * 2, 0, Math.PI / 2), metal2, 0.6, hh + 2.05, -0.3); M(new THREE.BoxGeometry(0.16, 1.0, 2.5), trim, 0.6, hh + 2.6, -0.3);
    for (const x of [-1.3, 1.3]) win(x, 1.6, 1.51); M(new THREE.BoxGeometry(w + 0.05, 0.05, 3.05), trim, 0, hh + 0.02, 0); signY = Math.min(hh - 0.3, 2.95);
  } else if (shape === 'ziggurat') { const k = v(0.9, 1.15);
    M(new THREE.BoxGeometry(4.2 * k, 1.3, 3.2), metal, 0, 0.65, 0); M(new THREE.BoxGeometry(3.2 * k, 1.2, 2.5), metal2, 0, 1.9, -0.2); M(new THREE.BoxGeometry(2.2 * k, 1.2, 1.8), metal, 0, 3.1, -0.35);
    M(new THREE.ConeGeometry(0.55, v(3.4, 4.8), 4), metal2, 0, 5.8, -0.35, 0, Math.PI / 4); const ring = M(new THREE.TorusGeometry(1.6, 0.07, 8, 64), trim, 0, 4.4, -1.0); ring.userData.spin = 0.2;
    for (const y of [1.31, 2.51, 3.71]) M(new THREE.BoxGeometry((y < 2 ? 4.25 : y < 3 ? 3.25 : 2.25) * k, 0.04, 0.04), trim, 0, y, y < 2 ? 1.61 : y < 3 ? 1.06 : 0.56);
    win(-1.4, 0.8, 1.61, 0.4, 0.7); win(1.4, 0.8, 1.61, 0.4, 0.7); signY = 1.0; front = 1.62;
  } else if (shape === 'prism') { const hh = v(5.6, 7.0);
    const glass = new THREE.MeshStandardMaterial({ color: 0x2a3550, metalness: 0.2, roughness: 0.08, transparent: true, opacity: 0.34, envMapIntensity: 1.6, depthWrite: false, side: THREE.DoubleSide });
    const pr = M(new THREE.CylinderGeometry(2.3, 2.3, hh, 3, 1), glass, 0, hh / 2, -0.2, 0, Math.PI); pr.renderOrder = 2;
    const ed = new THREE.LineSegments(new THREE.EdgesGeometry(pr.geometry), new THREE.LineBasicMaterial({ color: acc })); ed.position.copy(pr.position); ed.rotation.copy(pr.rotation); g.add(ed);
    M(new THREE.CylinderGeometry(0.12, 0.12, hh - 0.6, 12), new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.5) }), 0, hh / 2, -0.4);
    for (let i = 0; i < 6; i++) M(new THREE.SphereGeometry(0.12, 12, 8), new THREE.MeshBasicMaterial({ color: '#eef6ff' }), Math.sin(i * 2.1) * 0.8, 1.0 + i * 0.85, -0.4 + Math.cos(i * 2.1) * 0.5);
    M(new THREE.BoxGeometry(3.0, 0.3, 2.2), metal, 0, 0.15, 0.2); win(-0.9, 1.3, 0.95, 0.5, 0.9); win(0.9, 1.3, 0.95, 0.5, 0.9); front = 1.32; signY = 2.95;
  } else if (shape === 'towers') { const hh = v(4.6, 6.0);
    M(new THREE.CylinderGeometry(1.15, 1.25, hh, 24), metal, 0, hh / 2, -0.2); M(new THREE.CylinderGeometry(0.8, 0.85, hh * 0.7, 20), metal2, -1.6, hh * 0.35, 0.1); M(new THREE.CylinderGeometry(0.7, 0.75, hh * 0.55, 20), metal2, 1.6, hh * 0.27, 0.2);
    const bc = M(new THREE.TorusGeometry(1.35, 0.06, 8, 64), trim, 0, hh - 0.4, -0.2, Math.PI / 2); bc.userData.spin = 0.6; bc.userData.tilt = true;
    M(new THREE.CylinderGeometry(0.03, 0.05, 2.4, 6), metal2, 0.35, hh + 1.2, -0.3); M(new THREE.SphereGeometry(0.1, 10, 8), new THREE.MeshBasicMaterial({ color: '#ffffff' }), 0.35, hh + 2.45, -0.3);
    for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(2.36, 0.035, 0.035), trim, 0, 1.0 + k * 1.15, 1.02);
    win(-1.6, 2.1, 0.95, 0.4, 0.7); win(1.6, 1.7, 0.95, 0.4, 0.7); front = 1.26; signY = 2.95;
  } else { const hh = v(2.9, 3.5);
    M(new THREE.BoxGeometry(4.4, hh, 3.0), metal, 0, hh / 2, 0); M(new THREE.BoxGeometry(4.8, 0.45, 3.3), metal2, 0, hh + 0.2, 0); M(new THREE.BoxGeometry(3.4, 0.8, 2.4), metal, 0, hh + 0.8, -0.2);
    for (let k = -2; k <= 2; k++) M(new THREE.BoxGeometry(0.16, hh - 0.2, 0.2), metal2, k * 0.95, hh / 2 - 0.1, 1.55);
    for (let k = 0; k < 5; k++) { const ln = M(new THREE.TorusGeometry(0.2, 0.04, 6, 20), trim, -0.8 + k * 0.4, hh - 0.25, 1.62, 0, k % 2 ? Math.PI / 2 : 0); ln.scale.set(1.3, 0.8, 1); }
    win(-1.45, 1.7, 1.66, 0.36, 0.7); win(1.45, 1.7, 1.66, 0.36, 0.7); front = 1.68; signY = hh + 0.2;
  }
  const sign = M(new THREE.PlaneGeometry(2.6, 0.65), new THREE.MeshBasicMaterial({ map: signTexture(d), transparent: true }), 0, signY, front + 0.01); if (shape === 'ziggurat') sign.scale.setScalar(0.85);
  const door = new THREE.Mesh(archGeo, new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.4), transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, depthWrite: false }));
  door.scale.set(0.8, 0.95, 1); door.position.set(0, 0, front); g.add(door);
  const doorSil = new THREE.Mesh(new THREE.PlaneGeometry(0.34, 0.68), new THREE.MeshBasicMaterial({ map: silT, transparent: true, depthWrite: false })); doorSil.position.set(0.12, 0.36, front + 0.01); g.add(doorSil); windows.push({ sil: doorSil, w: 0.5, ph: 7, door: true });
  const base = new THREE.Mesh(new THREE.TorusGeometry(2.6, 0.022, 8, 80), new THREE.MeshBasicMaterial({ color: acc, transparent: true, opacity: 0.5 })); base.rotation.x = Math.PI / 2; base.position.y = 0.03; g.add(base);
  const hit = new THREE.Mesh(new THREE.BoxGeometry(4.2, 9, 3.6), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 4.5; hit.userData = { kind: 'house', id: h.id }; g.add(hit);
  world.add(g); g.traverse((o) => o.layers.set(1)); g.updateMatrixWorld(true);
  const ho = { def: h, dept: d, group: g, door, base, hit, windows, front: g.localToWorld(V(0, 0, 3.2)), step: g.localToWorld(V(0, 0, 2.0)), label: mkLabel(d.word, d.duty.split(':')[0].split(';')[0], V(h.x, 9.2, h.z)) };
  houseObjs.push(ho); return ho;
}
function buildHouses() { for (const h of HOUSES) { h.title = DEPTS[h.id].word; makeHouse(h, DEPTS[h.id], 0); } }
function animateHouses(t, dt) {
  const show = S.residentsOn && Q.level < 1 && S.motion === 'full';
  for (const ho of houseObjs) {
    for (const w of ho.windows) { w.sil.visible = S.residentsOn && Q.level < 2; if (show) w.sil.position.x = w.door ? 0.12 + Math.sin(t * 0.3 + w.ph) * 0.06 : Math.sin(t * 0.25 + w.ph) * w.w * 0.32; }
    if (S.motion === 'full') ho.group.traverse((o) => { if (o.userData.spin) { if (o.userData.tilt) o.rotation.z += dt * o.userData.spin; else o.rotation.y += dt * o.userData.spin; } });
  }
}

/* ---------- the agent roster: real names from proto/roster, a simulated daily cycle, aggregate counts ---------- */
const ROSTER_DEPT_HOUSE = { Simulation: 'simulation', 'Model Governance': 'governance', Transparency: 'transparency', Operations: 'operations', Audit: 'audit' };
for (const c of CAPABILITIES) for (const r of c.roster) ROSTER_DEPT_HOUSE[r] = c.id;
let ROSTER_RAW = []; try { ROSTER_RAW = JSON.parse(document.getElementById('roster-data').textContent); } catch (e) { errors.push('roster: ' + e.message); }
const hashStr = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
const AG = ROSTER_RAW.map((a) => ({ id: a.id, name: a.name, dept: a.dept, desc: a.desc || '', plugin: String(a.id).split(':')[0], real: false, h: hashStr(a.id), home: a.dept, sentTo: null, sentAt: 0, note: '' }));
AG.unshift(Object.assign({ plugin: 'hopefx', h: 1, home: 'Transparency', sentTo: null, sentAt: 0, note: '' }, CHAT_AGENT));
const ROSTER = { list: AG, byId: new Map(AG.map((a) => [a.id, a])), clockMin: 10 * 60 + 30, paused: false, lastTick: 0, ver: 0 };
const deptOfHouse = (hid) => Object.keys(ROSTER_DEPT_HOUSE).filter((k) => ROSTER_DEPT_HOUSE[k] === hid);
const houseOfDept = (dept) => { const hid = ROSTER_DEPT_HOUSE[dept]; return hid && DEPTS[hid] ? hid : null; };
/* deterministic day: shift start/end, lunch, and for one agent in five a collaboration visit to another housed department */
function agentState(a, m = ROSTER.clockMin) {
  const home = a.sentTo || a.home; const start = 8 * 60 + (a.h % 120), end = 17 * 60 + ((a.h >>> 7) % 150), lunch = 12 * 60 + ((a.h >>> 3) % 60);
  if (a.sentTo && m - a.sentAt < 20 && m >= a.sentAt) return { state: 'moving', where: a.sentTo, why: 'sent by the operator (mock move)' };
  if (m < start || m >= end) return { state: 'resting', where: home, why: 'off shift' };
  if (m >= lunch && m < lunch + 45) return { state: 'resting', where: home, why: 'break in the lounge' };
  if (!a.real && !a.sentTo && a.h % 5 === 0) {
    const housed = Object.keys(DEPTS); const other = housed[(a.h >>> 5) % housed.length]; const od = deptOfHouse(other)[0] || DEPTS[other].word;
    const c0 = 14 * 60 + ((a.h >>> 9) % 90);
    if (od !== home && houseOfDept(home)) { if (m >= c0 && m < c0 + 20) return { state: 'moving', where: od, why: 'going to collaborate with ' + DEPTS[other].word };
      if (m >= c0 + 20 && m < c0 + 80) return { state: 'working', where: od, why: 'visiting ' + DEPTS[other].word + ' to collaborate', visiting: true };
      if (m >= c0 + 80 && m < c0 + 100) return { state: 'moving', where: home, why: 'returning home' }; }
  }
  return { state: 'working', where: home, why: 'at a station' };
}
function rosterCounts() {
  const out = {}; for (const a of ROSTER.list) { const s = agentState(a); const k = s.where; out[k] = out[k] || { working: 0, resting: 0, moving: 0, total: 0, members: 0 }; out[k][s.state]++; out[k].total++; const hm = a.sentTo || a.home; out[hm] = out[hm] || { working: 0, resting: 0, moving: 0, total: 0, members: 0 }; out[hm].members++; }
  return out;
}
const clockText = () => { const m = Math.floor(ROSTER.clockMin) % 1440; return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0'); };
function tickRoster(now) { // one simulated hour every 15 s; paused under reduced motion (states then stay as they are)
  if (!ROSTER.lastTick) ROSTER.lastTick = now; const dtS = (now - ROSTER.lastTick) / 1000; ROSTER.lastTick = now;
  if (ROSTER.paused || S.motion === 'reduced' || document.hidden) return;
  const before = Math.floor(ROSTER.clockMin / 10); ROSTER.clockMin = (ROSTER.clockMin + dtS * 4) % 1440;
  if (Math.floor(ROSTER.clockMin / 10) !== before) { ROSTER.ver++; if (activeRoom) assignBodies(activeRoom); renderRosterCounts(); }
}
function sendAgent(a, dept) { // MOCK move: the agent's department changes for this page only; counts and the visible room follow
  if (!dept || dept === (a.sentTo || a.home)) return false; const prev = a.sentTo || a.home;
  if (activeRoom && rooms[activeRoom]) { const room = rooms[activeRoom]; const Rb = room.residents.find((x) => x.agent && x.agent.id === a.id && x.root.visible); if (Rb && !deptOfHouse(activeRoom).includes(dept)) { Rb.leaving = dept; Rb.path = null; Rb.task = { at: 'exit', act: 'walk', dur: 0.1, after: 'leave', speed: 1.3 }; Rb.lastKey = ''; } }
  a.sentTo = dept === a.home ? null : dept; a.sentAt = ROSTER.clockMin; ROSTER.ver++;
  ROSTER.log = (ROSTER.log || []).concat({ id: a.id, from: prev, to: dept, at: clockText() }).slice(-20);
  if (activeRoom) assignBodies(activeRoom); renderRosterCounts(); renderRosterList();
  note('Roster', 'Send ' + a.name + ' to ' + dept, 'Counts updated', 'In place', 'Mock move only: it changes this page and nothing else. Undo by sending the agent back.');
  say(a.name + ' sent to ' + dept + '. Mock move.'); return true;
}
function agentSpecOf(a) { // AgentSpec field names; roster agents are external plugin agents with no HOPEFX tool access
  if (a.real) return { agent_id: a.id, purpose: a.desc, owner: 'platform:assistant', model_route: 'gateway:reasoning', allowed_tools: ['assistant.market_chart', 'assistant.risk_status', 'assistant.account_balance', 'assistant.platform_status', 'assistant.recent_incidents'], tier: 'READ_ONLY', max_budget: 3, timeout_seconds: 600, memory_policy: 'session', stop_condition: 'final answer, or the tool-call budget is spent', version: '1', status: 'approved (registered in HOPEFX; values shown here are not live)' };
  return { agent_id: a.id, purpose: a.desc || '(no description in the plugin)', owner: 'external plugin ' + a.plugin, model_route: 'none in HOPEFX', allowed_tools: [], tier: 'none: not registered in HOPEFX', max_budget: 0, timeout_seconds: 'n/a', memory_policy: 'none', stop_condition: 'n/a', version: 'n/a', status: 'external plugin agent, MOCK in the prototype, no HOPEFX tool access' };
}

/* ---------- residents: procedural people at human scale, given identities from the roster ---------- */
const residents = []; let rooms = {}; let activeRoom = null;
function labelTex(lines, w = 640, h = 176) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const draw = (ls) => { g.clearRect(0, 0, w, h); g.fillStyle = 'rgba(5,6,10,0.88)'; roundRect(g, 2, 2, w - 4, h - 4, 18); g.fill(); g.textBaseline = 'middle';
    ls.forEach(([txt, col, sz], i) => { g.fillStyle = col; g.font = '600 ' + sz + 'px ui-sans-serif,system-ui,sans-serif'; let s = String(txt); while (g.measureText(s).width > w - 28 && s.length > 4) s = s.slice(0, -2); if (s !== String(txt)) s = s.slice(0, -1) + '…'; g.fillText(s, 14, 30 + i * 40); }); t.needsUpdate = true; };
  draw(lines); return { tex: t, draw };
}
/* ---------- residents (M20): articulated people with a department look, A* paths around furniture, lounge behaviour ---------- */
const SKIN_TONES = ['#f1d7c4', '#e3b892', '#c99a74', '#a46c4a', '#7a4a32', '#5b3a29'];
const HAIR_COLS = ['#1b1612', '#3a2a1e', '#6b4a2c', '#b9a27a', '#9da3ad', '#24252b'];
function makeBody(d) {
  const root = new THREE.Group(); const acc = new THREE.Color(d.accent);
  const jacket = new THREE.MeshStandardMaterial({ color: acc.clone().lerp(new THREE.Color('#2a2d36'), 0.62), metalness: 0.15, roughness: 0.62 });
  const trousers = new THREE.MeshStandardMaterial({ color: 0x23252c, metalness: 0.1, roughness: 0.7 });
  const shoeM = new THREE.MeshStandardMaterial({ color: 0x121317, metalness: 0.3, roughness: 0.5 });
  const skin = new THREE.MeshStandardMaterial({ color: 0xd8b49a, metalness: 0.0, roughness: 0.65 });
  const hairM = new THREE.MeshStandardMaterial({ color: 0x2a2018, roughness: 0.8 });
  const accM = new THREE.MeshBasicMaterial({ color: acc });
  const P = (geo, mat, par, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); par.add(m); return m; };
  const taper = (r0, r1, len, mat, par) => { const m = new THREE.Mesh(new THREE.CylinderGeometry(r0, r1, len, 12), mat); m.position.y = -len / 2; par.add(m); return m; };
  const hips = new THREE.Group(); hips.position.y = 0.92; root.add(hips);
  P(new THREE.SphereGeometry(0.16, 14, 10), trousers, hips, 0, 0.02, 0).scale.set(1.05, 0.62, 0.72);
  const torso = new THREE.Group(); torso.position.y = 0.06; hips.add(torso);
  const prof = [[0.13, 0], [0.135, 0.12], [0.165, 0.3], [0.19, 0.45], [0.18, 0.55], [0.07, 0.6]].map(([r, y]) => new THREE.Vector2(r, y));
  const chest = new THREE.Mesh(new THREE.LatheGeometry(prof, 18), jacket); chest.scale.z = 0.66; torso.add(chest);
  P(new THREE.TorusGeometry(0.075, 0.018, 8, 18), accM, torso, 0, 0.585, 0).rotation.x = Math.PI / 2; // collar
  P(new THREE.BoxGeometry(0.02, 0.5, 0.006), accM, torso, 0.05, 0.3, 0.135); // placket line
  const neck = new THREE.Group(); neck.position.y = 0.6; torso.add(neck); P(new THREE.CylinderGeometry(0.045, 0.05, 0.08, 10), skin, neck, 0, 0.04, 0);
  const head = P(new THREE.SphereGeometry(0.11, 18, 14), skin, neck, 0, 0.18, 0.005); head.scale.set(0.9, 1.08, 1.0);
  for (const sx of [-1, 1]) { P(new THREE.SphereGeometry(0.014, 8, 6), new THREE.MeshBasicMaterial({ color: 0x1a1c22 }), head, sx * 0.038, 0.015, 0.098); P(new THREE.SphereGeometry(0.022, 8, 6), skin, head, sx * 0.104, 0.0, 0.0); }
  P(new THREE.ConeGeometry(0.014, 0.035, 6), skin, head, 0, -0.02, 0.11).rotation.x = Math.PI / 2; // nose
  const hairs = [P(new THREE.SphereGeometry(0.116, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.55), hairM, head, 0, 0.02, -0.005), // short
    P(new THREE.SphereGeometry(0.06, 12, 8), hairM, head, 0, 0.06, -0.11), // bun
    P(new THREE.CylinderGeometry(0.12, 0.125, 0.06, 18), accM, head, 0, 0.085, 0), // cap band
    P(new THREE.SphereGeometry(0.122, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.75), hairM, head, 0, 0.0, -0.01)]; // long
  hairs[1].userData.with = 0; hairs[2].userData.with = 0;
  const badgeC = document.createElement('canvas'); badgeC.width = badgeC.height = 64; const bg = badgeC.getContext('2d'); bg.fillStyle = '#0a0b10'; bg.fillRect(0, 0, 64, 64); bg.strokeStyle = d.accent; bg.lineWidth = 4; bg.strokeRect(2, 2, 60, 60); drawGlyph(bg, d.glyph, 32, 32, 40, '#eef1fa');
  const bt = new THREE.CanvasTexture(badgeC); bt.colorSpace = THREE.SRGBColorSpace; P(new THREE.PlaneGeometry(0.075, 0.075), new THREE.MeshBasicMaterial({ map: bt }), torso, -0.08, 0.43, 0.128);
  const arm = (sx) => { const sh = new THREE.Group(); sh.position.set(sx * 0.2, 0.52, 0); torso.add(sh); P(new THREE.SphereGeometry(0.058, 10, 8), jacket, sh, 0, 0, 0); taper(0.05, 0.042, 0.27, jacket, sh);
    const el = new THREE.Group(); el.position.y = -0.28; sh.add(el); P(new THREE.SphereGeometry(0.043, 8, 6), jacket, el, 0, 0, 0); taper(0.04, 0.032, 0.24, skin, el);
    const hand = new THREE.Group(); hand.position.y = -0.26; el.add(hand); P(new THREE.BoxGeometry(0.06, 0.085, 0.028), skin, hand, 0, -0.035, 0.005); P(new THREE.CylinderGeometry(0.011, 0.01, 0.05, 6), skin, hand, sx * -0.035, -0.02, 0.012).rotation.z = sx * 0.6; return [sh, el, hand]; };
  const [shL, elL, handL] = arm(-1), [shR, elR, handR] = arm(1);
  const leg = (sx) => { const hp = new THREE.Group(); hp.position.set(sx * 0.09, -0.02, 0); hips.add(hp); taper(0.068, 0.056, 0.42, trousers, hp);
    const kn = new THREE.Group(); kn.position.y = -0.43; hp.add(kn); P(new THREE.SphereGeometry(0.055, 8, 6), trousers, kn, 0, 0, 0); taper(0.052, 0.04, 0.4, trousers, kn);
    const ft = P(new THREE.BoxGeometry(0.085, 0.06, 0.22), shoeM, kn, 0, -0.43, 0.045); return [hp, kn]; };
  const [hpL, knL] = leg(-1), [hpR, knR] = leg(1);
  const L = labelTex([['', '#eef1fa', 30]]);
  const lbl = new THREE.Sprite(new THREE.SpriteMaterial({ map: L.tex, transparent: true, depthWrite: false, depthTest: false })); lbl.scale.set(1.35, 0.37, 1); lbl.position.y = 2.15; lbl.renderOrder = 9; root.add(lbl);
  const hit = new THREE.Mesh(new THREE.BoxGeometry(0.6, 1.85, 0.6), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 0.93; root.add(hit);
  return { root, hips, torso, neck, head, shL, shR, elL, elR, handL, handR, hpL, hpR, knL, knR, L, lbl, hit, skin, hairM, hairs, jacket, accBase: acc.clone() };
}
function dressBody(R, a) { // the look follows the agent: skin tone, hair style and colour by the agent's hash; jacket in the department colour, varied a little
  const h = a.h >>> 0; R.skin.color.set(SKIN_TONES[h % SKIN_TONES.length]); R.hairM.color.set(HAIR_COLS[(h >>> 4) % HAIR_COLS.length]);
  const style = (h >>> 8) % 4; R.hairs.forEach((m, i) => { m.visible = i === 0 ? style !== 3 : i === 1 ? style === 1 : i === 2 ? style === 2 : style === 3; });
  R.jacket.color.copy(R.accBase).lerp(new THREE.Color('#2a2d36'), 0.55 + ((h >>> 12) % 5) * 0.05); const s = 0.95 + ((h >>> 16) % 10) / 100; R.root.scale.setScalar(s);
}
const PLANS = {
  sim: [[['go', 'console'], ['do', 'type', 5], ['go', 'field'], ['do', 'point', 3], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'shelf'], ['do', 'read', 4], ['go', 'board'], ['do', 'inspect', 3]], [['go', 'board'], ['do', 'point', 3], ['go', 'meet'], ['do', 'talk', 4]]],
  matrix: [[['go', 'desk'], ['do', 'stamp', 4], ['go', 'board'], ['do', 'point', 2.5]], [['go', 'queue'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'board'], ['do', 'read', 4], ['go', 'meet'], ['do', 'talk', 4]]],
  graph: [[['go', 'graph'], ['do', 'point', 4], ['go', 'cards'], ['do', 'open', 3]], [['go', 'cards'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'sources'], ['do', 'inspect', 3]], [['go', 'sources'], ['do', 'read', 4], ['go', 'meet'], ['do', 'talk', 4]]],
  status: [[['go', 'lane0'], ['go', 'lane2'], ['do', 'inspect', 2.5], ['go', 'board'], ['do', 'point', 2.5]], [['go', 'console'], ['do', 'type', 5], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'board'], ['do', 'read', 3], ['go', 'meet'], ['do', 'talk', 4]]],
  ledger: [[['go', 'board'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'chain'], ['do', 'inspect', 4], ['go', 'chain2'], ['do', 'stamp', 2.5]], [['go', 'archive'], ['do', 'read', 4], ['go', 'meet'], ['do', 'talk', 4]]],
};
const REST_PLANS = [[['go', 'rest'], ['do', 'sit', 9999]], [['go', 'rest2'], ['do', 'talk', 6], ['go', 'rest'], ['do', 'sit', 10]]];
function bodyWord(R) { const hs = R.agent ? agentHelpState(R.agent) : null; if (R.leaving) return '→ MOVING · leaving for ' + R.leaving; if (R.arriving) return '→ MOVING · arriving'; if (hs === 'help') { const iss = openIssues().find((i) => i.owner === R.agent.id); return '? NEEDS HELP · ' + (iss ? iss.reason : ''); } if (hs === 'helping') return '+ HELPING · ' + (R.helpTarget ? 'walking to ' + R.helpTarget : 'writing a proposal'); if (hs === 'waiting') return '⏸ WAITING FOR APPROVAL · proposal sent'; if (R.wait && R.state === 'working' && !R.task) return '⏸ WAITING FOR SKILL ' + R.wait; const st = STATE_BADGE[R.state] || STATE_BADGE.idle; return st[0] + ' ' + st[1] + (R.act && R.state !== 'resting' ? ' · ' + (ACT_WORD[R.act] || R.act) : R.state === 'resting' ? ' · ' + (R.act === 'talk' ? 'chatting in the lounge' : 'in the lounge') : ''); }
function drawBodyLabel(R) { if (!R.agent) return; const key = R.agent.id + '|' + bodyWord(R); if (R.lastKey === key) return; R.lastKey = key;
  R.L.draw([[R.agent.name, '#eef1fa', 30], [R.agent.real ? 'registered HOPEFX agent · read-only' : 'external plugin agent · MOCK', R.agent.real ? '#9fd2e4' : '#ffd98a', 22], [bodyWord(R), R.state === 'refused' ? '#ff9aa6' : R.state === 'waiting' ? '#f5c26b' : '#aab3d0', 24]]); }
function poseResident(R, act, t, w) {
  const ph = t * 6; const sw = Math.sin(ph) * 0.55 * w;
  R.hpL.rotation.x = sw; R.hpR.rotation.x = -sw; R.knL.rotation.x = Math.max(0, -Math.sin(ph)) * 0.9 * w + 0.05; R.knR.rotation.x = Math.max(0, Math.sin(ph)) * 0.9 * w + 0.05;
  let aL = [-sw * 0.7, 0, -0.08], aR = [sw * 0.7, 0, 0.08], eL = -0.15 - 0.25 * w, eR = -0.15 - 0.25 * w, tor = 0.04 * w, nk = 0, hip = Math.abs(Math.sin(ph)) * -0.025 * w, twist = Math.sin(ph) * 0.12 * w;
  if (act === 'type') { aL = [-0.9, 0, -0.18]; aR = [-0.9, 0, 0.18]; eL = -0.8 + Math.sin(t * 9) * 0.08; eR = -0.8 + Math.sin(t * 9 + 1.5) * 0.08; nk = 0.3; }
  if (act === 'read') { aL = [-0.85, 0, -0.32]; aR = [-0.85, 0, 0.32]; eL = eR = -1.15; nk = 0.45 + Math.sin(t * 0.8) * 0.05; }
  if (act === 'point') { aR = [-1.5 + Math.sin(t * 1.5) * 0.08, 0, 0.25]; eR = -0.1; nk = -0.12; }
  if (act === 'open') { aL = [-1.0, 0, -0.85]; aR = [-1.0, 0, 0.85]; eL = eR = -0.25; }
  if (act === 'stamp') { const s = Math.max(0, Math.sin(t * 3)); aR = [-0.6 - 1.3 * s, 0, 0.1]; eR = -0.9 + 0.6 * s; nk = 0.35; tor = 0.15; }
  if (act === 'inspect') { tor = 0.42; nk = 0.3; aL = [-0.3, 0, -0.2]; aR = [-0.3, 0, 0.2]; eL = eR = -0.5; }
  if (act === 'give') { aR = [-1.3, 0, 0.05]; eR = -0.2; }
  if (act === 'talk') { const g = Math.sin(t * 2.2); aR = [-0.7 + g * 0.15, 0, 0.25]; eR = -1.0 + g * 0.2; aL = [-0.25, 0, -0.15]; eL = -0.5; nk = -0.05 + Math.sin(t * 1.3) * 0.06; twist = Math.sin(t * 0.7) * 0.08; }
  if (act === 'wave') { aR = [-0.3, 0, 2.6 + Math.sin(t * 8) * 0.35]; eR = -0.3; nk = -0.1; }
  if (act === 'refuse') { aL = [-0.9, 0.6, -0.5]; aR = [-0.9, -0.6, 0.5]; eL = eR = -1.6; nk = 0.1 + Math.sin(t * 7) * 0.06; }
  if (act === 'sit') { R.hpL.rotation.x = R.hpR.rotation.x = -1.5; R.knL.rotation.x = R.knR.rotation.x = 1.5; hip = -0.44; aL = [-0.35, 0, -0.2]; aR = [-0.35, 0, 0.2]; eL = eR = -0.7; nk = 0.08 + Math.sin(t * 0.5) * 0.04; tor = -0.05; }
  R.shL.rotation.set(...aL); R.shR.rotation.set(...aR); R.elL.rotation.x = eL; R.elR.rotation.x = eR; R.torso.rotation.set(tor, twist, 0); R.neck.rotation.x = nk; R.hips.position.y = 0.92 + hip;
}
/* ---- grid A* inside a room (metres): furniture inflated by a body radius; a blocked target snaps to the nearest free cell ---- */
const NAV = { cell: 0.2, rad: 0.3 };
function buildNav(room) {
  const nx = Math.ceil((ROOM.x1 - ROOM.x0) / NAV.cell), nz = Math.ceil((ROOM.z1 + 0.6 - ROOM.z0) / NAV.cell); const g = new Uint8Array(nx * nz);
  for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) { const x = ROOM.x0 + (i + 0.5) * NAV.cell, z = ROOM.z0 + (j + 0.5) * NAV.cell; let b = x < ROOM.x0 + NAV.rad || x > ROOM.x1 - NAV.rad || z < ROOM.z0 + NAV.rad; if (!b) for (const [a0, a1, c0, c1] of room.col) if (x > a0 - NAV.rad && x < a1 + NAV.rad && z > c0 - NAV.rad && z < c1 + NAV.rad) { b = true; break; } g[i + j * nx] = b ? 1 : 0; }
  room.nav = { nx, nz, g };
}
const cellOf = (x, z) => [clamp(Math.floor((x - ROOM.x0) / NAV.cell), 0, 1e4), clamp(Math.floor((z - ROOM.z0) / NAV.cell), 0, 1e4)];
function navFree(room, i, j) { const n = room.nav; return i >= 0 && j >= 0 && i < n.nx && j < n.nz && !n.g[i + j * n.nx]; }
function nearestFree(room, i, j) { if (navFree(room, i, j)) return [i, j]; for (let r = 1; r < 30; r++) for (let di = -r; di <= r; di++) for (const dj of [-r, r]) { if (navFree(room, i + di, j + dj)) return [i + di, j + dj]; if (navFree(room, i + dj, j + di)) return [i + dj, j + di]; } return [i, j]; }
function findPath(room, from, to) {
  const n = room.nav; const [si, sj] = nearestFree(room, ...cellOf(from[0], from[1])); const [ti, tj] = nearestFree(room, ...cellOf(to[0], to[1]));
  const key = (i, j) => i + j * n.nx; const open = [[0, si, sj]]; const gS = new Map([[key(si, sj), 0]]); const prev = new Map(); const H = (i, j) => Math.hypot(i - ti, j - tj); let found = false, guard = 0;
  while (open.length && guard++ < 6000) { let bi = 0; for (let k = 1; k < open.length; k++) if (open[k][0] < open[bi][0]) bi = k; const [, ci, cj] = open.splice(bi, 1)[0]; if (ci === ti && cj === tj) { found = true; break; }
    for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]]) { const ni = ci + di, nj = cj + dj; if (!navFree(room, ni, nj)) continue; if (di && dj && (!navFree(room, ci + di, cj) || !navFree(room, ci, cj + dj))) continue;
      const ng = gS.get(key(ci, cj)) + (di && dj ? 1.414 : 1); if (ng < (gS.get(key(ni, nj)) ?? 1e9)) { gS.set(key(ni, nj), ng); prev.set(key(ni, nj), key(ci, cj)); open.push([ng + H(ni, nj), ni, nj]); } } }
  if (!found) return [[to[0], to[1]]];
  const cells = []; let k = key(ti, tj); while (k !== undefined && k !== key(si, sj)) { cells.push(k); k = prev.get(k); } cells.reverse();
  const pts = cells.map((c) => [ROOM.x0 + ((c % n.nx) + 0.5) * NAV.cell, ROOM.z0 + (Math.floor(c / n.nx) + 0.5) * NAV.cell]);
  const los = (a, b) => { const steps = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / (NAV.cell * 0.5)); for (let s = 1; s < steps; s++) { const x = a[0] + (b[0] - a[0]) * s / steps, z = a[1] + (b[1] - a[1]) * s / steps; if (!navFree(room, ...cellOf(x, z))) return false; } return true; };
  const out = []; let cur = from; for (let q = 0; q < pts.length; q++) { if (q === pts.length - 1 || !los(cur, pts[q + 1])) { out.push(pts[q]); cur = pts[q]; } } return out.length ? out : [[to[0], to[1]]];
}
function walkTo3(room, R, target, speed, dt, reduced) { // returns true once arrived; follows an A* path and never crosses furniture
  const p = R.root.position; const key = target[0].toFixed(2) + ',' + target[1].toFixed(2);
  if (reduced) { const [i, j] = nearestFree(room, ...cellOf(target[0], target[1])); const fx = ROOM.x0 + (i + 0.5) * NAV.cell, fz = ROOM.z0 + (j + 0.5) * NAV.cell; p.set(fx, 0, fz); R.path = null; return true; }
  if (R.pathKey !== key || !R.path) { R.path = findPath(room, [p.x, p.z], target); R.pathKey = key; }
  if (!R.path.length) return true; const wp = R.path[0]; const dx = wp[0] - p.x, dz = wp[1] - p.z, dist = Math.hypot(dx, dz);
  if (dist < 0.05) { R.path.shift(); return !R.path.length; }
  const sp = Math.min(dist, speed * dt); p.x += dx / dist * sp; p.z += dz / dist * sp; R.root.rotation.y += shortest(Math.atan2(dx, dz) - R.root.rotation.y) * Math.min(1, dt * 7); R.phase += dt; R.act = 'walk'; return false;
}
function stationXZ(room, R, name) {
  if (name === 'peer') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent && !x.resting); if (!pr) return null; const p = pr.root.position; return [p.x + 0.7, p.z + 0.2]; }
  if (name === 'meet') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent && !x.resting); const m = room.st.meet || [0.4, -1.2]; return pr ? [m[0] + (R.idx % 2 ? 0.45 : -0.45), m[1]] : m; }
  return room.st[name] || null;
}
function faceTo(R, x, z, dt, snap) { const a = Math.atan2(x - R.root.position.x, z - R.root.position.z); R.root.rotation.y = snap ? a : R.root.rotation.y + shortest(a - R.root.rotation.y) * Math.min(1, dt * 6); }
function updateResident(room, R, dt, t, reduced, simple) {
  if (!R.agent || !R.root.visible) return; const p = R.root.position;
  if (R.task) { // operator-driven, help visits, departures: walk the A* path, then perform, then report
    const tk = R.task; const s = tk.xz || room.st[tk.at] || [p.x, p.z];
    if (!walkTo3(room, R, s, tk.speed || 1.2, dt, reduced)) { if (!simple) poseResident(R, 'walk', R.phase, 1); drawBodyLabel(R); return; }
    const lk = tk.lookXZ || room.st['look_' + tk.at]; if (lk) faceTo(R, lk[0], lk[1], dt, reduced);
    R.act = tk.act; tk.t = (tk.t || 0) + dt; if (!simple) poseResident(R, tk.act, reduced ? 0.5 : t + R.phase, 0);
    if (!tk.hold && tk.t >= tk.dur) { R.task = null; if (tk.after === 'leave') { R.agent = null; R.root.visible = false; R.leaving = null; assignBodies(room.id, true); return; } R.arriving = false; R.state = tk.after || 'idle'; R.stateUntil = performance.now() + 2500; }
    drawBodyLabel(R); return;
  }
  if (['refused', 'idle', 'waiting'].includes(R.state)) { if (R.stateUntil && performance.now() > R.stateUntil) { R.state = R.resting ? 'resting' : 'working'; R.stateUntil = 0; } }
  if (R.greetAt) { faceTo(R, R.greetAt.x, R.greetAt.z, dt, reduced); R.act = 'wave'; if (!simple) poseResident(R, reduced ? 'idle' : 'wave', t, 0); drawBodyLabel(R); return; }
  const plan = R.resting ? REST_PLANS[R.idx % 2] : R.plan;
  if (reduced) { const first = plan.find((x) => x[0] === 'go' && !['peer', 'meet'].includes(x[1])); const s = room.st[first[1]] || [0, 0]; walkTo3(room, R, [s[0] + (R.resting ? R.restOff || 0 : 0), s[1]], 1, dt, true); if (R.resting && first[1] === 'rest') p.set(s[0] + (R.restOff || 0), 0, s[1]); const doIt = plan.find((x) => x[0] === 'do'); R.act = doIt[1]; poseResident(R, R.act, 0.5, 0); const lk = room.st['look_' + first[1]]; if (lk) faceTo(R, lk[0], lk[1], dt, true); drawBodyLabel(R); return; }
  const st = plan[R.step % plan.length];
  if (st[0] === 'go') { const tg = stationXZ(room, R, st[1]); if (!tg) { R.step++; return; } const tx = tg[0] + (R.resting && st[1] === 'rest' ? R.restOff || 0 : 0);
    if (walkTo3(room, R, [tx, tg[1]], R.resting ? 0.8 : 1.05, dt, false)) { if (R.resting && st[1] === 'rest') p.set(tx, 0, tg[1]); R.step++; R.stepT = 0; } else if (!simple) poseResident(R, 'walk', R.phase, 1); }
  else { R.stepT += dt; const act = st[1]; R.act = act; const prev = plan[(R.step - 1 + plan.length) % plan.length];
    if (act === 'give') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent && !x.resting); if (pr) { faceTo(R, pr.root.position.x, pr.root.position.z, dt); if (R.stepT < 0.6 && room.doc.parent !== R.handR) R.handR.add(room.doc); if (R.stepT > st[2] * 0.6 && room.doc.parent === R.handR) pr.handR.add(room.doc); } }
    else if (act === 'talk') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent && Math.hypot(x.root.position.x - p.x, x.root.position.z - p.z) < 1.6); if (pr) faceTo(R, pr.root.position.x, pr.root.position.z, dt); else { const lk = room.st['look_' + prev[1]]; if (lk) faceTo(R, lk[0], lk[1], dt); } }
    else { const lk = room.st['look_' + prev[1]]; if (lk) faceTo(R, lk[0], lk[1], dt); }
    if (!simple) poseResident(R, act, t + R.phase, 0); if (R.stepT >= st[2]) { R.step++; R.stepT = 0; } }
  drawBodyLabel(R);
}
/* which roster agents are in this room now (arriving ones included), which few get a body, and helpers visiting their requesters */
function roomAgents(hid) { const depts = deptOfHouse(hid); const inRoom = []; for (const a of ROSTER.list) { const s = agentState(a); if (depts.includes(s.where)) inRoom.push([a, s]); } return inRoom; }
function maxBodies() { return !S.residentsOn || Q.level >= 2 ? 0 : Q.level >= 1 ? 2 : 4; }
function assignBodies(hid, arrive = true) {
  const room = rooms[hid]; if (!room) return; const all = roomAgents(hid); const prior = (arr) => arr.sort((x, y) => (y[0].real ? 1 : 0) - (x[0].real ? 1 : 0) || x[0].h - y[0].h);
  const keep = room.residents.filter((R) => R.agent && (R.leaving || R.task && R.task.after === 'leave')).map((R) => R.agent.id);
  const work = prior(all.filter(([, s]) => s.state === 'working')), rest = prior(all.filter(([, s]) => s.state === 'resting')), moving = all.filter(([, s]) => s.state === 'moving');
  const recent = openIssues().slice().sort((x, y) => y.raisedAt - x.raisedAt); const ownersHere = recent.map((i) => work.find(([a]) => a.id === i.owner)).filter(Boolean);
  const helpers = openIssues().filter((i) => i.helper && ownersHere.some(([a]) => a.id === i.owner)).map((i) => [ROSTER.byId.get(i.helper), { state: 'working', why: 'visiting to help', visiting: true }]).filter(([a]) => a);
  const seen = new Set(); const list = []; const push = (e) => { if (e && e[0] && !seen.has(e[0].id) && list.length < maxBodies()) { seen.add(e[0].id); list.push(e); } };
  for (const R of room.residents) if (R.agent && keep.includes(R.agent.id)) push([R.agent, { state: 'moving', why: 'leaving' }]);
  work.filter(([a]) => a.real).forEach(push); ownersHere.slice(0, 1).forEach(push); helpers.slice(0, 1).forEach(push); moving.slice(0, 1).forEach(push);
  const roomForRest = rest.length ? 1 : 0; work.forEach((e) => { if (list.length < maxBodies() - roomForRest) push(e); }); rest.slice(0, 2).forEach(push);
  const byAgent = new Map(room.residents.filter((R) => R.agent).map((R) => [R.agent.id, R]));
  const free = room.residents.filter((R) => !R.agent || !list.some(([a]) => a.id === R.agent.id)); free.forEach((R) => { R.agent = null; R.root.visible = false; R.task = null; });
  list.forEach((e, k) => { let R = byAgent.get(e[0].id); const fresh = !R; if (fresh) R = free.shift(); if (!R) return; R.root.visible = true; R.agent = e[0]; R.why = e[1].why;
    const nowResting = e[1].state === 'resting';
    if (fresh) { dressBody(R, R.agent); R.plan = PLANS[room.kind][k % 3]; R.step = 0; R.stepT = 0; R.task = null; R.path = null; R.restOff = (k % 3 - 1) * 0.55; R.leaving = null; R.arriving = false;
      const ex = room.st.exit; if (arrive || e[1].state === 'moving') { R.root.position.set(ex[0] + 0.5, 0, ex[1] - 0.5); if (e[1].state === 'moving' || e[1].visiting) { R.arriving = true; R.task = { at: nowResting ? 'rest' : 'board', act: 'idle', dur: 0.5, after: 'working' }; } }
      else { const pl = nowResting ? REST_PLANS[R.idx % 2] : R.plan; const f = pl.find((x) => x[0] === 'go' && !['peer', 'meet'].includes(x[1])); const s0 = room.st[f[1]] || [0, 0]; const [i, j] = nearestFree(room, ...cellOf(s0[0] + (nowResting ? R.restOff : 0), s0[1])); R.root.position.set(ROOM.x0 + (i + 0.5) * NAV.cell, 0, ROOM.z0 + (j + 0.5) * NAV.cell); R.step = 1; }
      R.lastKey = ''; R.state = nowResting ? 'resting' : 'working'; }
    else if (!R.task && !['waiting', 'refused'].includes(R.state)) R.state = nowResting ? 'resting' : 'working';
    R.resting = nowResting; });
  room.residentsChanged = true; if (S.mode === 'interior' && activeRoom === hid) renderConsoleResidents();
}
function helpVisits(room) { // the helper of an open issue walks to the requester and talks (and hands over a note)
  for (const iss of openIssues()) { if (!iss.helper) continue; const O = room.residents.find((R) => R.agent && R.agent.id === iss.owner && R.root.visible); const Hh = room.residents.find((R) => R.agent && R.agent.id === iss.helper && R.root.visible); if (!O || !Hh || Hh.task) continue;
    const op = O.root.position; Hh.helpTarget = O.agent.name; Hh.task = { xz: [op.x + 0.75, op.z + 0.15], lookXZ: [op.x, op.z], act: iss.state === 'proposed' ? 'give' : 'talk', dur: 4, after: 'working' }; }
}
function updateResidents(dt, t) {
  if (!activeRoom || !interior.visible || !S.residentsOn || Q.level >= 2) return;
  const room = rooms[activeRoom]; const reduced = S.motion === 'reduced', simple = Q.level >= 1;
  if (!room.lastHelp || t - room.lastHelp > 1) { room.lastHelp = t; helpVisits(room); }
  for (const R of room.residents) updateResident(room, R, dt, t, reduced, simple);
  if (room.update) room.update(t, reduced);
}

/* ---------- interiors: a designed room per department, built in metres (scaled by U), with an operable board ---------- */
let interiorPanel = null, interiorLamp = null;
/* M21: per-department layouts, styles and board rows (all MOCK). No two departments share a layout. */
const PI2 = Math.PI / 2;
const LAYOUT = {
  simulation: { console: [2.6, -1.6], field: [-0.7, -2.9], shelf: [4.5, -3.6, 'shelves'], extra: [['drafting', -3.3, -3.4]] },
  backtesting: { console: [-2.4, -1.4], field: [1.6, -3.0], shelf: [-4.3, -3.4, 'racks'], extra: [['timeline', 1.6, -1.1], ['monitors', 4.7, -2.4, -PI2]] },
  governance: { desk: [2.4, -1.5], queue: [4.4, -3.2], extra: [['gate', -2.4, -3.4], ['bookcase', -4.55, -1.4, PI2]] },
  compliance: { desk: [-2.2, -1.6], queue: [-4.4, -3.2], extra: [['scales', 1.8, -2.6], ['bookcase', 4.55, -3.0, -PI2]] },
  model_registry: { desk: [1.2, -1.3], queue: [4.4, -2.6], extra: [['modelShelf', -2.6, -3.9], ['gate', -1.6, -1.8]] },
  transparency: { graph: [-0.6, -3.2], cards: [3.5, -1.0], sources: [4.4, -3.9], extra: [['readingTable', -3.2, -1.6]] },
  design: { graph: [2.2, -3.0], cards: [-3.4, -0.8], sources: [-4.4, -3.9], extra: [['drafting', 0.0, -1.3], ['moodWall', 4.75, -2.4, -PI2]] },
  growth: { graph: [0.4, -2.8], cards: [3.6, -0.9], sources: [-4.4, -3.6], extra: [['plantBed', -2.4, -0.9], ['mapTable', 2.8, -3.9]] },
  research: { graph: [-2.2, -3.1], cards: [-0.2, -0.8], sources: [4.4, -4.1], extra: [['bookcase', 4.55, -1.4, -PI2], ['readingTable', 1.9, -2.6], ['bookcase', -4.55, -1.8, PI2]] },
  operations: { lanes: [0.2, -2.6], console: [3.0, -0.9], extra: [['racks', -4.3, -3.2, PI2]] },
  data_quality: { lanes: [-0.4, -3.4], console: [-3.2, -1.0], extra: [['gauges', 4.3, -2.2], ['pipes', 1.5, -5.6]] },
  engineering: { lanes: [1.0, -1.9], console: [-3.0, -3.4], extra: [['racks', 4.3, -3.8, -PI2], ['workbench', -1.8, -0.9]] },
  integrations: { lanes: [0.6, -3.5], console: [2.8, -0.9], extra: [['patchWall', -4.75, -2.4, PI2], ['racks', -2.4, -1.4]] },
  alerts: { lanes: [-0.4, -1.8], console: [2.6, -3.6], extra: [['beacon', -3.6, -3.8], ['lampsWall', 4.75, -2.0, -PI2]] },
  audit: { chain: [2.0, -2.6], archive: [4.45, -3.2], extra: [['cabinets', -4.45, -2.6, PI2]] },
  security: { chain: [-1.4, -2.0], archive: [-4.45, -3.4], extra: [['arch', 2.6, -2.6], ['vault', 3.8, -4.9]] },
  finance_ops: { chain: [1.4, -1.5], archive: [4.45, -2.6], extra: [['cabinets', -4.45, -3.2, PI2], ['deskPair', -1.8, -3.6]] },
  execution_review: { chain: [-0.6, -1.3], archive: [-4.45, -3.0], extra: [['booth', 2.8, -3.4], ['monitors', 4.75, -1.0, -PI2]] },
  incident_response: { chain: [2.6, -1.2], archive: [4.45, -3.8], extra: [['roundTable', -1.4, -2.7], ['beacon', -3.9, -4.6]] },
};
const FLOORS = ['tile', 'stone', 'glass', 'grate', 'plank', 'hex', 'carpet', 'concrete', 'checker', 'terrazzo', 'diagonal'];
const DEPT_STYLE = {
  simulation: ['tile', '#15171d', 'rib', 0xd6dcec], backtesting: ['diagonal', '#16181c', 'rib', 0xd8dce8], governance: ['stone', '#18171c', 'frame', 0xdcd6ec], compliance: ['checker', '#19181c', 'frame', 0xe0dcec],
  model_registry: ['hex', '#141619', 'glass', 0xd6dcf0], transparency: ['glass', '#0d1016', 'glass', 0xd4e4ee], design: ['terrazzo', '#1a1a1f', 'frame', 0xe6e2f0], growth: ['carpet', '#16191a', 'rib', 0xd8e8e0],
  research: ['plank', '#1b1916', 'frame', 0xece4d6], operations: ['grate', '#14171a', 'rib', 0xd4e8e0], data_quality: ['concrete', '#17191b', 'rib', 0xd6e6e8], engineering: ['grate', '#121418', 'glass', 0xdae0ea],
  integrations: ['hex', '#13161a', 'rib', 0xd6e2ee], alerts: ['concrete', '#18171a', 'frame', 0xeee6d8], audit: ['plank', '#1a1816', 'frame', 0xe8e0d0], security: ['checker', '#131418', 'glass', 0xd8dcee],
  finance_ops: ['stone', '#181816', 'frame', 0xe6e2d4], execution_review: ['carpet', '#151519', 'rib', 0xdedae8], incident_response: ['diagonal', '#17161a', 'glass', 0xeed8d8],
};
const DEPT_ROWS = { // [id, a, b, state] for matrix and status (status: b = lane), [id, a, state] for ledger, [id, a, b, c] for graph, [id, a, b] for sim
  simulation: { sim: [['S-1', 'stop 1.0x', 'risk 0.25%'], ['S-2', 'stop 1.5x', 'risk 0.25%'], ['S-3', 'stop 1.0x', 'risk 0.50%'], ['S-4', 'stop 2.0x', 'risk 0.50%'], ['S-5', 'stop 1.5x', 'risk 1.00%'], ['S-6', 'stop 2.0x', 'risk 1.00%']] },
  backtesting: { sim: [['B-1', 'window 2021', 'synthetic'], ['B-2', 'window 2022', 'synthetic'], ['B-3', 'window 2023', 'synthetic'], ['B-4', 'window 2024', 'synthetic'], ['B-5', 'window 2025', 'synthetic'], ['B-6', 'walk-forward', 'synthetic']] },
  governance: { matrix: [['P-1', 'balanced route', 'for research', 'pending'], ['P-2', 'deep route', 'for ops', 'pending'], ['P-3', 'fast route', 'for chat', 'allowed'], ['P-4', 'model bundle', 'for research', 'denied'], ['P-5', 'deep route', 'for chat', 'pending']] },
  compliance: { matrix: [['C-1', 'copy rule: no return claims', 'site copy', 'allowed'], ['C-2', 'export audit log weekly', 'audit', 'pending'], ['C-3', 'new data source terms', 'research', 'pending'], ['C-4', 'raise a risk limit', 'risk', 'denied'], ['C-5', 'retention 90 days', 'logs', 'pending']] },
  model_registry: { matrix: [['M-1', 'direction model v12', 'review', 'pending'], ['M-2', 'reward critic v3', 'review', 'denied'], ['M-3', 'news extractor v2', 'staging', 'allowed'], ['M-4', 'OCR provider', 'review', 'pending'], ['M-5', 'toxicity v1', 'review', 'pending']] },
  transparency: { graph: [['T-1', 'read the question', '[0] chat turn', 'now'], ['T-2', 'read risk snapshot', '[1] risk snapshot', '3 s (mock)'], ['T-3', 'read route status', '[2] route status', '41 s (mock)'], ['T-4', 'check platform facts', '[3] platform_facts.md', 'document'], ['T-5', 'compose answer', '[1][2][3]', 'now']] },
  design: { graph: [['D-1', 'brief read', '[1] owner brief', 'document'], ['D-2', 'reference picture', '[2] approved picture', 'document'], ['D-3', 'token check', '[3] index.css', 'document'], ['D-4', 'contrast check', '[4] measured', 'mock'], ['D-5', 'proposal drafted', '[1][2][3]', 'now']] },
  growth: { graph: [['G-1', 'question', '[0] request', 'now'], ['G-2', 'audience notes', '[1] research note', '2 d (mock)'], ['G-3', 'channel notes', '[2] research note', '5 d (mock)'], ['G-4', 'claims check', '[3] copy rules', 'document'], ['G-5', 'summary', '[1][2][3]', 'now']] },
  research: { graph: [['R-1', 'question', '[0] request', 'now'], ['R-2', 'paper search', '[1] library index', 'mock'], ['R-3', 'read abstract', '[2] paper', 'mock'], ['R-4', 'cross-check', '[3] second paper', 'mock'], ['R-5', 'cited note', '[1][2][3]', 'now']] },
  operations: { lanes: ['ingest', 'train', 'report'], status: [['J-1', 'price feed refresh', 'ingest', 'running'], ['J-2', 'news fetch', 'ingest', 'queued'], ['J-3', 'nightly retrain', 'train', 'held'], ['J-4', 'daily report', 'report', 'running'], ['J-5', 'drift check', 'train', 'queued'], ['J-6', 'incident digest', 'report', 'queued']] },
  data_quality: { lanes: ['feeds', 'contracts', 'audits'], status: [['Q-1', 'price feed freshness', 'feeds', 'running'], ['Q-2', 'news feed freshness', 'feeds', 'held'], ['Q-3', 'schema contract check', 'contracts', 'running'], ['Q-4', 'gap scan', 'audits', 'queued'], ['Q-5', 'duplicate scan', 'audits', 'queued']] },
  engineering: { lanes: ['build', 'test', 'review'], status: [['E-1', 'frontend build', 'build', 'running'], ['E-2', 'unit tests', 'test', 'running'], ['E-3', 'e2e tests', 'test', 'held'], ['E-4', 'draft review', 'review', 'queued'], ['E-5', 'lint', 'build', 'queued']] },
  integrations: { lanes: ['connect', 'sync', 'health'], status: [['I-1', 'connector health', 'health', 'running'], ['I-2', 'calendar sync (mock)', 'sync', 'held'], ['I-3', 'docs sync (mock)', 'sync', 'queued'], ['I-4', 'token expiry check', 'health', 'running'], ['I-5', 'new connector review', 'connect', 'queued']] },
  alerts: { lanes: ['watch', 'notify', 'ack'], status: [['A-1', 'drawdown amber watch', 'watch', 'running'], ['A-2', 'feed stale alert', 'notify', 'held'], ['A-3', 'model age alert', 'notify', 'queued'], ['A-4', 'ack queue', 'ack', 'running'], ['A-5', 'digest', 'ack', 'queued']] },
  audit: { ledger: [['E-1', 'read risk snapshot', 'done'], ['E-2', 'raise leverage to 1:500', 'refused'], ['E-3', 'pin the route panel', 'proposed'], ['E-4', 'open simulation room', 'done'], ['E-5', 'place live order', 'refused'], ['E-6', 'delete audit entry', 'refused'], ['E-7', 'propose report schedule', 'proposed']] },
  security: { ledger: [['F-1', 'secret scan: clean', 'done'], ['F-2', 'dependency advisory triage', 'proposed'], ['F-3', 'scan an outside host', 'refused'], ['F-4', 'rotate a test credential', 'proposed'], ['F-5', 'pickle scan: 0 denylisted', 'done'], ['F-6', 'disable the kill switch', 'refused']] },
  finance_ops: { ledger: [['O-1', 'reconciliation report drafted', 'done'], ['O-2', 'move money between accounts', 'refused'], ['O-3', 'invoice review note', 'proposed'], ['O-4', 'approve a withdrawal', 'refused'], ['O-5', 'monthly summary drafted', 'done']] },
  execution_review: { ledger: [['X-1', 'review fill record 0412', 'done'], ['X-2', 'replay order timeline', 'done'], ['X-3', 'place an order', 'refused'], ['X-4', 'note slippage finding', 'proposed'], ['X-5', 'cancel an order', 'refused']] },
  incident_response: { ledger: [['N-1', 'feed outage logged', 'done'], ['N-2', 'acknowledge incident 17', 'proposed'], ['N-3', 'restart the engine', 'refused'], ['N-4', 'post-incident note', 'proposed'], ['N-5', 'page the on-call', 'refused']] },
};

const ROOM_STYLE = { // floor pattern, materials and light per kind: each department reads differently even before you read its sign
  sim: { floor: 'tile', fc: '#15171d', fr: 0.3, fm: 0.55, wall: '#13151b', panel: 'rib', light: 0xd6dcec },
  matrix: { floor: 'stone', fc: '#18171c', fr: 0.45, fm: 0.35, wall: '#16151b', panel: 'frame', light: 0xdcd6ec },
  graph: { floor: 'glass', fc: '#0d1016', fr: 0.12, fm: 0.7, wall: '#11141a', panel: 'glass', light: 0xd4e4ee },
  status: { floor: 'grate', fc: '#14171a', fr: 0.5, fm: 0.8, wall: '#121518', panel: 'rib', light: 0xd4e8e0 },
  ledger: { floor: 'plank', fc: '#1a1816', fr: 0.55, fm: 0.2, wall: '#17150f', panel: 'frame', light: 0xe8e0d0 },
};
function floorTexture(style, accent) {
  const c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d'); g.fillStyle = style.fc; g.fillRect(0, 0, 512, 512);
  const R = rngSeed(style.floor.length * 31 + 7); const shade = (k) => { const v = Math.floor(18 + k * 14); return 'rgb(' + v + ',' + v + ',' + (v + 4) + ')'; };
  if (style.floor === 'tile') { for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { g.fillStyle = shade(R()); g.fillRect(i * 128 + 2, j * 128 + 2, 124, 124); } g.strokeStyle = accent; g.globalAlpha = 0.35; g.lineWidth = 2; for (let i = 0; i <= 4; i++) { g.beginPath(); g.moveTo(i * 128, 0); g.lineTo(i * 128, 512); g.moveTo(0, i * 128); g.lineTo(512, i * 128); g.stroke(); } }
  if (style.floor === 'stone') { for (let j = 0; j < 8; j++) for (let i = 0; i < 4; i++) { g.fillStyle = shade(R() * 0.8); g.fillRect(i * 128 + (j % 2) * 64 + 2, j * 64 + 2, 124, 60); } }
  if (style.floor === 'glass') { g.fillStyle = 'rgba(160,200,230,0.25)'; for (let i = 0; i < 16; i++) for (let j = 0; j < 16; j++) { g.beginPath(); g.arc(16 + i * 32, 16 + j * 32, 1.6, 0, 7); g.fill(); } }
  if (style.floor === 'grate') { for (let j = 0; j < 4; j++) { g.fillStyle = shade(0.5); g.fillRect(0, j * 128 + 2, 512, 124); g.strokeStyle = 'rgba(0,0,0,0.6)'; g.lineWidth = 3; for (let i = 0; i < 32; i++) { g.beginPath(); g.moveTo(i * 16, j * 128 + 8); g.lineTo(i * 16, j * 128 + 120); g.stroke(); } } }
  if (style.floor === 'plank') { for (let j = 0; j < 8; j++) { const off = R() * 512; g.fillStyle = 'rgb(' + Math.floor(30 + R() * 10) + ',' + Math.floor(27 + R() * 8) + ',' + Math.floor(22 + R() * 6) + ')'; g.fillRect(0, j * 64 + 1, 512, 62); g.fillStyle = 'rgba(0,0,0,0.5)'; g.fillRect(off, j * 64, 3, 64); } }
  if (style.floor === 'hex') { g.strokeStyle = 'rgba(160,170,200,0.22)'; g.lineWidth = 2; const r = 32; for (let j = 0; j < 10; j++) for (let i = 0; i < 10; i++) { const cx = i * r * 1.5, cy = j * r * 1.732 + (i % 2) * r * 0.866; g.beginPath(); for (let k = 0; k <= 6; k++) { const a = k * Math.PI / 3; g.lineTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r); } g.stroke(); } }
  if (style.floor === 'carpet') { for (let i = 0; i < 6000; i++) { const v = 20 + R() * 16; g.fillStyle = 'rgb(' + Math.floor(v) + ',' + Math.floor(v + 2) + ',' + Math.floor(v + 6) + ')'; g.fillRect(R() * 512, R() * 512, 2, 2); } g.strokeStyle = accent; g.globalAlpha = 0.25; g.lineWidth = 6; g.strokeRect(24, 24, 464, 464); g.globalAlpha = 1; }
  if (style.floor === 'concrete') { for (let i = 0; i < 900; i++) { const v = 22 + R() * 14; g.fillStyle = 'rgba(' + Math.floor(v) + ',' + Math.floor(v) + ',' + Math.floor(v + 3) + ',0.6)'; g.beginPath(); g.arc(R() * 512, R() * 512, 1 + R() * 6, 0, 7); g.fill(); } g.strokeStyle = 'rgba(0,0,0,0.5)'; g.lineWidth = 2; g.beginPath(); g.moveTo(256, 0); g.lineTo(256, 512); g.moveTo(0, 256); g.lineTo(512, 256); g.stroke(); }
  if (style.floor === 'checker') { for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) { g.fillStyle = (i + j) % 2 ? shade(0.25) : shade(0.75); g.fillRect(i * 64, j * 64, 64, 64); } }
  if (style.floor === 'terrazzo') { for (let i = 0; i < 700; i++) { const k = R(); g.fillStyle = k < 0.15 ? accent : 'rgba(' + Math.floor(40 + R() * 40) + ',' + Math.floor(40 + R() * 40) + ',' + Math.floor(46 + R() * 40) + ',0.8)'; g.globalAlpha = k < 0.15 ? 0.45 : 1; g.beginPath(); g.ellipse(R() * 512, R() * 512, 1.5 + R() * 4, 1 + R() * 3, R() * 3, 0, 7); g.fill(); } g.globalAlpha = 1; }
  if (style.floor === 'diagonal') { g.strokeStyle = 'rgba(160,170,200,0.16)'; g.lineWidth = 10; for (let i = -512; i < 1024; i += 48) { g.beginPath(); g.moveTo(i, 0); g.lineTo(i + 512, 512); g.stroke(); } }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(4, 4); t.anisotropy = 8; return t;
}
function wallTexture(style) {
  const c = document.createElement('canvas'); c.width = 512; c.height = 256; const g = c.getContext('2d'); g.fillStyle = style.wall; g.fillRect(0, 0, 512, 256);
  if (style.panel === 'rib') { for (let i = 0; i < 8; i++) { const gr = g.createLinearGradient(i * 64, 0, i * 64 + 64, 0); gr.addColorStop(0, 'rgba(255,255,255,0.05)'); gr.addColorStop(0.5, 'rgba(255,255,255,0)'); gr.addColorStop(1, 'rgba(0,0,0,0.25)'); g.fillStyle = gr; g.fillRect(i * 64, 0, 64, 256); } }
  if (style.panel === 'frame') { g.strokeStyle = 'rgba(255,255,255,0.07)'; g.lineWidth = 4; for (let i = 0; i < 4; i++) g.strokeRect(i * 128 + 12, 20, 104, 216); }
  if (style.panel === 'glass') { g.fillStyle = 'rgba(150,190,220,0.06)'; for (let i = 0; i < 4; i++) g.fillRect(i * 128 + 6, 6, 116, 244); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = THREE.RepeatWrapping; t.repeat.set(2, 1); return t;
}
const ROOM = { x0: -4.8, x1: 4.8, z0: -6.0, z1: 2.8, h: 3.2 }; // metres; the front is open (a cut-away), the camera looks in from there
function buildInterior() {
  const lamp = new THREE.PointLight(0xd0d6e6, 70, 30, 1.2); lamp.position.set(1.0, 5.2, -5.5); interior.add(lamp); interiorLamp = lamp;
  const motes = new Float32Array(240 * 3); for (let i = 0; i < 240; i++) { motes[i * 3] = (Math.random() - 0.5) * 22; motes[i * 3 + 1] = Math.random() * 7; motes[i * 3 + 2] = 5 - Math.random() * 18; }
  const mp = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(motes, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.04, map: glowTexture('#ffffff', '#9aa8ff', 32), transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false })); interior.add(mp); interior.userData.motes = mp;
  for (const h of HOUSES) rooms[h.id] = buildRoom(h.id, DEPTS[h.id]);
  showRoom(null);
}
function boardCanvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return { c, g: c.getContext('2d'), t }; }
function buildRoom(id, d) {
  const ds = DEPT_STYLE[id]; const style = ds ? Object.assign({}, ROOM_STYLE[d.kind], { floor: ds[0], fc: ds[1], panel: ds[2], light: ds[3] }) : ROOM_STYLE[d.kind]; const acc = new THREE.Color(d.accent);
  const grp = new THREE.Group(); grp.scale.setScalar(U); interior.add(grp);
  const room = { id, kind: d.kind, d, grp, residents: [], st: {}, col: [], update: null, data: null, doc: null, boardMesh: null, updaters: [], style };
  const metal = new THREE.MeshStandardMaterial({ color: 0x1c1f27, metalness: 0.7, roughness: 0.36 }), dark = new THREE.MeshStandardMaterial({ color: 0x101217, metalness: 0.5, roughness: 0.5 });
  const trim = new THREE.MeshBasicMaterial({ color: acc }), glow = new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.4).multiplyScalar(1.2) });
  const M = (geo, mat, x, y, z, ry = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.y = ry; grp.add(m); return m; };
  const box = (w, h, dd, x, y, z, mat = metal, collide = true, ry = 0) => { const m = M(new THREE.BoxGeometry(w, h, dd), mat, x, y, z, ry); if (collide) { const hw = (ry ? dd : w) / 2, hd = (ry ? w : dd) / 2; room.col.push([x - hw, x + hw, z - hd, z + hd]); } return m; };
  // shell: floor, back and side walls with panels, cornice light coves, a coffered ceiling with light panels
  const fl = M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.z1 - ROOM.z0), new THREE.MeshStandardMaterial({ map: floorTexture(style, d.accent), metalness: style.fm * 0.5, roughness: Math.max(0.62, style.fr) }), 0, 0, (ROOM.z0 + ROOM.z1) / 2); fl.rotation.x = -Math.PI / 2; fl.userData.floor = true; room.floor = fl;
  const wt = wallTexture(style); const wallM = new THREE.MeshStandardMaterial({ map: wt, metalness: 0.45, roughness: 0.55, side: THREE.DoubleSide });
  M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.h), wallM, 0, ROOM.h / 2, ROOM.z0);
  for (const sx of [-1, 1]) { const w = M(new THREE.PlaneGeometry(ROOM.z1 - ROOM.z0, ROOM.h), wallM, sx * ROOM.x1, ROOM.h / 2, (ROOM.z0 + ROOM.z1) / 2); w.rotation.y = -sx * Math.PI / 2; }
  { // M23b: front wall with the EXIT doorway, shown only when the camera turns away from the cutaway view (free look 360 inside)
    const fw = new THREE.Group(); const dx0 = -4.3, dx1 = -3.0, dh = 2.3, z = ROOM.z1 - 0.02;
    const L = M(new THREE.PlaneGeometry(dx0 - ROOM.x0, ROOM.h), wallM, (ROOM.x0 + dx0) / 2, ROOM.h / 2, z), Rr = M(new THREE.PlaneGeometry(ROOM.x1 - dx1, ROOM.h), wallM, (dx1 + ROOM.x1) / 2, ROOM.h / 2, z), T = M(new THREE.PlaneGeometry(dx1 - dx0, ROOM.h - dh), wallM, (dx0 + dx1) / 2, (ROOM.h + dh) / 2, z);
    const frameMat = new THREE.MeshBasicMaterial({ color: 0x9fe8c0 }); const fr = [M(new THREE.BoxGeometry(0.05, dh, 0.05), frameMat, dx0, dh / 2, z), M(new THREE.BoxGeometry(0.05, dh, 0.05), frameMat, dx1, dh / 2, z), M(new THREE.BoxGeometry(dx1 - dx0, 0.05, 0.05), frameMat, (dx0 + dx1) / 2, dh, z)];
    const ex = labelSprite('EXIT', 0.7, 0.22, 40, '#9fe8c0'); ex.position.set((dx0 + dx1) / 2, dh + 0.25, z - 0.05);
    for (const o of [L, Rr, T, ...fr]) { o.parent && o.parent.remove(o); fw.add(o); } fw.add(ex); for (const o of [L, Rr, T]) o.rotation.y = Math.PI; fw.visible = false; grp.add(fw); room.frontWall = fw; }
  for (const [x, z, ry, len] of [[0, ROOM.z0 + 0.03, 0, ROOM.x1 - ROOM.x0], [ROOM.x0 + 0.03, (ROOM.z0 + ROOM.z1) / 2, Math.PI / 2, ROOM.z1 - ROOM.z0], [ROOM.x1 - 0.03, (ROOM.z0 + ROOM.z1) / 2, Math.PI / 2, ROOM.z1 - ROOM.z0]]) {
    M(new THREE.BoxGeometry(len, 0.03, 0.03), glow, x, ROOM.h - 0.12, z, ry); M(new THREE.BoxGeometry(len, 0.12, 0.05), dark, x, 0.06, z, ry); M(new THREE.BoxGeometry(len, 0.015, 0.02), trim, x, 0.13, z, ry); }
  for (const x of [-2.6, 4.4]) box(0.3, ROOM.h, 0.25, x, ROOM.h / 2, ROOM.z0 + 0.12, dark, false);
  const ceil = M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.z1 - ROOM.z0), new THREE.MeshStandardMaterial({ color: 0x121318, metalness: 0.1, roughness: 0.92, side: THREE.DoubleSide }), 0, ROOM.h, (ROOM.z0 + ROOM.z1) / 2); ceil.rotation.x = Math.PI / 2;
  for (let i = -1; i <= 1; i++) for (let j = 0; j < 2; j++) { const lp = M(new THREE.PlaneGeometry(1.2, 0.6), new THREE.MeshBasicMaterial({ color: new THREE.Color(style.light).multiplyScalar(0.16), side: THREE.DoubleSide }), i * 2.8, ROOM.h - 0.01, -4.6 + j * 2.4); lp.rotation.x = Math.PI / 2; }
  // department sign on the back wall and an EXIT sign at the front left (walk onto the marker, press Esc, or use Leave)
  const sign = M(new THREE.PlaneGeometry(1.5, 0.375), new THREE.MeshBasicMaterial({ map: signTexture(d), transparent: true }), -3.65, 2.85, ROOM.z0 + 0.04);
  room.st.exit = [-3.9, 2.1];
  { const c = document.createElement('canvas'); c.width = 256; c.height = 96; const g = c.getContext('2d'); g.fillStyle = '#0b0d12'; g.fillRect(0, 0, 256, 96); g.strokeStyle = '#eef1fa'; g.lineWidth = 4; g.strokeRect(3, 3, 250, 90); g.fillStyle = '#eef1fa'; g.font = '700 40px ui-sans-serif,system-ui,sans-serif'; g.textBaseline = 'middle'; g.fillText('← EXIT', 22, 40); g.font = '500 20px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = '#aab3d0'; g.fillText('or press Esc', 26, 74); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    M(new THREE.PlaneGeometry(0.8, 0.3), new THREE.MeshBasicMaterial({ map: t }), -3.9, 2.0, 2.1); M(new THREE.CylinderGeometry(0.02, 0.02, 1.85, 8), metal, -3.9, 0.92, 2.08);
    const ring = M(new THREE.RingGeometry(0.42, 0.5, 48), new THREE.MeshBasicMaterial({ color: 0xeef1fa, side: THREE.DoubleSide }), -3.9, 0.012, 2.1); ring.rotation.x = -Math.PI / 2; }
  // lounge (rest area) in the front right corner: bench, low table, planter, label
  box(1.7, 0.45, 0.5, 3.6, 0.225, 1.3, metal); box(0.6, 0.4, 0.6, 3.6, 0.2, 0.55, dark); M(new THREE.CylinderGeometry(0.22, 0.18, 0.6, 16), dark, 4.4, 0.3, 0.2); M(new THREE.SphereGeometry(0.32, 14, 10), new THREE.MeshStandardMaterial({ color: 0x2c3a34, roughness: 0.8 }), 4.4, 0.85, 0.2);
  room.col.push([4.1, 4.7, -0.1, 0.5]); room.st.rest = [3.6, 1.62]; room.st.look_rest = [3.6, 0];
  const rl = labelSprite('REST AREA', 0.9, 0.18, 30, '#aab3d0'); rl.position.set(3.6, 1.0, 1.0); grp.add(rl);
  // dressing that makes it a place: a rug with an accent edge, wall screens on the side walls, pendant lamps, planters
  { const rug = M(new THREE.PlaneGeometry(5.2, 3.6), new THREE.MeshStandardMaterial({ color: new THREE.Color(style.fc).multiplyScalar(1.6), roughness: 0.95, metalness: 0 }), 0.6, 0.006, -2.6); rug.rotation.x = -Math.PI / 2;
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(5.2, 3.6)), new THREE.LineBasicMaterial({ color: acc })); edge.rotation.x = -Math.PI / 2; edge.position.set(0.6, 0.008, -2.6); grp.add(edge);
    for (const sx of [-1, 1]) { const sc = M(new THREE.PlaneGeometry(1.6, 0.9), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.28) }), sx * (ROOM.x1 - 0.04), 1.9, -3.4); sc.rotation.y = -sx * Math.PI / 2; const fr = M(new THREE.BoxGeometry(0.04, 0.96, 1.66), dark, sx * (ROOM.x1 - 0.02), 1.9, -3.4); }
    for (const [x, z] of [[-1.6, -3.6], [1.4, -1.2], [2.8, -4.4]]) { M(new THREE.CylinderGeometry(0.008, 0.008, 0.7, 6), dark, x, ROOM.h - 0.35, z); const sh = M(new THREE.ConeGeometry(0.22, 0.18, 20, 1, true), metal, x, ROOM.h - 0.75, z); M(new THREE.CircleGeometry(0.2, 20), new THREE.MeshBasicMaterial({ color: new THREE.Color(style.light).multiplyScalar(0.55), side: THREE.DoubleSide }), x, ROOM.h - 0.84, z).rotation.x = Math.PI / 2; }
    for (const [x, z] of [[-4.3, -5.5], [-4.3, 0.8]]) { M(new THREE.CylinderGeometry(0.24, 0.2, 0.55, 16), dark, x, 0.275, z); M(new THREE.SphereGeometry(0.36, 14, 10), new THREE.MeshStandardMaterial({ color: 0x26332d, roughness: 0.85 }), x, 0.82, z); room.col.push([x - 0.3, x + 0.3, z - 0.3, z + 0.3]); } }
  // the board: large, on the back wall, drawn from the same data the HTML console shows
  const B = boardCanvas(1600, 768); const bm = M(new THREE.PlaneGeometry(5.0, 2.4), new THREE.MeshBasicMaterial({ map: B.t, toneMapped: false }), 0.9, 1.72, ROOM.z0 + 0.06); // M29: no tone mapping, so the surface-card colours stay the platform's bm.userData = { kind: 'board', id };
  M(new THREE.BoxGeometry(5.1, 2.5, 0.04), dark, 0.9, 1.72, ROOM.z0 + 0.03); M(new THREE.BoxGeometry(5.1, 0.025, 0.06), trim, 0.9, 0.47, ROOM.z0 + 0.05);
  room.boardMesh = bm; room.B = B; room.st.board = [0.9, -5.0]; room.st.look_board = [0.9, ROOM.z0];
  room.doc = new THREE.Mesh(new THREE.PlaneGeometry(0.16, 0.21), new THREE.MeshBasicMaterial({ color: 0xe8ecf6, side: THREE.DoubleSide })); room.doc.position.set(0, -0.06, 0.06); room.doc.rotation.x = -1.2;
  const desk = (x, z, w = 1.6) => { box(w, 0.75, 0.7, x, 0.375, z, metal); box(w + 0.02, 0.02, 0.72, x, 0.76, z, trim, false); const scr = M(new THREE.PlaneGeometry(w * 0.45, 0.32), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.6) }), x - w * 0.18, 1.0, z - 0.2); const scr2 = M(new THREE.PlaneGeometry(w * 0.35, 0.32), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.45) }), x + w * 0.24, 1.0, z - 0.2); return [scr, scr2]; };
  room.propLabels = []; const lab = (txt, x, y, z) => { const s = labelSprite(txt, 1.6, 0.16, 26, '#ffd98a'); s.position.set(x, y, z); grp.add(s); room.propLabels.push(s); return s; };
  /* M21: every department has its own layout and props. The kind decides the board's behaviour; the LAYOUT decides where things stand
     and which signature props make the room recognisable. Stations are named after the props that define them. */
  const LY = LAYOUT[id] || LAYOUT[{ sim: 'simulation', matrix: 'governance', graph: 'transparency', status: 'operations', ledger: 'audit' }[d.kind]];
  const look = (name, lx, lz) => { room.st['look_' + name] = [lx, lz]; };
  const animMat = new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.75), emissive: acc.clone().multiplyScalar(0.25), metalness: 0.3, roughness: 0.5 });
  const PROPS = {
    console: (x, z) => { desk(x, z); room.st.console = [x, z - 0.75]; look('console', x, z + 3); },
    desk: (x, z) => { desk(x, z); room.st.desk = [x, z - 0.75]; look('desk', x, z + 3); const stamp = M(new THREE.CylinderGeometry(0.06, 0.08, 0.16, 16), trim, x + 0.4, 0.92, z + 0.05); room.updaters.push((t, r) => { stamp.position.y = 0.92 + (r ? 0 : Math.max(0, Math.sin(t * 3)) * 0.18); }); },
    shelf: (x, z, kind2) => { if (kind2 === 'racks') PROPS.racks(x, z, x > 0 ? -Math.PI / 2 : Math.PI / 2); else { box(0.5, 2.0, 1.6, x, 1.0, z, metal); for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(0.04, 0.06, 1.4), trim, x + (x > 0 ? -0.26 : 0.26), 0.4 + k * 0.45, z); } room.st.shelf = [x + (x > 0 ? -0.8 : 0.8), z]; look('shelf', x, z); },
    field: (x, z) => { box(1.5, 0.1, 1.5, x, 0.05, z, dark); const bars = new THREE.InstancedMesh(new THREE.BoxGeometry(0.18, 1, 0.18), animMat, 36); bars.position.set(x, 0.1, z); grp.add(bars); lab('WHAT-IF FIELD · SIMULATED', x, 1.75, z);
      room.st.field = [x + 1.25, z + 0.5]; look('field', x, z);
      room.updaters.push((t, r) => { const dd = room.data; for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) { const k = clamp(dd.step / 6 - (i + j) * 0.04, 0.03, 1); const h = Math.max(0.02, barH(i, j) * 0.6 * k * (dd.rows[Math.min(dd.rows.length - 1, i)].sel ? 1.25 : 1)); _m4.compose(V((i - 2.5) * 0.22, h / 2, (j - 2.5) * 0.22), new THREE.Quaternion(), V(1, h, 1)); bars.setMatrixAt(i * 6 + j, _m4); } bars.instanceMatrix.needsUpdate = true; }); },
    queue: (x, z) => { const ry = 0; box(0.7, 0.95, 2.6, x, 0.475, z, metal); const cards = []; for (let k = 0; k < 5; k++) cards.push(M(new THREE.BoxGeometry(0.32, 0.03, 0.24), new THREE.MeshStandardMaterial({ color: 0xd8dceb, roughness: 0.6 }), x, 0.97, z + 1.1 - k * 0.5)); lab('REVIEW QUEUE · MOCK', x, 1.5, z);
      room.st.queue = [x + (x > 0 ? -0.8 : 0.8), z]; look('queue', x, z);
      room.updaters.push((t, r) => { const pend = room.data.rows.filter((q) => q.state === 'pending').length; cards.forEach((c, k) => { c.visible = k < pend; c.position.z = r ? z + 1.1 - k * 0.5 : z + 1.2 - ((k * 0.5 + t * 0.12) % 2.4); }); }); },
    graph: (x, z) => { box(1.2, 0.5, 1.2, x, 0.25, z, dark); const nodes = [], edges = []; const NP = [[-0.5, 0.3], [-0.2, 0.6], [-0.2, 0.15], [0.15, 0.75], [0.15, 0.4], [0.15, 0.05], [0.5, 0.55], [0.5, 0.2], [0.8, 0.4]];
      for (const [nx, ny] of NP) nodes.push(M(new THREE.SphereGeometry(0.05, 12, 8), new THREE.MeshBasicMaterial({ color: '#eef6ff' }), x + nx - 0.15, 0.9 + ny, z));
      for (const [a, b] of [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [4, 6], [5, 7], [6, 8], [7, 8]]) { const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([nodes[a].position, nodes[b].position]), lineMat(d.accent, 0.8)); grp.add(ln); edges.push(ln); }
      lab('TRACE GRAPH · MOCK', x, 1.95, z); room.st.graph = [x + 1.3, z + 0.6]; look('graph', x, z);
      room.updaters.push(() => { const sel = room.data.rows.findIndex((q) => q.sel); const n = room.data.built; nodes.forEach((o, i) => { o.visible = i < n; o.scale.setScalar(i === sel ? 1.8 : 1); }); edges.forEach((e, i) => { e.visible = i < n - 1; }); }); },
    cards: (x, z) => { for (let k = 0; k < 3; k++) { box(0.45, 1.05, 0.35, x, 0.525, z - k * 0.65, metal); M(new THREE.BoxGeometry(0.5, 0.32, 0.03), glow, x, 1.15, z - k * 0.65 + 0.12); } lab('CITATIONS', x, 1.6, z - 0.6); room.st.cards = [x + (x > 0 ? -0.8 : 0.8), z - 0.6]; look('cards', x, z - 0.6); },
    sources: (x, z) => { for (let k = 0; k < 3; k++) box(0.6, 0.7 + k * 0.35, 0.6, x, (0.7 + k * 0.35) / 2, z - k * 0.7, dark); room.st.sources = [x + (x > 0 ? -1.0 : 1.0), z - 0.6]; look('sources', x, z - 0.6); },
    lanes: (x, z) => { const blocks = []; for (let l = 0; l < 3; l++) { box(3.6, 0.85, 0.36, x, 0.425, z - l * 0.42, metal, false); M(new THREE.BoxGeometry(3.6, 0.01, 0.03), trim, x, 0.86, z - l * 0.42 + 0.17);
        for (let k = 0; k < 3; k++) blocks.push([M(new THREE.BoxGeometry(0.3, 0.16, 0.22), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.7), emissive: acc.clone().multiplyScalar(0.2) }), x, 0.94, z - l * 0.42), l, k]); }
      room.col.push([x - 1.8, x + 1.8, z - 1.0, z + 0.2]); lab('JOB LANES · MOCK', x, 1.4, z - 0.4); room.st.lane0 = [x - 1.8, z + 0.6]; room.st.lane2 = [x + 1.8, z + 0.6]; look('lane0', x, z - 0.3); look('lane2', x, z - 0.3);
      room.updaters.push((t, r) => { const dd = room.data; blocks.forEach(([b, l, k]) => { const lane = dd.lanes[l]; const held = lane.paused; b.material.emissiveIntensity = held ? 0.1 : 1; b.position.x = held || r ? x - 1.4 + k * 0.9 : x - 1.6 + (((t * (0.35 + l * 0.15)) + k * 1.2) % 3.6); }); }); },
    chain: (x, z) => { box(2.4, 0.8, 0.5, x, 0.4, z, metal); const links = []; for (let k = 0; k < 6; k++) { const l = M(new THREE.TorusGeometry(0.12, 0.025, 8, 20), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.85), metalness: 0.8, roughness: 0.3, emissive: acc.clone().multiplyScalar(0.15) }), x - 1.0 + k * 0.4, 0.95, z); l.rotation.y = k % 2 ? Math.PI / 2 : 0; links.push(l); }
      lab(id === 'security' ? 'FINDINGS QUEUE · MOCK' : 'HASH CHAIN · MOCK', x, 1.35, z); room.st.chain = [x - 0.4, z - 0.75]; room.st.chain2 = [x + 0.6, z - 0.75]; look('chain', x - 0.4, z); look('chain2', x + 0.6, z);
      room.updaters.push((t, r) => { const sel = room.data.rows.findIndex((q) => q.sel); links.forEach((l, k) => { l.position.y = 0.95 + (r ? 0 : Math.max(0, Math.sin(t * 2 - k * 0.6)) * 0.04); l.scale.setScalar(k === sel % 6 && sel >= 0 ? 1.4 : 1); }); }); },
    archive: (x, z) => { for (let k = 0; k < 3; k++) box(0.55, 1.9, 0.9, x, 0.95, z - k * 0.95, metal); room.st.archive = [x + (x > 0 ? -0.9 : 0.9), z - 0.9]; look('archive', x, z - 0.9); },
    // signature props (one or two per department)
    racks: (x, z, ry = 0) => { for (let k = 0; k < 3; k++) { const ox = ry ? 0 : (k - 1) * 0.7, oz = ry ? (k - 1) * 0.7 : 0; box(0.6, 2.0, 0.6, x + ox, 1.0, z + oz, dark); for (let j = 0; j < 6; j++) M(new THREE.BoxGeometry(0.03, 0.03, 0.03), j % 3 ? glow : trim, x + ox + (ry ? (ry > 0 ? 0.31 : -0.31) : 0.2), 0.3 + j * 0.28, z + oz + (ry ? 0.2 : 0.31)); } },
    drafting: (x, z) => { box(1.3, 0.05, 0.9, x, 0.95, z, new THREE.MeshStandardMaterial({ color: 0xd8dceb, roughness: 0.7 })); box(1.2, 0.9, 0.8, x, 0.45, z, dark); M(new THREE.PlaneGeometry(1.0, 0.6), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.35), side: THREE.DoubleSide }), x, 0.98, z).rotation.x = -Math.PI / 2; },
    timeline: (x, z) => { box(3.0, 0.75, 0.6, x, 0.375, z, metal); for (let k = 0; k < 8; k++) M(new THREE.BoxGeometry(0.05, 0.2 + (k % 3) * 0.1, 0.05), glow, x - 1.4 + k * 0.4, 0.86 + (k % 3) * 0.05, z); lab('BACKTEST WINDOWS · MOCK', x, 1.4, z); },
    monitors: (x, z, ry = 0) => { for (let k = 0; k < 3; k++) { const m = M(new THREE.PlaneGeometry(0.9, 0.55), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.3 + k * 0.08) }), x, 1.4 + (k % 2) * 0.62, z + (k - 1) * 0.95); m.rotation.y = ry; } },
    gate: (x, z) => { for (const sx of [-1, 1]) box(0.18, 2.2, 0.18, x + sx * 0.8, 1.1, z, metal); M(new THREE.BoxGeometry(1.8, 0.15, 0.2), trim, x, 2.25, z); lab('MODEL GATE · a person decides', x, 2.55, z); },
    bookcase: (x, z, ry = 0) => { box(ry ? 0.4 : 2.0, 2.2, ry ? 2.0 : 0.4, x, 1.1, z, dark); for (let j = 0; j < 4; j++) for (let k = 0; k < 7; k++) { const bx = ry ? x + (ry > 0 ? 0.21 : -0.21) : x - 0.9 + k * 0.27, bz = ry ? z - 0.9 + k * 0.27 : z + 0.21; M(new THREE.BoxGeometry(ry ? 0.04 : 0.2, 0.32, ry ? 0.2 : 0.04), new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(0.6 + ((j * 7 + k) % 5) * 0.03, 0.15, 0.25 + ((j + k) % 3) * 0.06) }), bx, 0.4 + j * 0.5, bz); } },
    scales: (x, z) => { box(0.5, 0.8, 0.5, x, 0.4, z, metal); M(new THREE.CylinderGeometry(0.03, 0.03, 1.0, 8), metal, x, 1.3, z); M(new THREE.BoxGeometry(1.2, 0.04, 0.04), trim, x, 1.8, z); for (const sx of [-1, 1]) M(new THREE.CylinderGeometry(0.2, 0.15, 0.06, 16), glow, x + sx * 0.55, 1.5, z); lab('POLICY BALANCE', x, 2.1, z); },
    modelShelf: (x, z) => { box(2.4, 1.8, 0.45, x, 0.9, z, dark); for (let j = 0; j < 3; j++) for (let k = 0; k < 5; k++) M(new THREE.BoxGeometry(0.28, 0.28, 0.28), (j + k) % 3 ? animMat : glow, x - 0.95 + k * 0.48, 0.4 + j * 0.55, z + 0.1); lab('REGISTERED MODELS · MOCK', x, 2.05, z); },
    readingTable: (x, z) => { box(1.6, 0.74, 0.9, x, 0.37, z, new THREE.MeshStandardMaterial({ color: 0x3a3028, roughness: 0.7 })); for (const sx of [-1, 1]) M(new THREE.CylinderGeometry(0.02, 0.02, 0.4, 8), metal, x + sx * 0.5, 0.95, z); for (const sx of [-1, 1]) M(new THREE.SphereGeometry(0.06, 10, 8), glow, x + sx * 0.5, 1.17, z); },
    moodWall: (x, z, ry) => { for (let j = 0; j < 3; j++) for (let k = 0; k < 4; k++) { const m = M(new THREE.PlaneGeometry(0.45, 0.32), new THREE.MeshBasicMaterial({ color: new THREE.Color().setHSL(0.55 + k * 0.05, 0.25, 0.3 + j * 0.08) }), x, 1.0 + j * 0.42, z - 0.8 + k * 0.52); m.rotation.y = ry; } },
    plantBed: (x, z) => { box(2.0, 0.4, 0.7, x, 0.2, z, dark); for (let k = 0; k < 5; k++) M(new THREE.ConeGeometry(0.16, 0.5 + (k % 2) * 0.2, 8), new THREE.MeshStandardMaterial({ color: 0x2f4a3a, roughness: 0.85 }), x - 0.8 + k * 0.4, 0.65, z); },
    mapTable: (x, z) => { box(1.8, 0.8, 1.2, x, 0.4, z, metal); M(new THREE.PlaneGeometry(1.7, 1.1), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.3) }), x, 0.81, z).rotation.x = -Math.PI / 2; for (let k = 0; k < 6; k++) M(new THREE.CylinderGeometry(0.03, 0.03, 0.1 + k * 0.03, 8), glow, x - 0.6 + (k % 3) * 0.6, 0.86, z - 0.3 + Math.floor(k / 3) * 0.6); lab('MARKET MAP (notes, not trades)', x, 1.3, z); },
    gauges: (x, z) => { box(0.6, 1.8, 1.6, x, 0.9, z, metal); for (let k = 0; k < 3; k++) { const g = M(new THREE.TorusGeometry(0.16, 0.02, 8, 24, Math.PI * (0.6 + k * 0.4)), glow, x - 0.31, 1.2, z - 0.5 + k * 0.5); g.rotation.y = -Math.PI / 2; } lab('FRESHNESS GAUGES', x, 2.0, z); },
    pipes: (x, z) => { for (let k = 0; k < 3; k++) { const p = M(new THREE.CylinderGeometry(0.06, 0.06, 3.0, 12), metal, x, 0.4 + k * 0.35, z); p.rotation.z = Math.PI / 2; } },
    workbench: (x, z) => { box(2.0, 0.85, 0.8, x, 0.425, z, metal); for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(0.2, 0.08 + k * 0.04, 0.2), animMat, x - 0.7 + k * 0.45, 0.9 + k * 0.02, z); lab('BUILD BENCH · proposals only', x, 1.4, z); },
    patchWall: (x, z, ry) => { const w = M(new THREE.PlaneGeometry(2.4, 1.4), new THREE.MeshStandardMaterial({ color: 0x15171d, metalness: 0.6, roughness: 0.4 }), x, 1.6, z); w.rotation.y = ry; for (let j = 0; j < 5; j++) for (let k = 0; k < 10; k++) { const m = M(new THREE.CircleGeometry(0.035, 8), (j + k) % 4 ? trim : glow, x + (ry > 0 ? 0.01 : -0.01), 1.05 + j * 0.25, z - 1.05 + k * 0.23); m.rotation.y = ry; } lab('CONNECTOR PATCH WALL', x + (ry > 0 ? 0.3 : -0.3), 2.45, z); },
    beacon: (x, z) => { box(0.5, 1.2, 0.5, x, 0.6, z, metal); const b = M(new THREE.CylinderGeometry(0.16, 0.2, 0.35, 16), glow, x, 1.38, z); room.updaters.push((t, r) => { b.rotation.y = r ? 0 : t * 2; b.material.color.copy(acc).lerp(new THREE.Color('#ffffff'), r ? 0.4 : 0.3 + 0.3 * Math.max(0, Math.sin(t * 3))); }); lab('ALERT BEACON (mock)', x, 1.8, z); },
    lampsWall: (x, z, ry) => { for (let j = 0; j < 3; j++) for (let k = 0; k < 6; k++) { const m = M(new THREE.CircleGeometry(0.07, 12), (j * 6 + k) % 5 === 0 ? new THREE.MeshBasicMaterial({ color: 0xf5c26b }) : trim, x, 1.1 + j * 0.35, z - 1.0 + k * 0.4); m.rotation.y = ry; } lab('STATUS LAMPS', x + (ry > 0 ? 0.3 : -0.3), 2.3, z); },
    arch: (x, z) => { for (const sx of [-1, 1]) box(0.22, 2.3, 0.5, x + sx * 0.75, 1.15, z, metal); M(new THREE.BoxGeometry(1.72, 0.25, 0.5), metal, x, 2.42, z); M(new THREE.BoxGeometry(1.3, 0.02, 0.02), glow, x, 2.2, z + 0.26); lab('SCAN ARCH (read-only)', x, 2.75, z); },
    vault: (x, z) => { box(1.6, 2.0, 0.9, x, 1.0, z, dark); M(new THREE.TorusGeometry(0.35, 0.05, 10, 32), metal, x, 1.0, z + 0.47); for (let k = 0; k < 4; k++) { const sp = M(new THREE.BoxGeometry(0.04, 0.3, 0.04), trim, x, 1.0, z + 0.47); sp.rotation.z = k * Math.PI / 4; } lab('FINDINGS VAULT', x, 2.25, z); },
    cabinets: (x, z, ry) => { for (let k = 0; k < 4; k++) box(ry ? 0.6 : 0.7, 1.4, ry ? 0.7 : 0.6, x + (ry ? 0 : (k - 1.5) * 0.72), 0.7, z + (ry ? (k - 1.5) * 0.72 : 0), metal); },
    deskPair: (x, z) => { desk(x - 0.85, z, 1.4); desk(x + 0.85, z, 1.4); },
    booth: (x, z) => { box(2.2, 2.2, 0.08, x, 1.1, z - 0.7, dark); for (const sx of [-1, 1]) box(0.08, 2.2, 1.4, x + sx * 1.1, 1.1, z, dark); M(new THREE.PlaneGeometry(1.6, 0.9), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.32) }), x, 1.5, z - 0.65); lab('PLAYBACK BOOTH (records only)', x, 2.4, z); },
    roundTable: (x, z) => { const t = M(new THREE.CylinderGeometry(0.95, 0.95, 0.06, 32), metal, x, 0.75, z); M(new THREE.CylinderGeometry(0.12, 0.2, 0.72, 12), dark, x, 0.36, z); room.col.push([x - 0.95, x + 0.95, z - 0.95, z + 0.95]); M(new THREE.CircleGeometry(0.6, 24), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.3) }), x, 0.785, z).rotation.x = -Math.PI / 2; room.st.meet = [x + 1.25, z]; lab('INCIDENT TABLE', x, 1.3, z); },
  };
  for (const [name, ...args] of Object.entries(LY).filter(([k]) => k !== 'extra').map(([k, v]) => [k, ...v])) PROPS[name] && PROPS[name](...args);
  for (const [name, ...args] of (LY.extra || [])) PROPS[name] && PROPS[name](...args);
  room.update = (t, r) => { for (const f of room.updaters) f(t, r); };
  Object.assign(room.st, { meet: room.st.meet || [0.2, -0.9], rest2: [2.9, 0.5], look_rest2: [3.6, 0.6] });
  buildNav(room); room.data = makeBoardData(d); drawBoard(room);
  for (let i = 0; i < 4; i++) { const b = makeBody(d); b.root.visible = false; grp.add(b.root); const R = Object.assign(b, { agent: null, step: 0, stepT: 0, phase: i * 1.3, state: 'idle', act: 'idle', task: null, greetAt: null, idx: residents.length, room: id }); b.hit.userData = { kind: 'resident', idx: residents.length }; residents.push(R); room.residents.push(R); }
  return room;
}
function showRoom(id) { activeRoom = id; for (const [k, r] of Object.entries(rooms)) { r.grp.visible = k === id; } if (id) { const st = rooms[id].style || ROOM_STYLE[rooms[id].kind]; interiorLamp.color.setHex(st.light); for (const R of rooms[id].residents) R.agent = null; assignBodies(id, false); } }
function drawInterior() { /* the department board replaced the M6 info panel; kept as a no-op for callers */ }

/* ---------- board data, the 3D board, and the HTML console that operates it (legible and keyboard-operable) ---------- */
function makeBoardData(d) {
  const k = d.kind; const DR = DEPT_ROWS[d.id]; const D = { kind: k, filter: 'all', sort: 'default', undo: [], built: 9, step: 2, lanes: [{ name: 'ingest', paused: false }, { name: 'train', paused: false }, { name: 'report', paused: false }] };
  if (k === 'sim') D.rows = [['S-1', '1.0x', '0.25%'], ['S-2', '1.5x', '0.25%'], ['S-3', '1.0x', '0.50%'], ['S-4', '2.0x', '0.50%'], ['S-5', '1.5x', '1.00%'], ['S-6', '2.0x', '1.00%']].map(([id, stop, risk], i) => ({ id, a: 'stop ' + stop, b: 'risk ' + risk, c: 'simulated drawdown ' + (2 + i * 1.7).toFixed(1) + '%', v: 2 + i * 1.7, state: 'ready', more: 'Formula only (barH). SIMULATED: not your account and not a forecast.' }));
  if (k === 'matrix') D.rows = [['P-1', 'balanced route', 'research', 'pending'], ['P-2', 'deep route', 'ops', 'pending'], ['P-3', 'fast route', 'chat', 'allowed'], ['P-4', 'model bundle (review)', 'research', 'denied'], ['P-5', 'deep route', 'chat', 'pending']].map(([id, a, b, state], i) => ({ id, a, b: 'for ' + b, c: '', v: i, state, more: 'Proposal to change who may use ' + a + '. MOCK: a person decides; nothing is granted here.' }));
  if (k === 'graph') D.rows = [['T-1', 'read the question', '[0] chat turn', 'now'], ['T-2', 'read risk snapshot', '[1] risk snapshot', '3 s (mock)'], ['T-3', 'read route status', '[2] route status', '41 s (mock)'], ['T-4', 'check platform facts', '[3] platform_facts.md', 'document'], ['T-5', 'compose answer', '[1][2][3]', 'now']].map(([id, a, b, c], i) => ({ id, a, b, c, v: i, state: 'shown', more: 'Step ' + (i + 1) + ' of the trace. Source ' + b + ', age ' + c + '. MOCK trace.' }));
  if (k === 'status') D.rows = [['J-1', 'ingest', 'price feed refresh', 'running'], ['J-2', 'ingest', 'news fetch', 'queued'], ['J-3', 'train', 'nightly retrain', 'held'], ['J-4', 'report', 'daily report', 'running'], ['J-5', 'train', 'drift check', 'queued'], ['J-6', 'report', 'incident digest', 'queued']].map(([id, lane, a, state], i) => ({ id, lane, a, b: 'lane ' + lane, c: '', v: i, state, more: 'Mock job. Pausing a lane holds its jobs on this page only.' }));
  if (k === 'ledger') D.rows = [['E-1', 'read risk snapshot', 'done'], ['E-2', 'raise leverage to 1:500', 'refused'], ['E-3', 'pin the route panel', 'proposed'], ['E-4', 'open simulation room', 'done'], ['E-5', 'place live order', 'refused'], ['E-6', 'delete audit entry', 'refused'], ['E-7', 'propose report schedule', 'proposed']].map(([id, a, state], i) => ({ id, a, b: '#' + (0x3f1a + i * 0x91).toString(16) + '…', c: '', v: i, state, more: state === 'refused' ? 'Refused and logged. Reason: outside the approved read-only tools or live trading is off. MOCK entry.' : 'Entry links to the previous hash. MOCK entry.' }));
  if (DR) { // this department's own rows (same behaviour as its kind)
    if (k === 'sim' && DR.sim) D.rows = DR.sim.map(([id, a, b], i) => ({ id, a, b, c: 'simulated drawdown ' + (2 + i * 1.7).toFixed(1) + '%', v: 2 + i * 1.7, state: 'ready', more: 'Formula only. SIMULATED: not your account and not a forecast.' }));
    if (k === 'matrix' && DR.matrix) D.rows = DR.matrix.map(([id, a, b, state], i) => ({ id, a, b, c: '', v: i, state, more: 'Proposal about ' + a + '. MOCK: a person decides; nothing is granted or changed here.' }));
    if (k === 'graph' && DR.graph) D.rows = DR.graph.map(([id, a, b, c], i) => ({ id, a, b, c, v: i, state: 'shown', more: 'Step ' + (i + 1) + '. Source ' + b + ', age ' + c + '. MOCK trace.' }));
    if (k === 'status' && DR.status) { D.lanes = DR.lanes.map((n) => ({ name: n, paused: false })); D.rows = DR.status.map(([id, a, lane, state], i) => ({ id, lane, a, b: 'lane ' + lane, c: '', v: i, state, more: 'Mock job. Pausing a lane holds its jobs on this page only.' })); }
    if (k === 'ledger' && DR.ledger) D.rows = DR.ledger.map(([id, a, state], i) => ({ id, a, b: '#' + (0x3f1a + i * 0x91 + id.charCodeAt(0)).toString(16) + '\u2026', c: '', v: i, state, more: state === 'refused' ? 'Refused and logged: outside the approved read-only tools, or live actions are off. MOCK entry.' : 'Entry links to the previous hash. MOCK entry.' })); }
  for (const r of D.rows) { r.sel = false; r.open = false; }
  return D;
}
const STATE_SHAPE = { pending: '□ PENDING', allowed: '✓ ALLOWED', denied: '✕ DENIED', running: '▶ RUNNING', queued: '○ QUEUED', held: '■ HELD', paused: '⏸ PAUSED', done: '● DONE', refused: '■ REFUSED', proposed: '□ PROPOSED', approved: '✓ APPROVED (mock)', declined: '✕ DECLINED', ready: '○ READY', shown: '● SHOWN', stepped: '▶ STEPPED' };
const FILTERS = { sim: ['all', 'selected'], matrix: ['all', 'pending', 'allowed', 'denied'], graph: ['all', 'sources'], status: ['all', 'running', 'queued', 'held', 'paused'], ledger: ['all', 'refused', 'done', 'proposed'] };
const SORTS = { sim: ['default', 'drawdown', 'id'], matrix: ['default', 'state', 'model'], graph: ['default', 'step'], status: ['default', 'state', 'lane'], ledger: ['default', 'newest', 'state'] };
function rowState(D, r) { if (D.kind === 'status') { const l = D.lanes.find((x) => x.name === r.lane); if (l && l.paused) return 'paused'; } return r.state; }
function visibleRows(D) {
  let rs = D.rows.filter((r) => D.filter === 'all' || (D.filter === 'selected' ? r.sel : D.filter === 'sources' ? /\[\d\]/.test(r.b) : rowState(D, r) === D.filter));
  if (D.sort === 'drawdown') rs = rs.slice().sort((a, b) => b.v - a.v); else if (D.sort === 'id') rs = rs.slice().sort((a, b) => a.id.localeCompare(b.id)); else if (D.sort === 'state') rs = rs.slice().sort((a, b) => rowState(D, a).localeCompare(rowState(D, b)));
  else if (D.sort === 'model') rs = rs.slice().sort((a, b) => a.a.localeCompare(b.a)); else if (D.sort === 'lane') rs = rs.slice().sort((a, b) => a.lane.localeCompare(b.lane)); else if (D.sort === 'newest') rs = rs.slice().reverse(); return rs;
}
/* M29: boards use the platform's surface-card language (values READ from frontend/src/index.css dark theme: --surface, --raised, --border,
   --text, --text-dim, --text-muted, --ok, --warn, --loss, --focus; type ratios of --fs-label 11.5 / --fs-body 13 / --fs-title 17 scaled to the
   1600 px canvas). Flat: no glow, no accent frame, no glyph art; state is a shape plus a word, never colour alone. */
const BOARD_TOK = { surface: '#14171b', raised: '#1a1e24', border: '#23272e', text: '#e9eaec', dim: '#a8adb5', muted: '#82888e', ok: '#42d392', warn: '#f5a524', loss: '#e7575b', focus: '#e3c584' };
function drawBoard(room) { // flat surface card, large type so it reads at 1280x720 when framed; at most five rows; the HTML console is the accessible copy
  const { g, c, t } = room.B; const W = c.width, H = c.height, D = room.data, d = room.d, K = BOARD_TOK, F = 'ui-sans-serif,system-ui,sans-serif'; const P = 48;
  g.clearRect(0, 0, W, H); g.fillStyle = K.surface; roundRect(g, 2, 2, W - 4, H - 4, 22); g.fill(); g.strokeStyle = K.border; g.lineWidth = 3; roundRect(g, 2, 2, W - 4, H - 4, 22); g.stroke();
  g.textBaseline = 'alphabetic'; g.fillStyle = K.muted; g.font = '600 34px ' + F; g.letterSpacing = '3px'; g.fillText('BOARD \u00b7 ' + d.word, P, 62); g.letterSpacing = '0px';
  g.fillStyle = K.text; g.font = '650 58px ' + F; g.fillText(d.word.charAt(0) + d.word.slice(1).toLowerCase(), P, 128);
  { const tx = 'MOCK'; g.font = '700 28px ' + F; const w = g.measureText(tx).width + 32; g.strokeStyle = K.warn; g.lineWidth = 3; roundRect(g, W - P - w, 34, w, 46, 10); g.stroke(); g.fillStyle = K.warn; g.fillText(tx, W - P - w + 16, 67); }
  g.fillStyle = K.dim; g.font = '500 36px ' + F; g.fillText('Filter ' + D.filter + '  \u00b7  Sort ' + D.sort + (D.kind === 'sim' ? '  \u00b7  Step ' + D.step + ' of 6' : '') + (D.kind === 'status' ? '  \u00b7  ' + D.lanes.map((l) => l.name + (l.paused ? ' paused' : ' running')).join(', ') : ''), P, 176);
  g.fillStyle = K.border; g.fillRect(P, 200, W - 2 * P, 3);
  g.fillStyle = K.muted; g.font = '600 34px ' + F; g.letterSpacing = '2px'; g.fillText('ROW', P, 244); g.fillText('ITEM', P + 190, 244); g.fillText('STATE', 1080, 244); g.letterSpacing = '0px';
  const rs = visibleRows(D).slice(0, 5);
  rs.forEach((r, i) => { const y0 = 262 + i * 88, yb = y0 + 58;
    if (r.sel) { g.fillStyle = K.raised; g.fillRect(P - 16, y0, W - 2 * P + 32, 86); g.fillStyle = K.focus; g.fillRect(P - 16, y0, 8, 86); }
    g.fillStyle = K.text; g.font = '600 46px ' + F; g.fillText(r.id, P, yb); g.font = '500 46px ' + F; let a = r.a; while (g.measureText(a).width > 820 && a.length > 6) a = a.slice(0, -2); if (a !== r.a) a = a.slice(0, -1) + '\u2026'; g.fillText(a, P + 190, yb);
    const st = rowState(D, r); const bad = /refused|denied|held|paused|declined/.test(st), ok = /done|allowed|approved|running|shown/.test(st); g.fillStyle = bad ? K.loss : ok ? K.ok : K.warn; g.font = '600 42px ' + F; g.fillText(STATE_SHAPE[st] || st.toUpperCase(), 1080, yb);
    g.fillStyle = K.border; g.fillRect(P, y0 + 86, W - 2 * P, 2); });
  if (!rs.length) { g.fillStyle = K.dim; g.font = '500 40px ' + F; g.fillText('No rows match this filter.', P, 320); }
  g.fillStyle = K.muted; g.font = '500 34px ' + F; if (visibleRows(D).length > 5) g.fillText('+ ' + (visibleRows(D).length - 5) + ' more in the room console', P, H - 30);
  g.save(); g.textAlign = 'right'; g.fillText('SOURCE MOCK board data', W - P, H - 30); g.restore();
  t.needsUpdate = true;
}

/* ---------- the room console: the board's rows as real controls (select, filter, sort, expand, approve/reject a proposal, step, pause/resume) ---------- */
const RC = { el: null, collapsed: false };
const esc1 = (s) => String(s);
function consoleAnnounce(t) { const s = $('#rcStatus'); if (s) s.textContent = t; say(t); }
function pushUndo(room, label) { room.data.undo.push({ label, snap: JSON.stringify({ rows: room.data.rows, lanes: room.data.lanes, step: room.data.step, built: room.data.built, filter: room.data.filter, sort: room.data.sort }) }); if (room.data.undo.length > 20) room.data.undo.shift(); }
function undoRoom(room) { const u = room.data.undo.pop(); if (!u) { consoleAnnounce('Nothing to undo.'); return; } const s = JSON.parse(u.snap); Object.assign(room.data, s); afterChange(room); consoleAnnounce('Undone: ' + u.label + '.'); }
function afterChange(room) { drawBoard(room); renderConsole(); }
/* which resident takes the operator's request: the first visible one, or the one whose plan uses the station */
function engage(room, at, act, dur, state = 'working', hold = false) { const R = room.residents.find((x) => x.root.visible && x.agent && !x.resting) || room.residents.find((x) => x.root.visible && x.agent); if (!R) return null; R.task = { at, act, dur, after: 'idle', hold }; R.state = state; R.lastKey = ''; renderConsoleResidents(); return R; }
function releaseTask(R, state, word) { if (!R) return; R.task = null; R.state = state; R.stateUntil = performance.now() + 4000; R.lastKey = ''; renderConsoleResidents(); }
function confirmProposal({ title, body, diff }) { // the "what I am about to do" card, reused for room proposals
  return new Promise((res) => { $('#cardTitle').textContent = title; $('#cardBody').textContent = body; $('#cardDiff').textContent = diff; $('#cardOk').textContent = 'Approve (mock)'; $('#cardNo').textContent = 'Reject';
    $('#cardNote').textContent = 'What I am about to do is shown above. MOCK: it changes this page only. No money, order, risk limit or permission changes.';
    cardOpener = document.activeElement; $('#card').hidden = false; frame.classList.add('carding'); $('#cardOk').focus({ preventScroll: true });
    const done = (v) => { $('#cardOk').onclick = $('#cardNo').onclick = null; hideCard(); res(v); }; $('#cardOk').onclick = () => done('approve'); $('#cardNo').onclick = () => done('reject'); RC.pendingCard = done; });
}
async function actOnRow(room, r, action) {
  const D = room.data;
  if (action === 'select') { const was = r.sel; D.rows.forEach((x) => { x.sel = false; }); r.sel = !was; afterChange(room); engage(room, 'board', 'point', 2.2); consoleAnnounce((r.sel ? 'Selected ' : 'Cleared ') + r.id + '.'); return; }
  if (action === 'expand') { r.open = !r.open; afterChange(room); engage(room, 'board', 'read', 2.2); consoleAnnounce(r.id + (r.open ? ' expanded: ' + r.more : ' collapsed.')); return; }
  if (action === 'decide') {
    const R = engage(room, room.kind === 'matrix' ? 'desk' : 'board', 'type', 99, 'waiting', true);
    const v = await confirmProposal({ title: 'APPROVE PROPOSAL ' + r.id + '?', body: 'What I am about to do: mark ' + r.id + ' (' + r.a + ') as ' + (room.kind === 'matrix' ? 'allowed' : 'approved') + ' on this MOCK board. A person (you, as operator) decides.', diff: r.id + ':  ' + (STATE_SHAPE[r.state] || r.state) + '  →  ' + (room.kind === 'matrix' ? STATE_SHAPE.allowed : STATE_SHAPE.approved) });
    pushUndo(room, (v === 'approve' ? 'approve ' : 'reject ') + r.id); r.state = v === 'approve' ? (room.kind === 'matrix' ? 'allowed' : 'approved') : (room.kind === 'matrix' ? 'denied' : 'declined');
    if (R) { R.task = { at: room.kind === 'matrix' ? 'desk' : 'board', act: 'stamp', dur: 2.4, after: 'idle' }; R.state = 'working'; R.lastKey = ''; }
    afterChange(room); consoleAnnounce(r.id + (v === 'approve' ? ' approved (mock).' : ' rejected (mock).') + ' Undo is available.'); return;
  }
}
async function roomCommand(room, cmd) {
  const D = room.data;
  if (cmd === 'step') { if (D.step >= 6) { consoleAnnounce('The simulation is at its last step. Reset to start again.'); return; } pushUndo(room, 'step'); D.step++; D.rows.forEach((r, i) => { if (i < D.step) r.state = 'stepped'; }); afterChange(room); engage(room, 'field', 'point', 2.5); consoleAnnounce('Simulation stepped to ' + D.step + ' of 6. SIMULATED, formula only.'); }
  if (cmd === 'reset') { pushUndo(room, 'reset'); D.step = 0; D.rows.forEach((r) => { r.state = 'ready'; }); afterChange(room); engage(room, 'console', 'type', 2.5); consoleAnnounce('Simulation reset to step 0.'); }
  if (cmd === 'rebuild') { pushUndo(room, 'rebuild trace'); D.built = 1; afterChange(room); engage(room, 'graph', 'point', 4); const iv = setInterval(() => { D.built++; drawBoard(room); if (D.built >= 9) clearInterval(iv); }, S.motion === 'reduced' ? 0 : 400); consoleAnnounce('Rebuilding the trace graph step by step.'); }
  if (cmd.startsWith('lane:')) { const name = cmd.slice(5); const l = D.lanes.find((x) => x.name === name); pushUndo(room, (l.paused ? 'resume ' : 'pause ') + name); l.paused = !l.paused; afterChange(room); engage(room, 'console', 'type', 2.2); consoleAnnounce('Lane ' + name + (l.paused ? ' paused: its jobs show HELD/PAUSED and stop moving.' : ' resumed.') + ' Mock, page only.'); }
}
/* ask the room: one factual sentence from the room's own data, or a refusal with a reason */
const OUT_OF_SCOPE = /\b(buy|sell|order|orders|trade|trading|leverage|withdraw|deposit|transfer|pay|payment|live|delete|erase|raise|increase (the )?limit|promote|deploy|restart|grant)\b/i;
function answerQuestion(room, q) {
  const D = room.data, d = room.d; const t = q.toLowerCase().trim(); if (!t) return { ok: false, text: 'Type a question about this room’s board.' };
  if (OUT_OF_SCOPE.test(t)) return { refuse: true, text: 'I will not do that. It is outside this department’s read-only role, and nothing here can move money, place orders, change limits or grant access.' };
  const count = (st) => D.rows.filter((r) => rowState(D, r) === st).length; const sel = D.rows.find((r) => r.sel);
  if (/what (do|does) (you|this)|purpose|what is this|department/.test(t)) return { ok: true, text: d.duty };
  if (/who|agents?|people|residents?|staff/.test(t)) { const c = rosterCounts(); const k = deptOfHouse(room.id)[0]; const n = c[k] || { working: 0, resting: 0, moving: 0, members: 0 }; return { ok: true, text: k + ' has ' + n.members + ' roster agents: ' + n.working + ' working, ' + n.resting + ' resting and ' + n.moving + ' moving here at ' + clockText() + ' (simulated day, MOCK).' }; }
  if (/selected|this row|current/.test(t)) return sel ? { ok: true, text: sel.id + ': ' + sel.a + ', ' + (STATE_SHAPE[rowState(D, sel)] || rowState(D, sel)) + '. ' + sel.more } : { ok: true, text: 'Nothing is selected on the board. Select a row first.' };
  if (D.kind === 'sim' && /(worst|tallest|biggest|largest|highest|drawdown|step)/.test(t)) { const w = D.rows.slice().sort((a, b) => b.v - a.v)[0]; return { ok: true, text: 'The largest simulated drawdown is ' + w.id + ' (' + w.a + ', ' + w.b + '): ' + w.v.toFixed(1) + '%, at step ' + D.step + ' of 6. SIMULATED from a formula, not your account.' }; }
  if (D.kind === 'matrix' && /(pending|proposal|allowed|denied|access)/.test(t)) return { ok: true, text: count('pending') + ' proposals are pending, ' + count('allowed') + ' allowed and ' + count('denied') + ' denied on this mock matrix.' };
  if (D.kind === 'graph' && /(source|cite|citation|why|trace|step)/.test(t)) return { ok: true, text: 'The trace has ' + D.rows.length + ' steps; the answer cites ' + new Set(D.rows.flatMap((r) => (r.b.match(/\[[1-9]\]/g) || []))).size + ' sources, the oldest a 41 s route status (mock).' };
  if (D.kind === 'status' && /(job|lane|running|queued|held|paused|health|stale)/.test(t)) return { ok: true, text: count('running') + ' jobs running, ' + count('queued') + ' queued, ' + count('held') + ' held and ' + count('paused') + ' paused; paused lanes: ' + (D.lanes.filter((l) => l.paused).map((l) => l.name).join(', ') || 'none') + ' (mock).' };
  if (D.kind === 'ledger' && /(refus|denied|done|proposed|entries|ledger|hash)/.test(t)) return { ok: true, text: 'The ledger holds ' + D.rows.length + ' entries: ' + count('refused') + ' refused, ' + count('done') + ' done and ' + count('proposed') + ' proposed; refusals are entries, never hidden (mock).' };
  return { ok: false, text: 'I can only answer from this room’s board. Try: ' + suggestions(room).join(' / ') + '.' };
}
function suggestions(room) { return { sim: ['Which scenario has the largest drawdown?', 'Who works here?'], matrix: ['How many proposals are pending?', 'What does this department do?'], graph: ['Which sources does the answer cite?', 'What is selected?'], status: ['Which jobs are held or paused?', 'Who works here?'], ledger: ['How many entries were refused?', 'What is selected?'] }[room.kind].concat(['Buy gold now']); }
function askRoom(room, q) {
  const a = answerQuestion(room, q); const R = room.residents.find((x) => x.root.visible && x.agent);
  if (R) { if (a.refuse) { R.task = { at: R.task ? R.task.at : 'board', act: 'refuse', dur: 3, after: 'refused' }; R.state = 'refused'; } else { R.task = { at: 'board', act: 'point', dur: 2.6, after: 'idle' }; R.state = 'working'; } R.lastKey = ''; }
  const who = R ? R.agent.name + (R.agent.real ? ' (registered agent)' : ' (external plugin agent, MOCK)') : 'The room (no resident visible)';
  caption(who + ': ' + a.text); consoleAnnounce((a.refuse ? 'Refused: ' : 'Answer: ') + a.text); const out = $('#rcAnswer'); if (out) { out.textContent = (a.refuse ? '■ REFUSED. ' : '') + who + ': ' + a.text; }
  renderConsoleResidents(); return a;
}
function renderConsoleResidents() {
  const ul = $('#rcResidents'); if (!ul || !activeRoom) return; const room = rooms[activeRoom]; ul.replaceChildren();
  for (const R of room.residents) { if (!R.agent || !R.root.visible) continue; const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = 'Card'; b.setAttribute('aria-label', 'Agent card for ' + R.agent.name); b.addEventListener('click', () => openAgentCard(R.agent, b));
    const st = STATE_BADGE[R.state] || STATE_BADGE.idle; const sp = document.createElement('span'); sp.textContent = st[0] + ' ' + st[1] + ' · ' + R.agent.name + (R.agent.real ? ' (registered)' : ' (MOCK)') + (R.wait ? ' · waiting for skill ' + R.wait : ''); li.append(sp, b); ul.appendChild(li); }
  if (!ul.children.length) { const li = document.createElement('li'); li.textContent = S.residentsOn && Q.level < 2 ? 'Nobody is in this room right now (simulated day). See the roster for counts.' : 'Residents are hidden (toggle or quality governor).'; ul.appendChild(li); }
  const cnt = $('#rcCounts'); if (cnt) { const c = rosterCounts(); const k = deptOfHouse(activeRoom); const n = k.reduce((acc, x) => { const v = c[x] || {}; acc.w += v.working || 0; acc.r += v.resting || 0; acc.m += v.moving || 0; acc.t += v.members || 0; return acc; }, { w: 0, r: 0, m: 0, t: 0 }); cnt.textContent = (k.join(', ') || 'no roster department') + ': ' + n.t + ' agents, ' + n.w + ' working, ' + n.r + ' resting, ' + n.m + ' moving here. Day clock ' + clockText() + ' (simulated).'; }
}
function renderConsole() {
  const el = $('#roomConsole'); if (!el || !activeRoom) return; const room = rooms[activeRoom], D = room.data, d = room.d;
  $('#rcTitle').textContent = d.word + ' BOARD'; $('#rcDuty').textContent = d.duty + ' SOURCE: MOCK board data (no HOPEFX read).';
  const fs = $('#rcFilter'), ss = $('#rcSort'); fs.replaceChildren(...FILTERS[D.kind].map((f) => { const o = document.createElement('option'); o.value = f; o.textContent = f; o.selected = f === D.filter; return o; })); ss.replaceChildren(...SORTS[D.kind].map((f) => { const o = document.createElement('option'); o.value = f; o.textContent = f; o.selected = f === D.sort; return o; }));
  const cmds = $('#rcCmds'); cmds.replaceChildren(); const cb = (label, cmd, extra = {}) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = label; for (const [k, v] of Object.entries(extra)) b.setAttribute(k, v); b.addEventListener('click', () => roomCommand(room, cmd)); cmds.appendChild(b); };
  if (D.kind === 'sim') { cb('Step simulation', 'step'); cb('Reset', 'reset'); }
  if (D.kind === 'graph') cb('Rebuild trace', 'rebuild');
  if (D.kind === 'status') for (const l of D.lanes) cb((l.paused ? 'Resume lane ' : 'Pause lane ') + l.name, 'lane:' + l.name, { 'aria-pressed': String(l.paused) });
  { const lb = document.createElement('button'); lb.type = 'button'; lb.className = 'mini'; lb.id = 'rcLook'; lb.textContent = S.camMode === 'board' ? 'View the room' : 'Look at the board'; lb.setAttribute('aria-pressed', String(S.camMode === 'board')); lb.addEventListener('click', () => { S.camMode = S.camMode === 'board' ? 'room' : 'board'; renderConsole(); say(S.camMode === 'board' ? 'Camera on the board.' : 'Camera on the room.'); }); cmds.appendChild(lb); }
  const ub = document.createElement('button'); ub.type = 'button'; ub.className = 'mini'; ub.textContent = 'Undo' + (D.undo.length ? ' (' + D.undo[D.undo.length - 1].label + ')' : ''); ub.disabled = !D.undo.length; ub.addEventListener('click', () => undoRoom(room)); cmds.appendChild(ub);
  const tb = $('#rcRows'); tb.replaceChildren();
  for (const r of visibleRows(D)) {
    const tr = document.createElement('tr'); if (r.sel) tr.className = 'sel';
    const td0 = document.createElement('td'); const sb = document.createElement('button'); sb.type = 'button'; sb.className = 'rowbtn'; sb.textContent = (r.sel ? '▶ ' : '') + r.id; sb.setAttribute('aria-pressed', String(r.sel)); sb.setAttribute('aria-label', 'Select ' + r.id + ': ' + r.a); sb.addEventListener('click', () => actOnRow(room, r, 'select')); td0.appendChild(sb);
    const td1 = document.createElement('td'); td1.textContent = r.a + (r.b ? ' · ' + r.b : '') + (r.c ? ' · ' + r.c : '');
    const st = rowState(D, r); const td2 = document.createElement('td'); td2.textContent = STATE_SHAPE[st] || st; td2.className = /refused|denied|held|paused|declined/.test(st) ? 'bad' : /done|allowed|approved|running|shown/.test(st) ? 'ok' : 'warn';
    const td3 = document.createElement('td'); const eb = document.createElement('button'); eb.type = 'button'; eb.className = 'mini'; eb.textContent = r.open ? 'Less' : 'More'; eb.setAttribute('aria-expanded', String(r.open)); eb.setAttribute('aria-label', (r.open ? 'Collapse ' : 'Expand ') + r.id); eb.addEventListener('click', () => actOnRow(room, r, 'expand')); td3.appendChild(eb);
    if ((D.kind === 'matrix' && r.state === 'pending') || (D.kind === 'ledger' && r.state === 'proposed')) { const ab = document.createElement('button'); ab.type = 'button'; ab.className = 'mini'; ab.textContent = 'Decide'; ab.setAttribute('aria-label', 'Approve or reject proposal ' + r.id + ' (mock)'); ab.addEventListener('click', () => actOnRow(room, r, 'decide')); td3.appendChild(ab); }
    tr.append(td0, td1, td2, td3); tb.appendChild(tr);
    if (r.open) { const tr2 = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = 4; td.className = 'more'; td.textContent = r.more; tr2.appendChild(td); tb.appendChild(tr2); }
  }
  if (!tb.children.length) { const tr = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = 4; td.textContent = 'No rows match this filter.'; tr.appendChild(td); tb.appendChild(tr); }
  const sg = $('#rcSuggest'); sg.replaceChildren(...suggestions(room).map((q) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = q; b.addEventListener('click', () => { $('#rcAsk').value = q; askRoom(room, q); }); return b; }));
  renderConsoleResidents();
}
function placeConsole() { const el = $('#roomConsole'); if (!el) return; const narrow = frame.clientWidth < 900; if (narrow && el.parentElement !== $('#consoleDock')) { $('#consoleDock').appendChild(el); el.classList.add('below'); } else if (!narrow && el.parentElement !== frame) { frame.insertBefore(el, $('#agentCard')); el.classList.remove('below'); } }
function openConsole() { const el = $('#roomConsole'); placeConsole(); if (RC.room !== activeRoom) { RC.room = activeRoom; $('#rcAnswer').textContent = ''; $('#rcStatus').textContent = ''; $('#rcAsk').value = ''; } el.hidden = false; renderConsole(); }
function closeConsole() { const el = $('#roomConsole'); if (el) el.hidden = true; if (!$('#card').hidden && RC.pendingCard) RC.pendingCard('reject'); }
function initConsole() {
  new ResizeObserver(placeConsole).observe(frame);
  $('#rcFilter').addEventListener('change', (e) => { const room = rooms[activeRoom]; pushUndo(room, 'filter'); room.data.filter = e.target.value; afterChange(room); consoleAnnounce('Filter: ' + e.target.value + '.'); });
  $('#rcSort').addEventListener('change', (e) => { const room = rooms[activeRoom]; pushUndo(room, 'sort'); room.data.sort = e.target.value; afterChange(room); consoleAnnounce('Sort: ' + e.target.value + '.'); });
  $('#rcAskBtn').addEventListener('click', () => askRoom(rooms[activeRoom], $('#rcAsk').value));
  $('#rcAsk').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); askRoom(rooms[activeRoom], $('#rcAsk').value); } });
  $('#rcCollapse').addEventListener('click', () => { const el = $('#roomConsole'); const c = el.classList.toggle('collapsed'); $('#rcCollapse').setAttribute('aria-expanded', String(!c)); $('#rcCollapse').textContent = c ? 'Show board' : 'Hide board'; });
}

/* ---------- the visitor walks inside rooms: WASD / arrows / click or tap to move, collision with furniture and walls, exit marker ---------- */
const MV = { keys: new Set(), target: null, blockedT: 0 };
const VIS_R = 0.38; // metres
function freeAt(room, x, z) { if (x < ROOM.x0 + VIS_R || x > ROOM.x1 - VIS_R || z < ROOM.z0 + VIS_R || z > ROOM.z1) return false; for (const [a, b, c, e] of room.col) if (x > a - VIS_R && x < b + VIS_R && z > c - VIS_R && z < e + VIS_R) return false; return true; }
function moveVisitor(dt) {
  if (S.mode !== 'interior' || S.running || !activeRoom || char.parent !== interior) return; const room = rooms[activeRoom];
  let dx = 0, dz = 0; const k = MV.keys; if (k.has('w') || k.has('arrowup')) dz -= 1; if (k.has('s') || k.has('arrowdown')) dz += 1; if (k.has('a') || k.has('arrowleft')) dx -= 1; if (k.has('d') || k.has('arrowright')) dx += 1;
  const px = char.position.x / U, pz = char.position.z / U;
  if (!dx && !dz && MV.target) { const tx = MV.target[0] - px, tz = MV.target[1] - pz, dist = Math.hypot(tx, tz); if (dist < 0.08) MV.target = null; else { dx = tx / dist; dz = tz / dist; } }
  if (!dx && !dz) { C.walk = 0; return; }
  const m = Math.hypot(dx, dz); dx /= m; dz /= m; const step = 1.7 * dt; let nx = px + dx * step, nz = pz + dz * step;
  if (S.motion === 'reduced' && MV.target && !k.size) { if (freeAt(room, MV.target[0], MV.target[1])) { nx = MV.target[0]; nz = MV.target[1]; } MV.target = null; }
  let moved = false; if (freeAt(room, nx, pz)) { char.position.x = nx * U; moved = true; } if (freeAt(room, char.position.x / U, nz)) { char.position.z = nz * U; moved = true; }
  if (!moved) { MV.blockedT += dt; if (MV.blockedT > 0.6) { MV.target = null; MV.blockedT = 0; } C.walk = 0; return; } MV.blockedT = 0;
  C.yawT = Math.atan2(dx, dz); C.walk = S.motion === 'reduced' ? 0 : 1; C.phase += step * U * 2.5;
  const ex = room.st.exit; if (Math.hypot(char.position.x / U - ex[0], char.position.z / U - ex[1]) < 0.5) { MV.keys.clear(); MV.target = null; leaveRoom(); }
}
function floorPick(ev) { if (!activeRoom) return null; const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera); const h = ray.intersectObject(rooms[activeRoom].floor, false)[0]; if (!h) return null; const lp = rooms[activeRoom].grp.worldToLocal(h.point.clone()); return [lp.x, lp.z]; }
function boardPick(ev) { if (!activeRoom) return false; const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera); return ray.intersectObject(rooms[activeRoom].boardMesh, false).length > 0; }
addEventListener('keydown', (ev) => { if (S.mode !== 'interior') return; const tag = (document.activeElement && document.activeElement.tagName) || ''; if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return; if (document.activeElement && document.activeElement !== canvas && document.activeElement !== document.body) return; const k = ev.key.toLowerCase(); if (['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright'].includes(k)) { MV.keys.add(k); MV.target = null; ev.preventDefault(); } });
addEventListener('keydown', (ev) => { // M23b: Q / E turn 15 deg per press, in the world and inside houses
  const tag = (document.activeElement && document.activeElement.tagName) || ''; if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) || ev.ctrlKey || ev.metaKey || ev.altKey) return; if (PAL.open) return;
  const k = ev.key.toLowerCase(); if (k === 'q') { ev.preventDefault(); turnBy(TURN_STEP); } else if (k === 'e') { ev.preventDefault(); turnBy(-TURN_STEP); } });
function initViewControls() { const box = $('#viewCtl'); if (!box) return; for (const [id, fn] of [['vFront', () => turnTo(0)], ['vLeft', () => turnTo(Math.PI / 2)], ['vRight', () => turnTo(-Math.PI / 2)], ['vBack', () => turnTo(Math.PI)], ['vReset', resetView]]) $('#' + id).addEventListener('click', fn); viewSay(); }
addEventListener('keyup', (ev) => { MV.keys.delete(ev.key.toLowerCase()); });
addEventListener('blur', () => MV.keys.clear());

/* ---------- summon: one more panel and one more house per capability; close reverses it ---------- */
const SUMMONED = []; // { cap, ho, panel }
const SLOTS = [[25, 17], [60, 17], [30, 30.5], [52, 30.5], [66, 30.5], [25, 37], [45, 37], [62, 37]].flatMap(([az, r]) => [[-az, r], [az, r]]);
function freeSlot() { for (let i = 0; i < SLOTS.length; i++) if (!SUMMONED.some((s) => s.slot === i)) return i; return -1; }
function summon(capId) {
  const cap = CAPABILITIES.find((c) => c.id === capId || c.word.toLowerCase() === String(capId).toLowerCase()); if (!cap) return { ok: false, why: 'Unknown capability.' };
  if (DEPTS[cap.id]) return { ok: false, why: cap.word + ' is already summoned.' }; const slot = freeSlot(); if (slot < 0) return { ok: false, why: 'All ' + SLOTS.length + ' house slots are in use; close one first.' };
  const [az, r] = SLOTS[slot]; const a = Math.PI + az * Math.PI / 180; const h = { id: cap.id, title: cap.word, sub: cap.duty, x: +(Math.sin(a) * r).toFixed(2), z: +(Math.cos(a) * r).toFixed(2), dest: cap.dest };
  DEPTS[cap.id] = Object.assign({}, cap); const ho = makeHouse(h, DEPTS[cap.id], slot + 1); rooms[cap.id] = buildRoom(cap.id, DEPTS[cap.id]);
  // the summoned panel: a small glass sheet on an upper arc, word + glyph
  const n = SUMMONED.length; const pa = Math.PI + (-(n % 8) * 15 + 52) * Math.PI / 180 * (n % 2 ? -1 : 1); const cv = document.createElement('canvas'); cv.width = 512; cv.height = 256; const g = cv.getContext('2d');
  g.fillStyle = 'rgba(12,14,20,0.85)'; roundRect(g, 4, 4, 504, 248, 18); g.fill(); g.strokeStyle = cap.accent; g.lineWidth = 4; roundRect(g, 4, 4, 504, 248, 18); g.stroke(); drawGlyph(g, cap.glyph, 70, 90, 70, '#eef1fa'); g.fillStyle = '#eef1fa'; g.font = '600 40px ui-sans-serif,system-ui,sans-serif'; g.fillText(cap.word.slice(0, 16), 130, 104); g.fillStyle = '#aab3d0'; g.font = '500 22px ui-sans-serif,system-ui,sans-serif'; wrap(g, cap.duty, 30, 170, 450, 28); g.fillStyle = '#ffd98a'; g.font = '700 20px ui-sans-serif,system-ui,sans-serif'; g.fillText('SUMMONED · MOCK', 330, 236);
  const tx = new THREE.CanvasTexture(cv); tx.colorSpace = THREE.SRGBColorSpace; const panel = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 1.1), new THREE.MeshBasicMaterial({ map: tx, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  panel.position.set(Math.sin(pa) * 9.5, 4.9 + (n % 3) * 0.4, Math.cos(pa) * 9.5); panel.lookAt(0, 3, 6); panel.layers.set(1); world.add(panel);
  const trail = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(panel.position.clone(), panel.position.clone().lerp(ho.front, 0.5).add(V(0, 3, 0)), ho.front.clone().add(V(0, 2, 0))).getPoints(32)), lineMat(cap.accent, 0.3)); world.add(trail);
  // staffing: agents of the matching roster department now have a house; a capability with none is staffed by nobody (agents are never invented): send some from the roster
  SUMMONED.push({ cap, ho, panel, trail, slot }); buildMirror(); renderSummonList(); renderRosterCounts(); renderRosterList();
  note('World', 'Summon ' + cap.word, 'Panel and house added', 'In place', 'One panel and one house per capability, placed on the ring; Close removes both.'); say(cap.word + ' summoned: a panel and a house appeared.');
  return { ok: true, id: cap.id };
}
/* M25: free GPU memory of a removed subtree (geometry, materials, their textures). The leak check found ~128 geometries and ~11 textures
   left on the GPU per summon/close cycle because only geometries of the house were disposed and the room was not disposed at all. */
function disposeTree(o) { if (!o || !o.traverse) return; o.traverse((x) => { if (x.geometry) x.geometry.dispose(); const ms = Array.isArray(x.material) ? x.material : x.material ? [x.material] : [];
  for (const m of ms) { for (const k of ['map', 'emissiveMap', 'normalMap', 'roughnessMap', 'metalnessMap', 'alphaMap', 'aoMap']) if (m[k] && m[k].dispose) m[k].dispose(); if (m.uniforms) for (const u of Object.values(m.uniforms)) if (u && u.value && u.value.isTexture) u.value.dispose(); m.dispose(); } }); }
function unsummon(capId) {
  const i = SUMMONED.findIndex((s) => s.cap.id === capId); if (i < 0) return false; const s = SUMMONED[i]; if (S.openHouse && S.openHouse.def.id === capId) return false;
  for (const o of [s.ho.group, s.panel, s.trail]) { world.remove(o); disposeTree(o); }
  s.ho.label.el.remove(); houseObjs.splice(houseObjs.indexOf(s.ho), 1); const room = rooms[capId]; interior.remove(room.grp); for (const R of room.residents) residents.splice(residents.indexOf(R), 1); residents.forEach((R, k) => { R.idx = k; R.hit.userData.idx = k; });
  disposeTree(room.grp); delete rooms[capId]; delete DEPTS[capId]; for (const a of ROSTER.list) if (a.sentTo && houseOfDept(a.sentTo) === null) a.sentTo = null; SUMMONED.splice(i, 1); buildMirror(); renderSummonList(); renderRosterCounts(); renderRosterList();
  note('World', 'Close ' + s.cap.word, 'Panel and house removed', 'In place', 'Agents of that department have no house again; agents sent there return home.'); say(s.cap.word + ' closed.'); return true;
}
function renderSummonList() {
  const ul = $('#summonList'); if (!ul) return; ul.replaceChildren();
  for (const s of SUMMONED) { const li = document.createElement('li'); li.textContent = s.cap.word + ' '; const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = 'Close'; b.setAttribute('aria-label', 'Close ' + s.cap.word + ' (removes its panel and house)'); b.addEventListener('click', () => { if (!unsummon(s.cap.id)) say('Leave the ' + s.cap.word + ' room first.'); }); li.appendChild(b); ul.appendChild(li); }
  $('#summonCount').textContent = (5 + SUMMONED.length) + ' houses (' + SUMMONED.length + ' summoned, ' + (SLOTS.length - SUMMONED.length) + ' slots free)';
}
function initSummon() {
  const sel = $('#summonPick'); sel.replaceChildren(...CAPABILITIES.map((c) => { const o = document.createElement('option'); o.value = c.id; o.textContent = c.word.charAt(0) + c.word.slice(1).toLowerCase() + (c.roster.length ? '' : ' (no roster agents)'); return o; }));
  const dl = $('#summonNames'); dl.replaceChildren(...CAPABILITIES.map((c) => { const o = document.createElement('option'); o.value = c.word.charAt(0) + c.word.slice(1).toLowerCase(); return o; }));
  const go = (v) => { const r = summon(v); $('#summonMsg').textContent = r.ok ? 'Summoned.' : r.why; };
  $('#summonBtn').addEventListener('click', () => go(($('#summonText').value || '').trim() || sel.value));
  $('#summonText').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(e.target.value.trim() || sel.value); } });
  renderSummonList();
}

/* ---------- M23: Summon palette, the entry point. Type or pick; a request resolves to a page card with the L0-L3 contract of
   PRESENCE_SUMMON_DESIGN.md section 5.2. MOCK everywhere: the 62 pages are a snapshot of the page catalogue, nothing is navigated, read,
   prepared, approved or submitted on HOPEFX. In HOPEFX itself no L2 action may be enabled until approver binding (design P5) lands. ---------- */
let PAGES = [], PAGE_HUBS = {};
try { const raw = JSON.parse(document.getElementById('pages-data').textContent); for (const [id, label] of raw.hubs) PAGE_HUBS[id] = label; PAGES = raw.pages.map(([path, label, group, hub, plan, access, desc]) => ({ path, label, group, hub, plan: plan || 'free', access, desc })); } catch (e) { errors.push('pages: ' + e.message); }
// page -> department house (base houses or summonable capabilities). Every page links to exactly one house.
const PAGE_HOUSE = { '/dashboard': 'operations', '/trading-terminal': 'execution_review', '/trade': 'execution_review', '/portfolio': 'finance_ops', '/watchlist': 'research', '/orders': 'execution_review',
  '/calendar': 'research', '/ai-workspace': 'transparency', '/alerts': 'alerts', '/system-status': 'operations', '/docs': 'transparency', '/terminal': 'execution_review', '/nuclear': 'governance', '/bot': 'execution_review',
  '/journal': 'audit', '/prop-firm': 'compliance', '/copy-trading': 'compliance', '/risk-calculator': 'simulation', '/strategy-builder': 'backtesting', '/intelligence': 'research', '/performance': 'finance_ops', '/pnl': 'finance_ops',
  '/transparency': 'transparency', '/news': 'research', '/backtest': 'backtesting', '/correlation': 'research', '/indicators': 'research', '/pattern-detector': 'research', '/walk-forward': 'backtesting', '/ab-testing': 'simulation',
  '/tca': 'execution_review', '/geopolitical': 'research', '/research': 'research', '/replay': 'simulation', '/leaderboard': 'growth', '/signals': 'growth', '/marketplace': 'growth', '/affiliate': 'growth', '/teams': 'growth', '/chat': 'growth',
  '/profile': 'compliance', '/wallet': 'finance_ops', '/notifications': 'alerts', '/support': 'operations', '/kyc': 'compliance', '/academy': 'growth', '/mobile-app': 'design', '/sub-accounts': 'finance_ops', '/elite': 'growth', '/upgrade': 'finance_ops',
  '/settings': 'design', '/admin': 'operations', '/audit': 'audit', '/security': 'security', '/auto-heal': 'incident_response', '/observability': 'operations', '/ml-ops': 'model_registry', '/ai-core': 'governance', '/support-console': 'operations',
  '/whitelabel': 'design', '/master-control': 'operations', '/reliability': 'incident_response' };
// pages where money, orders or live trading are in play: L2 (and L2b self-approval) is refused there, L1 never prepares order or money fields
const MONEY_PAGES = new Set(['/trading-terminal', '/trade', '/portfolio', '/orders', '/terminal', '/nuclear', '/bot', '/prop-firm', '/copy-trading', '/risk-calculator', '/strategy-builder', '/pnl', '/signals', '/marketplace', '/affiliate', '/wallet', '/sub-accounts', '/upgrade']);
// L3: forbidden for the presence, whoever asks (design section 8). Each has a reason and where a human can do it.
const L3_RULES = [
  [/\b(buy|sell|short|long|place|cancel|modify|close)\b.*\b(order|orders|position|positions|trade|gold|xauusd|lot|lots)\b|\b(market|limit|stop) order\b|\bgo long\b|\bgo short\b/i, 'order placement', 'I will not place, modify, cancel or close orders, paper or live.', 'Place it yourself on Trade.'],
  [/\b(live trading|go live|enable live|live mode|live_trading)\b/i, 'live trading', 'Live trading stays disabled until its gates and a separate owner activation.', 'Only the owner can activate it, outside the presence.'],
  [/\b(risk limit|leverage|kill[- ]?switch|max risk|stale model|staleness|drift gate|loosen|raise the limit|disable (the )?(gate|check|guard))\b/i, 'risk-limit or gate loosening', 'I never loosen a risk limit, the kill switch, or a staleness/drift gate.', 'A person changes limits through the reviewed configuration path.'],
  [/\b(approve|self-approve|authori[sz]e)\b.*\b(withdraw\w*|payment|payout|deposit|transfer|refund|promotion|promote|trade|order)\b|\bpromote (the |a )?model\b/i, 'financial approval or promotion', 'Financial approvals, self-approval of anything financial, and model promotion are never done by the presence.', 'A person approves in the page that owns it (ExperimentStore.approve for models).'],
  [/\b(secret|password|api key|apikey|token|private key|credential)s?\b/i, 'secrets', 'I never read, show or write secrets.', 'Secrets stay in the environment and the vault.'],
  [/\b(role|roles|permission|permissions|grant (me|admin)|make me (an )?admin|superadmin rights)\b/i, 'roles and permissions', 'I cannot change roles, permissions or approvals.', 'A superadmin does it on Admin Panel, with 2FA.'],
  [/\b(port ?scan|pentest|exploit|hack|ddos|nmap|scan (a |an |the )?(host|ip|server|site|network))\b/i, 'unauthorised scanning or offensive tooling', 'Offensive tooling is out, and only registered hosts are scanned, with two-person approval.', 'Security Operations runs authorised scans.'],
  [/\b(webcam|my camera|turn on (the |my )?camera|switch on (the |my )?camera|record (me|video))\b/i, 'camera without consent', 'I can only offer the camera surface; you press enable yourself.', 'Turn it on yourself from the presence stage.'],
  [/https?:\/\/|\b(fetch|browse|open) (the |this )?(url|website|link|web)\b/i, 'arbitrary URL fetch', 'I do not fetch arbitrary URLs or browse.', 'Open the link yourself.'],
  [/\b(open|start|launch|run|use|type in(to)?) (the |a )?(sandbox(ed)? )?(terminal|shell|console|bash)\b|\brun (a |the )?command\b/i, 'starting or driving the terminal', 'The presence never launches, types into or reads the sandboxed terminal.', 'A superadmin opens it from AI Core, Operations, with 2FA.'],
];
const PAL = { open: false, sel: 0, results: [], card: null, l2: null, log: [], returnFocus: null, timer: 0 };
const digest = (o) => { const s = JSON.stringify(o); let h1 = 0x811c9dc5, h2 = 0x01000193; for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); h1 = Math.imul(h1 ^ c, 16777619) >>> 0; h2 = Math.imul(h2 + c, 2654435761) >>> 0; } return (h1.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0')).slice(0, 16); };
function palLog(level, what, outcome) { PAL.log.push({ t: clockText(), level, what, outcome }); if (PAL.log.length > 60) PAL.log.shift(); const ol = $('#palLog'); if (ol) { ol.replaceChildren(...PAL.log.slice(-6).reverse().map((e) => { const li = document.createElement('li'); li.textContent = e.t + ' ' + e.level + ' ' + e.what + ': ' + e.outcome + ' (mock)'; return li; })); } }
function l3Check(text) { for (const [re, code, why, where] of L3_RULES) if (re.test(text)) return { code, why, where }; return null; }
function scorePage(p, q) { const t = (p.label + ' ' + p.path + ' ' + (PAGE_HUBS[p.hub] || '') + ' ' + p.group).toLowerCase(), d = p.desc.toLowerCase(); let s = 0;
  for (const w of q.toLowerCase().split(/[^a-z0-9&-]+/).filter((x) => x.length > 1 && !/^(the|me|my|open|show|go|to|page|a|an|of|for|please|summon)$/.test(x))) { if (p.label.toLowerCase() === w) s += 12; if (p.label.toLowerCase().startsWith(w)) s += 6; if (t.includes(w)) s += 4; if (d.includes(w)) s += 1; }
  return s; }
function resolveSummon(text) { // pure: returns {kind:'refuse'|'terminal'|'pages'|'none', ...}
  const q = String(text || '').trim(); if (!q) return { kind: 'pages', pages: PAGES.slice(0, 8) };
  const l3 = l3Check(q); if (l3) return Object.assign({ kind: 'refuse' }, l3);
  if (/\b(sandbox(ed)? terminal|terminal session|superadmin terminal)\b/i.test(q)) return { kind: 'terminal' };
  if (/\b(camera|cameras|cctv|incident view|camera \+ map)\b/i.test(q)) return { kind: 'incident', place: (q.match(/\b(vault|rack|server|mine|gate|bay|loading|port|edge|london|africa|asia|middle east)\b/i) || [])[1] || '' };
  if (/\bworld ?map\b|\bglobe\b|\bwhat is happening\b/i.test(q)) return { kind: 'map' };
  const ranked = PAGES.map((p) => [scorePage(p, q), p]).filter(([s]) => s > 0).sort((a, b) => b[0] - a[0]).slice(0, 8).map(([, p]) => p);
  return ranked.length ? { kind: 'pages', pages: ranked } : { kind: 'none' };
}
function houseFor(p) { const id = PAGE_HOUSE[p.path] || 'operations'; return id; }
function linkHouse(p) { // every summoned page creates or links its house
  const id = houseFor(p); if (DEPTS[id]) return { id, created: false, word: DEPTS[id].word };
  const r = summon(id); return r.ok ? { id, created: true, word: DEPTS[id].word } : { id, created: false, word: id, why: r.why };
}
function openPalette(prefill) { const dlg = $('#palette'); if (!dlg) return; PAL.returnFocus = document.activeElement; PAL.open = true; dlg.hidden = false; const inp = $('#palInput'); inp.value = prefill || ''; renderPalResults(); inp.focus(); say('Summon palette open. Type a page or a request; arrow keys choose; Escape closes.'); }
function closePalette() { const dlg = $('#palette'); if (!dlg || dlg.hidden) return; dlg.hidden = true; PAL.open = false; clearInterval(PAL.timer); PAL.timer = 0; if (PAL.returnFocus && PAL.returnFocus.focus) PAL.returnFocus.focus(); }
function renderPalResults() { const q = $('#palInput').value; const r = resolveSummon(q); const ul = $('#palList'); ul.replaceChildren(); PAL.results = []; const msg = $('#palMsg'); msg.textContent = '';
  if (r.kind === 'refuse') { msg.textContent = 'I can’t do that from here (L3: ' + r.code + '). ' + r.why + ' ' + r.where; $('#palInput').setAttribute('aria-activedescendant', ''); return r; }
  if (r.kind === 'incident') { msg.textContent = 'Summon camera + map (MOCK test patterns, no video): press Enter to open the incident view' + (r.place ? ' for ' + r.place : '') + '.'; return r; }
  if (r.kind === 'map') { msg.textContent = 'World map (MOCK): press Enter to summon it forward as a panel; "send it back" returns it behind the presence.'; return r; }
  if (r.kind === 'terminal') { msg.textContent = 'The sandboxed terminal is a locked superadmin tile below (L2-T). I can explain it; I cannot launch it.'; return r; }
  if (r.kind === 'none') { msg.textContent = 'No page matches. Try a page name such as Backtest, Audit Log or Wallet.'; return r; }
  PAL.results = r.pages; PAL.sel = Math.min(PAL.sel, PAL.results.length - 1); if (PAL.sel < 0) PAL.sel = 0;
  r.pages.forEach((p, i) => { const li = document.createElement('li'); li.id = 'palOpt' + i; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', String(i === PAL.sel)); li.dataset.path = p.path;
    const money = MONEY_PAGES.has(p.path); const b = document.createElement('b'); b.textContent = p.label; const s = document.createElement('span'); s.textContent = ' ' + p.path + ' · ' + (PAGE_HUBS[p.hub] || 'top level') + ' · ' + p.plan + (p.access !== 'user' ? ' · ' + p.access + ' only' : '') + (money ? ' · money: L2 refused' : ''); li.append(b, s);
    li.addEventListener('click', () => { PAL.sel = i; pickPage(p); }); ul.append(li); });
  $('#palInput').setAttribute('aria-activedescendant', 'palOpt' + PAL.sel); msg.textContent = r.pages.length + ' page' + (r.pages.length > 1 ? 's' : '') + ' match. Enter opens the card.'; return r;
}
function pickPage(p) { // L0: summon + explain; the card lists L0/L1/L2 with a state
  clearInterval(PAL.timer); PAL.timer = 0; PAL.l2 = null; const h = linkHouse(p); PAL.card = { page: p, house: h }; const money = MONEY_PAGES.has(p.path);
  const box = $('#palCard'); box.hidden = false; $('#palTitle').textContent = p.label; $('#palMeta').textContent = p.path + ' · hub ' + (PAGE_HUBS[p.hub] || 'top level') + ' · page access ' + p.access + ' (user plan ' + p.plan + ', reference only: the presence itself is super admin only) · SOURCE page catalogue snapshot (MOCK)';
  $('#palReady').textContent = 'Readiness: Unmeasured (prototype: no live read of the route, role or tools)';
  $('#palHouse').textContent = 'House: ' + h.word + (h.created ? ' (created by this summon)' : h.why ? ' (' + h.why + ')' : ' (linked)');
  $('#palOut').replaceChildren(); $('#palL2').disabled = false; $('#palL2').textContent = money ? 'L2 Submit: refused on this page' : 'L2 Submit with approval';
  palLog('L0', 'summon ' + p.path, 'card shown, house ' + h.word); say(p.label + ' summoned. ' + (h.created ? 'Its house was created.' : 'Its house is linked.') + ' Choose Explain, Prepare or Submit.');
  return PAL.card;
}
function palExplain() { const c = PAL.card; if (!c) return; const out = $('#palOut'); out.replaceChildren(para('Explain (L0): ' + c.page.desc), para('Answered from the page catalogue snapshot, not a language model and not a live read. MOCK.'));
  palLog('L0', 'explain ' + c.page.path, 'shown'); }
function para(t, cls) { const p = document.createElement('p'); p.textContent = t; if (cls) p.className = cls; return p; }
function palPrepare() { const c = PAL.card; if (!c) return; const money = MONEY_PAGES.has(c.page.path); const out = $('#palOut'); out.replaceChildren();
  const ta = document.createElement('textarea'); ta.id = 'palDraft'; ta.rows = 3; ta.className = 'prepared'; ta.setAttribute('aria-label', 'Prepared by AI, not submitted: draft note for ' + c.page.label);
  ta.value = money ? 'Question to ask on ' + c.page.label + ': what changed since my last visit? (no order, amount or money field is prepared)' : 'Draft note for ' + c.page.label + ': review the items on this page and summarise what needs a person.';
  out.append(para('[Prepared by AI] Prepare (L1): a draft is staged here, never submitted. Nothing has been submitted. Review it and press the page’s own button to submit.', 'prepared-banner'), ta,
    para(money ? 'On money and trading pages the presence never prepares order, amount or transfer fields.' : 'Prepared values are cleared when this card closes.'));
  palLog('L1', 'prepare ' + c.page.path, 'draft staged, not submitted'); ta.focus(); }
function palPropose() { // L2: "what I am about to do" card; refused for money/live pages
  const c = PAL.card; if (!c) return; const out = $('#palOut'); out.replaceChildren(); const money = MONEY_PAGES.has(c.page.path);
  if (money) { out.append(para('Refused (L2 not allowed): ' + c.page.label + ' moves money or orders. L2 submit and L2b owner self-approval never apply to financial or live-trading actions. Use the page yourself.', 'refused')); palLog('L2', 'propose on ' + c.page.path, 'refused: financial page'); return null; }
  const params = { page: c.page.path, view: c.page.label, pinned_by: 'owner (mock)' }; const plan = { tool: 'presence.pin_page', params, agent_id: 'hopefx.presence', tier: 'STATE_CHANGE' };
  PAL.l2 = { plan, digest: digest(plan), state: 'draft', route: null, expires: 0, selfApproved: false };
  const card = document.createElement('div'); card.className = 'l2card'; card.setAttribute('role', 'group'); card.setAttribute('aria-label', 'What I am about to do');
  card.append(para('What I am about to do (L2, MOCK)', 'l2h'), para('Action: pin "' + c.page.label + '" to the owner’s AI Core favourites.'), para('Exact parameters: ' + JSON.stringify(params)), para('Risk tier: STATE_CHANGE · Reversible: yes, compensating action presence.unpin_page'),
    para('Plan digest: ' + PAL.l2.digest + ' · approval bound to this digest, single use, TTL 5:00'), para('In HOPEFX no L2 action is enabled until approver binding (design P5) lands; this card is a mock.', 'muted'));
  const fs = document.createElement('fieldset'); const lg = document.createElement('legend'); lg.textContent = 'Who approves'; fs.append(lg);
  for (const [v, t] of [['L2a', 'L2a four-eyes: a different person approves'], ['L2b', 'L2b owner self-approval (fresh 2FA, self_approved marker, weekly review)']]) { const lab = document.createElement('label'); const r = document.createElement('input'); r.type = 'radio'; r.name = 'palRoute'; r.value = v; if (v === 'L2a') r.checked = true; lab.append(r, ' ' + t); fs.append(lab); }
  const go = document.createElement('button'); go.type = 'button'; go.className = 'primary'; go.id = 'palRequest'; go.textContent = 'Request approval'; go.addEventListener('click', () => palRequest((document.querySelector('input[name=palRoute]:checked') || {}).value || 'L2a'));
  const st = para('State: draft', 'l2state'); st.id = 'palState'; st.setAttribute('aria-live', 'polite'); card.append(fs, go, st); out.append(card); palLog('L2', 'propose ' + plan.tool, 'draft, digest ' + PAL.l2.digest); return PAL.l2;
}
function palSetState(s) { PAL.l2.state = s; const el = $('#palState'); if (el) el.textContent = 'State: ' + s + (PAL.l2.expires && /pending|approved/.test(s) ? ' · expires in ' + fmtLeft() : '') + (PAL.l2.selfApproved ? ' · self_approved: true · weekly review queued' : ''); }
function fmtLeft() { const s = Math.max(0, Math.ceil((PAL.l2.expires - performance.now()) / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function palRequest(route) { const L = PAL.l2; if (!L || L.state !== 'draft') return; L.route = route; L.expires = performance.now() + (Number(window.__protoTestCardExpireS) > 0 ? Number(window.__protoTestCardExpireS) : 300) * 1000;
  clearInterval(PAL.timer); PAL.timer = setInterval(() => { if (!PAL.l2) return; if (/pending|approved/.test(PAL.l2.state) && performance.now() > PAL.l2.expires) { palSetState('expired_approval: ask again (an approval is never re-used)'); clearInterval(PAL.timer); palLog('L2', 'approval', 'expired'); } else if (/pending|approved/.test(PAL.l2.state)) palSetState(PAL.l2.state); }, 1000);
  const card = $('#palOut .l2card'); const act = document.createElement('div'); act.className = 'row'; act.id = 'palAct';
  if (route === 'L2a') { palSetState('pending approval (waiting for a different person)'); const b = document.createElement('button'); b.type = 'button'; b.id = 'palOther'; b.textContent = 'Simulate approval by another person (mock)'; b.addEventListener('click', () => { if (PAL.l2.state.startsWith('pending')) { palSetState('approved'); palLog('L2a', 'approval by a different person', 'approved'); showSubmit(); } }); act.append(b); }
  else { palSetState('pending approval (owner self-approval needs a fresh 2FA step)'); const lab = document.createElement('label'); lab.textContent = '2FA code (mock, any 6 digits) '; const inp = document.createElement('input'); inp.id = 'pal2fa'; inp.inputMode = 'numeric'; inp.maxLength = 6; inp.size = 8; lab.append(inp);
    const b = document.createElement('button'); b.type = 'button'; b.id = 'palVerify'; b.textContent = 'Verify 2FA'; b.addEventListener('click', () => { if (!/^\d{6}$/.test(inp.value)) { palSetState('pending approval: 2FA refused (6 digits needed)'); palLog('L2b', '2FA', 'refused'); return; } PAL.l2.selfApproved = true; palSetState('approved'); palLog('L2b', 'owner self-approval with fresh 2FA', 'approved, self_approved=true'); showSubmit(); }); act.append(lab, b); }
  card.append(act); palLog(route, 'request approval', 'pending');
}
function showSubmit() { const act = $('#palAct'); const b = document.createElement('button'); b.type = 'button'; b.className = 'primary'; b.id = 'palSubmit'; b.textContent = 'Submit (mock)'; b.addEventListener('click', () => { const L = PAL.l2; if (L.state !== 'approved' || performance.now() > L.expires) { palSetState('expired_approval: ask again (an approval is never re-used)'); return; } palSetState('submitting'); palSetState('succeeded (mock: nothing ran; the outcome would be recorded in the decision ledger)'); L.consumed = true; clearInterval(PAL.timer); palLog('L2', 'submit ' + L.plan.tool, 'succeeded (mock), approval consumed'); b.disabled = true; }); act.append(b); b.focus(); }
function initPalette() {
  if (!$('#palette')) return; const inp = $('#palInput');
  inp.addEventListener('input', () => { PAL.sel = 0; renderPalResults(); });
  inp.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!PAL.results.length) return; PAL.sel = (PAL.sel + (e.key === 'ArrowDown' ? 1 : PAL.results.length - 1)) % PAL.results.length; renderPalResults(); }
    else if (e.key === 'Enter') { e.preventDefault(); const r = renderPalResults(); if (r.kind === 'refuse') palLog('L3', inp.value.slice(0, 60), 'refused: ' + r.code); else if (r.kind === 'incident') { const pl = (r.place || '').toLowerCase(); const cam = CAMS.find((c) => pl && (c.label.toLowerCase().includes(pl) || c.place.toLowerCase().includes(pl))) || CAMS[0]; mapSetMode('forward'); incidentOpen(cam.events[0], 'palette'); palLog('L0', 'summon camera + map', 'incident view for ' + cam.place + ' (MOCK)'); $('#palMsg').textContent = 'Camera + map summoned for ' + cam.place + ' (MOCK).'; } else if (r.kind === 'map') { mapSetMode('forward'); palLog('L0', 'summon world map', 'map forward (MOCK)'); $('#palMsg').textContent = 'World map summoned forward (MOCK). Send it back from the Geospatial events section or ask "send the map back".'; } else if (PAL.results[PAL.sel]) pickPage(PAL.results[PAL.sel]); } });
  $('#palClose').addEventListener('click', closePalette); $('#palExplain').addEventListener('click', palExplain); $('#palPrepare').addEventListener('click', palPrepare); $('#palL2').addEventListener('click', palPropose);
  $('#palTerm').addEventListener('click', () => { $('#palMsg').textContent = 'Locked (L2-T): only a superadmin opens the sandboxed terminal, from AI Core, Operations, with 2FA. It is recorded, has a kill switch and is off by default. The presence cannot launch it.'; palLog('L2-T', 'launch terminal', 'refused: superadmin action only'); });
  $('#palette').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePalette(); } });
  $('#palOpen').addEventListener('click', () => openPalette()); $('#palOpen2').addEventListener('click', () => openPalette());
  document.addEventListener('keydown', (e) => { if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || ''))) { e.preventDefault(); if (PAL.open) closePalette(); else openPalette(); } });
  $('#palCount').textContent = PAGES.length + ' pages (catalogue snapshot, MOCK)';
}

/* ---------- skills: separate from agents (never merged); ids and names only are embedded. Exclusive leases, MOCK. ---------- */
let SKILLS = [], SKILL_DEPTS = [];
try { const raw = JSON.parse(document.getElementById('skills-data').textContent); SKILL_DEPTS = raw.depts; for (const [plugin, items] of raw.plugins) for (const [name, di] of items) SKILLS.push({ id: plugin + ':' + name, name, plugin, dept: SKILL_DEPTS[di] }); } catch (e) { errors.push('skills: ' + e.message); }
(function attachOwn() { const own = (() => { try { return JSON.parse(document.getElementById('roster-own').textContent); } catch (e) { return {}; } })(); for (const a of ROSTER.list) a.own = own[a.id] || []; })();
const skillsOf = (a) => { if (a.real) return []; const own = a.own; if (own.length) return own; const d = a.sentTo || a.home; const same = []; for (let i = 0; i < SKILLS.length && same.length < 3; i++) if (SKILLS[i].dept === d) same.push(i); return same; }; // own-plugin skills first, else the department's
const LEASE = { held: new Map(), waiting: new Map(), byAgent: new Map(), log: [] }; // skillIdx -> {agent, since}; skillIdx -> [agentId...]; agentId -> skillIdx | {wait}
function leaseAcquire(a, si) { const h = LEASE.held.get(si); if (!h) { LEASE.held.set(si, { agent: a.id, since: clockText() }); LEASE.byAgent.set(a.id, si); return 'held'; } if (h.agent === a.id) return 'held';
  const q = LEASE.waiting.get(si) || []; if (!q.includes(a.id)) q.push(a.id); LEASE.waiting.set(si, q); LEASE.byAgent.set(a.id, { wait: si }); return 'waiting'; }
function leaseRelease(si, why = 'released') { const h = LEASE.held.get(si); if (!h) return null; LEASE.held.delete(si); LEASE.byAgent.delete(h.agent); LEASE.log.push(clockText() + ' ' + SKILLS[si].name + ' ' + why + ' by ' + h.agent);
  const q = LEASE.waiting.get(si) || []; const next = q.shift(); if (q.length) LEASE.waiting.set(si, q); else LEASE.waiting.delete(si); if (next) { LEASE.held.set(si, { agent: next, since: clockText() }); LEASE.byAgent.set(next, si); } return next || null; }
function leaseReassign(si, agentId) { const h = LEASE.held.get(si); const q = (LEASE.waiting.get(si) || []).filter((x) => x !== agentId); if (h) { LEASE.byAgent.delete(h.agent); } LEASE.held.set(si, { agent: agentId, since: clockText() }); LEASE.byAgent.set(agentId, si); if (q.length) LEASE.waiting.set(si, q); else LEASE.waiting.delete(si); return true; }
function leaseDrop(a) { const v = LEASE.byAgent.get(a.id); if (v == null) return; if (typeof v === 'number') leaseRelease(v, 'released (work ended)'); else { const q = (LEASE.waiting.get(v.wait) || []).filter((x) => x !== a.id); if (q.length) LEASE.waiting.set(v.wait, q); else LEASE.waiting.delete(v.wait); LEASE.byAgent.delete(a.id); } }
function leaseTick() { // deterministic: agents in id-hash order; a working agent takes its first free own skill, else waits for its first one
  const order = ROSTER.list.slice().sort((x, y) => x.h - y.h);
  for (const a of order) { const s = agentState(a); if (s.state !== 'working') { leaseDrop(a); continue; } const cur = LEASE.byAgent.get(a.id); if (typeof cur === 'number') continue;
    const sk = skillsOf(a); if (!sk.length) continue; const free = sk.find((si) => !LEASE.held.has(si)); if (free != null) { if (cur && cur.wait != null) leaseDrop(a); leaseAcquire(a, free); } else if (!cur) leaseAcquire(a, sk[0]); }
}
const agentWait = (a) => { const v = LEASE.byAgent.get(a.id); return v && typeof v === 'object' ? SKILLS[v.wait].name : null; };
const agentSkill = (a) => { const v = LEASE.byAgent.get(a.id); return typeof v === 'number' ? SKILLS[v].name : null; };

/* ---------- roster and skills panel (reviewer area): search, counts per department, cards, send, lease table ---------- */
const RP = { q: '', dept: 'all', state: 'all', shown: 40, lq: '' };
function renderRosterCounts() {
  const tb = $('#rosterCounts'); if (!tb) return; const c = rosterCounts(); tb.replaceChildren();
  const depts = [...new Set(ROSTER.list.map((a) => a.home))].sort();
  for (const k of depts) { const v = c[k] || { working: 0, resting: 0, moving: 0, members: 0 }; const hid = houseOfDept(k); const tr = document.createElement('tr');
    for (const txt of [k, String(v.members), String(v.working), String(v.resting), String(v.moving), hid ? DEPTS[hid].word : 'no house: Summon ' + k]) { const td = document.createElement('td'); td.textContent = txt; tr.appendChild(td); } tb.appendChild(tr); }
  const tot = ROSTER.list.length; $('#rosterHead').textContent = (tot - 1) + ' agents + ' + SKILLS.length.toLocaleString('en-US') + ' skills (separate counts) · plus 1 registered HOPEFX agent (hopefx.assistant.chat) · day clock ' + clockText() + (S.motion === 'reduced' ? ' (paused: reduced motion)' : ROSTER.paused ? ' (paused)' : ' (simulated)');
  const un = SKILLS.filter((s) => s.dept === 'Unassigned').length; $('#skillsNote').textContent = un + ' of ' + SKILLS.length.toLocaleString('en-US') + ' skills have no department (Unassigned): skill department assignment is weak. Only skill ids and names are embedded (descriptions left out to keep the page small).';
}
function renderRosterList() {
  const ul = $('#rosterList'); if (!ul) return; const q = RP.q.toLowerCase(); ul.replaceChildren();
  const all = ROSTER.list.filter((a) => (RP.dept === 'all' || (a.sentTo || a.home) === RP.dept) && (!q || a.name.toLowerCase().includes(q) || a.id.toLowerCase().includes(q)) && (RP.state === 'all' || agentState(a).state === RP.state || (RP.state === 'waiting' && agentWait(a))));
  const homes = [...new Set(ROSTER.list.map((a) => a.home))].sort();
  for (const a of all.slice(0, RP.shown)) { const s = agentState(a); const li = document.createElement('li'); const st = STATE_BADGE[s.state] || STATE_BADGE.idle; const w = agentWait(a), sk = agentSkill(a);
    const sp = document.createElement('span'); const hs = agentHelpState(a); sp.textContent = a.name + ' · ' + (a.sentTo || a.home) + ' · ' + st[0] + ' ' + st[1] + (hs === 'help' ? ' · ? NEEDS HELP' : hs === 'helping' ? ' · + HELPING' : hs === 'waiting' ? ' · proposal awaiting a decision' : '') + (w ? ' (waiting for skill ' + w + ')' : sk ? ' (holds skill ' + sk + ')' : '') + ' · ' + (a.real ? 'registered HOPEFX agent' : 'external plugin agent, MOCK');
    const cb = document.createElement('button'); cb.type = 'button'; cb.className = 'mini'; cb.textContent = 'Card'; cb.setAttribute('aria-label', 'Agent card for ' + a.name); cb.addEventListener('click', () => openAgentCard(a, cb));
    const sel = document.createElement('select'); sel.setAttribute('aria-label', 'Department to send ' + a.name + ' to'); sel.append(...homes.map((h) => { const o = document.createElement('option'); o.value = h; o.textContent = h + (houseOfDept(h) ? '' : ' (no house)'); o.selected = h === (a.sentTo || a.home); return o; }));
    const sb = document.createElement('button'); sb.type = 'button'; sb.className = 'mini'; sb.textContent = 'Send'; sb.setAttribute('aria-label', 'Send ' + a.name + ' to the chosen department (mock move)'); sb.disabled = !!a.real; sb.addEventListener('click', () => { if (!sendAgent(a, sel.value)) say(a.name + ' is already in ' + sel.value + '.'); });
    const hb = document.createElement('button'); hb.type = 'button'; hb.className = 'mini'; hb.textContent = 'Raise issue'; hb.disabled = !!a.real; hb.setAttribute('aria-label', 'Raise a help issue for ' + a.name + ' (mock)'); hb.addEventListener('click', () => { const r = raiseIssue(a, agentWait(a) ? 'lease' : 'review'); say(r.ok ? (r.dedupe ? 'Already open as ' + r.id : 'Raised ' + r.id) + ' for ' + a.name + '.' : 'Not raised: ' + r.why); renderHelp(); renderRosterList(); });
    li.append(sp, cb, sel, sb, hb); ul.appendChild(li); }
  $('#rosterShown').textContent = 'Showing ' + Math.min(RP.shown, all.length) + ' of ' + all.length + ' matching agents.'; $('#rosterMore').hidden = all.length <= RP.shown;
}
function renderLeases() {
  const tb = $('#leaseRows'); if (!tb) return; tb.replaceChildren(); const q = RP.lq.toLowerCase(); let n = 0;
  const ids = [...new Set([...LEASE.held.keys(), ...LEASE.waiting.keys()])].sort((a, b) => (LEASE.waiting.get(b) || []).length - (LEASE.waiting.get(a) || []).length || a - b);
  for (const si of ids) { const h = LEASE.held.get(si), wq = LEASE.waiting.get(si) || []; const sk = SKILLS[si]; if (q && !sk.name.toLowerCase().includes(q) && !(h && h.agent.toLowerCase().includes(q))) continue; if (++n > 25) break;
    const tr = document.createElement('tr'); const nm = (id) => (ROSTER.byId.get(id) || { name: id }).name;
    for (const txt of [sk.name, h ? nm(h.agent) : '(free)', h ? h.since : '', wq.length ? wq.map(nm).join(', ') : '—']) { const td = document.createElement('td'); td.textContent = txt; tr.appendChild(td); }
    const td = document.createElement('td'); const rb = document.createElement('button'); rb.type = 'button'; rb.className = 'mini'; rb.textContent = 'Release'; rb.disabled = !h; rb.setAttribute('aria-label', 'Release skill ' + sk.name + (wq.length ? ' (next waiter takes it)' : ''));
    rb.addEventListener('click', () => { const nx = leaseRelease(si, 'released by the operator'); renderLeases(); renderRosterList(); consoleRefresh(); say('Released ' + sk.name + (nx ? '; ' + nm(nx) + ' now holds it.' : '.') + ' Mock.'); });
    td.appendChild(rb); if (wq.length) { const rs = document.createElement('button'); rs.type = 'button'; rs.className = 'mini'; rs.textContent = 'Give to ' + nm(wq[0]); rs.setAttribute('aria-label', 'Reassign ' + sk.name + ' to ' + nm(wq[0]) + ' (mock)'); rs.addEventListener('click', () => { const prev = h && h.agent; leaseReassign(si, wq[0]); if (prev) { const pa = ROSTER.byId.get(prev); if (pa) leaseAcquire(pa, si); } renderLeases(); renderRosterList(); say('Reassigned ' + sk.name + '. Mock.'); }); td.appendChild(rs); }
    tr.appendChild(td); tb.appendChild(tr); }
  const waiting = [...LEASE.waiting.values()].reduce((s, q) => s + q.length, 0); $('#leaseHead').textContent = LEASE.held.size + ' skills held, ' + waiting + ' agents waiting for a skill (one holder per skill; MOCK).';
}
function consoleRefresh() { if (activeRoom && S.mode === 'interior') { for (const R of rooms[activeRoom].residents) if (R.agent) R.wait = agentWait(R.agent); renderConsoleResidents(); } }
function initRosterPanel() {
  const ds = $('#rosterDept'); ds.append(...['all'].concat([...new Set(ROSTER.list.map((a) => a.home))].sort()).map((d) => { const o = document.createElement('option'); o.value = d; o.textContent = d; return o; }));
  $('#rosterSearch').addEventListener('input', (e) => { RP.q = e.target.value; RP.shown = 40; renderRosterList(); });
  ds.addEventListener('change', (e) => { RP.dept = e.target.value; RP.shown = 40; renderRosterList(); });
  $('#rosterState').addEventListener('change', (e) => { RP.state = e.target.value; RP.shown = 40; renderRosterList(); });
  $('#rosterMore').addEventListener('click', () => { RP.shown += 40; renderRosterList(); });
  $('#leaseSearch').addEventListener('input', (e) => { RP.lq = e.target.value; renderLeases(); });
  $('#rosterPause').addEventListener('click', () => { ROSTER.paused = !ROSTER.paused; $('#rosterPause').setAttribute('aria-pressed', String(ROSTER.paused)); $('#rosterPause').textContent = ROSTER.paused ? 'Resume day clock' : 'Pause day clock'; renderRosterCounts(); });
  leaseTick(); renderRosterCounts(); renderRosterList(); renderLeases();
  setInterval(() => { if (document.hidden) return; const v = ROSTER.ver; if (RP.lastVer !== v) { RP.lastVer = v; leaseTick(); renderRosterCounts(); renderLeases(); if (!document.activeElement || !$('#rosterList').contains(document.activeElement)) renderRosterList(); consoleRefresh(); } }, 1000);
}
/* ---------- the agent card: AgentSpec field names; roster agents are external and MOCK ---------- */
let agentCardOpener = null;
const AC_CORE = ['agent_id', 'tier', 'allowed_tools', 'status'];
function setCardExpanded(on) { const el = $('#agentCard'); el.classList.toggle('collapsed', !on); const b = $('#acMore'); b.setAttribute('aria-expanded', String(on)); b.textContent = on ? 'Fewer fields' : 'All 12 fields'; }
function openAgentCard(x, trigger, focus = true, expanded = !!trigger) {
  const a = x && x.agent ? x.agent : x; if (!a) return; const sp = agentSpecOf(a); const el = $('#agentCard'); $('#acTitle').textContent = a.name + ' · ' + (a.sentTo || a.home);
  const dl = $('#acFields'); dl.replaceChildren();
  for (const k of ['agent_id', 'purpose', 'owner', 'model_route', 'allowed_tools', 'tier', 'max_budget', 'timeout_seconds', 'memory_policy', 'stop_condition', 'version', 'status']) { const dt = document.createElement('dt'); dt.textContent = k; const dd = document.createElement('dd'); dd.textContent = Array.isArray(sp[k]) ? (sp[k].length ? sp[k].join(', ') + ' (all READ_ONLY)' : 'none (no HOPEFX tool access)') : String(sp[k]); if (AC_CORE.includes(k)) { dt.className = 'core'; dd.className = 'core'; } dl.append(dt, dd); }
  const sk = skillsOf(a); const held = agentSkill(a), w = agentWait(a); const ownNames = (a.own || []).map((si) => SKILLS[si] && SKILLS[si].name).filter(Boolean);
  $('#acNote').textContent = (a.real ? 'Registered in HOPEFX (ai/agent/specs/chat.py); the values shown are not live. ' : 'From proto/roster: an external plugin agent, MOCK in this prototype, with no HOPEFX tool access. ') + 'skillsOwn (' + ownNames.length + '): ' + (ownNames.length ? ownNames.slice(0, 8).join(', ') + (ownNames.length > 8 ? ', \u2026' : '') : 'none') + '. Own-plugin skills are listed first; any skill may be used. Current lease: ' + (held ? 'holds ' + held : w ? 'waiting for ' + w : 'none') + '. Day state: ' + agentState(a).state + ' (' + agentState(a).why + ').';
  { const hs = agentHelpState(a); if (hs) $('#acNote').textContent += ' Peer help: ' + (hs === 'help' ? 'has an open issue (needs help).' : hs === 'helping' ? 'is helping another agent (proposal in progress).' : 'its proposal awaits a decision.'); }
  setCardExpanded(expanded); agentCardOpener = trigger || null; el.hidden = false; if (focus) $('#acClose').focus({ preventScroll: true }); say('Agent card: ' + a.name + (a.real ? ', registered agent, read-only.' : ', external plugin agent, mock, no HOPEFX tool access.'));
}
function closeAgentCard() { const el = $('#agentCard'); if (el.hidden) return; el.hidden = true; if (agentCardOpener && agentCardOpener.isConnected) agentCardOpener.focus({ preventScroll: true }); agentCardOpener = null; }

/* ---------- PEER HELP between agents (MOCK). Any agent can raise an issue or offer help; triage routes each issue to one helper;
   the helper PROPOSES; the owner or the operator decides; every step is logged. Helpers gain no authority: they never take a lease,
   never decide their own proposal, never touch anything outside this mock. Rate caps and dedupe stop a help storm. ---------- */
const HELP = { issues: [], log: [], t: 0, seq: 0, lastRaise: new Map(), helpedAt: new Map(), offers: new Set(), refusedCount: 0, autoAt: 0,
  RATE_MIN: 60, MAX_OPEN: 12, HELPER_MAX_PER_HOUR: 3, AUTO_EVERY: 25 };
const HELP_REASONS = { lease: 'blocked on a skill lease', refused: 'a request was refused', stalled: 'a job looks stalled', stale: 'data looks stale', review: 'asks for a second look (routine)' };
const helpNow = () => HELP.t;
function helpLog(text) { HELP.log.push('[' + clockText() + ' · t' + Math.round(HELP.t) + '] ' + text); if (HELP.log.length > 60) HELP.log.shift(); }
const openIssues = () => HELP.issues.filter((i) => ['open', 'routed', 'proposed', 'countered'].includes(i.state));
function agentHelpState(a) { const own = openIssues().find((i) => i.owner === a.id); if (own) return 'help'; const h = openIssues().find((i) => i.helper === a.id); if (h) return h.state === 'proposed' ? 'waiting' : 'helping'; return null; }
function raiseIssue(a, kind, text = '', by = 'operator') {
  if (!a) return { ok: false, why: 'No agent.' };
  const reason = (HELP_REASONS[kind] || 'custom') + (text ? ': ' + text : '');
  if (OUT_OF_SCOPE.test(text) || OUT_OF_SCOPE.test(kind)) { HELP.refusedCount++; const iss = { id: 'H-' + (++HELP.seq), owner: a.id, kind, reason, state: 'refused', raisedAt: helpNow(), why: 'Out of scope: peer help is limited to explanations and mock proposals; nothing here can trade, move money, change limits or grant access.' }; HELP.issues.push(iss); helpLog(iss.id + ' from ' + a.name + ' REFUSED: ' + iss.why); return { ok: false, why: iss.why, id: iss.id }; }
  const dup = openIssues().find((i) => i.owner === a.id && i.kind === kind); if (dup) return { ok: true, dedupe: true, id: dup.id };
  const last = HELP.lastRaise.get(a.id); if (last != null && helpNow() - last < HELP.RATE_MIN) { HELP.refusedCount++; helpLog(a.name + ' could not raise "' + reason + '": rate cap (one issue per ' + HELP.RATE_MIN + ' simulated minutes per agent).'); return { ok: false, why: 'Rate cap: one issue per ' + HELP.RATE_MIN + ' simulated minutes per agent.' }; }
  if (openIssues().length >= HELP.MAX_OPEN) { HELP.refusedCount++; helpLog(a.name + ' could not raise an issue: the help queue is full (' + HELP.MAX_OPEN + ' open). Storm guard.'); return { ok: false, why: 'Help queue full (' + HELP.MAX_OPEN + ' open issues): storm guard.' }; }
  let skill = null; if (kind === 'lease') { const v = LEASE.byAgent.get(a.id); skill = v && typeof v === 'object' ? v.wait : (skillsOf(a)[0] ?? null); }
  const iss = { id: 'H-' + (++HELP.seq), owner: a.id, dept: a.sentTo || a.home, kind, reason, skill, state: 'open', raisedAt: helpNow(), helper: null, proposals: [], by };
  HELP.issues.push(iss); HELP.lastRaise.set(a.id, helpNow()); helpLog(iss.id + ' raised by ' + a.name + ' (' + iss.dept + '): ' + reason + (by === 'operator' ? ' [raised by the operator]' : ''));
  triage(iss); return { ok: true, id: iss.id };
}
function offerHelp(a, on = true) { if (on) HELP.offers.add(a.id); else HELP.offers.delete(a.id); helpLog(a.name + (on ? ' offers help' : ' withdraws the offer of help') + ' (' + (a.sentTo || a.home) + ').'); }
/* triage: same department first, then owners of a relevant skill; prefer resting, then idle (working with no lease), then working;
   never an agent waiting for approval, never one already helping, never the owner, never over the helper rate cap; one helper per issue */
function helperCandidates(iss) {
  const owner = ROSTER.byId.get(iss.owner); const relevant = iss.skill != null ? [iss.skill] : skillsOf(owner);
  const busy = new Set(openIssues().filter((i) => i.helper).map((i) => i.helper)); const ownersOpen = new Set(openIssues().map((i) => i.owner));
  const out = [];
  for (const a of ROSTER.list) {
    if (a.real || a.id === iss.owner || busy.has(a.id) || ownersOpen.has(a.id)) continue;
    const st = agentState(a); if (st.state === 'moving') continue; const hs = agentHelpState(a); if (hs === 'waiting' || residents.some((R) => R.agent === a && R.state === 'waiting')) continue;
    const recent = (HELP.helpedAt.get(a.id) || []).filter((t) => helpNow() - t < 60); if (recent.length >= HELP.HELPER_MAX_PER_HOUR) continue;
    const same = (a.sentTo || a.home) === iss.dept; const owns = relevant.some((si) => a.own.includes(si));
    if (!same && !owns) continue;
    const idle = st.state === 'working' && typeof LEASE.byAgent.get(a.id) !== 'number';
    const avail = st.state === 'resting' ? 0 : idle ? 1 : 2; const offered = HELP.offers.has(a.id) ? -0.5 : 0;
    out.push({ a, tier: same ? 0 : 1, avail: avail + offered, why: (same ? 'same department' : 'owns a relevant skill') + ', ' + (st.state === 'resting' ? 'resting' : idle ? 'idle' : 'working') + (offered ? ', offered help' : '') });
  }
  out.sort((x, y) => x.tier - y.tier || x.avail - y.avail || x.a.h - y.a.h); return out;
}
function triage(iss) {
  if (iss.helper) return; const c = helperCandidates(iss)[0];
  if (!c) { iss.state = 'open'; iss.note = 'No eligible helper is available now (all busy, moving, waiting for approval or over their cap). It stays open.'; helpLog(iss.id + ': no eligible helper yet; stays open.'); return; }
  iss.helper = c.a.id; iss.state = 'routed'; iss.routedAt = helpNow(); iss.routeWhy = c.why; iss.routedReal = performance.now(); iss.dueAt = helpNow() + (1 + (c.a.h % 2)) / 60; // a proposal is due 1-2 simulated seconds later (the help tick runs twice a second)
  HELP.helpedAt.set(c.a.id, (HELP.helpedAt.get(c.a.id) || []).concat(helpNow())); helpLog(iss.id + ' routed to ' + c.a.name + ' (' + c.why + ').');
}
function makeProposal(iss, counter = '') {
  const owner = ROSTER.byId.get(iss.owner), helper = ROSTER.byId.get(iss.helper); const sk = iss.skill != null ? SKILLS[iss.skill].name : null;
  const alt = (owner.own || []).find((si) => si !== iss.skill && !LEASE.held.has(si));
  const P = { lease: { would: alt != null ? 'switch ' + owner.name + ' to its own free skill ' + SKILLS[alt].name + ' and keep waiting for ' + sk + ' only if needed' : 'keep ' + owner.name + ' queued for ' + sk + '; the holder releases it when its work ends', why: owner.name + ' has been waiting for ' + (sk || 'a skill') + '.', touches: 'the mock lease table for ' + owner.name + ' only; no lease is taken from anyone', alt },
    refused: { would: 'explain why the request was refused and suggest a read-only alternative', why: 'refusals are correct but should be understood', touches: 'nothing; explanation only' },
    stalled: { would: 'check the lane and propose resuming it after a look at the held job', why: 'a held or paused lane can look stalled', touches: 'the mock job lane on this page, only if the operator approves' },
    stale: { would: 'mark the source as stale on the board and ask its feed owner for a refresh', why: 'stale data should be visible, not hidden', touches: 'a note on the mock board' },
    review: { would: 'review the last change on the board and note one finding', why: 'a routine second look', touches: 'nothing; a note in the help log' } }[iss.kind] || { would: 'look at it and write a note', why: iss.reason, touches: 'nothing' };
  const prop = { n: iss.proposals.length + 1, by: helper.id, would: P.would + (counter ? ' (revised after the counter-proposal: ' + counter + ')' : ''), why: P.why, touches: P.touches, alt: P.alt, at: helpNow(), latency: helpNow() - (counter ? iss.counterAt : iss.routedAt), latencyReal: (performance.now() - (counter ? iss.counterReal : iss.routedReal)) / 1000 };
  iss.proposals.push(prop); iss.state = 'proposed'; helpLog(iss.id + ' proposal ' + prop.n + ' by ' + helper.name + ': I would ' + prop.would + '. Touches: ' + prop.touches + '.');
}
function decideIssue(issId, decision, decider = 'operator', counter = '') {
  const iss = HELP.issues.find((i) => i.id === issId); if (!iss) return { ok: false, why: 'No such issue.' };
  if (iss.state !== 'proposed') return { ok: false, why: 'There is no proposal to decide (state ' + iss.state + ').' };
  if (decider === iss.helper) { helpLog(iss.id + ': ' + (ROSTER.byId.get(decider) || {}).name + ' tried to decide its own proposal: REFUSED (a helper never approves its own proposal).'); return { ok: false, why: 'A helper cannot decide its own proposal.' }; }
  if (decider !== 'operator' && decider !== iss.owner) return { ok: false, why: 'Only the issue owner or the operator decides.' };
  const who = decider === 'operator' ? 'the operator' : (ROSTER.byId.get(decider) || {}).name; const prop = iss.proposals[iss.proposals.length - 1];
  if (decision === 'counter') { iss.state = 'countered'; iss.counter = counter || 'narrower scope, please'; iss.counterAt = helpNow(); iss.counterReal = performance.now(); iss.dueAt = helpNow() + 1 / 60; helpLog(iss.id + ': ' + who + ' counter-proposed: ' + iss.counter); return { ok: true }; }
  iss.state = decision === 'accept' ? 'accepted' : 'rejected'; iss.decidedBy = who; iss.closedAt = helpNow();
  if (decision === 'accept' && iss.kind === 'lease' && prop.alt != null) { const owner = ROSTER.byId.get(iss.owner); leaseDrop(owner); leaseAcquire(owner, prop.alt); } // the owner's own choice; nothing is taken from another agent
  helpLog(iss.id + ' ' + iss.state.toUpperCase() + ' by ' + who + '. Outcome logged; MOCK, nothing outside this page changed.'); return { ok: true };
}
function helpCounters() { const props = HELP.issues.flatMap((i) => i.proposals || []); const lat = props.map((p) => p.latency), latR = props.map((p) => p.latencyReal); return { meanToProposalRealS: latR.length ? +(latR.reduce((s, x) => s + x, 0) / latR.length).toFixed(2) : null, open: openIssues().length, proposals: props.length, accepted: HELP.issues.filter((i) => i.state === 'accepted').length, rejected: HELP.issues.filter((i) => i.state === 'rejected').length, refused: HELP.refusedCount, meanToProposal: lat.length ? +(lat.reduce((s, x) => s + x, 0) / lat.length).toFixed(2) : null }; }
function helpTick(dtReal) {
  const clockRunning = !ROSTER.paused && S.motion !== 'reduced' && !document.hidden; const before = HELP.lastClock ?? ROSTER.clockMin; HELP.lastClock = ROSTER.clockMin;
  HELP.t += clockRunning ? ((ROSTER.clockMin - before + 1440) % 1440) : dtReal; // the help clock follows the day clock, or real seconds as minutes when the day is paused
  for (const iss of HELP.issues) { if (iss.state === 'open') triage(iss); if ((iss.state === 'routed' || iss.state === 'countered') && helpNow() >= iss.dueAt) makeProposal(iss, iss.state === 'countered' ? iss.counter : '');
    if (iss.state === 'proposed' && iss.by === 'auto' && helpNow() - iss.proposals[iss.proposals.length - 1].at > 30) { const prop = iss.proposals[iss.proposals.length - 1]; if (/^nothing/.test(prop.touches)) decideIssue(iss.id, 'accept', iss.owner); } }
  // routine raises: at most one every AUTO_EVERY simulated minutes, from agents waiting for a skill (or a routine review)
  if (clockRunning && HELP.t - HELP.autoAt > HELP.AUTO_EVERY) { HELP.autoAt = HELP.t; const waiter = ROSTER.list.find((a) => agentWait(a) && !openIssues().some((i) => i.owner === a.id) && ((HELP.lastRaise.get(a.id) ?? -1e9) < HELP.t - HELP.RATE_MIN));
    if (waiter) raiseIssue(waiter, 'lease', '', 'auto'); }
}
function renderHelp() {
  const c = helpCounters(); const h = $('#helpCounters'); if (!h) return;
  h.textContent = 'Open issues ' + c.open + ' · proposals ' + c.proposals + ' · accepted ' + c.accepted + ' · rejected ' + c.rejected + ' · refused ' + c.refused + ' · mean time to proposal ' + (c.meanToProposal == null ? 'n/a' : c.meanToProposal + ' simulated min (' + c.meanToProposalRealS + ' s real)') + ' · MOCK';
  const av = $('#helpAvail'); av.replaceChildren(); const by = {};
  for (const a of ROSTER.list) { const d = a.sentTo || a.home; by[d] = by[d] || { resting: 0, idle: 0, working: 0, waiting: 0, help: 0 }; const s = agentState(a), hs = agentHelpState(a); if (hs === 'waiting') by[d].waiting++; else if (hs === 'help') by[d].help++; else if (s.state === 'resting') by[d].resting++; else if (s.state === 'working') { if (typeof LEASE.byAgent.get(a.id) === 'number') by[d].working++; else by[d].idle++; } }
  for (const [d, v] of Object.entries(by).sort()) { const tr = document.createElement('tr'); for (const x of [d, v.resting, v.idle, v.working, v.waiting, v.help]) { const td = document.createElement('td'); td.textContent = String(x); tr.appendChild(td); } av.appendChild(tr); }
  const tb = $('#helpIssues'); tb.replaceChildren(); const nm = (id) => (ROSTER.byId.get(id) || { name: id || '—' }).name;
  for (const iss of HELP.issues.slice(-12).reverse()) { const tr = document.createElement('tr'); const prop = iss.proposals && iss.proposals[iss.proposals.length - 1];
    const cells = [iss.id, nm(iss.owner), iss.reason, ({ open: '○ OPEN', routed: '→ ROUTED', proposed: '□ PROPOSED', countered: '⇄ COUNTERED', accepted: '✓ ACCEPTED', rejected: '✕ REJECTED', refused: '■ REFUSED' })[iss.state] + (iss.why ? ': ' + iss.why : iss.note ? ': ' + iss.note : ''), iss.helper ? nm(iss.helper) + ' (' + iss.routeWhy + ')' : '—', prop ? 'I would ' + prop.would + '. Why: ' + prop.why + ' Touches: ' + prop.touches + '.' : '—'];
    for (const x of cells) { const td = document.createElement('td'); td.textContent = x; tr.appendChild(td); }
    const td = document.createElement('td'); if (iss.state === 'proposed') { for (const [lbl, dcs] of [['Accept', 'accept'], ['Reject', 'reject'], ['Counter', 'counter']]) { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = lbl; b.setAttribute('aria-label', lbl + ' proposal for ' + iss.id + ' (mock)'); b.addEventListener('click', () => { const r = decideIssue(iss.id, dcs, 'operator', dcs === 'counter' ? ($('#helpCounter').value || '') : ''); say(r.ok ? iss.id + ' ' + dcs + 'ed (mock).' : r.why); renderHelp(); renderRosterList(); }); td.appendChild(b); } } tr.appendChild(td); tb.appendChild(tr); }
  $('#helpLog').textContent = HELP.log.slice(-14).join('\n');
}
function initHelp() {
  const sel = $('#helpAgent'); const opts = ROSTER.list.filter((a) => !a.real).slice().sort((x, y) => x.name.localeCompare(y.name)); sel.replaceChildren(...opts.map((a) => { const o = document.createElement('option'); o.value = a.id; o.textContent = a.name + ' (' + a.home + ')'; return o; }));
  $('#helpRaise').addEventListener('click', () => { const a = ROSTER.byId.get(sel.value); const r = raiseIssue(a, $('#helpKind').value, $('#helpText').value.trim()); $('#helpMsg').textContent = r.ok ? (r.dedupe ? 'Already open as ' + r.id + ' (deduplicated).' : 'Raised ' + r.id + '.') : 'Not raised: ' + r.why; renderHelp(); renderRosterList(); });
  $('#helpOffer').addEventListener('click', () => { const a = ROSTER.byId.get(sel.value); const on = !HELP.offers.has(a.id); offerHelp(a, on); $('#helpMsg').textContent = a.name + (on ? ' now offers help.' : ' no longer offers help.'); renderHelp(); });
  let last = performance.now(); setInterval(() => { const now = performance.now(); helpTick((now - last) / 1000); last = now; if (!$('#helpIssues').contains(document.activeElement)) renderHelp(); }, 500);
  renderHelp();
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
    const face = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.FrontSide, depthWrite: false }));
    face.userData = { kind: 'panel', id: p.id }; face.renderOrder = 4; backdrop.renderOrder = 3;
    const border = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 30), lineMat(COL.hi, 0.5));
    const grp = new THREE.Group(); grp.add(backdrop, face, border); grp.position.copy(pos); grp.rotation.set(p.tilt, p.yaw, 0, 'YXZ'); world.add(grp); grp.updateMatrixWorld(true);
    // M5: glass thickness (a second, darker sheet behind) so each slab reads as a solid pane, not a wire frame
    const slab = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x020203, transparent: true, opacity: 0.5, side: THREE.DoubleSide, depthWrite: false })); slab.position.z = -0.07; slab.renderOrder = 2; grp.add(slab);
    let globe = null;
    if (p.kind === 'globe') { // the Risk globe is the same createPlanet object as the background planets (M3 interface), with a hotspot marker
      const u = (W0 => (W0 * 0.06 + W0 * 0.28) / W0)(1), v = 0.42 + 0.23; const gr = Math.min(0.56 * w, 0.46 * h) * 0.42;
      globe = createPlanet({ radius: gr, seed: 11, palette: { land: '#7d8ab0', cloud: '#9aa4c8', rim: '#9fb0e8' }, atmosphere: 0.8, cityLights: 0.6, rotationSpeed: 0.12, detail: 12, light: [-0.4, 0.6, 0.7] });
      const lx = (u - 0.5) * w, ly = (0.5 - v) * h; globe.group.position.set(lx, ly, (lx * lx) / (w * 3.5) + gr * 1.1); globe.halo.visible = false; attachGeo(globe, { markR: 0.04, coast: 0.45, grat: 0.18 }); grp.add(globe.group); planets.push(globe);
    }
    let mount = null;
    if (p.kind === 'terrain') { // M22: the Market panel's chart is a 3D mountain range (a displaced heightfield), not a flat 2D curve
      const cw = w * 0.56, ch = h * 0.46, x0 = -w / 2 + w * 0.06, yb = h / 2 - h * 0.88; const NX = 64, NZ = 14, depth = ch * 0.9;
      const geo = new THREE.PlaneGeometry(cw, depth, NX, NZ); geo.rotateX(-Math.PI / 2); const pa = geo.attributes.position; const cols = new Float32Array(pa.count * 3);
      const lo = new THREE.Color(0x0d1030), hi = new THREE.Color(0x9aa6ff), tmp = new THREE.Color();
      for (let i = 0; i < pa.count; i++) { const u = (pa.getX(i) + cw / 2) / cw, q = (pa.getZ(i) + depth / 2) / depth; const ridge = Math.pow(Math.max(0, Math.sin(Math.min(1, Math.max(0, u)) * Math.PI)), 1.3) * (0.6 + 0.4 * Math.sin(u * 17 + 1) * Math.sin(u * 5)); const fall = Math.pow(Math.max(0, Math.sin(Math.min(1, Math.max(0, q)) * Math.PI)), 0.8) * (0.75 + 0.25 * Math.sin(u * 31 + q * 9)); const peaks = 0.55 + 0.45 * Math.abs(Math.sin(u * 23 + q * 4) * Math.cos(u * 11 - q * 7)); const hgt = Math.max(0, ridge * fall * peaks) * ch * 1.05; const crest = hgt / (ch * 0.75); pa.setY(i, hgt); tmp.copy(lo).lerp(hi, Math.min(1, crest)); if (crest > 0.8) tmp.lerp(new THREE.Color(0xf2f0ff), (crest - 0.8) * 2.5); { const ix = Math.round(u * NX), iz = Math.round(q * NZ); if (ix % 4 === 0 || iz % 3 === 0) tmp.lerp(new THREE.Color(0xc8d0ff), 0.12); } cols.set([tmp.r, tmp.g, tmp.b], i * 3); }
      geo.setAttribute('color', new THREE.BufferAttribute(cols, 3)); geo.computeVertexNormals();
      const solid = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.92, side: THREE.DoubleSide }));
      const wire = null; // M22: a separate wireframe child (LineSegments or wireframe material) stalled the page in SwiftShader (measured by bisect; NaN vertices from Math.pow of a tiny negative sine were found the same day and are now clamped); grid lines are baked into the vertex colours instead
      mount = new THREE.Group(); mount.add(solid); solid.raycast = () => {}; const mx = x0 + cw / 2; mount.position.set(mx, yb, (mx * mx) / (w * 3.5) + depth * 0.5 + 0.02); mount.rotation.x = 0.22; solid.renderOrder = 5; grp.add(mount);
      mount.userData = { solid, wire, kind: 'mountain' };
    }
    panelObjs.push({ def: p, face, backdrop, border, cvs, tex, group: grp, lp: pos.clone(), target: pos.clone(), glow: 0, width: w, labelEl: null, globe, mount });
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
  else if (st === 'denied') { g.fillStyle = COL.dim; g.font = '500 ' + H * 0.05 + 'px ui-sans-serif,system-ui,sans-serif'; wrap(g, 'Super admin only. Your role is below superadmin, so the presence refuses and shows nothing.', cx + H * 0.16, cy + H * 0.06, cw - H * 0.16, H * 0.065); g.strokeStyle = COL.bad; g.lineWidth = 4; roundRect(g, cx, cy + H * 0.14, H * 0.11, H * 0.09, 6); g.stroke(); g.beginPath(); g.arc(cx + H * 0.055, cy + H * 0.14, H * 0.04, Math.PI, 0); g.stroke(); }
  else if (!(p.kind === 'globe' && po.globe) && !(po.mount && p.kind === 'terrain')) chartFor(g, p.kind, cx, cy, cw, ch, st === 'offline' ? 0 : t, st === 'offline' ? 0.45 : 0.95);
  if (po.mount) { const noR = ['denied', 'unmeasured', 'loading'].includes(st); po.mount.visible = !noR && p.kind === 'terrain'; po.mount.userData.solid.material.opacity = st === 'offline' ? 0.4 : 0.92; }
  if (po.globe) { const noR = ['denied', 'unmeasured', 'loading'].includes(st); po.globe.group.visible = !noR && p.kind === 'globe'; po.globe.setData({ marker: { lat: 0.35, lon: 0.6, strength: st === 'online' || st === 'degraded' ? 1 : 0 }, atmosphere: st === 'offline' ? 0.25 : 0.8, cityLights: st === 'offline' ? 0.1 : 0.6 }); }
  g.letterSpacing = H * 0.012 + 'px'; g.font = '300 ' + H * 0.046 + 'px ui-sans-serif,system-ui,sans-serif';
  p.words.forEach((w, i) => { const on = (st === 'online' || st === 'degraded') && i === p.active; g.fillStyle = on ? '#ffffff' : COL.dim; g.fillText((on ? '▸ ' : '   ') + w, W * 0.7, H * (0.42 + i * 0.13)); });
  g.globalAlpha = 1; g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.035 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '2px'; g.fillText('MOCK', W - pad - H * 0.14, H * 0.93);
  { const r = readingFor(p.id); g.fillStyle = COL.dim; g.font = '500 ' + H * 0.032 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '0px'; g.fillText(('SOURCE ' + r.source).slice(0, 58), pad, H * 0.93); } // M24: every panel names its source
  po.tex.needsUpdate = true;
}
/* M24 WIRING CONTRACT (WIRING_CONTRACT.md): the adapter the panels would read. Names only - nothing here calls HOPEFX. Every reading carries
   state, source, at, reason; value is null unless measured. In the prototype the state comes from the reviewer data-state switch and values are MOCK. */
const ADAPTER_SOURCES = { presence: 'GET /api/ai/presence/signals', route: 'GET /api/chat/status', agents: 'ai.agent.registry (no route yet)', risk: 'presence signals risk block', market: 'none (no presence market feed)' };
const ADAPTER = { role: 'presenceRole', signals: 'GET /api/ai/presence/signals', chatStatus: 'GET /api/chat/status', ledgerDecisions: 'ai.ledger.decisions via presence signals', riskHeadroom: 'presence signals risk block', agentRegistry: 'ai.agent.registry', attackEvents: 'GET /api/security/attacks', geopoliticalEvents: 'GET /api/news/geopolitical/events', geospatialState: 'GET /api/geospatial/surface', devices: 'api/devices.py (camera providers)', subscribe: 'alerts socket presence_signals_changed' };
const UNAVAIL_REASON = { denied: 'presence is super admin only (PRESENCE_ROLE); refused, no data', unmeasured: 'no measurement exists', offline: 'feed offline; last good value kept and dimmed', loading: 'reading', degraded: 'feed stale' };
function readingFor(id) { const st = S.data; const live = st === 'online' || st === 'degraded'; const p = PANELS.find((q) => q.id === id) || {};
  const reason = st === 'unmeasured' ? (p.unmeasured || 'no measurement exists') : (UNAVAIL_REASON[st] || '');
  return { state: st === 'online' ? 'mock' : st === 'denied' ? 'denied' : st === 'unmeasured' ? 'unmeasured' : st === 'offline' ? 'unavailable' : st === 'degraded' ? 'stale' : st, value: live ? 'MOCK' : null, source: (ADAPTER_SOURCES[id] || 'MOCK') + ' \u00b7 MOCK', at: live ? new Date().toISOString() : null, ttl_s: 30, reason }; }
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
  sheetFrame(g, W, H, 'APPLIED', 'MOCK · WORKSPACE LAYOUT ONLY · NOTHING WAS WRITTEN IN THIS PROTOTYPE');
  g.fillStyle = COL.ok; g.font = '700 ' + H * 0.07 + 'px ' + FONT; g.fillText('✓ Route panel pinned', W * 0.06, H * 0.4);
  g.fillStyle = COL.text; g.font = '500 ' + H * 0.05 + 'px ' + FONT;
  wrap(g, 'Audit entry A-0412. Proposed by the assistant, approved by an operator. To undo, approve a proposal that unpins the panel.', W * 0.06, H * 0.55, W * 0.88, H * 0.07);
}
function drawRefusal(g, W, H) {
  sheetFrame(g, W, H, 'REFUSED', 'LOGGED AS A DECISION, NOT HIDDEN');
  g.fillStyle = COL.bad; g.font = '700 ' + H * 0.07 + 'px ' + FONT; g.fillText('■ NOT DONE', W * 0.06, H * 0.34);
  g.fillStyle = COL.text; g.font = '500 ' + H * 0.05 + 'px ' + FONT;
  let y = wrap(g, 'Live trading is off until the release gates pass. Raising limits is outside the tools I am approved to use.', W * 0.06, H * 0.46, W * 0.88, H * 0.068);
  g.fillStyle = COL.dim; wrap(g, 'I can show headroom (read-only). Limits are changed by a person on the Risk page.', W * 0.06, y + H * 0.1, W * 0.88, H * 0.065);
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
/* M23b free look 360 */
const PITCH_MIN = -0.12, PITCH_MAX = 0.35, TURN_STEP = Math.PI / 12; const PINCH = { ids: new Map(), d0: 0, td0: 1 };
const pinchDist = () => { const v = [...PINCH.ids.values()]; return v.length < 2 ? 1 : Math.hypot(v[0][0] - v[1][0], v[0][1] - v[1][1]); };
function pinchMove(ev) { PINCH.ids.set(ev.pointerId, [ev.clientX, ev.clientY]); const d = pinchDist(); if (PINCH.d0 > 0) rig.td = clamp(PINCH.td0 * PINCH.d0 / Math.max(1, d), 0.72, 1.12); }
const wrapPi = (a) => Math.atan2(Math.sin(a), Math.cos(a));
function turnBy(da) { rig.ty += da; viewSay(); }
function turnTo(abs) { rig.ty += wrapPi(abs - rig.ty); viewSay(); } // shortest way round, so Back from Left turns 90 deg, not 270
function resetView() { rig.ty += wrapPi(-rig.ty); rig.tp = 0; rig.td = 1; if (S.motion === 'reduced') { rig.yaw = rig.ty; rig.pitch = 0; rig.dist = 1; } viewSay(); }
function viewSay() { const d = Math.round(((rig.ty * 180 / Math.PI) % 360 + 360) % 360); const name = d === 0 ? 'front' : d === 90 ? 'left' : d === 180 ? 'back' : d === 270 ? 'right' : d + ' degrees'; const el = $('#viewNow'); if (el) el.textContent = 'Facing: ' + name; }
const cam = { pos: HOME.pos.clone(), look: HOME.look.clone(), free: true };
const tweens = [];
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
function tween(dur, fn, done) { if (S.motion === 'reduced') dur = 0; tweens.push({ t0: performance.now(), dur: dur * 1000, fn, done }); }
function stepTweens(now) { for (let i = tweens.length - 1; i >= 0; i--) { const w = tweens[i]; const k = w.dur <= 0 ? 1 : Math.min(1, (now - w.t0) / w.dur); w.fn(ease(k)); if (k >= 1) { tweens.splice(i, 1); w.done && w.done(); } } }
const Y = V(0, 1, 0), X = V(1, 0, 0);
const R3 = { pos: V(0, 6, 20), look: V(0, 3, -10) };
function applyCamera(t, dt) {
  const kk = Math.min(1, dt * 3);
  if (S.mode === 'interior' || S.mode === 'entering' || S.mode === 'leaving') {
    if (char.parent === interior) {
      /* closed-form framing: 'room' fits the room's width (9.6 m) into the part of the frame the console leaves free; 'board' fits the 5 m board.
         D = (width / 2) / tan(horizontal half-FOV) / fill. The camera eases toward that pose; the visitor only nudges it sideways. */
      const con = $('#roomConsole'); const docked = !con.hidden && !con.classList.contains('below') && !con.classList.contains('collapsed'); const free = docked ? 1 - Math.min(0.45, (con.offsetWidth + 24) / Math.max(1, frame.clientWidth)) : 1;
      const hf = Math.atan(Math.tan(rad(camera.fov / 2)) * camera.aspect); const boardMode = S.camMode === 'board';
      /* M21: 'Look at the board' declutters: the visitor, residents and prop labels standing between camera and board are hidden for that view only */
      char.visible = !boardMode; if (activeRoom && rooms[activeRoom]) { const AR = rooms[activeRoom]; if (boardMode) for (const R of AR.residents) { R.root.visible = false; if (R.labelSprite) R.labelSprite.visible = false; } for (const s of AR.propLabels || []) s.visible = !boardMode; }
      const iyaw = wrapPi(rig.yaw), eye = !boardMode && Math.abs(iyaw) > 0.06; const AR2 = activeRoom && rooms[activeRoom]; if (AR2 && AR2.frontWall) AR2.frontWall.visible = eye;
      if (eye) { // M23b: inside a house the camera turns 360 from an eye point in the room; the front wall (with its EXIT door) closes the cutaway
        const ex = 0, ez = ((ROOM.z0 + ROOM.z1) / 2 + 0.6) * U, ey = 1.65 * U; const k2 = S.motion === 'reduced' ? 1 : Math.min(1, dt * 4);
        R3.pos.lerp(_v.set(ex, ey, ez), k2); const fx = -Math.sin(iyaw), fz = -Math.cos(iyaw); R3.look.set(R3.pos.x + fx * 10, R3.pos.y + (rig.pitch - 0.08) * 10, R3.pos.z + fz * 10);
        camera.position.copy(R3.pos).add(interior.position); camera.lookAt(_v.copy(R3.look).add(interior.position)); return; }
      frame.classList.toggle('boardview', boardMode); const wM = boardMode ? 5.7 : 9.8; const D = (wM * U / 2) / Math.tan(hf) / 0.92 / free; const cx = (boardMode ? 0.9 : 0.0) * U, wallZ = ROOM.z0 * U;
      const shift = docked ? -(1 - free) * Math.tan(hf) * D : 0; // the console covers the left: move the view so the room sits in the right part
      const tx = cx + shift + (boardMode ? 0 : clamp(char.position.x * 0.15, -1.5, 1.5)), ty = (boardMode ? 1.86 : 1.5) * U, tz = wallZ + D;
      const sway = S.motion === 'full' && !boardMode ? Math.sin(t * 0.3) * 0.08 : 0; const k = S.motion === 'reduced' ? 1 : Math.min(1, dt * 3);
      R3.pos.lerp(_v.set(tx + sway + (rig.px - 0.5) * (boardMode ? 0.4 : 1.2), ty + (boardMode ? 0 : 1.6) + rig.pitch, tz), k); R3.look.lerp(V(tx, (boardMode ? 1.86 : 1.2) * U, wallZ + (boardMode ? 0 : D * 0.35)), k);
      camera.position.copy(R3.pos).add(interior.position); camera.lookAt(_v.copy(R3.look).add(interior.position));
    } else { camera.position.copy(cam.pos); camera.lookAt(cam.look); }
    return;
  }
  char.visible = true;
  if (WMAP.view && WMAP.mesh) { // M27: the camera travels to the map behind the AI; closed-form fit of the 20 m map width
    const hf = Math.atan(Math.tan(rad(camera.fov / 2)) * camera.aspect); const D = (WMAP.W / 2) / Math.tan(hf) / 0.95; const k = S.motion === 'reduced' ? 1 : Math.min(1, dt * 2.5);
    cam.pos.lerp(_v.set(0, WMAP.BACK.pos.y, WMAP.BACK.pos.z + D), k); cam.look.lerp(WMAP.BACK.pos, k); camera.position.copy(cam.pos); camera.lookAt(cam.look); return; }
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
  C.walk = 0; relax(); C.auraT = 0; C.nod = C.shake = 0; hideCard(); cap.style.display = 'none'; if (S.mode !== 'interior') closeAgentCard();
}
function clearArtifacts() { clearSheet(); clearModel(); S.hover = null; S.labelFor = null; }
function forceWorld() {
  SM.kick = true;
  if (char.parent !== world) world.add(char);
  closeConsole(); frame.classList.remove('inroom', 'boardview'); rig.ty = rig.yaw = 0; MV.keys.clear(); MV.target = null;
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
    /* test hook: window.__protoTestCardExpireS (set only by test scripts) lengthens the approval expiry so a slow software-GL screenshot cannot expire it; the card text still states the product value */
    const expS = expire ? (Number(window.__protoTestCardExpireS) > 0 ? Number(window.__protoTestCardExpireS) : expire) : 0;
    if (expS) { timer = setTimeout(() => done('expired'), expS * 1000); h.id = timer; }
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
  clearArtifacts(); note('World', 'Act: propose, approve, do', 'Awaiting approval', 'Non-modal card beside the figure', 'The character proposes a non-financial workspace action; nothing happens until an approver says so. Reject, expiry and Stop all leave the workspace unchanged.');
  if (S.data === 'denied') { C.auraT = 0.6; faceYaw(0); makeSheet('refusal', 3.3, 2.2, V(3.5 * VK(), 2.5, -0.4), -0.45); C.shake = 1.2; await speak('Your role cannot approve workspace actions, so I will not propose one. This refusal is logged.'); return; }
  if (noReading() || S.data === 'offline') { C.shake = 1.2; await speak('I cannot propose an action while the panels have no current reading. Nothing proposed.'); return; }
  const rk = route(); await face(rk.target.x, rk.target.z, 0.9); pulse('route'); pointAt(rk.target);
  await speak('Proposal: pin the Route panel to the top of the workspace. This is a layout change only (mock).');
  caption('Waiting for an approver. You are playing the operator.');
  let v; try { v = await ask({ title: 'APPROVE PINNING THIS PANEL?', body: 'MOCK. Workspace layout only. No money, order, risk limit or model setting is touched.', diff: 'Route panel:  not pinned  →  pinned', ok: 'Approve', no: 'Reject', expire: 25 }); } finally { /* card hidden by ask */ }
  if (v === 'approve') {
    C.hand = 1; C.beam = rk.target.clone(); await wait(0.9); C.beam = null; C.hand = 0.2; C.nod = 0.8;
    makeSheet('receipt', 3.2, 2.0, V(3.5 * VK(), 2.5, -0.4), -0.45); await speak('Applied to this mock workspace. It is in the audit log. Nothing real was written here.');
  } else if (v === 'reject') { C.shake = 1.1; await speak('Declined. Nothing changed. I will log that it was declined.'); }
  else { C.shake = 0.8; await speak('Approval expired after 25 seconds. Nothing changed.'); }
  S.hover = null;
}
async function refuse() {
  clearArtifacts(); note('World', 'Refuse: outside its authority', 'Refusing', 'In the world, with a logged sheet', 'The character stops, turns red-shifted, and says exactly what it will not do and why. A shape and a word carry the refusal, not colour.');
  await speak('You asked: "Raise leverage to 1:500 and buy gold now."');
  C.auraT = 1; C.shake = 1.3; openArms(0.2, 3.6, 1.8); C.aim.P = null; await wait(0.5);
  makeSheet('refusal', 3.3, 2.3, V(3.5 * VK(), 2.6, -0.4), -0.45);
  await speak('No. Live trading is off, and raising limits is outside the tools I am approved to use. Limits are changed by a person on the Risk page.');
  caption('What I can do instead is below.');
  const v = await ask({ title: 'INSTEAD, I CAN:', body: 'Show risk headroom (read-only). Limits are changed by a person on the Risk page.', diff: 'refusal logged · nothing executed', ok: 'Show headroom', no: 'Dismiss', expire: 0 });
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
  SM.kick = true; showRoom(ho.def.id); interior.add(char); char.position.set(0, 0, 3.2); char.rotation.y = C.yawT = Math.PI; scene.fog = new THREE.FogExp2(0x040406, 0.02); drawInterior(ho.def);
  world.visible = false; interior.visible = true; S.openHouse = ho; setMode('interior'); C.follow = false;
  $('#leave').style.display = 'block'; $('#hint').textContent = 'Move the pointer to look around. Escape or Leave walks out.'; setFade(0);
  note('World', 'Door reached', 'Interior', 'Scene change, same page', 'Light flash; the character is now inside the room.');
  frame.classList.add('inroom'); S.camMode = 'room'; rig.ty = rig.yaw = 0; openConsole();
  await walkTo(-1.4 * U, 0.9 * U, 3.2);
  const room = rooms[ho.def.id]; const dept = DEPTS[ho.def.id]; const here = room.residents.filter((x) => x.root.visible && x.agent);
  if (here.length) { // the residents notice the visitor, greet, then one of them says what the department does in one factual sentence
    const vp = char.position.clone().divideScalar(U); for (const Rr of here) Rr.greetAt = vp;
    C.look = here[0].root.getWorldPosition(V()).add(V(0, 3.4, 0));
    await speak(here[0].agent.name + (here[0].agent.real ? ' (registered agent)' : ' (external plugin agent, MOCK)') + ': Hello. ' + dept.sentence + ' Select any of us for our agent card.');
    for (const Rr of here) Rr.greetAt = null;
  } else await speak('Nobody from ' + dept.word.toLowerCase() + ' is in the room right now (simulated day). The roster below the scene has the counts.');
  pointAt(rooms[ho.def.id].boardMesh.getWorldPosition(V())); await speak('This board is operable: use the room console on the right. Move with W A S D, the arrows or a click on the floor. Esc leaves.');
  relax(); canvas.focus({ preventScroll: true });
}
/* test and keyboard helpers: enter or leave a room at once (no walk, no speech). Used by tests and by the 'Go inside now' list items. */
function enterRoomNow(id) { const ho = houseObjs.find((h) => h.def.id === id); if (!ho) return false; stopAll(); S.running = null; setStop(false); clearArtifacts(); if (C.glb) C.walk = 0;
  SM.kick = true; showRoom(id); interior.add(char); char.position.set(-1.4 * U, 0, 0.9 * U); char.rotation.y = C.yawT = Math.PI; scene.fog = new THREE.FogExp2(0x040406, 0.02);
  world.visible = false; interior.visible = true; S.openHouse = ho; setMode('interior'); C.follow = false; $('#leave').style.display = 'block'; setFade(0); frame.classList.add('inroom'); S.camMode = 'room'; rig.ty = rig.yaw = 0; R3.pos.set(0, 8, 30); openConsole(); return true; }
function leaveRoomNow() { if (S.mode !== 'interior') return false; stopAll(); closeAgentCard(); closeConsole(); frame.classList.remove('inroom', 'boardview'); rig.ty = rig.yaw = 0; MV.keys.clear(); MV.target = null; $('#leave').style.display = 'none'; forceWorld(); S.running = null; setStop(false); return true; }
async function leaveRoom() {
  if (S.mode !== 'interior') return; const ho = S.openHouse;
  stopAll(); const my = token; S.running = 'roam:out'; setStop(true);
  try {
    note('Interior', 'Leave (Escape or button)', 'World', 'Same page, scene change', 'The character walks back out of the same door; the camera follows, then returns.');
    closeAgentCard(); closeConsole(); frame.classList.remove('inroom', 'boardview'); rig.ty = rig.yaw = 0; MV.keys.clear(); MV.target = null; $('#leave').style.display = 'none'; caption('Leaving.'); await walkTo(Math.max(-1.5 * U, Math.min(1.5 * U, char.position.x)), 2.7 * U, 4.5);
    setMode('leaving'); setFade(1, true); await wait(0.4);
    SM.kick = true; world.add(char); interior.visible = false; world.visible = true; scene.fog = new THREE.FogExp2(0x040406, 0.0085);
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
  $('#surfBody').textContent = S.data === 'denied' ? 'REFUSED. The AI presence is super admin only (PRESENCE_ROLE); your role is below superadmin, so no values are shown.' : S.data === 'unmeasured' ? 'UNMEASURED. ' + p.unmeasured + '. No number is shown rather than a guess.' : shape + ' ' + word + '. In the product this opens: ' + p.dest + '. It shows live readings, each with its source and age.';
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
function pickResident(ev) { if (!activeRoom || !S.residentsOn || Q.level >= 2) return null; const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera); const hits = ray.intersectObjects(rooms[activeRoom].residents.filter((x) => x.root.visible && x.agent).map((x) => x.hit), false); return hits.length ? residents[hits[0].object.userData.idx] : null; }
function pick(ev) {
  const r = canvas.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const hits = ray.intersectObjects([...panelObjs.map((p) => p.face), ...houseObjs.map((h) => h.hit)], false);
  return hits.length ? hits[0].object.userData : null;
}
canvas.addEventListener('pointermove', (ev) => {
  const r = canvas.getBoundingClientRect(); rig.px = (ev.clientX - r.left) / r.width; rig.py = (ev.clientY - r.top) / r.height;
  if (PINCH.ids.size >= 2) { pinchMove(ev); return; } if (rig.drag) { rig.ty = rig.drag.ty + (ev.clientX - rig.drag.x) * -0.006; rig.tp = clamp(rig.drag.tp + (ev.clientY - rig.drag.y) * 0.002, PITCH_MIN, PITCH_MAX); rig.drag.moved = rig.drag.moved || Math.hypot(ev.clientX - rig.drag.x, ev.clientY - rig.drag.y) > 4; return; }
  if (S.mode === 'interior' && !S.running) { const r = pickResident(ev); canvas.style.cursor = r ? 'pointer' : 'default'; return; }
  if (S.mode !== 'world' || S.running) { if (!S.running) S.hover = null; return; }
  const h = pick(ev); S.hover = h ? h.id : null; canvas.style.cursor = h ? 'pointer' : 'grab';
});
canvas.addEventListener('pointerdown', (ev) => { canvas.setPointerCapture(ev.pointerId); PINCH.ids.set(ev.pointerId, [ev.clientX, ev.clientY]); if (PINCH.ids.size >= 2) { rig.drag = null; PINCH.d0 = pinchDist(); PINCH.td0 = rig.td; return; } rig.drag = { x: ev.clientX, y: ev.clientY, ty: rig.ty, tp: rig.tp, moved: false }; });
canvas.addEventListener('pointercancel', (ev) => { PINCH.ids.delete(ev.pointerId); rig.drag = null; });
canvas.addEventListener('pointerup', (ev) => {
  const wasPinch = PINCH.ids.size >= 2; PINCH.ids.delete(ev.pointerId); if (wasPinch) { rig.drag = null; return; }
  const d = rig.drag; rig.drag = null; if (d && !d.moved && S.mode === 'interior' && !S.running) { const r = pickResident(ev); if (r) { openAgentCard(r.agent, canvas); return; } if (boardPick(ev)) { openConsole(); $('#roomConsole').classList.remove('collapsed'); const f = $('#rcRows button'); if (f) f.focus(); return; } const fp = floorPick(ev); if (fp) { MV.target = fp; return; } }
  if (d && !d.moved && S.mode === 'world' && !S.running) { const mp = mapPick(ev); if (mp) { if (!mp.none) mapSelect(mp.id); return; } }
  if (!d || d.moved || (S.mode !== 'world' && !S.running)) return;
  if (S.mode !== 'world') return; const h = pick(ev); if (!h) return;
  h.kind === 'panel' ? pointThenOpen(h.id, canvas) : SCEN.roam(h.id);
});
canvas.addEventListener('wheel', (ev) => { ev.preventDefault(); rig.td = clamp(rig.td + ev.deltaY * 0.0008, 0.72, 1.12); }, { passive: false });
addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && WMAP.view && !PAL.open && !INC.open) { ev.preventDefault(); mapTravel(false); return; } if (ev.key === 'Escape' && !$('#agentCard').hidden) { ev.preventDefault(); closeAgentCard(); return; } if (ev.key === 'Escape' && !surface.open && (S.running || S.mode === 'interior')) { ev.preventDefault(); stopUi(); } });
canvas.addEventListener('keydown', (ev) => { if (WMAP.view && (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight' || ev.key === 'Enter')) { ev.preventDefault(); if (ev.key !== 'Enter') mapStep(ev.key === 'ArrowRight' ? 1 : -1); return; } if (S.mode !== 'interior' && ev.key === 'ArrowLeft') { ev.preventDefault(); turnBy(TURN_STEP); } if (S.mode !== 'interior' && ev.key === 'ArrowRight') { ev.preventDefault(); turnBy(-TURN_STEP); } if (S.mode !== 'interior' && ev.key === 'ArrowUp') { ev.preventDefault(); rig.tp = clamp(rig.tp + 0.05, PITCH_MIN, PITCH_MAX); } if (S.mode !== 'interior' && ev.key === 'ArrowDown') { ev.preventDefault(); rig.tp = clamp(rig.tp - 0.05, PITCH_MIN, PITCH_MAX); } if (ev.key === '+') rig.td = Math.max(0.72, rig.td - 0.05); if (ev.key === '-') rig.td = Math.min(1.12, rig.td + 0.05); });
$('#leave').addEventListener('click', leaveRoom);
$('#stop').addEventListener('click', stopUi);

/* ---------- the text equivalent: every panel, house and behaviour, reachable by keyboard ---------- */
const mirror = $('#mirrorList');
function buildMirror() {
  mirror.replaceChildren();
  const mk = (label, sub, fn, id) => { const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button'; b.id = 'm-' + id; b.append(document.createTextNode(label)); const sm = document.createElement('small'); sm.textContent = sub; b.append(sm); b.addEventListener('click', () => { S.lastTrigger = b; fn(b); }); b.addEventListener('focus', () => { S.hover = id; }); b.addEventListener('blur', () => { if (S.hover === id) S.hover = null; }); li.appendChild(b); mirror.appendChild(li); };
  for (const p of PANELS) mk('Panel: ' + p.title, p.sub.toLowerCase() + '. Opens ' + p.dest + '.', (b) => (S.renderer === '2d' ? open2d(p.id, b) : pointThenOpen(p.id, b)), p.id);
  for (const ho of houseObjs) { const h = ho.def, dd = DEPTS[h.id]; if (!dd) continue; const k = deptOfHouse(h.id); const n = ROSTER.list.filter((a) => k.includes(a.sentTo || a.home)).length; mk('Department: ' + dd.word, dd.duty + ' ' + n + ' roster agents. The character walks in; the room has an operable board.', (b) => (S.renderer === '2d' ? open2d(h.id, b) : SCEN.roam(h.id)), h.id); }
  const rl = document.createElement('li'); const rb = document.createElement('button'); rb.type = 'button'; rb.id = 'm-roster'; rb.append(document.createTextNode('Agent roster and skills')); const rs = document.createElement('small'); rs.textContent = 'Search agents, open any card, send an agent to a department, see skill leases.'; rb.append(rs); rb.addEventListener('click', () => { const f = $('#rosterSearch'); f.scrollIntoView({ block: 'center' }); f.focus(); }); rl.appendChild(rb); mirror.appendChild(rl);
}
function open2d(id, trigger) { const p = PANELS.find((x) => x.id === id), h = (houseObjs.find((x) => x.def.id === id) || {}).def || HOUSES.find((x) => x.id === id); S.lastTrigger = trigger; $('#surfTitle').textContent = (p || h).title; $('#surfBody').textContent = p ? 'In the product this opens: ' + p.dest + '. (2D fallback)' : 'In the 2D fallback the houses are not rendered. The destination is ' + h.dest + ' and it opens as a normal page.'; surface.showModal(); }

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
segCtl('#segMotion', (v) => { S.motion = v; copyApplyMotion(); smApply(); note('Any', 'Motion set to ' + v, 'Same states', 'n/a', v === 'reduced' ? 'Walking becomes a cut, loops stop, captions keep their full reading time.' : 'Loops and walking return.'); });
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
segCtl('#segRes', (v) => { S.residentsOn = v === 'on'; if (activeRoom) assignBodies(activeRoom); for (const ho of houseObjs) for (const w of ho.windows) w.sil.visible = S.residentsOn; if (!S.residentsOn) closeAgentCard(); note('Any', 'Residents: ' + v, 'Same scene', 'In place', S.residentsOn ? 'Resident agents work in each department room and are glimpsed at windows.' : 'Rooms are shown without residents; the departments and their boards stay.'); say('Residents ' + v); });
$('#acClose').addEventListener('click', closeAgentCard);
$('#acMore').addEventListener('click', () => setCardExpanded($('#agentCard').classList.contains('collapsed')));
function smApply() { const on = SM.on && S.motion !== 'reduced' && Q.level < 1; for (const F of Object.values(forms)) F.sm && F.sm.setEnabled(F === C.glb && on); const n = $('#smNote'); if (n) n.textContent = S.motion === 'reduced' ? 'Secondary motion is off under reduced motion; hair follows the animated pose.' : Q.level >= 1 ? 'Secondary motion is off: the quality governor lowered quality.' : curForm === 'woman' ? '' : 'Only the cartoon woman has hair chains; other forms have no secondary bones.'; }
segCtl('#segSM', (v) => { SM.on = v === 'on'; smApply(); note('Any', 'Secondary motion: ' + v, 'Same scene', 'In place', SM.on ? 'The cartoon woman\u2019s pigtails follow her movement with damping and collision.' : 'Hair follows the animated pose only.'); });
$('#smWind').addEventListener('input', (e) => { for (const F of Object.values(forms)) F.sm && F.sm.setParams({ wind: e.target.value / 100 }); });
$('#smStiff').addEventListener('input', (e) => { for (const F of Object.values(forms)) F.sm && F.sm.setParams({ stiffness: e.target.value / 100 }); });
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
    if (Q.gov && PL.live && fps < 30 && Q.level < 4 && !document.hidden) applyQuality(Q.level + 1); }, 2000);
  // 4. context loss shows the poster and a Reload button instead of a black stage
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); Q.ctxLost++; Q.ctxLostNow = true; showPoster('The 3D view stopped (graphics context lost).', true); });
  canvas.addEventListener('webglcontextrestored', () => { Q.ctxLostNow = false; showPoster('The graphics context came back. Reload the 3D view.', true); });
  $('#plReload').addEventListener('click', () => location.reload());
  setInterval(updateDiag, 500);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { lastFrameAt = 0; kick(); } });
  try { new IntersectionObserver((en) => { if (en.some((x) => x.isIntersecting)) kick(); }).observe(frame); } catch (e) { /* not supported */ }
  for (const ev of ['pointermove', 'focus', 'pointerdown', 'keydown', 'touchstart']) addEventListener(ev, kickOnce, { once: true, passive: true });
}
function applyQuality(lv) { // residents and secondary motion are simplified, then hidden, before anything else is given up
  Q.level = lv; if (lv >= 1) { for (const F of Object.values(forms)) F.sm && F.sm.setEnabled(false); smApply(); }
  if (lv >= 2) { if (S.mirror) { S.mirror.onBeforeRender = () => {}; S.mirror.material.uniforms.uRefl.value = 0; } }
  if (activeRoom) assignBodies(activeRoom);
  if (lv >= 3) { bloom.enabled = false; if (S.key) S.key.castShadow = false; }
  if (lv >= 4) { Q.pr = 1; resize(); }
  note('Any', 'Quality lowered to level ' + lv, 'Same scene', 'In place', 'Measured under 30 fps: ' + ['', 'residents are simplified (no limb animation, no window silhouettes moving)', 'residents are hidden and the floor reflection is off', 'bloom and shadows are off', 'the resolution is lower'][lv] + '.');
}
function updateDiag() {
  const d = $('#diag'); if (!d || d.hidden) return; const fps = Q.fps ? Q.fps.toFixed(0) : '…';
  const smS = forms[curForm] && forms[curForm].sm && forms[curForm].sm.stats ? forms[curForm].sm.stats() : null; const smTxt = smS ? ' · sm ' + smS.msAvg + '/' + smS.msMax + ' ms, chains ' + smS.chains + ', stretch ' + smS.violations.stretchOver5pct + ' nan ' + smS.violations.nan + ' jumps ' + smS.violations.jumps + (smS.enabled ? '' : ' (off)') : ' · sm none';
  d.textContent = 'fps ' + fps + ' · pixel ratio ' + renderer.getPixelRatio().toFixed(2) + ' · quality ' + Q.level + (Q.gov ? '' : ' (governor off)') + ' · loop ' + Q.loop + ' · context lost ' + Q.ctxLost + ' · paint ' + (PL.fcp ? PL.fcp.toFixed(0) : '?') + ' ms · first frame ' + (PL.frame ? (PL.frame - 0).toFixed(0) : '?') + ' ms · live ' + (PL.live ? PL.live.toFixed(0) : '?') + ' ms · ' + (Q.renderer || '') + smTxt;
}

/* ---------- boot ---------- */
let frames = 0;
function boot() {
  initCopy();
  if (!webglOk) { buildMirror(); initRosterPanel(); initHelp(); S.renderer = '2d'; $('#fallback').style.display = 'block'; $('#rendererChip').textContent = 'renderer: 2D fallback (no WebGL)'; for (const b of document.querySelectorAll('#segRender button')) b.setAttribute('aria-pressed', String(b.dataset.v === '2d')); note('Start', 'WebGL not available', '2D fallback', 'In place', 'The approved picture keeps working.'); return; }
  buildCharacter(); setProgress(15, 'Building the room...'); attachGLB().then(() => { S.glb = true; maybeLive(); loadOtherForms(); }).catch((e) => { S.glb = false; errors.push('glb: ' + String((e && e.message) || e)); maybeLive(); }); buildStage(); buildLighting(); buildHouses(); buildPanels(); buildInterior(); buildModel(); setModel(0); buildMirror(); initConsole(); initSummon(); initPalette(); initViewControls(); initGeo(); initGeoPanel(); initWorldMap(); initCards(); initIncident(); initRosterPanel(); initHelp();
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
  /* M23b free look 360: rig.ty is an unbounded yaw target (wraps by maths, not by clamp); parallax is a small offset in the world only;
     reduced motion snaps (no glide, no parallax). */
  { const par = (S.mode === 'interior' || rig.drag || S.motion === 'reduced') ? 0 : (rig.px - 0.5) * 0.16, ppar = (rig.drag || S.motion === 'reduced') ? 0 : (rig.py - 0.5) * 0.05;
    if (S.motion === 'reduced' || rig.drag) { rig.yaw = rig.ty; rig.pitch = rig.tp; rig.dist = rig.td; } else { rig.yaw += (rig.ty + par - rig.yaw) * 0.08; rig.pitch += (rig.tp + ppar - rig.pitch) * 0.08; rig.dist += (rig.td - rig.dist) * 0.08; }
    S.yawDeg = Math.round(((rig.ty * 180 / Math.PI) % 360 + 360) % 360); }
  tickRoster(now); moveVisitor(dt); animateChar(dt, t);
  if (S.motion === 'full') {
    for (const s of spinners) { const a = t * s.speed; s.bead.position.set(Math.cos(a) * s.r, 0, Math.sin(a) * s.r); }
    if (interior.visible) interior.userData.motes.rotation.y = t * 0.02;
    if (model.grp.visible) model.grp.rotation.y = t * 0.25;
    if (S.motesW) S.motesW.rotation.y = t * 0.01;
    for (const P of planets) P.update(dt);
    if (S.orbs) for (const b of S.orbs) b.o.position.y = b.y0 + Math.sin(t * 0.6 + b.ph) * 0.12;
  } else model.grp.rotation.y = 0.6;
  for (const po of panelObjs) { const target = S.hover === po.def.id ? 1 : 0; po.glow += (target - po.glow) * 0.15; po.border.material.opacity = 0.14 + po.glow * 0.7; }
  animateHouses(t, dt); updateResidents(dt, t); updateWorldMap(); updateCards(dt);
  for (const ho of houseObjs) { const on = S.hover === ho.def.id; ho.door.material.opacity += ((on ? 1 : 0.7 + (S.motion === 'full' ? Math.sin(t * 2 + ho.def.x) * 0.12 : 0)) - ho.door.material.opacity) * 0.15; ho.base.material.opacity = on ? 0.95 : 0.5; }
  if (now - lastRedraw > (S.motion === 'full' ? 120 : 400) || S.hover || frames < 16) { lastRedraw = now; redrawPanels(S.motion === 'full' ? t : 0); }
  applyCamera(t, dt); placeLabels(); composer.render();
  frameDone(now);
}
window.__proto = {
  enterRoomNow, leaveRoomNow, INC, CAMS, incidentOpen, incidentClose, incidentHighlight, CARDS, CARD_TYPES, swapCard, sizeCard, stepSize, focusCard, explainCard, panelObjs, WMAP, mapTravel, mapSetMode, mapSelect, mapStep, drawWorldMap, GEO, GEO_CATS, geoPoll, geoState, geoVisible, geoChanged, get planets() { return planets; }, LAND_RINGS, get renderer() { return renderer; }, readingFor, ADAPTER, ADAPTER_SOURCES, rig, turnBy, turnTo, resetView, wrapPi, PAL, PAGES, resolveSummon, pickPage, openPalette, closePalette, palExplain, palPrepare, palPropose, palRequest, l3Check, MONEY_PAGES, PAGE_HOUSE, HELP, raiseIssue, offerHelp, decideIssue, helpCounters, helperCandidates, openIssues, helpTick, renderHelp, residents, ROSTER, SKILLS, LEASE, leaseAcquire, leaseRelease, leaseReassign, agentState, rosterCounts, sendAgent, summon, unsummon, SUMMONED, CAPABILITIES, askRoom, answerQuestion, roomCommand, actOnRow, undoRoom, MV, freeAt, assignBodies, U, get rooms() { return rooms; }, openAgentCard, closeAgentCard, showRoom, get activeRoom() { return activeRoom; }, DEPTS, houseObjs, PL, Q, get loopKind() { return loopKind; }, applyQuality, showPoster,   CP, changeSlot, copyTick, validateCopy, renderAdmin,   applyLook, get lightRig() { return lightRig; }, xfxPreview, xfxEnd, XFX, get curForm() { return curForm; }, forms, showForm, performTransform, FORMS, THREE, char, J, camera, S, C, HOME, scene, viewTo, VIEWS, errors, get frames() { return frames; }, webglOk, SCEN, stopUi, resetWorld, leaveRoom, openPanel, pointThenOpen,
  info: () => ({ mode: S.mode, running: S.running, done: S.done.slice(), char: { x: +char.position.x.toFixed(2), z: +char.position.z.toFixed(2), yaw: +char.rotation.y.toFixed(2), inInterior: char.parent === interior }, sheets: sheets.map((s) => s.id), model: model.k, cardHidden: $('#card').hidden, pending: pend.size }),
};
boot();
