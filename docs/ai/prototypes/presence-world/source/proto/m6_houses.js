/* ============================================================
   M6: THE FIVE HOUSES ARE DEPARTMENTS. Each has its own exterior silhouette, a sign that carries a WORD and a SHAPE (never colour
   alone), an accent inside the navy/charcoal palette, its own room, and two resident agents with different roles and activities.
   Grounded in the repository (read-only): department keys and READ_ONLY action names are from ai/departments/__init__.py; card field
   names are AgentSpec's (ai/agent/registry.py). Every card is MOCK, every tool listed is READ_ONLY, and every action goes through the
   ToolBus in the product. Only hopefx.assistant.chat is a real agent id (ai/agent/specs/chat.py); the others are invented for the mock.
   ============================================================ */
const MOCK_SPEC = (o) => Object.assign({ model_route: 'gateway:reasoning (mock)', tier: 'READ_ONLY', max_budget: 3, timeout_seconds: 120, memory_policy: 'session', version: '1 (mock)', status: 'approved (mock)' }, o);
const DEPTS = {
  simulation: { word: 'SIMULATION', repo: 'research_intelligence', accent: '#8fa6e0', glyph: 'bars', dest: 'Simulation workspace',
    duty: 'Runs what-if models on synthetic inputs and labels every result SIMULATED.',
    sentence: 'We run what-if models on synthetic inputs; every result is labelled a simulation, never your account.',
    residents: [
      { name: 'Model Analyst', anim: 'type', spec: MOCK_SPEC({ agent_id: 'mock.research_intelligence.model_analyst', purpose: 'Run what-if backtests and walk-forward checks on synthetic inputs and report them as simulations.', owner: 'dept:research_intelligence', allowed_tools: ['research_intelligence.run_backtest', 'research_intelligence.walk_forward_validate'], stop_condition: 'report written, or the budget is spent' }),
        plan: [['go', 'console'], ['do', 'type', 5], ['go', 'field'], ['do', 'point', 3], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'console'], ['do', 'type', 3]] },
      { name: 'Research Scout', anim: 'read', spec: MOCK_SPEC({ agent_id: 'mock.research_intelligence.research_scout', purpose: 'Score the market regime and gather news context for a what-if run.', owner: 'dept:research_intelligence', allowed_tools: ['research_intelligence.score_regime', 'research_intelligence.fetch_market_news'], stop_condition: 'context summarised, or the budget is spent' }),
        plan: [['go', 'shelf'], ['do', 'read', 4], ['go', 'timeline'], ['do', 'inspect', 3], ['go', 'shelf'], ['do', 'read', 3]] },
    ] },
  governance: { word: 'MODEL GOVERNANCE', repo: 'risk_compliance + system_ops', accent: '#b2a8e2', glyph: 'shield', dest: 'Model governance workspace',
    duty: 'Reviews who may use which model; it can check and report, not grant.',
    sentence: 'We review who may use which model; we can check and report, and a person grants access.',
    residents: [
      { name: 'Compliance Guard', anim: 'stamp', spec: MOCK_SPEC({ agent_id: 'mock.risk_compliance.compliance_guard', purpose: 'Check requests against the risk gate and mark the result on the review queue; it cannot change a limit.', owner: 'dept:risk_compliance', allowed_tools: ['risk_compliance.check_drawdown', 'risk_compliance.validate_position_size'], stop_condition: 'queue item marked, or the budget is spent' }),
        plan: [['go', 'desk'], ['do', 'stamp', 4], ['go', 'matrix'], ['do', 'point', 2.5], ['go', 'desk'], ['do', 'stamp', 3]] },
      { name: 'Service Warden', anim: 'read', spec: MOCK_SPEC({ agent_id: 'mock.system_ops.service_warden', purpose: 'Report which model is serving, whether anything is promoted, and why not.', owner: 'dept:system_ops', allowed_tools: ['system_ops.model_serving', 'system_ops.service_health'], stop_condition: 'status reported, or the budget is spent' }),
        plan: [['go', 'queue'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'queue'], ['do', 'inspect', 3]] },
    ] },
  transparency: { word: 'TRANSPARENCY', repo: 'assistant + memory_ops', accent: '#9fd2e4', glyph: 'eye', dest: 'Transparency workspace',
    duty: 'Explains why the assistant answered: the trace it followed and the sources it cited.',
    sentence: 'We show why an answer was given: the steps it took and the source behind each claim.',
    residents: [
      { name: 'Chat Assistant', anim: 'point', spec: { agent_id: 'hopefx.assistant.chat', purpose: "Answer a signed-in user's chat turn, looking things up with read-only tools.", owner: 'platform:assistant', model_route: 'gateway:reasoning', allowed_tools: ['assistant.market_chart', 'assistant.risk_status', 'assistant.account_balance', 'assistant.platform_status', 'assistant.recent_incidents'], tier: 'READ_ONLY', max_budget: 3, timeout_seconds: 600, memory_policy: 'session', stop_condition: 'final answer, or the tool-call budget is spent', version: '1', status: 'approved (shown as mock here)', realId: true },
        plan: [['go', 'graph'], ['do', 'point', 4], ['go', 'cards'], ['do', 'open', 3], ['go', 'graph'], ['do', 'point', 3]] },
      { name: 'Recall Warden', anim: 'read', spec: MOCK_SPEC({ agent_id: 'mock.memory_ops.recall_warden', purpose: 'Recall the workspace notes a citation points to and report how fresh they are.', owner: 'dept:memory_ops', allowed_tools: ['memory_ops.recall_workspace', 'memory_ops.memory_health'], stop_condition: 'citation resolved, or the budget is spent' }),
        plan: [['go', 'cards'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'sources'], ['do', 'inspect', 3]] },
    ] },
  operations: { word: 'OPERATIONS', repo: 'system_ops + data_ops', accent: '#8fcdb6', glyph: 'pulse', dest: 'Operations workspace',
    duty: 'Monitors jobs and health: host resources, vendor reachability and feed freshness.',
    sentence: 'We watch jobs and health: host resources, which vendors answer, and how fresh each feed is.',
    residents: [
      { name: 'Resource Watch', anim: 'patrol', spec: MOCK_SPEC({ agent_id: 'mock.system_ops.resource_watch', purpose: 'Report CPU, memory, disk and recent failures, with unmeasured values kept as absent.', owner: 'dept:system_ops', allowed_tools: ['system_ops.host_resources', 'system_ops.recent_failures'], stop_condition: 'snapshot reported, or the budget is spent' }),
        plan: [['go', 'lane0'], ['go', 'lane2'], ['do', 'inspect', 2.5], ['go', 'board'], ['do', 'point', 2.5], ['go', 'lane0'], ['do', 'inspect', 2]] },
      { name: 'Feed Warden', anim: 'type', spec: MOCK_SPEC({ agent_id: 'mock.data_ops.feed_warden', purpose: 'Check feed health and list stale sources; it never restarts a feed.', owner: 'dept:data_ops', allowed_tools: ['data_ops.feed_health', 'data_ops.stale_sources'], stop_condition: 'stale list reported, or the budget is spent' }),
        plan: [['go', 'console'], ['do', 'type', 5], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'console'], ['do', 'type', 3]] },
    ] },
  audit: { word: 'AUDIT', repo: 'platform_engineering + data_ops', accent: '#d2c4a6', glyph: 'chain', dest: 'Audit workspace',
    duty: 'Records what was done and what was refused, in an append-only hash-chained ledger.',
    sentence: 'We record what was done and what was refused; refusals are entries, never hidden.',
    residents: [
      { name: 'Code Auditor', anim: 'read', spec: MOCK_SPEC({ agent_id: 'mock.platform_engineering.code_auditor', purpose: 'Walk the code, the AI’s own included, and report findings with evidence.', owner: 'dept:platform_engineering', allowed_tools: ['platform_engineering.walk_code', 'platform_engineering.scan_secrets'], stop_condition: 'findings reported, or the budget is spent' }),
        plan: [['go', 'ledger'], ['do', 'read', 4], ['go', 'peer'], ['do', 'give', 1.6], ['go', 'ledger'], ['do', 'read', 3]] },
      { name: 'Quality Auditor', anim: 'inspect', spec: MOCK_SPEC({ agent_id: 'mock.data_ops.quality_auditor', purpose: 'Check that each ledger link verifies and list the sources that are stale.', owner: 'dept:data_ops', allowed_tools: ['data_ops.stale_sources', 'platform_engineering.check_broken_imports'], stop_condition: 'chain verified, or the budget is spent' }),
        plan: [['go', 'chain'], ['do', 'inspect', 4], ['go', 'chain2'], ['do', 'stamp', 2.5], ['go', 'chain'], ['do', 'inspect', 2]] },
    ] },
};
const ACT_WORD = { type: 'working at the console', read: 'reading a document', point: 'pointing at the display', stamp: 'marking an entry', inspect: 'inspecting', give: 'handing over a document', open: 'presenting', walk: 'walking', wave: 'greeting the visitor', idle: 'waiting' };
/* the department glyph: a SHAPE that carries the meaning without colour */
function drawGlyph(g, kind, x, y, s, col) {
  g.save(); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = Math.max(2, s * 0.09); g.lineCap = 'round';
  if (kind === 'bars') { for (let i = 0; i < 4; i++) { const h = s * (0.3 + 0.17 * i); g.fillRect(x - s / 2 + i * s * 0.27, y + s / 2 - h, s * 0.18, h); } }
  if (kind === 'shield') { g.beginPath(); g.moveTo(x, y - s / 2); g.lineTo(x + s * 0.42, y - s * 0.3); g.lineTo(x + s * 0.36, y + s * 0.15); g.quadraticCurveTo(x, y + s * 0.55, x, y + s * 0.55); g.quadraticCurveTo(x, y + s * 0.55, x - s * 0.36, y + s * 0.15); g.lineTo(x - s * 0.42, y - s * 0.3); g.closePath(); g.stroke(); g.beginPath(); g.moveTo(x - s * 0.16, y); g.lineTo(x - s * 0.02, y + s * 0.14); g.lineTo(x + s * 0.2, y - s * 0.12); g.stroke(); }
  if (kind === 'eye') { g.beginPath(); g.moveTo(x - s / 2, y); g.quadraticCurveTo(x, y - s * 0.45, x + s / 2, y); g.quadraticCurveTo(x, y + s * 0.45, x - s / 2, y); g.stroke(); g.beginPath(); g.arc(x, y, s * 0.14, 0, 7); g.fill(); }
  if (kind === 'pulse') { g.beginPath(); g.moveTo(x - s / 2, y); g.lineTo(x - s * 0.2, y); g.lineTo(x - s * 0.08, y - s * 0.38); g.lineTo(x + s * 0.06, y + s * 0.34); g.lineTo(x + s * 0.18, y); g.lineTo(x + s / 2, y); g.stroke(); }
  if (kind === 'chain') { for (let i = 0; i < 3; i++) { g.beginPath(); g.ellipse(x - s * 0.3 + i * s * 0.3, y, s * 0.2, s * 0.12, 0, 0, 7); g.stroke(); } }
  g.restore();
}
function signTexture(d, w = 768, h = 192) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
  g.fillStyle = 'rgba(6,7,11,0.92)'; roundRect(g, 2, 2, w - 4, h - 4, 18); g.fill(); g.strokeStyle = d.accent; g.lineWidth = 3; roundRect(g, 2, 2, w - 4, h - 4, 18); g.stroke();
  drawGlyph(g, d.glyph, h * 0.5, h * 0.5, h * 0.55, '#e8ecf8');
  g.fillStyle = '#eef1fa'; g.font = '600 ' + h * 0.3 + 'px ' + 'ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = h * 0.03 + 'px'; g.textBaseline = 'middle'; g.fillText(d.word, h * 0.95, h * 0.42);
  g.fillStyle = '#ffd98a'; g.font = '600 ' + h * 0.13 + 'px ui-sans-serif,system-ui,sans-serif'; g.letterSpacing = '2px'; g.fillText('DEPARTMENT · MOCK · READ-ONLY', h * 0.95, h * 0.76);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function silhouetteTexture() { // a small dark humanoid drawn once; used at lit windows so residents are glimpsed from outside
  const c = document.createElement('canvas'); c.width = 64; c.height = 128; const g = c.getContext('2d'); g.fillStyle = 'rgba(4,5,8,0.95)';
  g.beginPath(); g.arc(32, 22, 11, 0, 7); g.fill(); roundRect(g, 18, 36, 28, 46, 9); g.fill(); g.fillRect(20, 78, 10, 46); g.fillRect(34, 78, 10, 46); g.fillRect(9, 40, 8, 36); g.fillRect(47, 40, 8, 36);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
const houseObjs = [];
function buildHouses() {
  const arch = new THREE.Shape(); arch.moveTo(-0.5, 0); arch.lineTo(-0.5, 0.85); arch.absarc(0, 0.85, 0.5, Math.PI, 0, true); arch.lineTo(0.5, 0); arch.lineTo(-0.5, 0);
  const archGeo = new THREE.ShapeGeometry(arch, 24); const silT = silhouetteTexture();
  const metal = new THREE.MeshStandardMaterial({ color: 0x15171d, metalness: 0.75, roughness: 0.4, envMapIntensity: 0.9 });
  const metal2 = new THREE.MeshStandardMaterial({ color: 0x1d2028, metalness: 0.8, roughness: 0.32, envMapIntensity: 1.1 });
  for (const h of HOUSES) {
    const d = DEPTS[h.id]; const acc = new THREE.Color(d.accent); const trim = new THREE.MeshBasicMaterial({ color: acc.clone().multiplyScalar(0.85) });
    const g = new THREE.Group(); g.position.set(h.x, 0, h.z); g.lookAt(0, 0, 8);
    const M = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); g.add(m); return m; };
    const windows = [];
    const win = (x, y, z, w = 0.45, hh = 0.8) => { const wm = M(new THREE.PlaneGeometry(w, hh), new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.55).multiplyScalar(0.9) }), x, y, z); const sil = new THREE.Mesh(new THREE.PlaneGeometry(hh * 0.32, hh * 0.64), new THREE.MeshBasicMaterial({ map: silT, transparent: true, depthWrite: false })); sil.position.set(0, -hh * 0.17, 0.01); wm.add(sil); windows.push({ sil, w, ph: x * 3 + y }); return wm; };
    if (h.id === 'simulation') { // a lab block with offset terraces and an observatory dome
      M(new THREE.BoxGeometry(4.0, 2.6, 3.0), metal, 0, 1.3, 0); M(new THREE.BoxGeometry(2.8, 1.2, 2.4), metal2, -0.5, 3.2, -0.2, 0, 0.12); M(new THREE.BoxGeometry(1.8, 0.9, 1.8), metal, 0.7, 4.2, -0.3, 0, -0.2);
      M(new THREE.SphereGeometry(1.25, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2), metal2, 0.6, 4.65, -0.3); M(new THREE.BoxGeometry(0.16, 1.0, 2.5), trim, 0.6, 5.2, -0.3, 0, 0, 0.0);
      for (const x of [-1.3, 1.3]) win(x, 1.6, 1.51); win(-0.5, 3.25, 1.0, 0.9, 0.5);
      M(new THREE.BoxGeometry(4.05, 0.05, 3.05), trim, 0, 2.62, 0);
    } else if (h.id === 'governance') { // a stepped ziggurat with a central spire and a gate ring
      M(new THREE.BoxGeometry(4.2, 1.3, 3.2), metal, 0, 0.65, 0); M(new THREE.BoxGeometry(3.2, 1.2, 2.5), metal2, 0, 1.9, -0.2); M(new THREE.BoxGeometry(2.2, 1.2, 1.8), metal, 0, 3.1, -0.35);
      M(new THREE.ConeGeometry(0.55, 4.2, 4), metal2, 0, 5.8, -0.35, 0, Math.PI / 4); const ring = M(new THREE.TorusGeometry(1.6, 0.07, 8, 64), trim, 0, 4.4, -1.0); ring.userData.spin = 0.2;
      for (const y of [1.31, 2.51, 3.71]) M(new THREE.BoxGeometry(y < 2 ? 4.25 : y < 3 ? 3.25 : 2.25, 0.04, 0.04), trim, 0, y, y < 2 ? 1.61 : y < 3 ? 1.06 : 0.56);
      win(-1.4, 0.8, 1.61, 0.4, 0.7); win(1.4, 0.8, 1.61, 0.4, 0.7); win(0, 3.15, 0.56, 0.7, 0.5);
    } else if (h.id === 'transparency') { // a glass prism with a lit core: you can see inside
      const glass = new THREE.MeshStandardMaterial({ color: 0x2a3550, metalness: 0.2, roughness: 0.08, transparent: true, opacity: 0.34, envMapIntensity: 1.6, depthWrite: false, side: THREE.DoubleSide });
      const pr = M(new THREE.CylinderGeometry(2.3, 2.3, 6.4, 3, 1), glass, 0, 3.2, -0.2, 0, Math.PI); pr.renderOrder = 2;
      const ed = new THREE.LineSegments(new THREE.EdgesGeometry(pr.geometry), new THREE.LineBasicMaterial({ color: acc })); ed.position.copy(pr.position); ed.rotation.copy(pr.rotation); g.add(ed);
      M(new THREE.CylinderGeometry(0.12, 0.12, 5.8, 12), new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.5) }), 0, 3.0, -0.4);
      for (let i = 0; i < 6; i++) M(new THREE.SphereGeometry(0.12, 12, 8), new THREE.MeshBasicMaterial({ color: '#eef6ff' }), Math.sin(i * 2.1) * 0.8, 1.0 + i * 0.85, -0.4 + Math.cos(i * 2.1) * 0.5);
      M(new THREE.BoxGeometry(3.0, 0.3, 2.2), metal, 0, 0.15, 0.2);
      win(-0.9, 1.3, 0.95, 0.5, 0.9); win(0.9, 1.3, 0.95, 0.5, 0.9);
    } else if (h.id === 'operations') { // a cluster of towers, masts and a turning beacon ring
      M(new THREE.CylinderGeometry(1.15, 1.25, 5.4, 24), metal, 0, 2.7, -0.2); M(new THREE.CylinderGeometry(0.8, 0.85, 3.8, 20), metal2, -1.6, 1.9, 0.1); M(new THREE.CylinderGeometry(0.7, 0.75, 3.0, 20), metal2, 1.6, 1.5, 0.2);
      const bc = M(new THREE.TorusGeometry(1.35, 0.06, 8, 64), trim, 0, 5.0, -0.2, Math.PI / 2); bc.userData.spin = 0.6; bc.userData.tilt = true;
      for (const [x, hh] of [[0.35, 2.4], [-0.4, 1.7]]) M(new THREE.CylinderGeometry(0.03, 0.05, hh, 6), metal2, x, 5.4 + hh / 2, -0.3);
      M(new THREE.SphereGeometry(0.1, 10, 8), new THREE.MeshBasicMaterial({ color: '#ffffff' }), 0.35, 6.65, -0.3);
      for (let k = 0; k < 4; k++) M(new THREE.BoxGeometry(2.36, 0.035, 0.035), trim, 0, 1.0 + k * 1.15, 1.02);
      win(-1.6, 2.1, 0.95, 0.4, 0.7); win(1.6, 1.7, 0.95, 0.4, 0.7);
    } else { // audit: a heavy vault with vertical ribs and a chain of links across the facade
      M(new THREE.BoxGeometry(4.4, 3.2, 3.0), metal, 0, 1.6, 0); M(new THREE.BoxGeometry(4.8, 0.45, 3.3), metal2, 0, 3.4, 0); M(new THREE.BoxGeometry(3.4, 0.8, 2.4), metal, 0, 4.0, -0.2);
      for (let k = -2; k <= 2; k++) M(new THREE.BoxGeometry(0.16, 3.0, 0.2), metal2, k * 0.95, 1.5, 1.55);
      for (let k = 0; k < 5; k++) { const ln = M(new THREE.TorusGeometry(0.2, 0.04, 6, 20), trim, -0.8 + k * 0.4, 2.95, 1.62, 0, k % 2 ? Math.PI / 2 : 0); ln.scale.set(1.3, 0.8, 1); }
      win(-1.45, 1.7, 1.66, 0.36, 0.7); win(1.45, 1.7, 1.66, 0.36, 0.7);
    }
    const sign = M(new THREE.PlaneGeometry(2.6, 0.65), new THREE.MeshBasicMaterial({ map: signTexture(d), transparent: true }), 0, h.id === 'audit' ? 3.4 : 2.95, h.id === 'audit' ? 1.67 : h.id === 'governance' ? 1.63 : h.id === 'transparency' ? 1.0 : h.id === 'operations' ? 1.2 : 1.53);
    if (h.id === 'governance') sign.position.y = 1.0, sign.position.z = 1.62, sign.scale.setScalar(0.85);
    if (h.id === 'audit') sign.position.y = 3.4, sign.position.z = 1.68;
    const door = new THREE.Mesh(archGeo, new THREE.MeshBasicMaterial({ color: acc.clone().lerp(new THREE.Color('#ffffff'), 0.4), transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, depthWrite: false }));
    door.scale.set(0.8, 0.95, 1); door.position.set(0, 0, h.id === 'transparency' ? 1.32 : h.id === 'operations' ? 1.26 : h.id === 'audit' ? 1.68 : h.id === 'governance' ? 1.62 : 1.52); g.add(door);
    const doorSil = new THREE.Mesh(new THREE.PlaneGeometry(0.34, 0.68), new THREE.MeshBasicMaterial({ map: silT, transparent: true, depthWrite: false })); doorSil.position.set(0.12, 0.36, door.position.z + 0.01); g.add(doorSil); windows.push({ sil: doorSil, w: 0.5, ph: 7, door: true });
    const base = new THREE.Mesh(new THREE.TorusGeometry(2.6, 0.022, 8, 80), new THREE.MeshBasicMaterial({ color: acc, transparent: true, opacity: 0.5 })); base.rotation.x = Math.PI / 2; base.position.y = 0.03; g.add(base);
    const hit = new THREE.Mesh(new THREE.BoxGeometry(4.2, 9, 3.6), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 4.5; hit.userData = { kind: 'house', id: h.id }; g.add(hit);
    world.add(g); g.updateMatrixWorld(true);
    houseObjs.push({ def: h, dept: d, group: g, door, base, hit, windows, front: g.localToWorld(V(0, 0, 3.2)), step: g.localToWorld(V(0, 0, 2.0)), label: mkLabel(d.word, d.duty.split(':')[0].split(';')[0], V(h.x, 9.2, h.z)) });
  }
}
function animateHouses(t, dt) {
  const show = S.residentsOn && Q.level < 1 && S.motion === 'full';
  for (const ho of houseObjs) {
    for (const w of ho.windows) { w.sil.visible = S.residentsOn && Q.level < 2; if (show) w.sil.position.x = w.door ? 0.12 + Math.sin(t * 0.3 + w.ph) * 0.06 : Math.sin(t * 0.25 + w.ph) * w.w * 0.32; }
    if (S.motion === 'full') ho.group.traverse((o) => { if (o.userData.spin) { if (o.userData.tilt) o.rotation.z += dt * o.userData.spin; else o.rotation.y += dt * o.userData.spin; } });
  }
}

