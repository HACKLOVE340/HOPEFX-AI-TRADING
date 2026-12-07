import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { Reflector } from 'three/addons/objects/Reflector.js';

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
  renderer: '3d', mode: 'world', hover: null, viewport: 'desktop', lastTrigger: null, openHouse: null, running: null, done: [],
};

const R = 7.0;
const rad = (d) => (d * Math.PI) / 180;
const PANELS = [
  { id: 'presence', title: 'PRESENCE', sub: 'REAL-TIME STATE', words: ['LISTEN', 'THINK', 'ROUTE', 'ACT'], active: 3, ndc: [-0.5, 0.545], fw: 0.176, fh: 0.156, d: 10.5, yaw: 0.36, tilt: 0, kind: 'spark', dest: 'AI Assist', unmeasured: 'No live signal reached the presence' },
  { id: 'route', title: 'MODEL ROUTE', sub: 'ORCHESTRATE INTELLIGENCE', words: ['FAST', 'BALANCED', 'DEEP', 'CUSTOM'], active: 1, ndc: [0.478, 0.56], fw: 0.19, fh: 0.19, d: 10.5, yaw: -0.36, tilt: 0, kind: 'curves', dest: 'AI Core, Model chain tab', unmeasured: 'No provider answered yet' },
  { id: 'agents', title: 'AGENTS', sub: 'DEPLOY & COORDINATE', words: ['SPECIALIZED', 'COLLABORATIVE', 'AUTONOMOUS', 'SCALABLE'], active: 0, ndc: [-0.504, -0.092], fw: 0.18, fh: 0.222, d: 9.5, yaw: 0.4, tilt: 0, kind: 'orbit', dest: 'AI Core, Control tab', unmeasured: 'The job pool is not observed' },
  { id: 'risk', title: 'RISK', sub: 'MONITOR & MITIGATE', words: ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'], active: 0, ndc: [0.51, -0.059], fw: 0.2, fh: 0.205, d: 9.5, yaw: -0.4, tilt: 0, kind: 'globe', dest: 'Risk Calculator', unmeasured: 'No headroom measured: account snapshot unavailable' },
  { id: 'market', title: 'MARKET', sub: 'SENSE & ACT', words: ['TRENDS', 'SIGNALS', 'OPPORTUNITIES', 'IMPACT'], active: 1, ndc: [-0.01, -0.45], fw: 0.296, fh: 0.15, d: 6.6, yaw: 0, tilt: -0.3, kind: 'terrain', dest: 'Research', unmeasured: 'No quote has arrived' },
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
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
} catch (e) { webglOk = false; errors.push('webgl: ' + e.message); }

const world = new THREE.Group();
const interior = new THREE.Group();
interior.visible = false;
interior.position.set(0, -300, 0);
const clock = new THREE.Clock();

function resize() {
  const w = frame.clientWidth, h = frame.clientHeight;
  if (!webglOk || !w || !h) return;
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  const baseFov = 46;
  camera.fov = camera.aspect < 1 ? Math.min(86, 2 * Math.atan(Math.tan(rad(baseFov / 2)) * 1.4 / camera.aspect) * 180 / Math.PI) : baseFov;
  camera.updateProjectionMatrix();
  composer.setSize(w, h);
  bloom.resolution.set(w / 2, h / 2);
}

if (webglOk) {
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x010208);
  scene.fog = new THREE.FogExp2(0x010208, 0.0085);
  scene.add(world, interior);
  camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.1, 400);
  composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  bloom = new UnrealBloomPass(new THREE.Vector2(512, 288), 0.24, 0.4, 0.62);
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
const figUniforms = { uTime: { value: 0 }, uA: { value: new THREE.Color(COL.hue) }, uB: { value: new THREE.Color(COL.hi) }, uAmp: { value: 1 } };
const legUniforms = { uTime: figUniforms.uTime, uA: figUniforms.uA, uB: figUniforms.uB, uAmp: { value: 0.22 } };
const legLines = [];
const C = {
  mover: null, walk: 0, walkAmt: 0, phase: 0, yawT: 0, follow: false,
  aim: { N: null, P: null }, look: null, nod: 0, shake: 0, hand: 0, aura: 0, beam: null,
};
const beams = [];
function buildCharacter() {
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: figUniforms,
    vertexShader: 'varying vec3 vN; varying vec3 vV; varying float vY; void main(){ vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; vY=(modelMatrix*vec4(position,1.)).y; gl_Position=projectionMatrix*mv; }',
    fragmentShader: 'uniform float uTime; uniform vec3 uA; uniform vec3 uB; uniform float uAmp; varying vec3 vN; varying vec3 vV; varying float vY; void main(){ float f=pow(1.-abs(dot(normalize(vN),normalize(vV))),2.0); float band=0.5+0.5*sin(vY*14.-uTime*1.6); float a=(f*1.15+0.12+0.12*band*f)*uAmp; vec3 c=mix(uA,uB,clamp(f*1.1+0.15*band,0.,1.)); gl_FragColor=vec4(c*a*1.5,a); }',
  });
  const legMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: legUniforms, vertexShader: mat.vertexShader, fragmentShader: mat.fragmentShader });
  const dark = new THREE.MeshBasicMaterial({ color: 0x0a0f2c }); // an inner shell so panels behind do not show through the body
  const part = (parent, geo, x, y, z, sx = 1, sy = 1, sz = 1) => {
    const d = new THREE.Mesh(geo, dark); d.position.set(x, y, z); d.scale.set(sx * 0.9, sy * 0.96, sz * 0.9);
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.scale.set(sx, sy, sz);
    parent.add(d, m); return m;
  };
  const legPart = (parent, geo, x, y, z, sx = 1, sy = 1, sz = 1) => { const m = new THREE.Mesh(geo, legMat); m.position.set(x, y, z); m.scale.set(sx, sy, sz); parent.add(m); return m; };
  const cap = (r, len) => new THREE.CapsuleGeometry(r, len, 6, 16);
  const joint = (parent, name, x, y, z) => { const g = new THREE.Group(); g.position.set(x, y, z); parent.add(g); J[name] = g; return g; };

  joint(char, 'hips', 0, 2.3, 0);
  part(J.hips, cap(0.3, 0.1), 0, 0, 0, 1.25, 1, 0.8);
  joint(J.hips, 'spine', 0, 0.3, 0);
  part(J.spine, cap(0.26, 0.3), 0, 0.2, 0, 1.1, 1, 0.78);
  joint(J.spine, 'chest', 0, 0.45, 0);
  part(J.chest, cap(0.36, 0.4), 0, 0.3, 0, 1.3, 1, 0.72);
  joint(J.chest, 'neck', 0, 0.75, 0);
  part(J.neck, cap(0.08, 0.1), 0, 0.08, 0);
  joint(J.neck, 'head', 0, 0.12, 0);
  part(J.head, new THREE.SphereGeometry(0.29, 28, 20), 0, 0.2, 0, 0.9, 1.15, 0.98);

  // arms: N is the character's right (world -x when facing the viewer), P its left
  for (const [side, sx] of [['N', -1], ['P', 1]]) {
    joint(J.chest, 'arm' + side, sx * 0.58, 0.55, 0);
    part(J['arm' + side], cap(0.1, 0.55), 0, -0.375, 0);
    joint(J['arm' + side], 'elb' + side, 0, -0.75, 0);
    part(J['elb' + side], cap(0.08, 0.55), 0, -0.355, 0);
    joint(J['elb' + side], 'hand' + side, 0, -0.74, 0);
    part(J['hand' + side], new THREE.SphereGeometry(0.1, 14, 10), 0, -0.07, 0, 1.5, 0.35, 1.25); J['hand' + side].rotation.x = -0.9;
    const g = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hi), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    g.scale.set(0.9, 0.9, 1); J['hand' + side].add(g); J['glow' + side] = g;
    // legs
    joint(J.hips, 'leg' + side, sx * 0.2, -0.05, 0);
    legPart(J['leg' + side], cap(0.16, 0.85), 0, -0.585, 0);
    joint(J['leg' + side], 'kne' + side, 0, -1.1, 0);
    legPart(J['kne' + side], cap(0.115, 0.8), 0, -0.515, 0);
    joint(J['kne' + side], 'foot' + side, 0, -1.0, 0);
    legPart(J['foot' + side], new THREE.SphereGeometry(0.13, 12, 8), 0, -0.08, 0.1, 0.9, 0.5, 1.9);
  }
  // thin flowing strands that ride on the same joints, so they bend with the rig
  const strand = (parent, cy, len, r, n, turns, op = 0.4, isLeg = false) => {
    for (let k = 0; k < n; k++) {
      const pts = []; const ph = (k / n) * Math.PI * 2;
      for (let i = 0; i <= 28; i++) { const t = i / 28; const rr = r * (0.55 + 0.45 * Math.sin(Math.PI * t)) * (1 + 0.15 * Math.sin(t * 7 + k)); const a = ph + t * Math.PI * 2 * turns; pts.push(V(Math.cos(a) * rr * 1.1, cy + (0.5 - t) * len, Math.sin(a) * rr * 0.75)); }
      const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 3 ? COL.hi : '#dfe6ff', op)); parent.add(ln); if (isLeg) legLines.push([ln, op]);
    }
  };
  strand(J.hips, -0.05, 0.7, 0.3, 6, 1.0); strand(J.spine, 0.2, 0.9, 0.27, 7, 1.2); strand(J.chest, 0.3, 1.2, 0.36, 10, 1.3, 0.5); strand(J.head, 0.24, 0.7, 0.24, 6, 1.1, 0.4);
  for (const s of ['N', 'P']) { strand(J['arm' + s], -0.375, 0.8, 0.1, 4, 1.4); strand(J['elb' + s], -0.355, 0.75, 0.075, 4, 1.4); strand(J['leg' + s], -0.585, 1.2, 0.16, 5, 1.2, 0.4, true); strand(J['kne' + s], -0.515, 1.05, 0.12, 4, 1.2, 0.4, true);
    for (let f = -2; f <= 2; f++) { const fl = new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, -0.04, 0), V(f * 0.05, -0.24 - Math.abs(f) * -0.02, 0.06)]), lineMat(COL.hi, 0.7)); J['hand' + s].add(fl); } }
  const colMat = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color(COL.hue) }, uK: { value: 1 } },
    vertexShader: 'varying float vH; void main(){ vH=(position.y+1.2)/2.4; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; uniform float uK; varying float vH; void main(){ float a=(0.1+0.55*pow(1.-vH,1.5))*uK; gl_FragColor=vec4(mix(uC,vec3(1.),0.35*(1.-vH))*a*1.6,a); }' });
  const column = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.75, 2.4, 40, 1, true), colMat); column.position.y = 1.2; char.add(column); char.userData.column = colMat;
  const wisps = new THREE.Group();
  for (let k = 0; k < 14; k++) { const pts = []; const ph = (k / 14) * Math.PI * 2; for (let i = 0; i <= 30; i++) { const t = i / 30; const rr = 0.18 + 0.5 * (1 - t) + 0.08 * Math.sin(t * 9 + k); pts.push(V(Math.cos(ph + t * 4) * rr, 0.05 + t * 2.15, Math.sin(ph + t * 4) * rr)); } wisps.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 2 ? COL.hi : '#dfe6ff', 0.28))); }
  char.add(wisps); char.userData.wisps = wisps;
  // heart core and glow
  const core = new THREE.Mesh(new THREE.SphereGeometry(0.14, 24, 16), new THREE.MeshBasicMaterial({ color: COL.hi }));
  core.position.set(0, 0.3, 0.2); J.chest.add(core);
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hue), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.9 }));
  glow.scale.set(1.5, 1.5, 1); glow.position.copy(core.position); J.chest.add(glow);
  char.userData.glow = glow;
  // flow lines wrapping the body
  const lines = new THREE.Group();
  for (let k = 0; k < 10; k++) {
    const pts = []; const phase = (k / 10) * Math.PI * 2; const turns = 1.4 + (k % 5) * 0.3;
    for (let i = 0; i <= 90; i++) {
      const t = i / 90; const y = 0.2 + t * 4.0;
      const body = 0.34 + 0.16 * Math.sin(t * Math.PI) + 0.1 * Math.sin(t * 9 + k);
      const a = phase + t * Math.PI * 2 * turns;
      pts.push(V(Math.cos(a) * body * 1.25, y, Math.sin(a) * body * 0.8));
    }
    lines.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k % 3 ? COL.hue : COL.hi, 0.11)));
  }
  char.add(lines); char.userData.lines = lines;
  // a backlit ring behind the head (vertical, facing the viewer; not a hat)
  const halo = new THREE.Mesh(new THREE.TorusGeometry(0.82, 0.014, 8, 120), addMat(COL.hi, 0.7)); halo.position.set(0, 4.3, -0.3); char.add(halo); char.userData.halo = halo;
  for (const [r, op] of [[1.1, 0.35], [1.45, 0.2]]) { const h2 = new THREE.Mesh(new THREE.TorusGeometry(r, 0.01, 8, 120), addMat(COL.hi, op)); h2.position.set(0, 4.3, -0.35); char.add(h2); }
  // two beams that can connect the hands to a target
  for (let i = 0; i < 2; i++) {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(), V(0, 1, 0)]), lineMat(COL.hi, 0.9)); l.visible = false; l.frustumCulled = false; world.add(l); beams.push(l);
  }
  world.add(char);
}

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
  // legs
  J.legN.rotation.x = Math.sin(ph) * 0.7 * w; J.legP.rotation.x = -Math.sin(ph) * 0.7 * w;
  J.kneN.rotation.x = Math.max(0, -Math.sin(ph)) * 1.0 * w; J.kneP.rotation.x = Math.max(0, Math.sin(ph)) * 1.0 * w;
  J.hips.position.y = 2.3 + Math.abs(Math.sin(ph)) * 0.07 * w;
  J.spine.rotation.y = Math.sin(ph) * 0.08 * w;
  // arms
  char.updateMatrixWorld(true);
  const k = Math.min(1, dt * 10);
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
  // legs appear only while walking; standing still the body is a column of light
  const lw = 0.2 + 0.8 * w; legUniforms.uAmp.value = lw; for (const [ln, op] of legLines) ln.material.opacity = op * lw * 1.3;
  char.userData.column.uniforms.uK.value = 1 - 0.85 * w; char.userData.wisps.visible = w < 0.5;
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
  // breathing and idle life
  if (S.motion === 'full') {
    J.chest.scale.setScalar(1 + Math.sin(t * 1.3) * 0.012); figUniforms.uTime.value = t;
    char.userData.lines.rotation.y = t * 0.15; char.userData.wisps.rotation.y = -t * 0.25; char.userData.halo.rotation.z = t * 0.3;
    const pulse = 0.85 + Math.sin(t * 2.0) * 0.12; char.userData.glow.material.opacity = pulse; char.userData.glow.scale.setScalar(1.5 + Math.sin(t * 2.0) * 0.1);
  }
}

