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
