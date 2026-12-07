/* ---------- residents: procedural people at human scale, given identities from the roster ---------- */
const residents = []; let rooms = {}; let activeRoom = null;
function labelTex(lines, w = 640, h = 176) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const draw = (ls) => { g.clearRect(0, 0, w, h); g.fillStyle = 'rgba(5,6,10,0.88)'; roundRect(g, 2, 2, w - 4, h - 4, 18); g.fill(); g.textBaseline = 'middle';
    ls.forEach(([txt, col, sz], i) => { g.fillStyle = col; g.font = '600 ' + sz + 'px ui-sans-serif,system-ui,sans-serif'; let s = String(txt); while (g.measureText(s).width > w - 28 && s.length > 4) s = s.slice(0, -2); if (s !== String(txt)) s = s.slice(0, -1) + '…'; g.fillText(s, 14, 30 + i * 40); }); t.needsUpdate = true; };
  draw(lines); return { tex: t, draw };
}
function makeBody(d) {
  const root = new THREE.Group();
  const suit = new THREE.MeshStandardMaterial({ color: 0x6a7184, metalness: 0.35, roughness: 0.45, emissive: 0x0d0f15 });
  const skin = new THREE.MeshStandardMaterial({ color: 0xd2d7e4, metalness: 0.2, roughness: 0.4, emissive: 0x15171d });
  const acc = new THREE.MeshBasicMaterial({ color: new THREE.Color(d.accent) });
  const P = (geo, mat, par, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); par.add(m); return m; };
  const hips = new THREE.Group(); hips.position.y = 0.92; root.add(hips); const torso = new THREE.Group(); hips.add(torso);
  P(new THREE.CapsuleGeometry(0.19, 0.42, 4, 10), suit, torso, 0, 0.36, 0); P(new THREE.CapsuleGeometry(0.17, 0.12, 4, 10), suit, hips, 0, 0.0, 0);
  const neck = new THREE.Group(); neck.position.y = 0.78; torso.add(neck);
  const head = P(new THREE.SphereGeometry(0.15, 16, 12), skin, neck, 0, 0.14, 0); P(new THREE.BoxGeometry(0.2, 0.045, 0.05), acc, head, 0, 0.02, 0.13);
  const badgeC = document.createElement('canvas'); badgeC.width = badgeC.height = 64; const bg = badgeC.getContext('2d'); bg.fillStyle = '#0a0b10'; bg.fillRect(0, 0, 64, 64); bg.strokeStyle = d.accent; bg.lineWidth = 4; bg.strokeRect(2, 2, 60, 60); drawGlyph(bg, d.glyph, 32, 32, 40, '#eef1fa');
  const bt = new THREE.CanvasTexture(badgeC); bt.colorSpace = THREE.SRGBColorSpace; P(new THREE.PlaneGeometry(0.13, 0.13), new THREE.MeshBasicMaterial({ map: bt }), torso, 0.07, 0.5, 0.2);
  const limb = (par, x, y, len, r) => { const piv = new THREE.Group(); piv.position.set(x, y, 0); par.add(piv); P(new THREE.CapsuleGeometry(r, len, 3, 8), suit, piv, 0, -len / 2 - r, 0); const j = new THREE.Group(); j.position.y = -len - r * 2; piv.add(j); return [piv, j]; };
  const [shL, elL] = limb(torso, -0.27, 0.66, 0.24, 0.055), [shR, elR] = limb(torso, 0.27, 0.66, 0.24, 0.055);
  P(new THREE.CapsuleGeometry(0.045, 0.22, 3, 8), suit, elL, 0, -0.15, 0); P(new THREE.CapsuleGeometry(0.045, 0.22, 3, 8), suit, elR, 0, -0.15, 0);
  const handL = new THREE.Group(); handL.position.y = -0.33; elL.add(handL); P(new THREE.SphereGeometry(0.05, 10, 8), skin, handL, 0, 0, 0);
  const handR = new THREE.Group(); handR.position.y = -0.33; elR.add(handR); P(new THREE.SphereGeometry(0.05, 10, 8), skin, handR, 0, 0, 0);
  const [hpL, knL] = limb(hips, -0.11, -0.05, 0.3, 0.07), [hpR, knR] = limb(hips, 0.11, -0.05, 0.3, 0.07);
  P(new THREE.CapsuleGeometry(0.06, 0.28, 3, 8), suit, knL, 0, -0.19, 0); P(new THREE.CapsuleGeometry(0.06, 0.28, 3, 8), suit, knR, 0, -0.19, 0);
  P(new THREE.BoxGeometry(0.1, 0.06, 0.2), suit, knL, 0, -0.42, 0.04); P(new THREE.BoxGeometry(0.1, 0.06, 0.2), suit, knR, 0, -0.42, 0.04);
  const L = labelTex([['', '#eef1fa', 30]]);
  const lbl = new THREE.Sprite(new THREE.SpriteMaterial({ map: L.tex, transparent: true, depthWrite: false, depthTest: false })); lbl.scale.set(0.95, 0.26, 1); lbl.position.y = 2.12; lbl.renderOrder = 9; root.add(lbl);
  const hit = new THREE.Mesh(new THREE.BoxGeometry(0.7, 1.9, 0.7), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 0.95; root.add(hit);
  return { root, hips, torso, neck, shL, shR, elL, elR, handL, handR, hpL, hpR, knL, knR, L, lbl, hit };
}
const PLANS = {
  sim: [[['go', 'console'], ['do', 'type', 5], ['go', 'field'], ['do', 'point', 3], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'shelf'], ['do', 'read', 4], ['go', 'board'], ['do', 'inspect', 3]], [['go', 'board'], ['do', 'point', 3], ['go', 'field'], ['do', 'inspect', 3]]],
  matrix: [[['go', 'desk'], ['do', 'stamp', 4], ['go', 'board'], ['do', 'point', 2.5]], [['go', 'queue'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'board'], ['do', 'read', 4], ['go', 'desk'], ['do', 'inspect', 2]]],
  graph: [[['go', 'graph'], ['do', 'point', 4], ['go', 'cards'], ['do', 'open', 3]], [['go', 'cards'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'sources'], ['do', 'inspect', 3]], [['go', 'sources'], ['do', 'read', 4], ['go', 'board'], ['do', 'point', 2]]],
  status: [[['go', 'lane0'], ['go', 'lane2'], ['do', 'inspect', 2.5], ['go', 'board'], ['do', 'point', 2.5]], [['go', 'console'], ['do', 'type', 5], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'board'], ['do', 'read', 3], ['go', 'console'], ['do', 'type', 3]]],
  ledger: [[['go', 'board'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6]], [['go', 'chain'], ['do', 'inspect', 4], ['go', 'chain2'], ['do', 'stamp', 2.5]], [['go', 'archive'], ['do', 'read', 4], ['go', 'board'], ['do', 'point', 2]]],
};
const REST_PLAN = [['go', 'rest'], ['do', 'sit', 9999]];
function bodyWord(R) { if (R.wait && R.state === 'working' && !R.task) return '\u23f8 WAITING FOR SKILL ' + R.wait; const st = STATE_BADGE[R.state] || STATE_BADGE.idle; return st[0] + ' ' + st[1] + (R.act && R.state !== 'resting' ? ' · ' + (ACT_WORD[R.act] || R.act) : ''); }
function drawBodyLabel(R) { if (!R.agent) return; const key = R.agent.id + '|' + bodyWord(R); if (R.lastKey === key) return; R.lastKey = key;
  R.L.draw([[R.agent.name, '#eef1fa', 30], [R.agent.real ? 'registered HOPEFX agent · read-only' : 'external plugin agent · MOCK', R.agent.real ? '#9fd2e4' : '#ffd98a', 22], [bodyWord(R), R.state === 'refused' ? '#ff9aa6' : R.state === 'waiting' ? '#f5c26b' : '#aab3d0', 24]]); }