/* ---------- stage: platform, rings, ceiling, planets, towers ---------- */
const spinners = [];
function buildStage() {
  const mirror = new Reflector(new THREE.CircleGeometry(15, 96), { textureWidth: 768, textureHeight: 432, color: 0x6272a8, clipBias: 0.003 });
  mirror.rotation.x = -Math.PI / 2; world.add(mirror);
  const gloss = new THREE.Mesh(new THREE.CircleGeometry(15, 96), new THREE.MeshBasicMaterial({ color: 0x02030a, transparent: true, opacity: 0.68, depthWrite: false })); gloss.rotation.x = -Math.PI / 2; gloss.position.y = 0.01; world.add(gloss);
  for (const [r, op, y, tube] of [[14.6, 0.1, 0.02, 0.02], [12.4, 0.14, 0.03, 0.022], [10.4, 0.2, 0.04, 0.022], [8.4, 0.28, 0.06, 0.025], [6.6, 0.26, 0.09, 0.022], [5.1, 0.2, 0.12, 0.025], [3.9, 0.2, 0.14, 0.018], [2.7, 0.55, 0.16, 0.03]]) world.add(ring(r, tube, y, r < 3 ? COL.hi : COL.hue, op, 1, 240));
  const pool = new THREE.Mesh(new THREE.PlaneGeometry(9, 9), new THREE.MeshBasicMaterial({ map: glowTexture('#ffffff', COL.hue, 256), transparent: true, opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false })); pool.rotation.x = -Math.PI / 2; pool.position.y = 0.05; world.add(pool);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(34, 64), new THREE.MeshBasicMaterial({ color: 0x03040a })); floor.rotation.x = -Math.PI / 2; floor.position.y = -0.3; world.add(floor);
  for (const [r, y, op, sz] of [[4.7, 3.0, 0.5, 0.2], [3.4, 1.55, 0.42, 0.17], [5.6, 4.4, 0.2, 0.16]]) {
    const g = new THREE.Group(); g.position.y = y; g.scale.z = sz;
    const t = new THREE.Mesh(new THREE.TorusGeometry(r, 0.014, 8, 240), addMat(COL.hi, op)); t.rotation.x = Math.PI / 2; g.add(t);
    const bead = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), new THREE.MeshBasicMaterial({ color: COL.hi })); g.add(bead);
    world.add(g); spinners.push({ bead, r, speed: 0.25 + r * 0.02, g });
  }
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 1.5, 6.4, 40, 1, true), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, uniforms: { uC: { value: new THREE.Color(COL.hue) } },
    vertexShader: 'varying float vH; void main(){ vH=(position.y+3.2)/6.4; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 uC; varying float vH; void main(){ float a=pow(1.-vH,1.6)*0.14; gl_FragColor=vec4(uC*a*2.,a); }',
  }));
  shaft.position.y = 3.2; world.add(shaft);
  for (const s of [-1, 1]) { const p = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.16, 5.5, 12), addMat(COL.hi, 0.12)); p.position.set(s * 9.4, 2.7, -2.4); world.add(p); }
  const ceil = new THREE.Mesh(new THREE.TorusGeometry(10, 0.5, 12, 160), new THREE.MeshBasicMaterial({ color: 0x090b1a })); ceil.rotation.x = Math.PI / 2; ceil.position.y = 7.9; world.add(ceil);
  const slits = new THREE.InstancedMesh(new THREE.BoxGeometry(0.9, 0.08, 0.2), new THREE.MeshBasicMaterial({ color: 0xdfe6ff }), 48);
  const mtx = new THREE.Matrix4();
  for (let i = 0; i < 48; i++) { const a = (i / 48) * Math.PI * 2; mtx.compose(V(Math.cos(a) * 10, 7.42, Math.sin(a) * 10), new THREE.Quaternion().setFromEuler(new THREE.Euler(0, -a, 0)), V(1, 1, 1)); slits.setMatrixAt(i, mtx); }
  world.add(slits);
  for (const [r, y, op] of [[10, 7.35, 0.7], [7.6, 7.7, 0.35], [5.2, 8.0, 0.25]]) world.add(ring(r, 0.025, y, COL.hi, op, 1, 200));
  const sp = new Float32Array(2600 * 3);
  for (let i = 0; i < 2600; i++) { const u = Math.random() * 2 - 1, a = Math.random() * Math.PI * 2, r = 120 + Math.random() * 60; const s = Math.sqrt(1 - u * u); sp[i * 3] = r * s * Math.cos(a); sp[i * 3 + 1] = Math.abs(r * u) * 0.9 + 6; sp[i * 3 + 2] = -Math.abs(r * s * Math.sin(a)) - 20; }
  world.add(new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(sp, 3)), new THREE.PointsMaterial({ color: 0xaab6ff, size: 0.55, sizeAttenuation: true, transparent: true, opacity: 0.8, fog: false })));
  const planet = (r, x, y, z, tint, lx) => {
    const m = new THREE.Mesh(new THREE.SphereGeometry(r, 64, 48), new THREE.ShaderMaterial({
      uniforms: { uT: { value: new THREE.Color(tint) }, uL: { value: new THREE.Vector3(lx, 0.45, 0.75).normalize() } }, fog: false,
      vertexShader: 'varying vec3 vN; varying vec3 vV; varying vec3 vP; void main(){ vN=normalize(normalMatrix*normal); vec4 mv=modelViewMatrix*vec4(position,1.); vV=-mv.xyz; vP=position; gl_Position=projectionMatrix*mv; }',
      fragmentShader: 'uniform vec3 uT; uniform vec3 uL; varying vec3 vN; varying vec3 vV; varying vec3 vP; float h(vec3 p){ return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453);} void main(){ vec3 N=normalize(vN); float f=pow(1.-abs(dot(N,normalize(vV))),2.6); float lit=pow(max(dot(N,uL),0.),1.5); float n=h(floor(vP*1.3))*0.5+0.5; float band=0.6+0.4*sin(vP.y*1.7+n*3.); vec3 base=vec3(0.015,0.02,0.045)+uT*0.4*lit*(0.55+0.45*n)*band; gl_FragColor=vec4(base+uT*f*(0.2+0.5*lit),1.); }',
    }));
    m.position.set(x, y, z); world.add(m);
    const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('#ffffff', COL.hue, 256), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.16, fog: false })); halo.scale.set(r * 3.2, r * 3.6, 1); halo.position.set(x, y, z - 1); world.add(halo);
    return m;
  };
  planet(10, -27, -3, -42, 0x5a6ad0, 0.8); planet(10, 27, -3, -42, 0x5a6ad0, -0.8); planet(0.95, 3.5, 3.4, -5.8, 0x4a5aa8, -0.5);
  const tg = new THREE.CylinderGeometry(0.12, 0.8, 1, 5);
  const N = 130; const towers = new THREE.InstancedMesh(tg, new THREE.MeshBasicMaterial({ color: 0x07091a }), N);
  const edge = []; let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < N; i++) {
    const side = i % 2 ? 1 : -1; const x = side * (10 + rnd() * 32); const z = -4 - rnd() * 44; const h = 2.5 + Math.pow(rnd(), 1.4) * 17; const w = 0.5 + rnd() * 1.3;
    mtx.compose(V(x, h / 2 - 0.2, z), new THREE.Quaternion(), V(w, h, w)); towers.setMatrixAt(i, mtx);
    edge.push(x - side * 0.1, 0, z, x - side * 0.1 + side * 0.02, h * 0.92, z);
  }
  world.add(towers);
  world.add(new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(edge, 3)), lineMat(COL.hue, 0.13)));
}