/* ---------- residents: small procedural humanoids (not a GLB: ten skinned characters would cost memory and frame rate) ---------- */
const residents = []; let rooms = {}; let activeRoom = null;
function labelTex(lines, w = 512, h = 150) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const draw = (ls) => { g.clearRect(0, 0, w, h); g.fillStyle = 'rgba(5,6,10,0.86)'; roundRect(g, 2, 2, w - 4, h - 4, 16); g.fill(); g.textBaseline = 'middle';
    ls.forEach(([txt, col, sz], i) => { g.fillStyle = col; g.font = '600 ' + sz + 'px ui-sans-serif,system-ui,sans-serif'; g.fillText(txt, 14, 26 + i * 34); }); t.needsUpdate = true; };
  draw(lines); return { tex: t, draw };
}
function makeResident(def, d, idx, doc) {
  const root = new THREE.Group(); const S0 = 1.55; root.scale.setScalar(S0);
  const suit = new THREE.MeshStandardMaterial({ color: 0x272b36, metalness: 0.45, roughness: 0.5 });
  const skin = new THREE.MeshStandardMaterial({ color: 0xaeb5c8, metalness: 0.25, roughness: 0.45 });
  const acc = new THREE.MeshBasicMaterial({ color: new THREE.Color(d.accent) });
  const P = (geo, mat, par, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); par.add(m); return m; };
  const hips = new THREE.Group(); hips.position.y = 0.92; root.add(hips);
  const torso = new THREE.Group(); hips.add(torso);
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
  const L = labelTex([[def.name, '#eef1fa', 26], [def.spec.agent_id, '#aab3d0', 20], ['read-only · mock · ' + ACT_WORD.idle, '#ffd98a', 20]]);
  const lbl = new THREE.Sprite(new THREE.SpriteMaterial({ map: L.tex, transparent: true, depthWrite: false, depthTest: false })); lbl.scale.set(1.25, 0.37, 1); lbl.position.y = 2.05; lbl.renderOrder = 9; root.add(lbl);
  const hit = new THREE.Mesh(new THREE.BoxGeometry(0.8, 2.0, 0.8), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = 1.0; hit.userData = { kind: 'resident', idx: residents.length }; root.add(hit);
  const R = { def, dept: d, root, hips, torso, neck, shL, shR, elL, elR, handL, handR, hpL, hpR, knL, knR, doc, L, lbl, hit, step: 0, stepT: 0, act: 'idle', phase: idx * 1.3, greetT: 0, greetAt: null, peer: null, stations: null, lastWord: '', idx: residents.length };
  if (idx === 0) handR.add(doc);
  residents.push(R); return R;
}
function setResidentWord(R, w) { const word = ACT_WORD[w] || w; if (R.lastWord === word) return; R.lastWord = word; R.L.draw([[R.def.name, '#eef1fa', 26], [R.def.spec.agent_id, '#aab3d0', 20], ['read-only · mock · ' + word, '#ffd98a', 20]]); }
function poseResident(R, act, t, w) { // w = walk amount 0..1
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
  R.shL.rotation.set(...aL); R.shR.rotation.set(...aR); R.elL.rotation.x = eL; R.elR.rotation.x = eR; R.torso.rotation.x = tor; R.neck.rotation.x = nk; R.hips.position.y = 0.92 - hip;
}
function residentTarget(R) { const st = R.def.plan[R.step % R.def.plan.length]; if (st[0] !== 'go') return null; if (st[1] === 'peer') { const p = R.peer.root.position; return V(p.x + 0.85, 0, p.z + 0.25); } const s = R.stations[st[1]] || [0, 0]; return V(s[0], 0, s[1]); }
function updateResident(R, dt, t, reduced, simple) {
  const p = R.root.position;
  if (reduced) { // reduced motion: a static pose at the first station, and the activity written on the label
    const first = R.def.plan.find((x) => x[0] === 'go' && x[1] !== 'peer'); const s = R.stations[first[1]]; p.set(s[0], 0, s[1]); const doIt = R.def.plan.find((x) => x[0] === 'do');
    const act = R.greetAt ? 'wave' : doIt[1]; poseResident(R, act === 'wave' ? 'idle' : act, 0.5, 0); R.root.rotation.y = R.greetAt ? Math.atan2(R.greetAt.x - p.x, R.greetAt.z - p.z) : (R.stations.face || 0); setResidentWord(R, act); return;
  }
  if (R.greetT > 0) { R.greetT -= dt; const a = Math.atan2(R.greetAt.x - p.x, R.greetAt.z - p.z); R.root.rotation.y += shortest(a - R.root.rotation.y) * Math.min(1, dt * 6); if (!simple) poseResident(R, 'wave', t, 0); setResidentWord(R, 'wave'); if (R.greetT <= 0) R.greetAt = null; return; }
  const st = R.def.plan[R.step % R.def.plan.length];
  if (st[0] === 'go') {
    const tg = residentTarget(R); const dx = tg.x - p.x, dz = tg.z - p.z, dist = Math.hypot(dx, dz);
    if (dist < 0.06) { R.step++; R.stepT = 0; }
    else { const sp = Math.min(dist, 1.05 * dt); p.x += dx / dist * sp; p.z += dz / dist * sp; const a = Math.atan2(dx, dz); R.root.rotation.y += shortest(a - R.root.rotation.y) * Math.min(1, dt * 7); R.phase += dt; if (!simple) poseResident(R, 'walk', R.phase, 1); setResidentWord(R, 'walk'); }
  } else {
    R.stepT += dt; const act = st[1];
    if (act === 'give' && R.peer) { const a = Math.atan2(R.peer.root.position.x - p.x, R.peer.root.position.z - p.z); R.root.rotation.y += shortest(a - R.root.rotation.y) * Math.min(1, dt * 6); if (R.stepT < 0.6 && R.doc.parent !== R.handR) R.handR.add(R.doc); if (R.stepT > st[2] * 0.6 && R.doc.parent === R.handR) R.peer.handR.add(R.doc); }
    else { const aim = R.stations['look_' + R.def.plan[(R.step - 1 + R.def.plan.length) % R.def.plan.length][1]]; if (aim) { const a = Math.atan2(aim[0] - p.x, aim[1] - p.z); R.root.rotation.y += shortest(a - R.root.rotation.y) * Math.min(1, dt * 5); } }
    if (!simple) poseResident(R, act, t + R.phase, 0); setResidentWord(R, act);
    if (R.stepT >= st[2]) { R.step++; R.stepT = 0; }
  }
}
function updateResidents(dt, t) {
  if (!activeRoom || !interior.visible || !S.residentsOn || Q.level >= 2) return;
  const reduced = S.motion === 'reduced', simple = Q.level >= 1;
  for (const R of rooms[activeRoom].residents) updateResident(R, dt, t, reduced, simple);
  if (rooms[activeRoom].update) rooms[activeRoom].update(t, reduced);
}
