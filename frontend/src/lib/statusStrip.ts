/**
 * The global status strip's readings (INSTITUTIONAL_PAGE_STANDARD §C, batch 0).
 *
 * Pure functions: each takes what its route answered (or nothing, when the
 * route did not answer) and returns one item. An item is green ONLY when the
 * answer proves it is fine. A missing answer is "Unavailable" with the reason,
 * never a default that looks healthy — the defect class this standard exists
 * to stop (P5: "real data only").
 */

export type StripTone = 'ok' | 'warn' | 'alert' | 'unknown';

export interface StripItem {
  /** Stable key, also the test id suffix. */
  key: 'mode' | 'engine' | 'kill-switch' | 'feed' | 'model' | 'connection';
  label: string;
  value: string;
  tone: StripTone;
  /** The route (or socket) the value came from, shown on hover. */
  source: string;
}

const UNAVAILABLE = 'Unavailable';

/** Paper is quiet, live is loud, unknown is never paper. */
export function modeItem(mode: 'paper' | 'live' | null, error: string | null): StripItem {
  const source = 'GET /api/health/live → trading_mode';
  if (mode === 'paper') return { key: 'mode', label: 'Mode', value: 'Paper', tone: 'ok', source };
  if (mode === 'live') return { key: 'mode', label: 'Mode', value: 'LIVE', tone: 'alert', source };
  return {
    key: 'mode', label: 'Mode', tone: 'unknown', source,
    value: `${UNAVAILABLE}${error ? ` — ${error}` : ' — the server did not say'}`,
  };
}

/** `components.engine` from GET /health: healthy | stopped | unavailable | degraded. */
export function engineItem(engine: unknown, error: string | null): StripItem {
  const source = 'GET /health → components.engine';
  if (typeof engine !== 'string') {
    return { key: 'engine', label: 'Engine', tone: 'unknown', source,
      value: `${UNAVAILABLE} — ${error ?? 'not reported'}` };
  }
  switch (engine) {
    case 'healthy':     return { key: 'engine', label: 'Engine', value: 'Running', tone: 'ok', source };
    case 'stopped':     return { key: 'engine', label: 'Engine', value: 'Idle', tone: 'warn', source };
    case 'unavailable': return { key: 'engine', label: 'Engine', value: 'Not started', tone: 'warn', source };
    case 'degraded':    return { key: 'engine', label: 'Engine', value: 'Degraded', tone: 'alert', source };
    default:            return { key: 'engine', label: 'Engine', value: engine, tone: 'unknown', source };
  }
}

/** GET /api/kill-switch/status → { active, reason }. */
export function killSwitchItem(status: unknown, error: string | null): StripItem {
  const source = 'GET /api/kill-switch/status';
  const s = status as { active?: unknown; reason?: unknown } | null | undefined;
  if (!s || typeof s.active !== 'boolean') {
    return { key: 'kill-switch', label: 'Kill switch', tone: 'unknown', source,
      value: `${UNAVAILABLE} — ${error ?? 'not reported'}` };
  }
  if (s.active) {
    const reason = typeof s.reason === 'string' && s.reason ? ` — ${s.reason}` : '';
    return { key: 'kill-switch', label: 'Kill switch', value: `ACTIVE${reason}`, tone: 'alert', source };
  }
  return { key: 'kill-switch', label: 'Kill switch', value: 'Off', tone: 'ok', source };
}

/** Feed age from the live socket's last data frame. */
export function feedItem(lastDataAt: number | null, feedLive: boolean, now: number, staleAfterS = 30): StripItem {
  const source = '/ws/live — last data frame';
  if (lastDataAt == null) {
    return { key: 'feed', label: 'Feed', value: 'No data received', tone: 'unknown', source };
  }
  const age = Math.max(0, Math.round((now - lastDataAt) / 1000));
  if (!feedLive || age > staleAfterS) {
    return { key: 'feed', label: 'Feed', value: `Stale · ${formatAge(age)}`, tone: 'warn', source };
  }
  return { key: 'feed', label: 'Feed', value: `Live · ${formatAge(age)}`, tone: 'ok', source };
}

/**
 * Model age from GET /api/ml/health → last_trained_at. The freshness gate's
 * own limit (MODEL_MAX_AGE_DAYS, default 30) decides the tone; the server is
 * what actually refuses, this only reports.
 */
export function modelItem(health: unknown, error: string | null, now: number, maxAgeDays = 30): StripItem {
  const source = 'GET /api/ml/health → last_trained_at';
  const h = health as { last_trained_at?: unknown; model_loaded?: unknown; status?: unknown } | null | undefined;
  if (!h) {
    return { key: 'model', label: 'Model age', tone: 'unknown', source,
      value: `${UNAVAILABLE} — ${error ?? 'not reported'}` };
  }
  if (h.model_loaded === false) {
    return { key: 'model', label: 'Model age', tone: 'warn', source, value: 'No model loaded' };
  }
  const t = typeof h.last_trained_at === 'string' ? Date.parse(h.last_trained_at) : NaN;
  if (!Number.isFinite(t)) {
    return { key: 'model', label: 'Model age', tone: 'unknown', source,
      value: `${UNAVAILABLE} — no training date recorded` };
  }
  const days = Math.max(0, Math.floor((now - t) / 86_400_000));
  return {
    key: 'model', label: 'Model age', source,
    value: `${days} day${days === 1 ? '' : 's'}`,
    tone: days > maxAgeDays ? 'warn' : 'ok',
  };
}

/** The live socket's connection state from the store. */
export function connectionItem(wsStatus: string | null | undefined): StripItem {
  const source = '/ws/live socket state';
  if (wsStatus === 'connected') return { key: 'connection', label: 'Connection', value: 'Connected', tone: 'ok', source };
  if (!wsStatus) return { key: 'connection', label: 'Connection', value: 'Offline', tone: 'warn', source };
  const pretty = wsStatus.charAt(0).toUpperCase() + wsStatus.slice(1);
  return { key: 'connection', label: 'Connection', value: pretty, tone: 'warn', source };
}

export function formatAge(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)}h`;
  return `${Math.floor(seconds / 86_400)}d`;
}

/** The axios/fetch error as one short reason. */
export function errorReason(err: unknown): string | null {
  if (!err) return null;
  const status = (err as { response?: { status?: number } })?.response?.status
    ?? (err as { status?: number })?.status;
  if (typeof status === 'number') return `HTTP ${status}`;
  const msg = (err as { message?: unknown })?.message;
  return typeof msg === 'string' && msg ? msg : 'no answer';
}
