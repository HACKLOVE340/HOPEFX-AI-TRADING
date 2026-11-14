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
function camsFor(ev) { if (!ev) return []; return CAMS.filter((c) => c.events.includes(ev.id) || (Math.abs(c.lat - ev.lat) < 3 && Math.abs(c.lon - ev.lon) < 3)); }
function incidentOpen(evId, why) { const host = $('#incident'); if (!host) return null;
  if (S.data === 'denied') { host.hidden = false; INC.open = true; $('#incBody').replaceChildren(para('Refused: the incident view is super admin only (PRESENCE_ROLE). Nothing is shown.', 'refused')); $('#incTitle').textContent = 'Incident view'; INC.log.push('refused: role'); return { refused: true }; }
  const ev = GEO.events.find((e) => e.id === evId) || GEO.events[0]; INC.event = ev; INC.cams = camsFor(ev).map((c) => c.id); INC.open = true; INC.opened = performance.now(); INC.hl = null; INC.prompt = null; host.hidden = false; renderIncident();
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
  g.fillStyle = 'rgba(122,136,180,0.45)'; g.strokeStyle = 'rgba(201,210,255,0.7)'; for (const ring of LAND_RINGS) { g.beginPath(); ring.forEach(([lo, la], i) => { const [x, y] = xy(la, lo); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill('evenodd'); g.stroke(); }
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
  const o = $('#incOpen'); if (o) o.addEventListener('click', () => incidentOpen(WMAP.sel || 'mock-3', 'button')); }
