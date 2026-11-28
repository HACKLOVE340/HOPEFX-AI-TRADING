/* ---------- M29b: INCIDENT VIEW - the map, bound to a selected event. MOCK ONLY. 2026-11-27: the mock camera tiles were REMOVED (directive 23 and
   owner decision T0-06 = B): no tile may imply a real feed, so the view shows the map and the incident panel plus an honest, labelled empty
   state for cameras. The prototype opens no webcam, records nothing, stores nothing, identifies no person and tracks no person. A real camera
   view needs the camera privacy design and the privacy impact assessment first. Super admin only. ---------- */
const INC_NO_CAMERA = 'No camera connected. Live view only, consent per session.'; // the empty-state wording the owner asked for
const INC_PLACES = [ // the palette asks for a place by a word; each place maps to a MOCK event
  { place: 'London', words: ['vault', 'rack', 'server', 'london'], event: 'mock-13' },
  { place: 'Southern Africa', words: ['mine', 'gate', 'bay', 'loading', 'africa'], event: 'mock-3' },
  { place: 'South East Asia', words: ['edge', 'asia'], event: 'mock-10' },
  { place: 'Middle East', words: ['port', 'middle east'], event: 'mock-4' },
];
function incPlaceFor(word) { const w = String(word || '').toLowerCase(); return INC_PLACES.find((p) => w && p.words.includes(w)) || INC_PLACES[0]; }
const INC = { open: false, event: null, hl: null, timer: 0, opened: 0, log: [] };
function eventById(id) { const e = GEO.events.find((x) => x.id === id); if (e) return e; const k = +String(id).replace('mock-', ''); const r = GEO_POOL[k]; return r ? { id, cat: r[0], title: r[1], region: r[2], lat: r[3], lon: r[4], severity: r[5], ts: Date.now(), source: 'MOCK', mock: true } : null; }
function incidentOpen(evId, why) { const host = $('#incident'); if (!host) return null;
  if (S.data === 'denied') { host.hidden = false; INC.open = true; $('#incBody').replaceChildren(para('Refused: the incident view is super admin only (PRESENCE_ROLE). Nothing is shown.', 'refused')); $('#incTitle').textContent = 'Incident view'; INC.log.push('refused: role'); return { refused: true }; }
  const ev = eventById(evId) || GEO.events[0]; INC.event = ev; INC.mapClosed = false; INC.open = true; INC.opened = performance.now(); INC.hl = null; host.hidden = false; renderIncident();
  if (WMAP && ev) { WMAP.sel = ev.id; drawWorldMap(); renderMapSel(); }
  clearInterval(INC.timer); INC.timer = setInterval(() => { if (!INC.open) return; const a = $('#incAge'); if (a) a.textContent = 'Opened ' + Math.round((performance.now() - INC.opened) / 1000) + ' s ago · events ' + geoAgeText(); }, S.motion === 'reduced' ? 1000 : 250);
  INC.log.push('open ' + (ev ? ev.id : 'none') + ' via ' + (why || 'select')); say('Incident view: map for ' + (ev ? ev.region : 'this place') + '. ' + INC_NO_CAMERA);
  note('World', 'Incident view', 'Same page', 'In place', 'The map and the incident panel open together. No camera is connected, so no camera tile is drawn.'); return { event: ev && ev.id }; }
function incidentClose(part) { // the map is the only part left, so closing it closes the view
  INC.open = false; INC.mapClosed = part === 'map'; clearInterval(INC.timer); $('#incident').hidden = true; INC.log.push(part === 'map' ? 'close map' : 'close all'); say('Incident view closed.'); return 'closed'; }
