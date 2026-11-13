/* ---------- interiors: a designed room per department, built in metres (scaled by U), with an operable board ---------- */
let interiorPanel = null, interiorLamp = null;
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
  const lamp = new THREE.PointLight(0xd0d6e6, 120, 26, 1.3); lamp.position.set(1.5, 6.6, -4.5); interior.add(lamp); interiorLamp = lamp;
  const motes = new Float32Array(240 * 3); for (let i = 0; i < 240; i++) { motes[i * 3] = (Math.random() - 0.5) * 22; motes[i * 3 + 1] = Math.random() * 7; motes[i * 3 + 2] = 5 - Math.random() * 18; }
  const mp = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(motes, 3)), new THREE.PointsMaterial({ color: COL.hi, size: 0.04, map: glowTexture('#ffffff', '#9aa8ff', 32), transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false })); interior.add(mp); interior.userData.motes = mp;
  for (const h of HOUSES) rooms[h.id] = buildRoom(h.id, DEPTS[h.id]);
  showRoom(null);
}
function boardCanvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return { c, g: c.getContext('2d'), t }; }
function buildRoom(id, d) {
  const style = ROOM_STYLE[d.kind]; const acc = new THREE.Color(d.accent);
  const grp = new THREE.Group(); grp.scale.setScalar(U); interior.add(grp);
  const room = { id, kind: d.kind, d, grp, residents: [], st: {}, col: [], update: null, data: null, doc: null, boardMesh: null };
  const metal = new THREE.MeshStandardMaterial({ color: 0x1c1f27, metalness: 0.7, roughness: 0.36 }), dark = new THREE.MeshStandardMaterial({ color: 0x101217, metalness: 0.5, roughness: 0.5 });
  const trim = new THREE.MeshBasicMaterial({ color: acc }), glow = new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.4).multiplyScalar(1.2) });
  const M = (geo, mat, x, y, z, ry = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.y = ry; grp.add(m); return m; };
  const box = (w, h, dd, x, y, z, mat = metal, collide = true, ry = 0) => { const m = M(new THREE.BoxGeometry(w, h, dd), mat, x, y, z, ry); if (collide) { const hw = (ry ? dd : w) / 2, hd = (ry ? w : dd) / 2; room.col.push([x - hw, x + hw, z - hd, z + hd]); } return m; };
  // shell: floor, back and side walls with panels, cornice light coves, a coffered ceiling with light panels
  const fl = M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.z1 - ROOM.z0), new THREE.MeshStandardMaterial({ map: floorTexture(style, d.accent), metalness: style.fm, roughness: style.fr }), 0, 0, (ROOM.z0 + ROOM.z1) / 2); fl.rotation.x = -Math.PI / 2; fl.userData.floor = true; room.floor = fl;
  const wt = wallTexture(style); const wallM = new THREE.MeshStandardMaterial({ map: wt, metalness: 0.45, roughness: 0.55, side: THREE.DoubleSide });
  M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.h), wallM, 0, ROOM.h / 2, ROOM.z0);
  for (const sx of [-1, 1]) { const w = M(new THREE.PlaneGeometry(ROOM.z1 - ROOM.z0, ROOM.h), wallM, sx * ROOM.x1, ROOM.h / 2, (ROOM.z0 + ROOM.z1) / 2); w.rotation.y = -sx * Math.PI / 2; }
  for (const [x, z, ry, len] of [[0, ROOM.z0 + 0.03, 0, ROOM.x1 - ROOM.x0], [ROOM.x0 + 0.03, (ROOM.z0 + ROOM.z1) / 2, Math.PI / 2, ROOM.z1 - ROOM.z0], [ROOM.x1 - 0.03, (ROOM.z0 + ROOM.z1) / 2, Math.PI / 2, ROOM.z1 - ROOM.z0]]) {
    M(new THREE.BoxGeometry(len, 0.03, 0.03), glow, x, ROOM.h - 0.12, z, ry); M(new THREE.BoxGeometry(len, 0.12, 0.05), dark, x, 0.06, z, ry); M(new THREE.BoxGeometry(len, 0.015, 0.02), trim, x, 0.13, z, ry); }
  for (const x of [-3.2, 3.2]) box(0.3, ROOM.h, 0.25, x, ROOM.h / 2, ROOM.z0 + 0.12, dark, false);
  const ceil = M(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.z1 - ROOM.z0), new THREE.MeshStandardMaterial({ color: 0x0f1015, metalness: 0.4, roughness: 0.6, side: THREE.DoubleSide }), 0, ROOM.h, (ROOM.z0 + ROOM.z1) / 2); ceil.rotation.x = Math.PI / 2;
  for (let i = -1; i <= 1; i++) for (let j = 0; j < 3; j++) { const lp = M(new THREE.PlaneGeometry(1.6, 0.9), new THREE.MeshBasicMaterial({ color: new THREE.Color(style.light).multiplyScalar(0.9), side: THREE.DoubleSide }), i * 2.8, ROOM.h - 0.01, -4.6 + j * 2.4); lp.rotation.x = Math.PI / 2; }
  // department sign on the back wall and an EXIT sign at the front left (walk onto the marker, press Esc, or use Leave)
  const sign = M(new THREE.PlaneGeometry(2.0, 0.5), new THREE.MeshBasicMaterial({ map: signTexture(d), transparent: true }), -2.6, 2.75, ROOM.z0 + 0.04);
  room.st.exit = [-3.9, 2.1];
  { const c = document.createElement('canvas'); c.width = 256; c.height = 96; const g = c.getContext('2d'); g.fillStyle = '#0b0d12'; g.fillRect(0, 0, 256, 96); g.strokeStyle = '#eef1fa'; g.lineWidth = 4; g.strokeRect(3, 3, 250, 90); g.fillStyle = '#eef1fa'; g.font = '700 40px ui-sans-serif,system-ui,sans-serif'; g.textBaseline = 'middle'; g.fillText('← EXIT', 22, 40); g.font = '500 20px ui-sans-serif,system-ui,sans-serif'; g.fillStyle = '#aab3d0'; g.fillText('or press Esc', 26, 74); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    M(new THREE.PlaneGeometry(0.8, 0.3), new THREE.MeshBasicMaterial({ map: t }), -3.9, 2.0, 2.1); M(new THREE.CylinderGeometry(0.02, 0.02, 1.85, 8), metal, -3.9, 0.92, 2.08);
    const ring = M(new THREE.RingGeometry(0.42, 0.5, 48), new THREE.MeshBasicMaterial({ color: 0xeef1fa, side: THREE.DoubleSide }), -3.9, 0.012, 2.1); ring.rotation.x = -Math.PI / 2; }
  // lounge (rest area) in the front right corner: bench, low table, planter, label
  box(1.7, 0.45, 0.5, 3.6, 0.225, 1.3, metal); box(0.6, 0.4, 0.6, 3.6, 0.2, 0.55, dark); M(new THREE.CylinderGeometry(0.22, 0.18, 0.6, 16), dark, 4.4, 0.3, 0.2); M(new THREE.SphereGeometry(0.32, 14, 10), new THREE.MeshStandardMaterial({ color: 0x2c3a34, roughness: 0.8 }), 4.4, 0.85, 0.2);
  room.col.push([4.1, 4.7, -0.1, 0.5]); room.st.rest = [3.6, 1.62]; room.st.look_rest = [3.6, 0];
  const rl = labelSprite('REST AREA', 0.9, 0.18, 30, '#aab3d0'); rl.position.set(3.6, 1.0, 1.0); grp.add(rl);
  // the board: large, on the back wall, drawn from the same data the HTML console shows
  const B = boardCanvas(1280, 640); const bm = M(new THREE.PlaneGeometry(3.6, 1.8), new THREE.MeshBasicMaterial({ map: B.t }), 0.9, 1.75, ROOM.z0 + 0.06); bm.userData = { kind: 'board', id };
  M(new THREE.BoxGeometry(3.7, 1.9, 0.04), dark, 0.9, 1.75, ROOM.z0 + 0.03); M(new THREE.BoxGeometry(3.7, 0.02, 0.06), trim, 0.9, 0.79, ROOM.z0 + 0.05);
  room.boardMesh = bm; room.B = B; room.st.board = [0.9, -4.9]; room.st.look_board = [0.9, ROOM.z0];
  room.doc = new THREE.Mesh(new THREE.PlaneGeometry(0.16, 0.21), new THREE.MeshBasicMaterial({ color: 0xe8ecf6, side: THREE.DoubleSide })); room.doc.position.set(0, -0.06, 0.06); room.doc.rotation.x = -1.2;
  const desk = (x, z, w = 1.6) => { box(w, 0.75, 0.7, x, 0.375, z, metal); box(w + 0.02, 0.02, 0.72, x, 0.76, z, trim, false); const scr = M(new THREE.PlaneGeometry(w * 0.45, 0.32), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.6) }), x - w * 0.18, 1.0, z - 0.2); const scr2 = M(new THREE.PlaneGeometry(w * 0.35, 0.32), new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.45) }), x + w * 0.24, 1.0, z - 0.2); return [scr, scr2]; };
  const lab = (txt, x, y, z) => { const s = labelSprite(txt, 1.6, 0.16, 26, '#ffd98a'); s.position.set(x, y, z); grp.add(s); return s; };
  if (d.kind === 'sim') {
    desk(2.6, -1.6); Object.assign(room.st, { console: [2.6, -2.35], look_console: [2.6, 0], field: [0.6, -2.4], look_field: [-0.7, -2.9], shelf: [3.7, -3.6], look_shelf: [4.6, -3.6] });
    box(1.5, 0.1, 1.5, -0.7, 0.05, -2.9, dark); const bars = new THREE.InstancedMesh(new THREE.BoxGeometry(0.18, 1, 0.18), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.75), emissive: acc.clone().multiplyScalar(0.25), metalness: 0.3, roughness: 0.5 }), 36); bars.position.set(-0.7, 0.1, -2.9); grp.add(bars); room.col.push([-1.5, 0.1, -3.7, -2.1]);
    box(0.5, 2.0, 1.6, 4.5, 1.0, -3.6, metal); for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(0.04, 0.06, 1.4), trim, 4.24, 0.4 + k * 0.45, -3.6);
    lab('WHAT-IF FIELD · SIMULATED', -0.7, 1.75, -2.9);
    room.update = (t, reduced) => { const dd = room.data; for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) { const k = clamp(dd.step / 6 - (i + j) * 0.04, 0.03, 1); const h = Math.max(0.02, barH(i, j) * 0.6 * k * (dd.rows[Math.min(5, i)].sel ? 1.25 : 1)); _m4.compose(V((i - 2.5) * 0.22, h / 2, (j - 2.5) * 0.22), new THREE.Quaternion(), V(1, h, 1)); bars.setMatrixAt(i * 6 + j, _m4); } bars.instanceMatrix.needsUpdate = true; };
  } else if (d.kind === 'matrix') {
    desk(2.4, -1.5); const stamp = M(new THREE.CylinderGeometry(0.06, 0.08, 0.16, 16), trim, 2.8, 0.92, -1.45);
    Object.assign(room.st, { desk: [2.4, -2.25], look_desk: [2.4, 0], queue: [3.6, -3.2], look_queue: [4.5, -3.2] });
    box(0.7, 0.95, 2.6, 4.4, 0.475, -3.2, metal); const cards = []; for (let k = 0; k < 5; k++) { cards.push(M(new THREE.BoxGeometry(0.32, 0.03, 0.24), new THREE.MeshStandardMaterial({ color: 0xd8dceb, roughness: 0.6 }), 4.4, 0.97, -2.1 - k * 0.5)); }
    lab('REVIEW QUEUE · MOCK', 4.4, 1.5, -3.2);
    room.update = (t, reduced) => { stamp.position.y = 0.92 + (reduced ? 0 : Math.max(0, Math.sin(t * 3)) * 0.18); const pend = room.data.rows.filter((r) => r.state === 'pending').length; cards.forEach((c, k) => { c.visible = k < pend; c.position.z = reduced ? -2.1 - k * 0.5 : -2.0 - ((k * 0.5 + t * 0.12) % 2.4); }); };
  } else if (d.kind === 'graph') {
    Object.assign(room.st, { graph: [0.9, -2.6], look_graph: [-0.6, -3.2], cards: [2.7, -1.6], look_cards: [3.5, -1.6], sources: [3.4, -4.0], look_sources: [4.4, -4.6] });
    box(1.2, 0.5, 1.2, -0.6, 0.25, -3.2, dark); const nodes = [], edges = []; const NP = [[-0.5, 0.3], [-0.2, 0.6], [-0.2, 0.15], [0.15, 0.75], [0.15, 0.4], [0.15, 0.05], [0.5, 0.55], [0.5, 0.2], [0.8, 0.4]];
    for (const [x, y] of NP) nodes.push(M(new THREE.SphereGeometry(0.05, 12, 8), new THREE.MeshBasicMaterial({ color: '#eef6ff' }), x - 0.75, 0.9 + y, -3.2));
    for (const [a, b] of [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [4, 6], [5, 7], [6, 8], [7, 8]]) { const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([nodes[a].position, nodes[b].position]), lineMat(d.accent, 0.8)); grp.add(ln); edges.push(ln); }
    for (let k = 0; k < 3; k++) { box(0.45, 1.05, 0.35, 3.5, 0.525, -1.0 - k * 0.65, metal); M(new THREE.BoxGeometry(0.5, 0.32, 0.03), glow, 3.5, 1.15, -1.0 - k * 0.65 + 0.12); }
    for (let k = 0; k < 3; k++) box(0.6, 0.7 + k * 0.35, 0.6, 4.4, (0.7 + k * 0.35) / 2, -4.0 - k * 0.7, dark);
    lab('TRACE GRAPH · MOCK', -0.6, 1.95, -3.2); lab('CITATIONS', 3.5, 1.6, -1.6);
    room.update = (t, reduced) => { const sel = room.data.rows.findIndex((r) => r.sel); const n = room.data.built; nodes.forEach((o, i) => { o.visible = i < n; o.scale.setScalar(i === sel ? 1.8 : 1); }); edges.forEach((e, i) => { e.visible = i < n - 1; }); };
  } else if (d.kind === 'status') {
    desk(3.0, -1.3); Object.assign(room.st, { lane0: [-1.6, -2.0], look_lane0: [0.2, -2.9], lane2: [2.0, -2.0], look_lane2: [0.2, -2.9], console: [3.0, -2.05], look_console: [3.0, 0] });
    const blocks = []; for (let l = 0; l < 3; l++) { box(3.6, 0.85, 0.36, 0.2, 0.425, -2.6 - l * 0.42, metal, l === 0); M(new THREE.BoxGeometry(3.6, 0.01, 0.03), trim, 0.2, 0.86, -2.6 - l * 0.42 + 0.17);
      for (let k = 0; k < 3; k++) blocks.push([M(new THREE.BoxGeometry(0.3, 0.16, 0.22), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.7), emissive: acc.clone().multiplyScalar(0.2) }), 0, 0.94, -2.6 - l * 0.42), l, k]); }
    room.col.push([-1.6, 2.0, -3.6, -2.4]); lab('JOB LANES · MOCK', 0.2, 1.4, -3.0);
    room.update = (t, reduced) => { const dd = room.data; blocks.forEach(([b, l, k]) => { const lane = dd.lanes[l]; const held = lane.paused; b.material.emissiveIntensity = held ? 0.1 : 1; if (!reduced && !held) lane.pos = (lane.pos || 0) + 0.0; b.position.x = held || reduced ? -1.2 + k * 0.9 : -1.4 + (((t * (0.35 + l * 0.15)) + k * 1.2) % 3.6); }); };
  } else {
    Object.assign(room.st, { chain: [1.6, -3.3], look_chain: [1.6, -2.6], chain2: [2.6, -3.3], look_chain2: [2.6, -2.6], archive: [3.7, -4.4], look_archive: [4.6, -4.4] });
    box(2.4, 0.8, 0.5, 2.0, 0.4, -2.6, metal); const links = []; for (let k = 0; k < 6; k++) { const l = M(new THREE.TorusGeometry(0.12, 0.025, 8, 20), new THREE.MeshStandardMaterial({ color: acc.clone().multiplyScalar(0.85), metalness: 0.8, roughness: 0.3, emissive: acc.clone().multiplyScalar(0.15) }), 1.0 + k * 0.4, 0.95, -2.6); l.rotation.y = k % 2 ? Math.PI / 2 : 0; links.push(l); }
    for (let k = 0; k < 3; k++) box(0.55, 1.9, 0.9, 4.45, 0.95, -3.4 - k * 0.95, metal); lab('HASH CHAIN · MOCK', 2.0, 1.35, -2.6);
    room.update = (t, reduced) => { const sel = room.data.rows.findIndex((r) => r.sel); links.forEach((l, k) => { l.position.y = 0.95 + (reduced ? 0 : Math.max(0, Math.sin(t * 2 - k * 0.6)) * 0.04); l.scale.setScalar(k === sel % 6 && sel >= 0 ? 1.4 : 1); }); };
  }
  room.data = makeBoardData(d); drawBoard(room);
  for (let i = 0; i < 4; i++) { const b = makeBody(d); b.root.visible = false; grp.add(b.root); const R = Object.assign(b, { agent: null, step: 0, stepT: 0, phase: i * 1.3, state: 'idle', act: 'idle', task: null, greetAt: null, idx: residents.length, room: id }); b.hit.userData = { kind: 'resident', idx: residents.length }; residents.push(R); room.residents.push(R); }
  return room;
}
function showRoom(id) { activeRoom = id; for (const [k, r] of Object.entries(rooms)) { r.grp.visible = k === id; } if (id) { const st = ROOM_STYLE[rooms[id].kind]; interiorLamp.color.setHex(st.light); assignBodies(id); } }
function drawInterior() { /* the department board replaced the M6 info panel; kept as a no-op for callers */ }

