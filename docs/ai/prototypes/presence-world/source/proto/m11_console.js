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
  if (D.kind === 'graph' && /(source|cite|citation|why|trace|step)/.test(t)) return { ok: true, text: 'The trace has ' + D.rows.length + ' steps; the answer cites ' + D.rows.filter((r) => /\[\d\]/.test(r.b)).length + ' sources, the oldest a 41 s route status (mock).' };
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
  $('#rcTitle').textContent = d.word + ' BOARD'; $('#rcDuty').textContent = d.duty;
  const fs = $('#rcFilter'), ss = $('#rcSort'); fs.replaceChildren(...FILTERS[D.kind].map((f) => { const o = document.createElement('option'); o.value = f; o.textContent = f; o.selected = f === D.filter; return o; })); ss.replaceChildren(...SORTS[D.kind].map((f) => { const o = document.createElement('option'); o.value = f; o.textContent = f; o.selected = f === D.sort; return o; }));
  const cmds = $('#rcCmds'); cmds.replaceChildren(); const cb = (label, cmd, extra = {}) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = label; for (const [k, v] of Object.entries(extra)) b.setAttribute(k, v); b.addEventListener('click', () => roomCommand(room, cmd)); cmds.appendChild(b); };
  if (D.kind === 'sim') { cb('Step simulation', 'step'); cb('Reset', 'reset'); }
  if (D.kind === 'graph') cb('Rebuild trace', 'rebuild');
  if (D.kind === 'status') for (const l of D.lanes) cb((l.paused ? 'Resume lane ' : 'Pause lane ') + l.name, 'lane:' + l.name, { 'aria-pressed': String(l.paused) });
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
function openConsole() { const el = $('#roomConsole'); el.hidden = false; renderConsole(); }
function closeConsole() { const el = $('#roomConsole'); if (el) el.hidden = true; if (!$('#card').hidden && RC.pendingCard) RC.pendingCard('reject'); }
function initConsole() {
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
function unsummon(capId) {
  const i = SUMMONED.findIndex((s) => s.cap.id === capId); if (i < 0) return false; const s = SUMMONED[i]; if (S.openHouse && S.openHouse.def.id === capId) return false;
  for (const o of [s.ho.group, s.panel, s.trail]) { world.remove(o); o.traverse && o.traverse((x) => { if (x.geometry) x.geometry.dispose(); }); }
  s.ho.label.el.remove(); houseObjs.splice(houseObjs.indexOf(s.ho), 1); const room = rooms[capId]; interior.remove(room.grp); for (const R of room.residents) residents.splice(residents.indexOf(R), 1); residents.forEach((R, k) => { R.idx = k; R.hit.userData.idx = k; });
  delete rooms[capId]; delete DEPTS[capId]; for (const a of ROSTER.list) if (a.sentTo && houseOfDept(a.sentTo) === null) a.sentTo = null; SUMMONED.splice(i, 1); buildMirror(); renderSummonList(); renderRosterCounts(); renderRosterList();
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
