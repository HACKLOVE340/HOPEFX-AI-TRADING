/* ---------- M26: planets as geospatial globes. Land outlines are Natural Earth 1:110m (public domain) via world-atlas 2.0.2 (ISC),
   simplified to ~0.8 deg and embedded (no tiles, no network). Events are MOCK fixtures: "MOCK: geo-enrichment not implemented in the app".
   Mapping: lat/lon -> unit sphere x = cos(lat) sin(lon), y = sin(lat), z = cos(lat) cos(lon) (same function as the Risk globe marker). ---------- */
let LAND_RINGS = []; try { LAND_RINGS = JSON.parse(document.getElementById('land-data').textContent).map((r) => { const o = []; for (let i = 0; i < r.length; i += 2) o.push([r[i] / 2, r[i + 1] / 2]); return o; }); } catch (e) { errors.push('land: ' + e.message); }
const geoV = (latDeg, lonDeg, r = 1) => { const la = latDeg * Math.PI / 180, lo = lonDeg * Math.PI / 180; return new THREE.Vector3(r * Math.cos(la) * Math.sin(lo), r * Math.sin(la), r * Math.cos(la) * Math.cos(lo)); };
let LAND_TEX = null;
function landTexture() { if (LAND_TEX) return LAND_TEX; const c = document.createElement('canvas'); c.width = 1024; c.height = 512; const g = c.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, 1024, 512); g.fillStyle = '#fff';
  for (const ring of LAND_RINGS) { g.beginPath(); ring.forEach(([lo, la], i) => { const x = (lo + 180) / 360 * 1024, y = (90 - la) / 180 * 512; i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill('evenodd'); }
  LAND_TEX = new THREE.CanvasTexture(c); LAND_TEX.wrapS = THREE.RepeatWrapping; return LAND_TEX; }
let GEO_LINES = null;
function geoLineGeometries() { if (GEO_LINES) return GEO_LINES; const coast = [], grat = [];
  for (const ring of LAND_RINGS) for (let i = 0; i < ring.length; i++) { const a = ring[i], b = ring[(i + 1) % ring.length]; if (Math.abs(a[0] - b[0]) > 90) continue; const p = geoV(a[1], a[0], 1.004), q = geoV(b[1], b[0], 1.004); coast.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  for (let la = -60; la <= 60; la += 30) for (let lo = -180; lo < 180; lo += 6) { const p = geoV(la, lo, 1.003), q = geoV(la, lo + 6, 1.003); grat.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  for (let lo = -180; lo < 180; lo += 30) for (let la = -84; la < 84; la += 6) { const p = geoV(la, lo, 1.003), q = geoV(la + 6, lo, 1.003); grat.push(p.x, p.y, p.z, q.x, q.y, q.z); }
  const mk = (arr) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); g.computeBoundingSphere(); return g; };
  GEO_LINES = { coast: mk(coast), grat: mk(grat) }; return GEO_LINES; }
// MOCK event fixtures. Categories follow the owner's examples; the security category mirrors the attack-map intents (documentation-range IPs).
const GEO_CATS = { rate: { word: 'Rate decision', col: '#9fb4ff', shape: 'diamond' }, supply: { word: 'Supply disruption', col: '#ffd98a', shape: 'diamond' }, conflict: { word: 'Conflict alert', col: '#ff9a9a', shape: 'diamond' }, attack: { word: 'Attack origin', col: '#ffb27a', shape: 'diamond' } };
const GEO_POOL = [
  ['rate', 'MOCK rate decision fixture', 'North America', 38.9, -77.0, 0.6], ['rate', 'MOCK rate decision fixture', 'Europe', 50.1, 8.7, 0.5], ['rate', 'MOCK rate decision fixture', 'East Asia', 35.7, 139.7, 0.4],
  ['supply', 'MOCK mine output disruption fixture', 'Southern Africa', -26.2, 28.0, 0.7], ['supply', 'MOCK shipping lane disruption fixture', 'Middle East', 26.6, 56.3, 0.8], ['supply', 'MOCK refinery outage fixture', 'South America', -23.5, -46.6, 0.45],
  ['conflict', 'MOCK conflict alert fixture', 'Eastern Europe', 48.5, 35.0, 0.85], ['conflict', 'MOCK conflict alert fixture', 'Horn of Africa', 9.0, 40.0, 0.6], ['conflict', 'MOCK unrest alert fixture', 'South Asia', 28.6, 77.2, 0.5],
  ['attack', 'MOCK probe from 192.0.2.x', 'Western Europe', 52.4, 4.9, 0.55], ['attack', 'MOCK bruteforce from 198.51.100.x', 'South East Asia', 1.35, 103.8, 0.75], ['attack', 'MOCK probe from 203.0.113.x', 'North America', 37.8, -122.4, 0.4],
  ['rate', 'MOCK rate decision fixture', 'Oceania', -33.9, 151.2, 0.35], ['supply', 'MOCK gold vault audit delay fixture', 'Europe', 51.5, -0.1, 0.5], ['conflict', 'MOCK maritime alert fixture', 'East Asia', 22.3, 114.2, 0.65], ['attack', 'MOCK exfil attempt from 198.51.100.x', 'Eastern Europe', 55.8, 37.6, 0.9],
];
const GEO = { events: [], fetchedAt: 0, polls: 0, timer: 0, newIds: new Set(), filter: new Set(Object.keys(GEO_CATS)), windowMin: 0, POLL_S: 15, target: { label: 'platform (mock)', lat: 51.5, lon: -0.1 } };
function geoState() { const st = S.data; if (st === 'denied') return { state: 'denied', reason: 'presence is super admin only (PRESENCE_ROLE); refused, no data' }; if (st === 'unmeasured') return { state: 'not_configured', reason: 'geo feed not configured: geo-enrichment not implemented in the app (MOCK)' }; if (st === 'loading') return { state: 'loading', reason: 'Loading event data...' }; if (st === 'offline') return { state: 'unavailable', reason: 'feed error - retrying in 15 s; last good markers kept and dimmed' };
  const age = (performance.now() - GEO.fetchedAt) / 1000; return age > 3 * GEO.POLL_S || st === 'degraded' ? { state: 'stale', reason: 'last update ' + Math.round(age) + ' s ago (older than 3 polls)' } : { state: 'live', reason: '' }; }
function geoPoll() { // mock poll: same diff as the attack map's marker sync (add / keep / drop), deterministic
  if (S.data === 'offline' || S.data === 'denied' || S.data === 'unmeasured') { geoChanged(); return; }
  const n = Math.min(GEO_POOL.length, 8 + (GEO.polls % 9)); const t0 = Date.now(); const prev = new Set(GEO.events.map((e) => e.id)); const next = [];
  for (let i = 0; i < n; i++) { const k = (i + GEO.polls * 3) % GEO_POOL.length; const [cat, title, region, lat, lon, sev] = GEO_POOL[k]; const id = 'mock-' + k; const old = GEO.events.find((e) => e.id === id);
    next.push(old || { id, cat, title, region, lat, lon, severity: sev, ts: t0 - ((k * 137) % 900) * 1000, source: 'MOCK', mock: true }); }
  GEO.newIds = new Set(next.filter((e) => !prev.has(e.id)).map((e) => e.id)); GEO.events = next; GEO.fetchedAt = performance.now(); GEO.polls++; geoChanged(); }
function geoVisible() { const now = Date.now(); return GEO.events.filter((e) => GEO.filter.has(e.cat) && (!GEO.windowMin || now - e.ts <= GEO.windowMin * 60000)); }
const GEO_LISTENERS = []; function geoChanged() { const st = geoState(); for (const P of planets) if (P.setEvents) P.setEvents(st.state === 'live' || st.state === 'stale' || st.state === 'unavailable' ? geoVisible() : [], st, GEO.newIds); for (const f of GEO_LISTENERS) f(st); }
function geoAgeText() { if (!GEO.fetchedAt) return 'not yet updated'; const s = Math.round((performance.now() - GEO.fetchedAt) / 1000); return 'updated ' + s + ' s ago'; }
function attachGeo(P, o) { // adds land, coastline, graticule and an instanced marker layer to a createPlanet object
  P.uniforms.uGeo.value = 1; P.uniforms.uLandTex.value = landTexture();
  const L = geoLineGeometries(); const coastMat = new THREE.LineBasicMaterial({ color: 0xc9d2ff, transparent: true, opacity: o.coast ?? 0.32, depthWrite: false, fog: false }); const gratMat = new THREE.LineBasicMaterial({ color: 0x8e9ad0, transparent: true, opacity: o.grat ?? 0.12, depthWrite: false, fog: false });
  const coast = new THREE.LineSegments(L.coast, coastMat), grat = new THREE.LineSegments(L.grat, gratMat); coast.raycast = grat.raycast = () => {}; P.spin.add(coast, grat);
  const MAXM = 32; const mk = new THREE.InstancedMesh(new THREE.OctahedronGeometry(o.markR ?? 0.035, 0), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, depthWrite: false, fog: false }), MAXM); mk.count = 0; mk.raycast = () => {}; P.spin.add(mk);
  const ringGeo = new THREE.RingGeometry(0.9, 1, 24); const pulses = []; const tmpM = new THREE.Matrix4(), q = new THREE.Quaternion(), col = new THREE.Color();
  P.geo = { coast, grat, mk, events: [], state: 'loading' };
  P.setEvents = (list, st, newIds) => { const dimAll = st.state === 'unavailable' ? 0.4 : 1; mk.count = Math.min(MAXM, list.length); P.geo.events = list.slice(0, MAXM); P.geo.state = st.state;
    coastMat.opacity = (o.coast ?? 0.32) * (st.state === 'denied' ? 0.3 : 1);
    list.slice(0, MAXM).forEach((e, i) => { const p = geoV(e.lat, e.lon, 1.02); q.setFromUnitVectors(new THREE.Vector3(0, 1, 0), p.clone().normalize()); const s = 0.8 + e.severity * 0.9; tmpM.compose(p, q, new THREE.Vector3(s, s * 1.4, s));
      mk.setMatrixAt(i, tmpM); const age = (Date.now() - e.ts) / 60000; const fade = Math.max(0.25, Math.min(1, 1 - Math.max(0, age - 0.5) / 10)) * dimAll; col.set(GEO_CATS[e.cat].col).multiplyScalar(fade); mk.setColorAt(i, col);
      if (newIds && newIds.has(e.id) && S.motion === 'full' && pulses.length < 8) { const r = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: GEO_CATS[e.cat].col, transparent: true, opacity: 0.8, side: THREE.DoubleSide, depthWrite: false, fog: false })); r.position.copy(geoV(e.lat, e.lon, 1.022)); r.lookAt(r.position.clone().multiplyScalar(2)); r.scale.setScalar(0.04); r.raycast = () => {}; P.spin.add(r); pulses.push({ r, t: 0 }); } });
    mk.instanceMatrix.needsUpdate = true; if (mk.instanceColor) mk.instanceColor.needsUpdate = true; };
  const up0 = P.update; P.update = (dt) => { up0(dt); for (let i = pulses.length - 1; i >= 0; i--) { const pu = pulses[i]; pu.t += dt; const k = pu.t / 1.2; pu.r.scale.setScalar(0.04 * (1 + 2 * k)); pu.r.material.opacity = 0.8 * (1 - k); if (k >= 1) { P.spin.remove(pu.r); pu.r.material.dispose(); pulses.splice(i, 1); } } };
  return P; }
function initGeo() { geoPoll(); GEO.timer = setInterval(geoPoll, GEO.POLL_S * 1000); setInterval(() => { const el = $('#geoAge'); if (el) el.textContent = geoAgeText(); const st = geoState(); const se = $('#geoState'); if (se && se.dataset.s !== st.state) { geoChanged(); } }, 1000); }