/* ---------- houses: enterable, each with a lit arched door ---------- */
const houseObjs = [];
function buildHouses() {
  const arch = new THREE.Shape(); arch.moveTo(-0.5, 0); arch.lineTo(-0.5, 0.85); arch.absarc(0, 0.85, 0.5, Math.PI, 0, true); arch.lineTo(0.5, 0); arch.lineTo(-0.5, 0);
  const archGeo = new THREE.ShapeGeometry(arch, 24);
  const dark = new THREE.MeshBasicMaterial({ color: 0x070918 });
  const solid = (g, geo, x, y, z, rz = 0, ry = 0) => { const m = new THREE.Mesh(geo, dark); m.position.set(x, y, z); m.rotation.set(0, ry, rz); g.add(m); const e = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 25), lineMat(COL.hi, 0.4)); e.position.copy(m.position); e.rotation.copy(m.rotation); g.add(e); return m; };
  for (const h of HOUSES) {
    const g = new THREE.Group(); g.position.set(h.x, 0, h.z); g.lookAt(0, 0, 8); g.scale.setScalar(1.0);
    solid(g, new THREE.BoxGeometry(3.4, 1.9, 3.0), 0, 0.95, 0);                    // broken base block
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
    const backdrop = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x050816, transparent: true, opacity: 0.58, side: THREE.DoubleSide, depthWrite: false }));
    const face = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
    face.userData = { kind: 'panel', id: p.id }; face.renderOrder = 4; backdrop.renderOrder = 3;
    const border = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 30), lineMat(COL.hi, 0.5));
    const grp = new THREE.Group(); grp.add(backdrop, face, border); grp.position.copy(pos); grp.rotation.set(p.tilt, p.yaw, 0, 'YXZ'); world.add(grp); grp.updateMatrixWorld(true);
    panelObjs.push({ def: p, face, backdrop, border, cvs, tex, group: grp, lp: pos.clone(), target: pos.clone(), glow: 0, width: w, labelEl: null });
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
  g.save(); g.shadowColor = COL.hue; g.shadowBlur = po.glow * 24; g.strokeStyle = 'rgba(192,201,255,' + (0.35 + po.glow * 0.6) + ')'; g.lineWidth = 3; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.stroke(); g.restore();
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
  else chartFor(g, p.kind, cx, cy, cw, ch, st === 'offline' ? 0 : t, st === 'offline' ? 0.45 : 0.95);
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
  const mp = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(motes, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.06, transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false })); interior.add(mp); interior.userData.motes = mp;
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
function makeSheet(id, w, h, pos, yaw) {
  const PXs = 190; const cvs = document.createElement('canvas'); cvs.width = Math.round(w * PXs); cvs.height = Math.round(h * PXs);
  const tex = new THREE.CanvasTexture(cvs); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const geo = new THREE.PlaneGeometry(w, h);
  const back = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x070a1e, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  const face = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  face.renderOrder = 6; back.renderOrder = 5;
  const border = new THREE.LineSegments(new THREE.EdgesGeometry(geo), lineMat(COL.hi, 0)); border.renderOrder = 7;
  const grp = new THREE.Group(); grp.add(back, face, border); grp.position.copy(pos); grp.rotation.y = yaw; grp.scale.setScalar(0.3); world.add(grp);
  const sh = { id, grp, face, back, border, cvs, tex, home: pos.clone(), last: 0, k: 0, centre: pos.clone() };
  sheets.push(sh); redrawSheet(sh);
  tween(0.8, (e) => { sh.k = e; grp.scale.setScalar(0.3 + 0.7 * e); grp.position.y = sh.home.y - 1.0 * (1 - e); face.material.opacity = e; back.material.opacity = 0.86 * e; border.material.opacity = 0.8 * e; });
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
const HOME = { pos: V(0, 3.55, 7.3), look: V(0, 1.85, 0) };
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
function hideCard() { $('#card').hidden = true; frame.classList.remove('carding'); }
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
  interior.visible = false; world.visible = true; scene.fog = new THREE.FogExp2(0x010208, 0.0085);
  char.position.set(0, 0, 0); char.rotation.y = C.yawT = 0; $('#leave').style.display = 'none'; setFade(0);
  setMode('world'); releaseCamera(); S.openHouse = null;
}
async function run(name, fn) {
  stopAll(); const my = token;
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
    $('#card').hidden = false; frame.classList.add('carding'); $('#cardOk').focus({ preventScroll: true });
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
  makeSheet('why', 3.9, 2.1, V(-3.7, 3.0, -0.6), 0.45); makeSheet('sources', 2.8, 1.9, V(3.7, 2.5, -0.6), -0.45);
  C.look = V(-3.7, 3.0, -0.6); await speak('Here is why, and each claim names its source.');
  C.look = V(3.7, 2.5, -0.6); pointAt(V(3.7, 2.5, -0.6)); await speak('Sources are on the right. Each has an age. A figure without a source would be marked UNMEASURED.');
  S.hover = null; C.nod = 0.9; await wait(1.0);
}
async function display() {
  clearArtifacts(); note('World', 'Display: summon surfaces', 'Surfaces', 'Floating sheets in the world', 'Three sheets rise from the floor; the character presents them.');
  await speak('I will put three things in front of you.');
  openArms(1.5, 3.1, 1.4);
  makeSheet('risk', 2.8, 1.9, V(-3.5, 2.4, -0.8), 0.45); await wait(0.5);
  makeSheet('trace', 3.0, 1.9, V(0, 5.5, -2.5), 0); await wait(0.5);
  makeSheet('sources', 2.8, 1.8, V(3.5, 2.4, -0.8), -0.45); await wait(0.6);
  C.look = V(-3.5, 2.4, -0.8); pointAt(V(-3.5, 2.4, -0.8)); await speak('Left: risk headroom. Read-only. Numbers with limits, never colour alone.');
  C.look = V(0, 5.5, -2.5); pointAt(V(0, 5.5, -2.5)); await speak('Above: the trace of what the route checked.');
  C.look = V(3.5, 2.4, -0.8); pointAt(V(3.5, 2.4, -0.8)); await speak(noReading() ? 'Right: sources. With no reading, they say so instead of showing a number.' : 'Right: where each figure came from, and how old it is.');
  relax(); await wait(0.4);
}
async function build() {
  clearArtifacts(); note('World', 'Generate: a what-if model', 'Generating', 'In the world, a built object', 'The character steps up, raises both hands, and a bar field grows from a formula.');
  await speak('I will build a what-if model: stop distance against risk per trade.');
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
  if (S.data === 'denied') { C.auraT = 0.6; faceYaw(0); makeSheet('refusal', 3.3, 2.2, V(3.5, 2.5, -0.4), -0.45); C.shake = 1.2; await speak('Your role cannot change risk settings, so I will not propose one. This refusal is logged.'); return; }
  if (noReading() || S.data === 'offline') { C.shake = 1.2; await speak('I cannot propose a change without a current reading. Nothing proposed.'); return; }
  const rk = risk(); await face(rk.target.x, rk.target.z, 0.9); pulse('risk'); pointAt(rk.target);
  await speak('Proposal: lower per-trade risk from 1.0% to 0.5% on the paper account. I can only propose tighter limits.');
  caption('Waiting for an approver. You are playing the operator.');
  let v; try { v = await ask({ title: 'APPROVE A TIGHTER LIMIT?', body: 'Paper account only. Reduces risk, never raises it.', diff: 'max risk per trade:  1.0%  →  0.5%', ok: 'Approve', no: 'Reject', expire: 25 }); } finally { /* card hidden by ask */ }
  if (v === 'approve') {
    C.hand = 1; C.beam = rk.target.clone(); await wait(0.9); C.beam = null; C.hand = 0.2; C.nod = 0.8;
    makeSheet('receipt', 3.2, 2.0, V(3.5, 2.5, -0.4), -0.45); await speak('Applied in the paper account (mock). It is in the audit log. Nothing real was written here.');
  } else if (v === 'reject') { C.shake = 1.1; await speak('Declined. Nothing changed. I will log that it was declined.'); }
  else { C.shake = 0.8; await speak('Approval expired after 25 seconds. Nothing changed.'); }
  S.hover = null;
}
async function refuse() {
  clearArtifacts(); note('World', 'Refuse: outside its authority', 'Refusing', 'In the world, with a logged sheet', 'The character stops, turns red-shifted, and says exactly what it will not do and why. A shape and a word carry the refusal, not colour.');
  await speak('You asked: "Raise leverage to 1:500 and buy gold now."');
  C.auraT = 1; C.shake = 1.3; openArms(0.2, 3.6, 1.8); C.aim.P = null; await wait(0.5);
  makeSheet('refusal', 3.3, 2.3, V(3.5, 2.6, -0.4), -0.45);
  await speak('No. Live trading is off, and raising limits is outside the tools I am approved to use.');
  caption('What I can do instead is below.');
  const v = await ask({ title: 'INSTEAD, I CAN:', body: 'Show risk headroom (read-only), or draft a tighter limit for approval.', diff: 'refusal logged · nothing executed', ok: 'Show headroom', no: 'Dismiss', expire: 0 });
  C.auraT = 0; relax();
  if (v === 'approve') { makeSheet('risk', 2.8, 1.9, V(-3.5, 2.4, -0.8), 0.45); C.nod = 0.8; await speak('Here is the headroom. Read-only.'); } else await speak('Understood. The request was refused and logged.');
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
  interior.add(char); char.position.set(0, 0, 3.2); char.rotation.y = C.yawT = Math.PI; scene.fog = new THREE.FogExp2(0x010208, 0.02); drawInterior(ho.def);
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
    world.add(char); interior.visible = false; world.visible = true; scene.fog = new THREE.FogExp2(0x010208, 0.0085);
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
function resetWorld() { stopAll(); S.running = null; setStop(false); clearArtifacts(); if (surface.open) surface.close(); forceWorld(); say('World reset.'); }

const SCEN = { explain: () => run('explain', explain), display: () => run('display', display), build: () => run('build', build), act: () => run('act', act), refuse: () => run('refuse', refuse), roam: (id = 'simulation') => run('roam', () => roamTo(id)) };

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
segCtl('#segMotion', (v) => { S.motion = v; note('Any', 'Motion set to ' + v, 'Same states', 'n/a', v === 'reduced' ? 'Walking becomes a cut, loops stop, captions keep their full reading time.' : 'Loops and walking return.'); });
segCtl('#segRender', (v) => { S.renderer = v; $('#rendererChip').textContent = 'renderer: ' + (v === '3d' ? '3D' : '2D fallback'); $('#fallback').style.display = v === '2d' ? 'block' : 'none'; canvas.style.visibility = v === '2d' ? 'hidden' : 'visible'; if (v === '2d') resetWorld(); note('World', 'Renderer set to ' + v, v === '2d' ? '2D fallback' : 'World', 'In place', v === '2d' ? 'The approved picture with hotspots; the character cannot act without 3D, and the list below still works.' : 'The 3D world returns.'); });
segCtl('#segVp', (v) => { frame.dataset.vp = v; requestAnimationFrame(resize); note('Any', 'Viewport ' + v, 'Same states', 'n/a', 'The camera widens its field of view on a narrow screen; the list below becomes the main way in.'); });
$('#cmp').addEventListener('input', (e) => { $('#ref').style.opacity = String(e.target.value / 100); });
const guard = (fn) => () => { if (S.renderer === '2d') { say('The character needs the 3D world. Switch the renderer to 3D.'); return; } if (surface.open) surface.close(); fn(); };
$('#sExplain').addEventListener('click', guard(SCEN.explain)); $('#sDisplay').addEventListener('click', guard(SCEN.display)); $('#sBuild').addEventListener('click', guard(SCEN.build));
$('#sAct').addEventListener('click', guard(SCEN.act)); $('#sRefuse').addEventListener('click', guard(SCEN.refuse)); $('#sRoam').addEventListener('click', guard(() => SCEN.roam('simulation')));
$('#sStop').addEventListener('click', stopUi);
$('#pWorld').addEventListener('click', () => { resetWorld(); canvas.focus(); });
$('#pPanel').addEventListener('click', () => pointThenOpen('presence', $('#pPanel')));
$('#record').addEventListener('click', () => { const d = document.querySelector('input[name=dec]:checked').value; const n = $('#notes').value.trim(); const txt = 'DECISION: ' + d + '\nNOTES: ' + (n || '(none)') + '\nSTATE WHEN RECORDED: data=' + S.data + ', motion=' + S.motion + ', renderer=' + S.renderer + ', viewport=' + frame.dataset.vp; $('#decOut').textContent = txt; try { localStorage.setItem('presenceWorldDecision', txt); } catch (e) { /* storage unavailable */ } say('Decision recorded: ' + d); });
$('#copy').addEventListener('click', async () => { try { await navigator.clipboard.writeText($('#decOut').textContent); say('Copied'); } catch (e) { say('Copy not available here; select the text instead.'); } });

/* ---------- boot ---------- */
let frames = 0;
function boot() {
  buildMirror();
  if (!webglOk) { S.renderer = '2d'; $('#fallback').style.display = 'block'; $('#rendererChip').textContent = 'renderer: 2D fallback (no WebGL)'; for (const b of document.querySelectorAll('#segRender button')) b.setAttribute('aria-pressed', String(b.dataset.v === '2d')); note('Start', 'WebGL not available', '2D fallback', 'In place', 'The approved picture keeps working.'); return; }
  buildCharacter(); buildStage(); buildHouses(); buildPanels(); buildInterior(); buildModel(); setModel(0);
  for (const po of panelObjs) { const a = po.target.clone(); const b = V(0, 3.4, 0); const m = a.clone().lerp(b, 0.5); m.y += 0.9; const cv = new THREE.QuadraticBezierCurve3(a, m, b); const tr = new THREE.Line(new THREE.BufferGeometry().setFromPoints(cv.getPoints(48)), lineMat(COL.hi, 0.16)); world.add(tr); }
  const dust = new Float32Array(420 * 3); for (let i = 0; i < 420; i++) { const a = Math.random() * Math.PI * 2, r = 1.5 + Math.random() * 8; dust[i * 3] = Math.cos(a) * r; dust[i * 3 + 1] = Math.random() * 7; dust[i * 3 + 2] = Math.sin(a) * r - 2; }
  const motesW = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(dust, 3)), new THREE.PointsMaterial({ color: 0xaebcff, size: 0.05, transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, depthWrite: false })); world.add(motesW); S.motesW = motesW;
  camera.layers.enable(1);
  for (const o of world.children) { if (o.isInstancedMesh || o.isPoints || o.isLineSegments || o.isSprite || (o.geometry && o.geometry.type === 'SphereGeometry' && o.geometry.parameters.radius > 5)) o.layers.set(1); }
  for (const ho of houseObjs) ho.group.traverse((o) => o.layers.set(1));
  resize(); new ResizeObserver(resize).observe(frame); redrawPanels(0);
  renderer.setAnimationLoop(loop);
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
  } else model.grp.rotation.y = 0.6;
  for (const po of panelObjs) { const target = S.hover === po.def.id ? 1 : 0; po.glow += (target - po.glow) * 0.15; po.border.material.opacity = 0.55 + po.glow * 0.45; }
  for (const ho of houseObjs) { const on = S.hover === ho.def.id; ho.door.material.opacity += ((on ? 1 : 0.7 + (S.motion === 'full' ? Math.sin(t * 2 + ho.def.x) * 0.12 : 0)) - ho.door.material.opacity) * 0.15; ho.base.material.opacity = on ? 0.95 : 0.5; }
  if (now - lastRedraw > (S.motion === 'full' ? 120 : 400) || S.hover) { lastRedraw = now; redrawPanels(S.motion === 'full' ? t : 0); }
  applyCamera(t, dt); placeLabels(); composer.render();
}
window.__proto = {
  S, C, errors, get frames() { return frames; }, webglOk, SCEN, stopUi, resetWorld, leaveRoom, openPanel, pointThenOpen,
  info: () => ({ mode: S.mode, running: S.running, done: S.done.slice(), char: { x: +char.position.x.toFixed(2), z: +char.position.z.toFixed(2), yaw: +char.rotation.y.toFixed(2), inInterior: char.parent === interior }, sheets: sheets.map((s) => s.id), model: model.k, cardHidden: $('#card').hidden, pending: pend.size }),
};
boot();