function incidentHighlight(id) { INC.hl = id; renderIncHighlights(); drawIncMap(); }
function renderIncHighlights() { const m = $('#incMapBox'); if (m) m.classList.toggle('hl', INC.hl === 'event'); }
function drawIncMap() { const c = $('#incMap'); if (!c || !INC.event) return; const g = c.getContext('2d'), W = c.width, H = c.height, e = INC.event; const span = 40, lo0 = e.lon - span, la0 = e.lat + span / 2;
  const xy = (la, lo) => [(lo - lo0) / (2 * span) * W, (la0 - la) / span * H]; g.fillStyle = '#0b0d18'; g.fillRect(0, 0, W, H); g.strokeStyle = 'rgba(142,154,208,0.25)'; g.lineWidth = 1;
  for (let k = -180; k <= 180; k += 10) { const [x] = xy(0, k); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); } for (let k = -80; k <= 80; k += 10) { const [, y] = xy(k, 0); g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
  g.fillStyle = 'rgba(122,136,180,0.45)'; g.strokeStyle = 'rgba(201,210,255,0.7)'; for (const ring of LAND_RINGS) { if (ring.some(([, la]) => la < -60)) continue; g.beginPath(); ring.forEach(([lo, la], i) => { const [x, y] = xy(la, lo); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill('evenodd'); g.stroke(); } // Antarctica's ring spans the antimeridian; it is out of every crop here
  { const [x, y] = xy(e.lat, e.lon); const s = 9; g.fillStyle = GEO_CATS[e.cat].col; g.beginPath(); g.moveTo(x, y - s); g.lineTo(x + s * 0.7, y); g.lineTo(x, y + s); g.lineTo(x - s * 0.7, y); g.closePath(); g.fill(); if (INC.hl === 'event') { g.strokeStyle = '#fff'; g.lineWidth = 3; g.beginPath(); g.arc(x, y, 16, 0, 7); g.stroke(); } }
  g.fillStyle = '#ffd98a'; g.font = '600 12px ui-sans-serif,system-ui,sans-serif'; g.fillText('MOCK: geo-enrichment not implemented in the app', 8, H - 8); }
function renderIncident() { const ev = INC.event; $('#incTitle').textContent = 'Incident view' + (ev ? ': ' + GEO_CATS[ev.cat].word + ', ' + ev.region : '') + ' (MOCK)';
  const body = $('#incBody'); body.replaceChildren(); const wrap = document.createElement('div'); wrap.className = 'incgrid';
  const mb = document.createElement('figure'); mb.id = 'incMapBox'; mb.className = 'incmap'; mb.tabIndex = 0; mb.setAttribute('aria-label', 'Map of ' + (ev ? ev.region : 'the place') + ' with the event.');
  const c = document.createElement('canvas'); c.id = 'incMap'; c.width = 320; c.height = 200; c.setAttribute('role', 'img'); c.setAttribute('aria-label', ev ? GEO_CATS[ev.cat].word + ' at ' + ev.region + ', severity ' + Math.round(ev.severity * 100) + '%, MOCK' : 'no event'); const cap = document.createElement('figcaption'); cap.textContent = ev ? ev.title + ' · ' + ev.region + ' · source MOCK' : 'No event';
  const x = document.createElement('button'); x.type = 'button'; x.className = 'mini'; x.textContent = 'Close map'; x.id = 'incCloseMap'; x.addEventListener('click', () => incidentClose('map'));
  for (const evn of ['mouseenter', 'focus']) mb.addEventListener(evn, () => incidentHighlight('event')); for (const evn of ['mouseleave', 'blur']) mb.addEventListener(evn, () => incidentHighlight(null));
  mb.append(c, cap, x); wrap.append(mb);
  const nc = document.createElement('div'); nc.id = 'incNoCam'; nc.className = 'incempty'; nc.setAttribute('role', 'status'); const h = document.createElement('strong'); h.textContent = INC_NO_CAMERA;
  const d = document.createElement('p'); d.className = 'muted'; d.textContent = 'Nothing is recorded or stored here, and no webcam is opened. A real camera view is blocked until the camera privacy design and the privacy impact assessment exist (directive 23). (MOCK: a design prototype.)'; nc.append(h, d); wrap.append(nc); body.append(wrap);
  const tl = document.createElement('p'); tl.id = 'incAge'; tl.className = 'muted'; tl.textContent = 'Opened 0 s ago · events ' + geoAgeText(); body.append(tl);
  drawIncMap(); renderIncHighlights(); }
function initIncident() { const c = $('#incCloseAll'); if (!c) return; c.addEventListener('click', () => incidentClose('all')); $('#incident').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); incidentClose('all'); } });
  const o = $('#incOpen'); if (o) o.addEventListener('click', () => incidentOpen(WMAP.sel || 'mock-3', 'button')); }
