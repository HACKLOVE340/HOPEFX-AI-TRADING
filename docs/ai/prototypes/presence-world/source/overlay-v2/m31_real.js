
/* ---------- M31 (2026-12-01, owner decision "Yes, do it"): REAL readings instead of mocks.
   Appended to the owner's script by tools/rebuild_page.py --overlay; the owner's own lines are not edited. It
   reassigns the page's own seams (readingFor, drawPanel, drawRisk, drawTrace, drawSources, geoPoll, geoState,
   openPanel, agentState) and declares no new top-level name. Sources (MOCK_TO_REAL.md, WIRING_CONTRACT.md):
   GET /api/ai/presence/signals, /api/chat/status, /api/chat/notices, /api/ai-core/presence, /api/ai-core/agents,
   /api/news/geopolitical/events. Every request is a same-origin GET with the signed-in cookie: the page stays
   read-only (directive 15). A value with no measured source says "Unavailable: <why>" or "Unmeasured: <why>";
   nothing falls back to a fixture. Third-party plugin agents stay in the data, HIDDEN. Reviewer controls are
   hidden unless the address ends in #review. ---------- */
(() => {
  const POLL_MS = 15000, TIMEOUT_MS = 10000;
  const R = { panels: {}, geo: { state: 'unavailable', reason: 'reading', events: [] }, agents: null, risk: null, at: 0, polls: 0, requests: [] };
  window.__real = R; // read by the capture script only
  const get = (url) => {
    const ac = new AbortController(); const tm = setTimeout(() => ac.abort(), TIMEOUT_MS); R.requests.push(url);
    return fetch(url, { method: 'GET', credentials: 'same-origin', headers: { Accept: 'application/json' }, signal: ac.signal })
      .then(async (r) => ({ status: r.status, body: r.ok ? await r.json().catch(() => null) : null }))
      .catch((e) => (e && e.name === 'AbortError' ? { timeout_s: TIMEOUT_MS / 1000 } : { network: true }))
      .finally(() => clearTimeout(tm));
  };
  const rd = (state, text, source, at, extra) => Object.assign({ state, text, source, at: at || null }, extra || {});
  const refused = (o, source) => { // presence_adapter.js httpOutcome, same wording
    if (o.network) return rd('unavailable', 'Unavailable: cannot reach the platform', source);
    if (o.timeout_s) return rd('unavailable', 'Unavailable: no answer in ' + o.timeout_s + ' s', source);
    if (o.status === 401) return rd('denied', 'Sign in again', source);
    if (o.status === 403) return rd('denied', 'Super admin only (PRESENCE_ROLE)', source);
    if (o.status === 404) return rd('unavailable', 'Unavailable: route not found on this server', source);
    if (o.status === 429) return rd('unavailable', 'Unavailable: rate limited, retry later', source);
    if (o.status >= 500) return rd('unavailable', 'Unavailable: server error', source);
    if (!o.body) return rd('unavailable', 'Unavailable: unreadable answer', source);
    return null;
  };
  const pct = (x) => (typeof x === 'number' && isFinite(x) ? (Math.round(x * 1000) / 10) + '%' : null);

  function mapAll(sig, chat, core, agents, geo) {
    const P = {};
    // PRESENCE: the ledger's latest event and refusals (signals route)
    const SIG = 'GET /api/ai/presence/signals';
    const sr = refused(sig, SIG);
    if (sr) { P.presence = sr; P.risk = sr; } else {
      const b = sig.body; const le = b.latest_event || {}; const rf = b.refusals || {};
      const n = rf.status === 'measured' && Array.isArray(rf.value) ? rf.value.length : null;
      if (le.status === 'measured') {
        const v = le.value || {}; const what = v.kind || v.event || v.action || v.type || 'decision';
        P.presence = rd('live', 'Latest: ' + what + (n === null ? '' : ' · ' + n + ' refusal' + (n === 1 ? '' : 's') + ' recorded'), SIG, le.at);
      } else P.presence = rd('unmeasured', 'Unmeasured: ' + (le.reason || 'no decision recorded') + (n === null ? '' : ' · ' + n + ' refusals'), SIG, null);
      const rk = b.risk || {};
      if (rk.status === 'measured' && rk.value && typeof rk.value.headroom === 'number') P.risk = rd('live', 'Headroom ' + pct(rk.value.headroom) + ' (' + (rk.value.status || 'status unknown') + ')', SIG + ' risk block', rk.at, { headroom: rk.value.headroom });
      else P.risk = rd('unmeasured', 'Unmeasured: ' + (rk.reason || 'risk headroom is not measured'), SIG + ' risk block', null);
    }
    // MODEL ROUTE: the gateway chain's readiness (chat status) and providers reachable (AI Core presence)
    const CS = 'GET /api/chat/status';
    const cr = refused(chat, CS);
    if (cr) P.route = cr; else {
      const c = chat.body; const reach = core && core.body && core.body.presence && core.body.presence.value;
      const tail = reach && typeof reach.providers_reachable === 'number' ? ' · ' + reach.providers_reachable + ' of ' + reach.providers_total + ' providers reachable' : '';
      P.route = c.ready ? rd('live', 'Ready: ' + (c.backend || 'backend') + ' ' + (c.model || ''), CS, c.checked_at || null)
        : rd('unavailable', 'Unavailable: no model is ready' + tail + (c.fallback && c.fallback.is_language_model === false ? ' · local retrieval answers instead' : ''), CS, c.checked_at || null);
    }
    // AGENTS: registered HOPEFX agents only (plugin agents stay hidden) and the job pool
    const AGS = 'GET /api/ai-core/agents';
    const ar = refused(agents, AGS);
    if (ar) P.agents = ar; else {
      const a = agents.body; const jp = core && core.body && core.body.agents && core.body.agents.value && core.body.agents.value.job_pool;
      const jobs = jp && jp.measured ? ' · ' + jp.running + ' running, ' + jp.queued + ' queued' : ' · job pool unmeasured';
      P.agents = rd('live', a.count + ' registered HOPEFX agent' + (a.count === 1 ? '' : 's') + ', ' + a.approved + ' approved' + jobs, AGS, null);
      R.agents = a.agents || [];
    }
    // MARKET: the feed state the shipped presence already reads (AI Core presence market block); never a quote it lacks
    const CP = 'GET /api/ai-core/presence';
    const crr = refused(core, CP);
    if (crr) { P.market = crr; R.risk = null; } else {
      const m = core.body.market || {}; const v = m.value || {};
      if (v.market_live && v.symbol) P.market = rd(v.freshness === 'healthy' ? 'live' : 'stale', v.symbol + ': feed ' + v.freshness + ' · ' + v.live_count + ' of ' + v.universe_size + ' symbols live', CP + ' market block', null);
      else P.market = rd('unavailable', 'Unavailable: market feed ' + (v.freshness || m.status || 'unknown') + ' (' + (v.sources_up || 0) + ' of ' + (v.sources_total || 0) + ' sources up, ' + (v.quoted_count || 0) + ' quoted)', CP + ' market block', null);
      R.risk = core.body.risk && core.body.risk.value && core.body.risk.value.available ? core.body.risk.value : null;
    }
    // GEOSPATIAL events: only events from a live feed. The route's static fallback list is not a measurement.
    const GE = 'GET /api/news/geopolitical/events';
    const gr = refused(geo, GE);
    if (gr) R.geo = { state: gr.state, reason: gr.text, events: [] }; else {
      const evs = Array.isArray(geo.body.events) ? geo.body.events : [];
      const live = evs.filter((e) => e && e.source && e.source !== 'static_fallback' && Array.isArray(e.coordinates));
      const CAT = { conflict: 'conflict', war: 'conflict', military: 'conflict', terrorism: 'conflict', sanctions: 'supply', trade: 'supply', supply: 'supply', energy: 'supply', monetary: 'rate', central_bank: 'rate', rate: 'rate', cyber: 'attack' };
      if (!live.length) R.geo = { state: 'unavailable', reason: evs.length ? 'Unavailable: no live geopolitical feed (the route returned its static fallback list, ' + evs.length + ' curated entries, not a measurement)' : 'Unavailable: no geopolitical event reached the platform', events: [] };
      else R.geo = { state: 'live', reason: '', events: live.map((e, i) => ({ id: 'real-' + i + '-' + (e.title || '').slice(0, 24), cat: CAT[String(e.event_type).toLowerCase()] || 'conflict', title: e.title || 'event', region: e.region || '', lat: e.coordinates[0], lon: e.coordinates[1], severity: typeof e.risk_score === 'number' ? Math.min(1, e.risk_score / 10) : 0.5, ts: Date.parse(e.timestamp) || Date.now(), source: e.source, mock: false })) };
    }
    return P;
  }

  async function poll() {
    const [sig, chat, core, agents, geo] = await Promise.all(['/api/ai/presence/signals', '/api/chat/status', '/api/ai-core/presence', '/api/ai-core/agents', '/api/news/geopolitical/events'].map(get));
    R.panels = mapAll(sig, chat, core, agents, geo); R.at = Date.now(); R.polls++;
    const states = Object.values(R.panels).map((x) => x.state);
    // The character and the sheets read S.data: drive it from the real readings, not the reviewer switch.
    S.data = states.every((s) => s === 'denied') ? 'denied' : states.every((s) => s === 'unavailable' || s === 'denied') ? 'offline' : 'online';
    const chip = $('#stateChip'); if (chip) chip.textContent = STATE_LABEL[S.data][0] + ' ' + STATE_LABEL[S.data][1] + ' (live readings)';
    geoPoll(); redrawPanels(); refreshMirror(); refreshBanner();
  }

  // ---- panels ----
  const DRAW = { live: ['●', 'LIVE', COL.ok], stale: ['▲', 'STALE', COL.warn], unmeasured: ['—', 'UNMEASURED', COL.dim], unavailable: ['■', 'UNAVAILABLE', COL.dim], denied: ['◆', 'RESTRICTED', COL.bad], reading: ['◌', 'READING', COL.dim] };
  const cur = (id) => R.panels[id] || rd('reading', 'Reading the platform', '');
  readingFor = function (id) { const r = cur(id); return { state: r.state, value: r.state === 'live' || r.state === 'stale' ? r.text : null, source: r.source, at: r.at, ttl_s: POLL_MS / 1000, reason: r.state === 'live' ? '' : r.text }; };
  drawPanel = function (po, t) {
    const p = po.def, c = po.cvs, g = c.getContext('2d'); const W = c.width, H = c.height; g.clearRect(0, 0, W, H);
    const r = cur(p.id); const has = r.state === 'live' || r.state === 'stale'; const [shape, word, col] = DRAW[r.state] || DRAW.reading;
    g.save(); { const sh = g.createLinearGradient(0, 0, W * 0.6, H); sh.addColorStop(0, 'rgba(200,210,240,0.12)'); sh.addColorStop(0.45, 'rgba(200,210,240,0.03)'); sh.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = sh; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.fill(); } g.shadowColor = COL.hue; g.shadowBlur = po.glow * 24; g.strokeStyle = 'rgba(200,208,232,' + (0.16 + po.glow * 0.7) + ')'; g.lineWidth = 2; roundRect(g, 4, 4, W - 8, H - 8, H * 0.05); g.stroke(); { const tg = g.createLinearGradient(0, 0, W, 0); tg.addColorStop(0, 'rgba(230,236,255,0)'); tg.addColorStop(0.3, 'rgba(230,236,255,0.55)'); tg.addColorStop(0.7, 'rgba(230,236,255,0.55)'); tg.addColorStop(1, 'rgba(230,236,255,0)'); g.strokeStyle = tg; g.lineWidth = 2; g.beginPath(); g.moveTo(W * 0.04, 5); g.lineTo(W * 0.96, 5); g.stroke(); } g.restore();
    g.globalAlpha = has ? 1 : 0.8; g.textBaseline = 'alphabetic';
    const pad = W * 0.06; g.fillStyle = COL.text; g.font = '300 ' + H * 0.085 + 'px ' + FONT; g.letterSpacing = H * 0.022 + 'px'; g.fillText(p.title, pad, H * 0.19);
    g.fillStyle = COL.dim; g.font = '300 ' + H * 0.04 + 'px ' + FONT; g.letterSpacing = H * 0.012 + 'px'; g.fillText(p.sub, pad, H * 0.265);
    g.letterSpacing = '0px'; g.font = '500 ' + H * 0.055 + 'px ' + FONT; g.fillStyle = col; g.fillText(shape + '  ' + word, pad, H * 0.36);
    // the value, or the reason there is none; no chart is drawn from a shape that is not data
    g.fillStyle = has ? COL.text : COL.dim; g.font = '500 ' + H * 0.05 + 'px ' + FONT; wrap(g, r.text, pad, H * 0.48, W * 0.58, H * 0.065);
    if (po.mount) po.mount.visible = false; // the market mountain was a MOCK shape
    if (po.globe) { po.globe.group.visible = has && p.kind === 'globe'; po.globe.setData({ marker: { lat: 0.35, lon: 0.6, strength: 0 }, atmosphere: 0.8, cityLights: 0.6 }); }
    g.letterSpacing = H * 0.012 + 'px'; g.font = '300 ' + H * 0.046 + 'px ' + FONT;
    p.words.forEach((w, i) => { g.fillStyle = COL.dim; g.fillText('   ' + w, W * 0.7, H * (0.42 + i * 0.13)); }); // no word is lit: nothing measures which applies
    g.fillStyle = COL.dim; g.font = '500 ' + H * 0.032 + 'px ' + FONT; g.letterSpacing = '0px'; g.fillText(('SOURCE ' + (r.source || 'none')).slice(0, 58), pad, H * 0.93);
    po.tex.needsUpdate = true;
  };
  // ---- sheets the character shows ----
  const sheetNo = (g, W, H, msg) => { g.fillStyle = COL.dim; g.font = '500 ' + H * 0.052 + 'px ' + FONT; wrap(g, msg, W * 0.06, H * 0.42, W * 0.88, H * 0.07); };
  drawRisk = function (g, W, H) {
    sheetFrame(g, W, H, 'RISK HEADROOM', 'READ-ONLY · PAPER ACCOUNT');
    const v = R.risk; if (!v) return sheetNo(g, W, H, cur('risk').text);
    const rows = [['Daily loss', v.daily_loss_pct, v.daily_loss_limit], ['Open risk', v.open_risk_pct, null], ['Drawdown', v.max_drawdown_pct, v.max_drawdown_limit]];
    rows.forEach(([n, used, lim], i) => {
      const y = H * (0.34 + i * 0.2); g.fillStyle = COL.text; g.font = '600 ' + H * 0.055 + 'px ' + FONT; g.fillText(n, W * 0.06, y);
      g.fillStyle = COL.dim; g.font = '500 ' + H * 0.05 + 'px ' + FONT; g.fillText((pct(used) || 'unmeasured') + (lim ? ' used of ' + pct(lim) + ' limit' : ' (no limit reported)'), W * 0.06, y + H * 0.06);
      g.fillStyle = 'rgba(141,150,189,.25)'; roundRect(g, W * 0.06, y + H * 0.085, W * 0.88, H * 0.03, 6); g.fill();
      if (typeof used === 'number' && lim) { g.fillStyle = COL.ok; roundRect(g, W * 0.06, y + H * 0.085, W * 0.88 * Math.min(1, used / lim), H * 0.03, 6); g.fill(); }
    });
    g.fillStyle = COL.dim; g.font = '500 ' + H * 0.04 + 'px ' + FONT; g.fillText('kill switch ' + (v.kill_switch ? 'ACTIVE' : 'off') + ' · source /api/ai-core/presence', W * 0.06, H * 0.9);
  };
  drawTrace = function (g, W, H) { sheetFrame(g, W, H, 'DECISION TRACE', 'WHAT THE ROUTE CHECKED'); sheetNo(g, W, H, 'Unavailable: no decision trace is recorded for the presence yet (' + cur('presence').text + ').'); };
  drawSources = function (g, W, H) {
    sheetFrame(g, W, H, 'SOURCES', 'WHERE EACH FIGURE CAME FROM');
    const age = R.at ? Math.round((Date.now() - R.at) / 1000) + ' s ago' : 'not yet read';
    [['[1]', 'risk', cur('risk').source], ['[2]', 'route', cur('route').source], ['[3]', 'read', age]].forEach(([n, a, b], i) => { const y = H * (0.36 + i * 0.17); g.fillStyle = COL.hi; g.font = '700 ' + H * 0.055 + 'px ' + FONT; g.fillText(n, W * 0.06, y); g.fillStyle = COL.text; g.font = '600 ' + H * 0.052 + 'px ' + FONT; g.fillText(a, W * 0.17, y); g.fillStyle = COL.dim; g.font = '500 ' + H * 0.044 + 'px ' + FONT; g.fillText(String(b || 'none').slice(0, 48), W * 0.17, y + H * 0.06); });
  };
  // ---- geospatial events ----
  geoState = function () { return R.geo.state === 'live' ? { state: 'live', reason: '' } : { state: R.geo.state === 'denied' ? 'denied' : 'unavailable', reason: R.geo.reason }; };
  geoPoll = function () { const prev = new Set(GEO.events.map((e) => e.id)); GEO.events = R.geo.events.slice(); GEO.newIds = new Set(GEO.events.filter((e) => !prev.has(e.id)).map((e) => e.id)); GEO.fetchedAt = performance.now(); GEO.polls++; GEO.target = { label: 'platform', lat: GEO.target.lat, lon: GEO.target.lon }; geoChanged(); };
  if (GEO.timer) { clearInterval(GEO.timer); GEO.timer = 0; } // the mock poll must never run again
  // ---- roster: registered HOPEFX agents only; plugin agents stay in the data, hidden ----
  const hidden = ROSTER.list.filter((a) => a.plugin !== 'hopefx');
  ROSTER.list = ROSTER.list.filter((a) => a.plugin === 'hopefx'); ROSTER.byId = new Map(ROSTER.list.map((a) => [a.id, a])); ROSTER.hiddenPlugins = hidden.length;
  agentState = function (a) { return { state: 'resting', where: a.sentTo || a.home, why: 'registered and approved; no activity is measured for agents yet' }; };
  // Skill leases and peer help are built on the plugin agents and have no store or API (MOCK_TO_REAL J-2..J-4): hidden, not deleted.
  { const more = $('#rosterMore'); if (more) { let n = more.nextElementSibling; const hid = []; while (n) { n.hidden = true; hid.push(n); n = n.nextElementSibling; }
      const note = document.createElement('p'); note.className = 'dimp'; note.id = 'm31Hidden'; note.textContent = 'Skill leases and peer help are hidden: they were built on the third-party plugin agents, and no lease store or help API exists in HOPEFX.'; more.after(note); }
    const intro = document.querySelector('.roster .dimp'); if (intro && /external plugin agents/.test(intro.textContent)) intro.textContent = 'Only agents registered in HOPEFX are shown (GET /api/ai-core/agents). Third-party plugin agents are hidden. Nothing here can move money, place orders or change risk limits.';
    buildMirror(); }
  // ---- day clock: the real local time, not a simulated day ----
  const localClock = () => { const d = new Date(); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0') + ' (local time)'; };
  ROSTER.paused = true; // the simulated day stops; clockText is a const in the page, so the real time is shown beside it
  // ---- text equivalent, panel dialog and banner read the same readings ----
  function refreshMirror() { for (const p of PANELS) { const sm = document.querySelector('#m-' + p.id + ' small'); if (sm) sm.textContent = p.sub.toLowerCase() + '. ' + cur(p.id).text + ' Opens ' + p.dest + '.'; } }
  const baseOpen = openPanel;
  openPanel = function (id, trigger) { baseOpen(id, trigger); const r = cur(id); const b = $('#surfBody'); if (b) b.textContent = (DRAW[r.state] || DRAW.reading)[1] + '. ' + r.text + ' Source: ' + (r.source || 'none') + '.'; };
  function refreshBanner() {
    const el = $('#bannerText'); if (!el) return;
    const real = PANELS.filter((p) => ['live', 'stale'].includes(cur(p.id).state)).map((p) => p.title.toLowerCase());
    el.textContent = 'Read-only. Readings come from the platform (' + (real.length ? 'live now: ' + real.join(', ') : 'none live right now') + '); anything without a measured source says Unavailable or Unmeasured. Nothing here changes anything.';
    const rt = $('#rosterTitle'); if (rt) rt.textContent = 'Agents (registered HOPEFX agents only; ' + hidden.length + ' third-party plugin agents hidden)';
    const rh = $('#rosterHead'); if (rh) rh.textContent = ROSTER.list.length + ' registered HOPEFX agent' + (ROSTER.list.length === 1 ? '' : 's') + ' · ' + hidden.length + ' plugin agents hidden · day clock ' + localClock();
  }
  // ---- reviewer controls: hidden unless the address ends in #review ----
  const review = () => document.body.classList.toggle('reviewOn', location.hash === '#review');
  addEventListener('hashchange', review); review();
  poll(); setInterval(poll, POLL_MS);
})();
