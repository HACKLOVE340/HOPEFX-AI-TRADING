'use strict';
// PresenceAdapter (prototype level), WIRING_CONTRACT B-1. PRIVATE REVIEW ONLY prototype; MOCK data elsewhere.
// Maps the REAL response shapes of GET /api/ai/presence/signals, GET /api/chat/status and GET /api/chat/notices to panel
// Readings. It performs NO network call: callers hand it a response body or an HTTP outcome. Every value with no real source
// carries state 'mock' and the marker MOCK. Rules: absent -> 'unmeasured' (value null, never 0); measured -> 'live', or
// 'stale' after ttl_s (an adapter choice, the route supplies none); 401/403 -> 'denied'; 404/429/5xx/network/timeout -> 'unavailable'.
const PRESENCE_ROLE = 'superadmin';
const DEFAULT_TTL_S = { signals: 30, chat: 60 }; // adapter decisions, UNVERIFIED as thresholds (WIRING_CONTRACT G8)
const reading = (state, value, source, at, reason, extra) => Object.assign({ state, value: value === undefined ? null : value, source: source || '', at: at || null, ttl_s: 0, reason: reason || '' }, extra || {});
const MOCK = 'MOCK';

function httpOutcome(o, source) { // o: {status} | {network:true} | {timeout_s}
  if (o && o.network) return reading('unavailable', null, source, null, 'Unavailable: cannot reach the platform');
  if (o && o.timeout_s) return reading('unavailable', null, source, null, 'Unavailable: no answer in ' + o.timeout_s + ' s');
  const s = o && o.status;
  if (s === 401) return reading('denied', null, source, null, 'Sign in again');
  if (s === 403) return reading('denied', null, source, null, 'presence is superadmin-only (PRESENCE_ROLE)');
  if (s === 404) return reading('unavailable', null, source, null, 'Unavailable: route not found on this server');
  if (s === 429) return reading('unavailable', null, source, null, 'Unavailable: rate limited, retry later');
  if (s >= 500) return reading('unavailable', null, source, null, 'Unavailable: server error');
  return null; // 2xx: the body is mapped by the caller
}

function mapBlock(block, observedAt, nowMs, ttlS) {
  if (!block || typeof block !== 'object') return reading('unavailable', null, '', null, 'Unavailable: block missing from the response');
  if (block.status === 'absent') return reading('unmeasured', null, block.source, block.at, block.reason || 'unmeasured');
  if (block.status !== 'measured') return reading('unavailable', null, block.source, null, 'Unavailable: unknown block status');
  const at = block.at || null; const ref = at || observedAt; const t = ref ? Date.parse(ref) : NaN;
  const stale = Number.isFinite(t) && nowMs - t > ttlS * 1000;
  return reading(stale ? 'stale' : 'live', block.value, block.source, at, block.reason || '', { ttl_s: ttlS, age_ms: block.age_ms === undefined ? null : block.age_ms, durable: block.durable === undefined ? null : block.durable, atKnown: !!at });
}

function mapSignals(body, nowMs, ttlS) {
  ttlS = ttlS || DEFAULT_TTL_S.signals;
  if (!body || body.visible_to_role !== PRESENCE_ROLE) return { denied: reading('denied', null, 'GET /api/ai/presence/signals', null, 'presence is superadmin-only (PRESENCE_ROLE)') };
  const o = body.observed_at; const m = (k) => mapBlock(body[k], o, nowMs, ttlS);
  return {
    refusals: m('refusals'), latest_event: m('latest_event'), vision: m('vision'), learning_loop: m('learning_loop'), risk: m('risk'),
    unrecorded: (body.unrecorded_refusal_sources || []).map((r) => ({ source: r.source, state: 'unrecorded', reason: r.reason })), // never zero
    observed_at: o,
  };
}

function mapChatStatus(body, nowMs, ttlS) {
  ttlS = ttlS || DEFAULT_TTL_S.chat; if (!body || typeof body.ready !== 'boolean') return reading('unavailable', null, 'GET /api/chat/status', null, 'Unavailable: chat status not readable');
  const t = Date.parse(body.checked_at); const stale = Number.isFinite(t) && nowMs - t > ttlS * 1000;
  return reading(stale ? 'stale' : 'live', { ready: body.ready, backend: body.backend, model: body.model, vision: body.vision && body.vision.available, local: body.local && body.local.ready, hosted_allowed: !!(body.egress && body.egress.hosted_allowed), detail: body.detail, fallback_is_language_model: !!(body.fallback && body.fallback.is_language_model) }, 'GET /api/chat/status', body.checked_at, '', { ttl_s: ttlS });
}

function mapNotices(body) {
  if (!body || !Array.isArray(body.notices)) return reading('unavailable', null, 'GET /api/chat/notices', null, 'Unavailable: notices not readable');
  return reading('live', body.notices.map((n) => ({ id: n.id, at: n.at, level: n.level, title: n.title, text: n.text, figures: n.figures })), 'GET /api/chat/notices', body.notices.length ? body.notices[body.notices.length - 1].at : null, body.notices.length ? '' : 'no unseen notice');
}

// The MARKET panel has no route (WIRING_CONTRACT G3): it stays mock and says so, never a quote.
function marketReading() { return reading('mock', null, 'none (no presence market feed) · ' + MOCK, null, 'Unmeasured: No quote has arrived', { marker: MOCK }); }

// One call for the panels: signals body + chat body + notices body -> state per panel, each value marked.
function toPanels(inp, nowMs) {
  const s = mapSignals(inp.signals, nowMs); const panels = {};
  if (s.denied) { for (const k of ['presence', 'refusals', 'risk', 'learning']) panels[k] = s.denied; }
  else { panels.presence = s.latest_event; panels.refusals = s.refusals; panels.risk = s.risk; panels.learning = s.learning_loop; panels.vision = s.vision; panels.unrecorded = s.unrecorded; }
  panels.route = mapChatStatus(inp.chat, nowMs); panels.alerts = mapNotices(inp.notices); panels.market = marketReading();
  for (const k of ['agents', 'attacks', 'geopolitical', 'geospatial', 'devices']) panels[k] = Object.assign(reading('mock', null, 'no adapter yet · ' + MOCK, null, 'Not bound: ' + MOCK), { marker: MOCK }); // WIRING_CONTRACT B-1 leaves these routes for later
  return panels;
}
const api = { PRESENCE_ROLE, DEFAULT_TTL_S, httpOutcome, mapBlock, mapSignals, mapChatStatus, mapNotices, marketReading, toPanels };
if (typeof module !== 'undefined') module.exports = api; else globalThis.PresenceAdapter = api;