function poseResident(R, act, t, w) {
  const sw = Math.sin(t * 6) * 0.6 * w;
  R.hpL.rotation.x = sw; R.hpR.rotation.x = -sw; R.knL.rotation.x = Math.max(0, -Math.sin(t * 6)) * 0.8 * w; R.knR.rotation.x = Math.max(0, Math.sin(t * 6)) * 0.8 * w;
  let aL = [-sw * 0.6, 0, -0.12], aR = [sw * 0.6, 0, 0.12], eL = 0, eR = 0, tor = 0, nk = 0, hip = 0;
  if (act === 'type') { aL = [-1.0, 0, -0.15]; aR = [-1.0, 0, 0.15]; eL = -0.7 + Math.sin(t * 9) * 0.08; eR = -0.7 + Math.sin(t * 9 + 1.5) * 0.08; nk = 0.25; }
  if (act === 'read') { aL = [-0.9, 0, -0.3]; aR = [-0.9, 0, 0.3]; eL = eR = -1.1; nk = 0.45 + Math.sin(t * 0.8) * 0.05; }
  if (act === 'point') { aR = [-1.55 + Math.sin(t * 1.5) * 0.08, 0, 0.25]; eR = -0.1; nk = -0.15; }
  if (act === 'open') { aL = [-1.1, 0, -0.9]; aR = [-1.1, 0, 0.9]; eL = eR = -0.2; }
  if (act === 'stamp') { const s = Math.max(0, Math.sin(t * 3)); aR = [-0.6 - 1.4 * s, 0, 0.1]; eR = -0.9 + 0.6 * s; nk = 0.35; tor = 0.15; }
  if (act === 'inspect') { tor = 0.45; nk = 0.3; aL = [-0.3, 0, -0.2]; aR = [-0.3, 0, 0.2]; eL = eR = -0.4; hip = 0.05; }
  if (act === 'give') { aR = [-1.35, 0, 0.05]; eR = -0.15; }
  if (act === 'wave') { aR = [-0.3, 0, 2.6 + Math.sin(t * 8) * 0.35]; eR = -0.3; nk = -0.1; }
  if (act === 'refuse') { aL = [-0.9, 0.6, -0.5]; aR = [-0.9, -0.6, 0.5]; eL = eR = -1.6; nk = 0.1 + Math.sin(t * 7) * 0.06; }
  if (act === 'sit') { R.hpL.rotation.x = R.hpR.rotation.x = -1.45; R.knL.rotation.x = R.knR.rotation.x = 1.45; hip = 0.44; aL = [-0.4, 0, -0.2]; aR = [-0.4, 0, 0.2]; eL = eR = -0.6; nk = 0.1; }
  R.shL.rotation.set(...aL); R.shR.rotation.set(...aR); R.elL.rotation.x = eL; R.elR.rotation.x = eR; R.torso.rotation.x = tor; R.neck.rotation.x = nk; R.hips.position.y = 0.92 - hip;
}
function stationXZ(room, R, name) { if (name === 'peer') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent); if (!pr) return null; const p = pr.root.position; return [p.x + 0.75, p.z + 0.25]; } return room.st[name] || null; }
function updateResident(room, R, dt, t, reduced, simple) {
  if (!R.agent || !R.root.visible) return; const p = R.root.position;
  if (R.task) { // operator-driven: walk to the station, then perform, then report
    const tk = R.task; const s = room.st[tk.at] || [p.x, p.z]; const dx = s[0] - p.x, dz = s[1] - p.z, dist = Math.hypot(dx, dz);
    if (dist > 0.06 && !reduced) { const sp = Math.min(dist, 1.2 * dt); p.x += dx / dist * sp; p.z += dz / dist * sp; R.root.rotation.y += shortest(Math.atan2(dx, dz) - R.root.rotation.y) * Math.min(1, dt * 7); R.phase += dt; R.act = 'walk'; if (!simple) poseResident(R, 'walk', R.phase, 1); }
    else { if (reduced) p.set(s[0], 0, s[1]); const lk = room.st['look_' + tk.at]; if (lk) R.root.rotation.y = reduced ? Math.atan2(lk[0] - p.x, lk[1] - p.z) : R.root.rotation.y + shortest(Math.atan2(lk[0] - p.x, lk[1] - p.z) - R.root.rotation.y) * Math.min(1, dt * 6);
      R.act = tk.act; tk.t = (tk.t || 0) + dt; if (!simple) poseResident(R, tk.act, reduced ? 0.5 : t + R.phase, 0); if (tk.hold) { /* waits until released */ } else if (tk.t >= tk.dur) { R.task = null; R.state = tk.after || 'idle'; R.stateUntil = performance.now() + 2500; } }
    drawBodyLabel(R); return;
  }
  if (R.state === 'refused' || R.state === 'idle' || R.state === 'waiting') { if (R.stateUntil && performance.now() > R.stateUntil) { R.state = R.resting ? 'resting' : 'working'; R.stateUntil = 0; } }
  if (R.greetAt) { const a = Math.atan2(R.greetAt.x - p.x, R.greetAt.z - p.z); R.root.rotation.y += shortest(a - R.root.rotation.y) * Math.min(1, dt * 6); R.act = 'wave'; if (!simple) poseResident(R, reduced ? 'idle' : 'wave', t, 0); drawBodyLabel(R); return; }
  const plan = R.resting ? REST_PLAN : R.plan;
  if (reduced) { const first = plan.find((x) => x[0] === 'go' && x[1] !== 'peer'); const s = room.st[first[1]] || [0, 0]; p.set(s[0] + (R.restOff || 0), 0, s[1]); const doIt = plan.find((x) => x[0] === 'do'); R.act = doIt[1]; poseResident(R, R.act, 0.5, 0); const lk = room.st['look_' + first[1]]; if (lk) R.root.rotation.y = Math.atan2(lk[0] - p.x, lk[1] - p.z); drawBodyLabel(R); return; }
  const st = plan[R.step % plan.length];
  if (st[0] === 'go') { const tg = stationXZ(room, R, st[1]); if (!tg) { R.step++; return; } const tx = tg[0] + (R.resting ? R.restOff || 0 : 0); const dx = tx - p.x, dz = tg[1] - p.z, dist = Math.hypot(dx, dz);
    if (dist < 0.06) { R.step++; R.stepT = 0; } else { const sp = Math.min(dist, 1.05 * dt); p.x += dx / dist * sp; p.z += dz / dist * sp; R.root.rotation.y += shortest(Math.atan2(dx, dz) - R.root.rotation.y) * Math.min(1, dt * 7); R.phase += dt; R.act = 'walk'; if (!simple) poseResident(R, 'walk', R.phase, 1); } }
  else { R.stepT += dt; const act = st[1]; R.act = act;
    if (act === 'give') { const pr = room.residents.find((x) => x !== R && x.root.visible && x.agent); if (pr) { R.root.rotation.y += shortest(Math.atan2(pr.root.position.x - p.x, pr.root.position.z - p.z) - R.root.rotation.y) * Math.min(1, dt * 6); if (R.stepT < 0.6 && room.doc.parent !== R.handR) R.handR.add(room.doc); if (R.stepT > st[2] * 0.6 && room.doc.parent === R.handR) pr.handR.add(room.doc); } }
    else { const prev = plan[(R.step - 1 + plan.length) % plan.length]; const lk = room.st['look_' + prev[1]]; if (lk) R.root.rotation.y += shortest(Math.atan2(lk[0] - p.x, lk[1] - p.z) - R.root.rotation.y) * Math.min(1, dt * 5); }
    if (!simple) poseResident(R, act, t + R.phase, 0); if (R.stepT >= st[2]) { R.step++; R.stepT = 0; } }
  drawBodyLabel(R);
}
/* which roster agents are in this room right now, and which few of them get a body (the governor decides how many) */
function roomAgents(hid) { const depts = deptOfHouse(hid); const inRoom = []; for (const a of ROSTER.list) { const s = agentState(a); if (depts.includes(s.where) && s.state !== 'moving') inRoom.push([a, s]); } return inRoom; }
function maxBodies() { return !S.residentsOn || Q.level >= 2 ? 0 : Q.level >= 1 ? 2 : 4; }
function assignBodies(hid) {
  const room = rooms[hid]; if (!room) return; const all = roomAgents(hid); const work = all.filter(([, s]) => s.state === 'working'), rest = all.filter(([, s]) => s.state === 'resting');
  const realFirst = (arr) => arr.sort((x, y) => (y[0].real ? 1 : 0) - (x[0].real ? 1 : 0) || x[0].h - y[0].h);
  const pick = realFirst(work).slice(0, Math.max(0, maxBodies() - (rest.length ? 1 : 0))).concat(realFirst(rest).slice(0, 1)).slice(0, maxBodies());
  room.residents.forEach((R, i) => {
    const e = pick[i]; R.root.visible = !!e && interior.visible !== undefined; if (!e) { R.agent = null; return; }
    const changed = !R.agent || R.agent.id !== e[0].id; R.agent = e[0]; R.resting = e[1].state === 'resting'; R.why = e[1].why;
    if (changed) { R.plan = PLANS[room.kind][i % 3]; R.step = 0; R.stepT = 0; R.task = null; R.state = R.resting ? 'resting' : 'working'; R.restOff = (i - 1.5) * 0.55; const ex = room.st.exit; R.root.position.set(ex[0] + 0.6 + i * 0.3, 0, ex[1] - 0.6); R.lastKey = ''; }
    else if (!R.task && !['waiting', 'refused'].includes(R.state)) R.state = R.resting ? 'resting' : 'working';
  });
  room.residentsChanged = true; if (S.mode === 'interior' && activeRoom === hid) renderConsoleResidents();
}
function updateResidents(dt, t) {
  if (!activeRoom || !interior.visible || !S.residentsOn || Q.level >= 2) return;
  const room = rooms[activeRoom]; const reduced = S.motion === 'reduced', simple = Q.level >= 1;
  for (const R of room.residents) updateResident(room, R, dt, t, reduced, simple);
  if (room.update) room.update(t, reduced);
}
