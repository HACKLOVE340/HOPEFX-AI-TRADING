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
  const owners = new Set(openIssues().map((i) => i.owner)); const ownersHere = work.filter(([a]) => owners.has(a.id));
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
