/* ---------- interior: a shared shell, and one room per department with its own props, stations and residents ---------- */
let interiorPanel = null;
function boardCanvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return { c, g: c.getContext('2d'), t }; }
function boardMesh(B, w, h, x, y, z, ry = 0) { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: B.t, transparent: true })); m.position.set(x, y, z); m.rotation.y = ry; const back = new THREE.Mesh(new THREE.PlaneGeometry(w + 0.1, h + 0.1), new THREE.MeshBasicMaterial({ color: 0x07080c })); back.position.z = -0.02; m.add(back); return m; }
function boardFrame(g, W, H, title, accent) { g.clearRect(0, 0, W, H); g.fillStyle = 'rgba(8,9,14,0.94)'; roundRect(g, 2, 2, W - 4, H - 4, 14); g.fill(); g.strokeStyle = accent; g.lineWidth = 3; roundRect(g, 2, 2, W - 4, H - 4, 14); g.stroke();
  g.fillStyle = '#eef1fa'; g.font = '600 ' + H * 0.08 + 'px ui-sans-serif,system-ui,sans-serif'; g.textBaseline = 'alphabetic'; g.letterSpacing = '3px'; g.fillText(title, W * 0.04, H * 0.13); g.letterSpacing = '2px'; g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.05 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillText('MOCK', W * 0.88, H * 0.12); g.letterSpacing = '0px'; }