/* ---------- board data, the 3D board, and the HTML console that operates it (legible and keyboard-operable) ---------- */
function makeBoardData(d) {
  const k = d.kind; const D = { kind: k, filter: 'all', sort: 'default', undo: [], built: 9, step: 2, lanes: [{ name: 'ingest', paused: false }, { name: 'train', paused: false }, { name: 'report', paused: false }] };
  if (k === 'sim') D.rows = [['S-1', '1.0x', '0.25%'], ['S-2', '1.5x', '0.25%'], ['S-3', '1.0x', '0.50%'], ['S-4', '2.0x', '0.50%'], ['S-5', '1.5x', '1.00%'], ['S-6', '2.0x', '1.00%']].map(([id, stop, risk], i) => ({ id, a: 'stop ' + stop, b: 'risk ' + risk, c: 'simulated drawdown ' + (2 + i * 1.7).toFixed(1) + '%', v: 2 + i * 1.7, state: 'ready', more: 'Formula only (barH). SIMULATED: not your account and not a forecast.' }));
  if (k === 'matrix') D.rows = [['P-1', 'balanced route', 'research', 'pending'], ['P-2', 'deep route', 'ops', 'pending'], ['P-3', 'fast route', 'chat', 'allowed'], ['P-4', 'model bundle (review)', 'research', 'denied'], ['P-5', 'deep route', 'chat', 'pending']].map(([id, a, b, state], i) => ({ id, a, b: 'for ' + b, c: '', v: i, state, more: 'Proposal to change who may use ' + a + '. MOCK: a person decides; nothing is granted here.' }));
  if (k === 'graph') D.rows = [['T-1', 'read the question', '[0] chat turn', 'now'], ['T-2', 'read risk snapshot', '[1] risk snapshot', '3 s (mock)'], ['T-3', 'read route status', '[2] route status', '41 s (mock)'], ['T-4', 'check platform facts', '[3] platform_facts.md', 'document'], ['T-5', 'compose answer', '[1][2][3]', 'now']].map(([id, a, b, c], i) => ({ id, a, b, c, v: i, state: 'shown', more: 'Step ' + (i + 1) + ' of the trace. Source ' + b + ', age ' + c + '. MOCK trace.' }));
  if (k === 'status') D.rows = [['J-1', 'ingest', 'price feed refresh', 'running'], ['J-2', 'ingest', 'news fetch', 'queued'], ['J-3', 'train', 'nightly retrain', 'held'], ['J-4', 'report', 'daily report', 'running'], ['J-5', 'train', 'drift check', 'queued'], ['J-6', 'report', 'incident digest', 'queued']].map(([id, lane, a, state], i) => ({ id, lane, a, b: 'lane ' + lane, c: '', v: i, state, more: 'Mock job. Pausing a lane holds its jobs on this page only.' }));
  if (k === 'ledger') D.rows = [['E-1', 'read risk snapshot', 'done'], ['E-2', 'raise leverage to 1:500', 'refused'], ['E-3', 'propose tighter limit', 'proposed'], ['E-4', 'open simulation room', 'done'], ['E-5', 'place live order', 'refused'], ['E-6', 'delete audit entry', 'refused'], ['E-7', 'propose report schedule', 'proposed']].map(([id, a, state], i) => ({ id, a, b: '#' + (0x3f1a + i * 0x91).toString(16) + '…', c: '', v: i, state, more: state === 'refused' ? 'Refused and logged. Reason: outside the approved read-only tools or live trading is off. MOCK entry.' : 'Entry links to the previous hash. MOCK entry.' }));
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
function drawBoard(room) {
  const { g, c, t } = room.B; const W = c.width, H = c.height, D = room.data, d = room.d; g.clearRect(0, 0, W, H);
  g.fillStyle = '#0a0b10'; g.fillRect(0, 0, W, H); g.strokeStyle = d.accent; g.lineWidth = 6; g.strokeRect(3, 3, W - 6, H - 6);
  drawGlyph(g, d.glyph, 54, 52, 52, '#eef1fa'); g.fillStyle = '#eef1fa'; g.font = '700 46px ui-sans-serif,system-ui,sans-serif'; g.textBaseline = 'middle'; g.fillText(d.word + ' BOARD', 100, 54);
  g.fillStyle = '#ffd98a'; g.font = '700 28px ui-sans-serif,system-ui,sans-serif'; g.fillText('MOCK', W - 110, 54);
  g.fillStyle = '#aab3d0'; g.font = '500 26px ui-sans-serif,system-ui,sans-serif'; g.fillText('filter: ' + D.filter + '   sort: ' + D.sort + (D.kind === 'sim' ? '   step ' + D.step + ' of 6' : '') + (D.kind === 'status' ? '   lanes: ' + D.lanes.map((l) => l.name + (l.paused ? ' ⏸' : ' ▶')).join('  ') : ''), 40, 110);
  const rs = visibleRows(D).slice(0, 7);
  rs.forEach((r, i) => { const y = 170 + i * 64; if (r.sel) { g.fillStyle = 'rgba(200,210,240,0.14)'; g.fillRect(24, y - 30, W - 48, 58); g.strokeStyle = '#eef1fa'; g.lineWidth = 3; g.strokeRect(24, y - 30, W - 48, 58); }
    g.fillStyle = '#eef1fa'; g.font = '700 32px ui-sans-serif,system-ui,sans-serif'; g.fillText((r.sel ? '▶ ' : '') + r.id, 40, y); g.font = '500 30px ui-sans-serif,system-ui,sans-serif'; g.fillText(r.a, 190, y); g.fillStyle = '#aab3d0'; g.fillText(r.b, 610, y);
    const st = rowState(D, r); const bad = /refused|denied|held|paused/.test(st), ok = /done|allowed|approved|running|shown/.test(st); g.fillStyle = bad ? '#ff9aa6' : ok ? '#8fcdb6' : '#f5c26b'; g.font = '700 28px ui-sans-serif,system-ui,sans-serif'; g.fillText(STATE_SHAPE[st] || st.toUpperCase(), 930, y); });
  if (!rs.length) { g.fillStyle = '#aab3d0'; g.font = '500 30px ui-sans-serif,system-ui,sans-serif'; g.fillText('No rows match this filter.', 40, 200); }
  g.fillStyle = '#aab3d0'; g.font = '500 22px ui-sans-serif,system-ui,sans-serif'; g.fillText('Operate it from the room console (right). Every state carries a shape and a word.', 40, H - 26); t.needsUpdate = true;
}