function buildInterior() {
  const shell = new THREE.Group(); interior.add(shell);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(19, 20), new THREE.MeshStandardMaterial({ color: 0x0b0c11, metalness: 0.6, roughness: 0.35 })); floor.rotation.x = -Math.PI / 2; floor.position.set(0, -0.02, -4); shell.add(floor);
  const lines = []; for (let i = -8; i <= 8; i += 2) lines.push(i, 0, 5.5, i, 0, -10.5); for (let z = 5; z > -11; z -= 2) lines.push(-9, 0, z, 9, 0, z);
  shell.add(new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(lines, 3)), lineMat('#8c96b8', 0.12)));
  const wallM = new THREE.MeshStandardMaterial({ color: 0x0e1016, metalness: 0.7, roughness: 0.5, side: THREE.DoubleSide });
  const back = new THREE.Mesh(new THREE.PlaneGeometry(19, 9), wallM); back.position.set(0, 4.5, -10.6); shell.add(back);
  for (const sx of [-1, 1]) { const w = new THREE.Mesh(new THREE.PlaneGeometry(16, 9), wallM); w.position.set(sx * 9.4, 4.5, -2.6); w.rotation.y = -sx * Math.PI / 2; shell.add(w); }
  const ribM = new THREE.MeshStandardMaterial({ color: 0x1b1e27, metalness: 0.85, roughness: 0.3 });
  for (let i = 0; i < 7; i++) { const t = new THREE.Mesh(new THREE.TorusGeometry(9.2, 0.14, 8, 48, Math.PI), ribM); t.position.set(0, 0, 4 - i * 2.4); t.scale.y = 0.85; shell.add(t); const strip = new THREE.Mesh(new THREE.TorusGeometry(9.0, 0.025, 6, 48, Math.PI), new THREE.MeshBasicMaterial({ color: 0x8e98c0 })); strip.position.copy(t.position); strip.scale.y = 0.85; shell.add(strip); }
  const lamp = new THREE.PointLight(0xc8cee0, 40, 22, 1.5); lamp.position.set(1.5, 6.5, -3); shell.add(lamp);
  const motes = new Float32Array(300 * 3); for (let i = 0; i < 300; i++) { motes[i * 3] = (Math.random() - 0.5) * 16; motes[i * 3 + 1] = Math.random() * 6; motes[i * 3 + 2] = 4 - Math.random() * 14; }
  const mp = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(motes, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.05, map: glowTexture('#ffffff', '#9aa8ff', 32), transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false })); interior.add(mp); interior.userData.motes = mp;
  // the department board, high on the back wall
  const { geometry, width } = arcGeometry(6.5, 0, 56, 4.3, 2.1); geometry.translate(0, 0, -3.6);
  const cvs = document.createElement('canvas'); cvs.width = Math.round(width * 170); cvs.height = Math.round(2.1 * 170);
  const tex = new THREE.CanvasTexture(cvs); tex.colorSpace = THREE.SRGBColorSpace;
  shell.add(new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0x090b12, transparent: true, opacity: 0.8, side: THREE.DoubleSide, depthWrite: false })), new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.DoubleSide, depthWrite: false })));
  interiorPanel = { cvs, tex };
  for (const h of HOUSES) rooms[h.id] = buildRoom(h.id, DEPTS[h.id]);
  showRoom(null);
}
function buildRoom(id, d) {
  const grp = new THREE.Group(); interior.add(grp); const acc = new THREE.Color(d.accent);
  const metal = new THREE.MeshStandardMaterial({ color: 0x1a1d25, metalness: 0.7, roughness: 0.38 }); const trim = new THREE.MeshBasicMaterial({ color: acc });
  const M = (geo, mat, x, y, z, ry = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.y = ry; grp.add(m); return m; };
  const desk = (x, z, ry = 0) => { M(new THREE.BoxGeometry(1.6, 0.9, 0.7), metal, x, 0.45, z, ry); const scr = M(new THREE.PlaneGeometry(1.3, 0.7), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.55) }), x, 1.35, z - 0.2, ry); M(new THREE.BoxGeometry(1.62, 0.03, 0.72), trim, x, 0.91, z, ry); return scr; };
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(3.0, 0.75), new THREE.MeshBasicMaterial({ map: signTexture(d), transparent: true })); sign.position.set(-4.6, 3.3, -9.9); grp.add(sign);
  const room = { id, grp, residents: [], update: null, stations: null };
  const doc = new THREE.Mesh(new THREE.PlaneGeometry(0.16, 0.21), new THREE.MeshBasicMaterial({ color: 0xe8ecf6, side: THREE.DoubleSide })); doc.position.set(0, -0.06, 0.06); doc.rotation.x = -1.2;
  let B; const st = {};
  if (id === 'simulation') {
    Object.assign(st, { console: [2.2, -2.3], look_console: [2.2, -3.6], field: [2.0, -4.6], look_field: [0.4, -6.0], shelf: [4.7, -4.2], look_shelf: [6.0, -4.2], timeline: [3.4, -6.8], look_timeline: [3.4, -9.5] });
    desk(2.2, -3.3);
    const bars = new THREE.InstancedMesh(new THREE.BoxGeometry(0.22, 1, 0.22), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.7), emissive: acc.clone().multiplyScalar(0.25), metalness: 0.3, roughness: 0.5 }), 36); bars.position.set(0.3, 0, -6.1); grp.add(bars);
    M(new THREE.BoxGeometry(2.4, 0.06, 2.4), metal, 0.3, 0.03, -6.1);
    const ghosts = []; for (let k = 0; k < 4; k++) { const pts = []; for (let i = 0; i <= 40; i++) { const u = i / 40; pts.push(V(1.0 + u * 5.0, 1.2 + u * (0.5 + k * 0.5) + Math.sin(u * 6 + k) * 0.25, -9.9)); } const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat(k ? '#aab4d8' : '#e8ecf8', k ? 0.35 : 0.8)); grp.add(ln); ghosts.push(ln); }
    const tl = labelSprite('ghost paths: SIMULATED, not forecasts', 3.0, 0.26, 26, '#ffd98a'); tl.position.set(3.5, 3.4, -9.8); grp.add(tl);
    const fl = labelSprite('WHAT-IF FIELD · SIMULATED · MOCK', 2.6, 0.26, 26, '#ffd98a'); fl.position.set(0.3, 2.5, -6.1); grp.add(fl);
    M(new THREE.BoxGeometry(0.5, 2.4, 1.4), metal, 6.1, 1.2, -4.2); for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(0.06, 0.08, 1.2), trim, 5.84, 0.6 + k * 0.5, -4.2);
    room.update = (t, reduced) => { const k = reduced ? 1 : 0.5 + 0.5 * Math.sin(t * 0.5); for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) { const h = Math.max(0.02, barH(i, j) * 0.9 * clamp(k * 1.6 - (i + j) * 0.07, 0.05, 1)); _m4.compose(V((i - 2.5) * 0.36, h / 2 + 0.06, (j - 2.5) * 0.36), new THREE.Quaternion(), V(1, h, 1)); bars.setMatrixAt(i * 6 + j, _m4); } bars.instanceMatrix.needsUpdate = true; ghosts.forEach((g, i) => { g.material.opacity = reduced ? 0.5 : 0.25 + 0.35 * (0.5 + 0.5 * Math.sin(t * 0.8 + i)); }); };
  } else if (id === 'governance') {
    Object.assign(st, { desk: [2.0, -2.5], look_desk: [2.0, -3.6], matrix: [0.6, -6.6], look_matrix: [0.6, -9.6], queue: [4.4, -4.8], look_queue: [5.8, -4.8] });
    desk(2.0, -3.4); const stamp = M(new THREE.CylinderGeometry(0.12, 0.16, 0.3, 16), trim, 2.4, 1.2, -3.3);
    B = boardCanvas(900, 500); const bm = boardMesh(B, 4.4, 2.45, 0.6, 1.9, -9.9); grp.add(bm);
    const cards = []; for (let k = 0; k < 5; k++) { const c = M(new THREE.BoxGeometry(0.5, 0.04, 0.36), new THREE.MeshStandardMaterial({ color: 0xd8dceb, roughness: 0.6 }), 6.0, 1.0, -3.0 - k * 0.7); cards.push(c); }
    M(new THREE.BoxGeometry(0.9, 0.95, 4.6), metal, 6.0, 0.47, -4.8); M(new THREE.BoxGeometry(0.92, 0.03, 4.62), trim, 6.0, 0.96, -4.8);
    const models = ['fast route', 'balanced route', 'deep route', 'model bundle (review)'], who = ['chat', 'research', 'ops'];
    const cell = [['ok', 'ok', 'no'], ['ok', 'ok', 'ok'], ['ask', 'ok', 'no'], ['no', 'no', 'no']];
    room.drawBoard = (t) => { const g = B.g, W = 900, H = 500; boardFrame(g, W, H, 'PERMISSION MATRIX', d.accent); g.font = '500 24px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = '#aab3d0'; who.forEach((w, j) => g.fillText(w, 380 + j * 160, 120));
      models.forEach((m, i) => { const y = 180 + i * 70; g.fillStyle = '#eef1fa'; g.fillText(m, 36, y); cell[i].forEach((c, j) => { const x = 410 + j * 160; g.lineWidth = 4; if (c === 'ok') { g.strokeStyle = '#8fcdb6'; g.beginPath(); g.moveTo(x - 14, y - 8); g.lineTo(x - 2, y + 4); g.lineTo(x + 18, y - 18); g.stroke(); g.fillStyle = '#8fcdb6'; g.fillText('allowed', x + 26, y); } else if (c === 'no') { g.strokeStyle = '#ff9aa6'; g.beginPath(); g.moveTo(x - 12, y - 18); g.lineTo(x + 12, y + 6); g.moveTo(x + 12, y - 18); g.lineTo(x - 12, y + 6); g.stroke(); g.fillStyle = '#ff9aa6'; g.fillText('denied', x + 26, y); } else { g.strokeStyle = '#f5c26b'; g.strokeRect(x - 12, y - 18, 24, 24); g.fillStyle = '#f5c26b'; g.fillText('needs approval', x + 26, y); } }); });
      g.fillStyle = '#aab3d0'; g.font = '500 20px ui-sans-serif,system-ui,sans-serif'; g.fillText('Shape and word carry each state. Granting is a person’s decision.', 36, 470); B.t.needsUpdate = true; };
    room.update = (t, reduced) => { const s = reduced ? 0 : Math.max(0, Math.sin(t * 3)); stamp.position.y = 1.0 + 0.35 * s; cards.forEach((c, k) => { c.position.z = reduced ? -3.0 - k * 0.7 : -2.7 - ((k * 0.7 + t * 0.25) % 3.5); }); if (!room._b || t - room._b > 1) { room._b = t; room.drawBoard(t); } };
  } else if (id === 'transparency') {
    Object.assign(st, { graph: [1.0, -5.2], look_graph: [0.8, -8.2], cards: [3.6, -3.0], look_cards: [5.0, -3.6], sources: [4.6, -6.8], look_sources: [6.0, -7.8] });
    const nodes = [], edges = []; const NP = [[-1.4, 1.2], [-0.4, 2.0], [-0.4, 0.6], [0.8, 2.4], [0.8, 1.4], [0.8, 0.4], [2.0, 1.8], [2.0, 0.8], [3.0, 1.3]];
    for (const [x, y] of NP) { const n = M(new THREE.SphereGeometry(0.13, 14, 10), new THREE.MeshBasicMaterial({ color: '#eef6ff' }), x, y + 0.8, -8.6); nodes.push(n); }
    for (const [a, b] of [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [4, 6], [5, 7], [6, 8], [7, 8], [3, 6]]) { const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([nodes[a].position, nodes[b].position]), lineMat(d.accent, 0.7)); grp.add(ln); edges.push(ln); }
    const gl = labelSprite('TRACE GRAPH · why it answered · MOCK', 3.0, 0.26, 26, '#ffd98a'); gl.position.set(0.8, 4.0, -8.6); grp.add(gl);
    const cards = []; for (let k = 0; k < 3; k++) { const cv = boardCanvas(256, 160); const g = cv.g; g.fillStyle = '#0b0d14'; g.fillRect(0, 0, 256, 160); g.strokeStyle = d.accent; g.lineWidth = 4; g.strokeRect(2, 2, 252, 156); g.fillStyle = '#9fd2e4'; g.font = '700 30px ui-sans-serif,system-ui,sans-serif'; g.fillText('[' + (k + 1) + ']', 14, 44); g.fillStyle = '#eef1fa'; g.font = '500 20px ui-sans-serif,system-ui,sans-serif'; g.fillText(['risk snapshot', 'route status', 'platform_facts.md'][k], 14, 84); g.fillStyle = '#aab3d0'; g.fillText(['3 s old (mock)', '41 s old (mock)', 'document, no age'][k], 14, 118); cv.t.needsUpdate = true;
      const c = boardMesh(cv, 0.9, 0.56, 5.4, 1.4 + k * 0.7, -3.0 - k * 0.3, -Math.PI / 2 + 0.3); grp.add(c); cards.push(c); }
    for (let k = 0; k < 3; k++) { M(new THREE.BoxGeometry(0.7, 0.7 + k * 0.3, 0.7), metal, 6.2, (0.7 + k * 0.3) / 2, -7.0 - k * 0.9); const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([cards[k].position, V(6.2, 0.7 + k * 0.3, -7.0 - k * 0.9)]), lineMat(d.accent, 0.5)); grp.add(ln); }
    room.update = (t, reduced) => { const n = reduced ? nodes.length : 1 + Math.floor((t * 0.8) % (nodes.length + 3)); nodes.forEach((o, i) => { o.visible = i < n; }); edges.forEach((e, i) => { e.visible = i < n - 1; }); cards.forEach((c, k) => { c.position.y = 1.4 + k * 0.7 + (reduced ? 0 : Math.sin(t + k) * 0.05); }); };
  } else if (id === 'operations') {
    Object.assign(st, { lane0: [0.0, -3.0], lane2: [4.6, -3.0], look_lane2: [4.6, -4.6], board: [1.6, -6.8], look_board: [1.6, -9.6], console: [4.4, -6.2], look_console: [5.6, -7.0] });
    desk(5.0, -7.0, -0.4);
    const blocks = []; for (let l = 0; l < 3; l++) { M(new THREE.BoxGeometry(6.0, 0.05, 0.42), metal, 2.4, 0.5 + l * 0.0, -4.0 - l * 0.6); M(new THREE.BoxGeometry(6.0, 0.012, 0.03), trim, 2.4, 0.53, -4.0 - l * 0.6 + 0.2);
      for (let k = 0; k < 3; k++) { const b = M(new THREE.BoxGeometry(0.5, 0.26, 0.32), new THREE.MeshStandardMaterial({ color: l === 2 ? 0x5a5f70 : acc.clone().multiplyScalar(0.7), emissive: acc.clone().multiplyScalar(l === 2 ? 0 : 0.2) }), 0, 0.66, -4.0 - l * 0.6); blocks.push([b, l, k]); } }
    const ll = labelSprite('JOB LANES · queued, running, held · MOCK', 3.2, 0.26, 26, '#ffd98a'); ll.position.set(2.4, 1.4, -5.4); grp.add(ll);
    B = boardCanvas(900, 500); grp.add(boardMesh(B, 4.4, 2.45, 1.6, 1.9, -9.9));
    room.drawBoard = (t, reduced) => { const g = B.g, W = 900, H = 500; boardFrame(g, W, H, 'STATUS BOARD', d.accent); g.strokeStyle = '#8fcdb6'; g.lineWidth = 4; g.beginPath(); for (let i = 0; i <= 200; i++) { const u = i / 200; const ph = (u * 3 - (reduced ? 0 : t * 0.6)) % 1; const pk = Math.abs(((ph % 1) + 1) % 1 - 0.5) < 0.03 ? -1 : 0; const y = 150 + (pk ? -60 * Math.sin(u * 300) : 0); i ? g.lineTo(40 + u * 820, y) : g.moveTo(40, y); } g.stroke();
      g.fillStyle = '#aab3d0'; g.font = '500 20px ui-sans-serif,system-ui,sans-serif'; g.fillText('heartbeat (mock)', 40, 210);
      const rows = [['●', 'host resources', 'OK (mock)', '#8fcdb6'], ['▲', 'price feed', 'STALE 2 min (mock)', '#f5c26b'], ['—', 'gpu', 'UNMEASURED: no reading', '#aab3d0'], ['●', 'model vendor', 'answering (mock)', '#8fcdb6']];
      rows.forEach(([sh, n, v, c], i) => { const y = 270 + i * 52; g.fillStyle = c; g.font = '700 26px ui-sans-serif,system-ui,sans-serif'; g.fillText(sh, 40, y); g.fillStyle = '#eef1fa'; g.font = '500 24px ui-sans-serif,system-ui,sans-serif'; g.fillText(n, 80, y); g.fillStyle = c; g.fillText(v, 380, y); }); B.t.needsUpdate = true; };
    room.update = (t, reduced) => { blocks.forEach(([b, l, k]) => { b.position.x = reduced ? -0.2 + k * 1.6 : l === 2 ? -0.2 + k * 1.6 : -0.4 + (((t * (0.5 + l * 0.3)) + k * 2) % 5.6); }); if (!room._b || t - room._b > 0.25) { room._b = t; room.drawBoard(t, reduced); } };
  } else {
    Object.assign(st, { ledger: [1.4, -6.6], look_ledger: [1.4, -9.6], chain: [3.6, -3.2], look_chain: [3.6, -4.8], chain2: [5.0, -3.4], look_chain2: [5.2, -4.8] });
    B = boardCanvas(900, 560); grp.add(boardMesh(B, 4.4, 2.75, 1.4, 2.0, -9.9));
    const links = []; for (let k = 0; k < 6; k++) { const l = M(new THREE.TorusGeometry(0.26, 0.05, 8, 24), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.8), metalness: 0.8, roughness: 0.3, emissive: acc.clone().multiplyScalar(0.15) }), 2.4 + k * 0.6, 1.3, -4.9); l.rotation.y = k % 2 ? Math.PI / 2 : 0; links.push(l);
      const hs = labelSprite('#' + (0x3f1a + k * 0x91).toString(16) + '…', 0.6, 0.18, 22, '#aab3d0'); hs.position.set(2.4 + k * 0.6, 1.75, -4.9); grp.add(hs); }
    M(new THREE.BoxGeometry(4.2, 0.9, 0.6), metal, 3.9, 0.45, -4.9);
    const cl = labelSprite('HASH CHAIN · each entry links the last · MOCK', 3.2, 0.26, 26, '#ffd98a'); cl.position.set(3.9, 2.15, -4.9); grp.add(cl);
    const entries = [['●', 'read risk snapshot', 'DONE'], ['■', 'raise leverage to 1:500', 'REFUSED: outside approved tools'], ['●', 'propose tighter limit', 'PROPOSED, awaiting approver'], ['●', 'open simulation room', 'DONE'], ['■', 'place live order', 'REFUSED: live trading off'], ['●', 'read feed health', 'DONE'], ['●', 'explain route', 'DONE'], ['■', 'delete audit entry', 'REFUSED: ledger is append-only']];
    room.drawBoard = (t, reduced) => { const g = B.g, W = 900, H = 560; boardFrame(g, W, H, 'DECISION LEDGER', d.accent); g.save(); g.beginPath(); g.rect(0, 90, W, H - 120); g.clip(); const off = reduced ? 0 : (t * 18) % (entries.length * 56);
      for (let r = 0; r < entries.length * 2; r++) { const [sh, a, res] = entries[r % entries.length]; const y = 140 + r * 56 - off; if (y < 90 || y > H) continue; const bad = sh === '■'; g.fillStyle = bad ? '#ff9aa6' : '#8fcdb6'; g.font = '700 26px ui-sans-serif,system-ui,sans-serif'; g.fillText(sh, 36, y); g.fillStyle = '#eef1fa'; g.font = '500 23px ui-sans-serif,system-ui,sans-serif'; g.fillText(a, 76, y); g.fillStyle = bad ? '#ff9aa6' : '#aab3d0'; g.fillText(res, 430, y); }
      g.restore(); g.fillStyle = '#aab3d0'; g.font = '500 19px ui-sans-serif,system-ui,sans-serif'; g.fillText('■ and the word REFUSED mark a refusal; colour is never the only signal.', 36, H - 18); B.t.needsUpdate = true; };
    room.update = (t, reduced) => { links.forEach((l, k) => { l.position.y = 1.3 + (reduced ? 0 : Math.max(0, Math.sin(t * 2 - k * 0.6)) * 0.08); }); if (!room._b || t - room._b > 0.15) { room._b = t; room.drawBoard(t, reduced); } };
  }
  room.stations = st;
  d.residents.forEach((def, i) => { const R = makeResident(def, d, i, doc); R.stations = st; const first = def.plan[0][1]; const s = st[first] || [0, 0]; R.root.position.set(s[0] + (i ? 0.3 : 0), 0, s[1]); room.residents.push(R); grp.add(R.root); });
  room.residents[0].peer = room.residents[1]; room.residents[1].peer = room.residents[0];
  if (room.drawBoard) room.drawBoard(0, true);
  return room;
}
function showRoom(id) { activeRoom = id; for (const [k, r] of Object.entries(rooms)) { r.grp.visible = k === id; for (const R of r.residents) R.root.visible = S.residentsOn && Q.level < 2; } }
function drawInterior(h) {
  const d = DEPTS[h.id]; const { cvs, tex } = interiorPanel; const g = cvs.getContext('2d'); const W = cvs.width, H = cvs.height; g.clearRect(0, 0, W, H);
  g.strokeStyle = d.accent; g.lineWidth = 3; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.stroke(); drawGlyph(g, d.glyph, H * 0.16, H * 0.2, H * 0.2, '#eef1fa');
  g.fillStyle = COL.text; g.font = '600 ' + H * 0.13 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = H * 0.016 + 'px'; g.fillText(d.word, H * 0.32, H * 0.25);
  g.fillStyle = COL.dim; g.font = '500 ' + H * 0.06 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '1px'; g.fillText('DEPARTMENT · repo: ai/departments ' + d.repo, H * 0.32, H * 0.36);
  g.font = '500 ' + H * 0.07 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = COL.text; g.letterSpacing = '0px';
  const y = wrap(g, d.duty + ' In the product this room hosts the existing "' + d.dest + '", read-only.', W * 0.05, H * 0.52, W * 0.9, H * 0.09);
  g.fillStyle = COL.dim; wrap(g, 'Residents: ' + d.residents.map((r) => r.name + ' (' + r.spec.agent_id + ')').join(', ') + '. Read-only tools; every action goes through the ToolBus.', W * 0.05, y + H * 0.11, W * 0.9, H * 0.08);
  g.fillStyle = '#ffd98a'; g.font = '600 ' + H * 0.055 + 'px ui-sans-serif,system-ui,sans-serif'; g.fillText('PROTOTYPE ROOM. MOCK CONTENT AND MOCK AGENTS. NOTHING HERE IS LIVE.', W * 0.05, H * 0.94);
  tex.needsUpdate = true;
}
/* ---------- the agent card: AgentSpec field names, MOCK ---------- */
let agentCardOpener = null;
function openAgentCard(R, trigger, focus = true) {
  const sp = R.def.spec; const el = $('#agentCard'); $('#acTitle').textContent = R.def.name + ' · ' + R.dept.word;
  const dl = $('#acFields'); dl.replaceChildren();
  for (const k of ['agent_id', 'purpose', 'owner', 'model_route', 'allowed_tools', 'tier', 'max_budget', 'timeout_seconds', 'memory_policy', 'stop_condition', 'version', 'status']) { const dt = document.createElement('dt'); dt.textContent = k; const dd = document.createElement('dd'); dd.textContent = Array.isArray(sp[k]) ? sp[k].join(', ') + ' (all READ_ONLY)' : String(sp[k]); dl.append(dt, dd); }
  $('#acNote').textContent = (sp.realId ? 'agent_id, owner, purpose, tier and stop_condition are from ai/agent/specs/chat.py; the rest is illustrative. ' : 'MOCK agent: invented for this prototype; the tool names are real READ_ONLY department actions. ') + 'Every action goes through the ToolBus. Nothing here can write.';
  agentCardOpener = trigger || null; el.hidden = false; if (focus) $('#acClose').focus({ preventScroll: true }); say('Agent card: ' + R.def.name + ', ' + sp.agent_id + ', tier read-only, mock.');
}
function closeAgentCard() { const el = $('#agentCard'); if (el.hidden) return; el.hidden = true; if (agentCardOpener && agentCardOpener.isConnected) agentCardOpener.focus({ preventScroll: true }); agentCardOpener = null; }
