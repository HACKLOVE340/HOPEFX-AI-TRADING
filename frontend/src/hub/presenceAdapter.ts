/**
 * hub/presenceAdapter.ts — what the presence world may show, from the real
 * response shapes of its routes (PORT_PLAN step 1).
 *
 * Ported from the approved prototype's `source/proto/presence_adapter.js`
 * (docs/ai/prototypes/presence-world/). It performs no network call: callers
 * hand it a response body or an HTTP outcome, and get a `Reading` per panel.
 *
 * Rules (unchanged from the prototype):
 *  - a block the route marks absent -> `unmeasured`, value null, never 0;
 *  - a measured block -> `live`, or `stale` once the READ (`observed_at`) is
 *    older than the adapter's ttl (the route supplies no ttl, so the ttl is
 *    this file's choice). The prototype keyed this on the event time, which
 *    marked every quiet ledger stale; see `presence_world_adapter.test.ts`;
 *  - 401/403 -> `denied`; 404/429/5xx/network/timeout -> `unavailable`.
 *
 * One deliberate change (owner directive 50: everything the world shows is
 * real and measured). The prototype showed `mock` readings with a MOCK marker.
 * Here there is no mock state at all: a panel with no bound route is
 * `unavailable` with "Unavailable: <why>", and the market reads the measured
 * block of `GET /api/ai-core/presence`, which the shipped presence already
 * reads. Third-party plugin agents, skill leases and proposals are not panels
 * here at all: they stay hidden until a real registry and runtime exist.
 */

export const PRESENCE_ROLE = 'superadmin';
/** Adapter decisions, not route facts (WIRING_CONTRACT G8). */
export const DEFAULT_TTL_S = { signals: 30, chat: 60 } as const;

export type ReadingState = 'live' | 'stale' | 'unmeasured' | 'unavailable' | 'denied';

export interface Reading<V = unknown> {
  state: ReadingState;
  value: V | null;
  source: string;
  at: string | null;
  ttl_s: number;
  reason: string;
  age_ms?: number | null;
  durable?: boolean | null;
  atKnown?: boolean;
}

export interface UnrecordedSource {
  source: string;
  state: 'unrecorded';
  reason: string;
}

function reading<V>(
  state: ReadingState, value: V | null | undefined, source: string, at: string | null, reason: string,
  extra: Partial<Reading<V>> = {},
): Reading<V> {
  return { state, value: value === undefined ? null : value, source: source || '', at: at || null, ttl_s: 0, reason: reason || '', ...extra };
}

export type HttpOutcome = { status?: number; network?: boolean; timeout_s?: number };

/** A non-2xx outcome as a reading; `null` for 2xx (the caller maps the body). */
export function httpOutcome(o: HttpOutcome | null | undefined, source: string): Reading | null {
  if (o?.network) return reading('unavailable', null, source, null, 'Unavailable: cannot reach the platform');
  if (o?.timeout_s) return reading('unavailable', null, source, null, `Unavailable: no answer in ${o.timeout_s} s`);
  const s = o?.status;
  if (s === 401) return reading('denied', null, source, null, 'Sign in again');
  if (s === 403) return reading('denied', null, source, null, 'presence is superadmin-only (PRESENCE_ROLE)');
  if (s === 404) return reading('unavailable', null, source, null, 'Unavailable: route not found on this server');
  if (s === 429) return reading('unavailable', null, source, null, 'Unavailable: rate limited, retry later');
  if (typeof s === 'number' && s >= 500) return reading('unavailable', null, source, null, 'Unavailable: server error');
  if (typeof s === 'number' && s >= 300) return reading('unavailable', null, source, null, `Unavailable: HTTP ${s}`);
  return null;
}

interface WireBlock {
  status?: unknown;
  value?: unknown;
  source?: unknown;
  at?: unknown;
  reason?: unknown;
  age_ms?: unknown;
  durable?: unknown;
}

const str = (v: unknown): string => (typeof v === 'string' ? v : '');

export function mapBlock(block: unknown, observedAt: string | null, nowMs: number, ttlS: number): Reading {
  if (!block || typeof block !== 'object') return reading('unavailable', null, '', null, 'Unavailable: block missing from the response');
  const b = block as WireBlock;
  if (b.status === 'absent') return reading('unmeasured', null, str(b.source), str(b.at) || null, str(b.reason) || 'unmeasured');
  if (b.status !== 'measured') return reading('unavailable', null, str(b.source), null, 'Unavailable: unknown block status');
  const at = str(b.at) || null;
  // Freshness is the age of the READ (`observed_at`), not of the event: a
  // refusal recorded ten minutes ago and read just now is current news about a
  // quiet ledger, not a stale reading. The event's own age stays in `age_ms`.
  // Only without a read time does the event time stand in.
  const ref = observedAt ?? at;
  const t = ref ? Date.parse(ref) : NaN;
  const stale = Number.isFinite(t) && nowMs - t > ttlS * 1000;
  return reading(stale ? 'stale' : 'live', b.value, str(b.source), at, str(b.reason), {
    ttl_s: ttlS,
    age_ms: typeof b.age_ms === 'number' ? b.age_ms : null,
    durable: typeof b.durable === 'boolean' ? b.durable : null,
    atKnown: !!at,
  });
}

export interface SignalReadings {
  denied?: Reading;
  refusals?: Reading;
  latest_event?: Reading;
  vision?: Reading;
  learning_loop?: Reading;
  risk?: Reading;
  unrecorded?: UnrecordedSource[];
  observed_at?: string | null;
}

export function mapSignals(body: unknown, nowMs: number, ttlS: number = DEFAULT_TTL_S.signals): SignalReadings {
  const b = body as Record<string, unknown> | null | undefined;
  if (!b || b.visible_to_role !== PRESENCE_ROLE) {
    return { denied: reading('denied', null, 'GET /api/ai/presence/signals', null, 'presence is superadmin-only (PRESENCE_ROLE)') };
  }
  const o = str(b.observed_at) || null;
  const m = (k: string) => mapBlock(b[k], o, nowMs, ttlS);
  const unrecorded = Array.isArray(b.unrecorded_refusal_sources) ? b.unrecorded_refusal_sources : [];
  return {
    refusals: m('refusals'),
    latest_event: m('latest_event'),
    vision: m('vision'),
    learning_loop: m('learning_loop'),
    risk: m('risk'),
    // Never zero: a source that records nothing is "unrecorded", not "none".
    unrecorded: unrecorded.map((r: { source?: unknown; reason?: unknown }) => ({ source: str(r.source), state: 'unrecorded' as const, reason: str(r.reason) })),
    observed_at: o,
  };
}

export interface ChatRoute {
  ready: boolean;
  backend: string | null;
  model: string | null;
  vision: boolean;
  local: boolean;
  hosted_allowed: boolean;
  detail: string;
  fallback_is_language_model: boolean;
}

export function mapChatStatus(body: unknown, nowMs: number, ttlS: number = DEFAULT_TTL_S.chat): Reading<ChatRoute> {
  const b = body as Record<string, unknown> | null | undefined;
  if (!b || typeof b.ready !== 'boolean') return reading<ChatRoute>('unavailable', null, 'GET /api/chat/status', null, 'Unavailable: chat status not readable');
  const flag = (k: string, f: string) => !!(b[k] && typeof b[k] === 'object' && (b[k] as Record<string, unknown>)[f]);
  const t = Date.parse(str(b.checked_at));
  const stale = Number.isFinite(t) && nowMs - t > ttlS * 1000;
  return reading<ChatRoute>(stale ? 'stale' : 'live', {
    ready: b.ready,
    backend: typeof b.backend === 'string' ? b.backend : null,
    model: typeof b.model === 'string' ? b.model : null,
    vision: flag('vision', 'available'),
    local: flag('local', 'ready'),
    hosted_allowed: flag('egress', 'hosted_allowed'),
    detail: str(b.detail),
    fallback_is_language_model: flag('fallback', 'is_language_model'),
  }, 'GET /api/chat/status', str(b.checked_at) || null, '', { ttl_s: ttlS });
}

export interface Notice {
  id: string;
  at: string;
  level: string;
  title: string;
  text: string;
  figures: Record<string, unknown> | null;
}

export function mapNotices(body: unknown): Reading<Notice[]> {
  const b = body as { notices?: unknown } | null | undefined;
  if (!b || !Array.isArray(b.notices)) return reading<Notice[]>('unavailable', null, 'GET /api/chat/notices', null, 'Unavailable: notices not readable');
  const list = (b.notices as Array<Record<string, unknown>>).map((n) => ({
    id: str(n.id), at: str(n.at), level: str(n.level), title: str(n.title), text: str(n.text),
    figures: n.figures && typeof n.figures === 'object' ? (n.figures as Record<string, unknown>) : null,
  }));
  return reading<Notice[]>('live', list, 'GET /api/chat/notices', list[list.length - 1]?.at ?? null, list.length ? '' : 'no unseen notice');
}

export interface MarketValue {
  symbol: string;
  freshness: string | null;
  live_count: number | null;
  universe_size: number | null;
}

const MARKET_SOURCE = 'GET /api/ai-core/presence (market)';

/**
 * The `market` block of `GET /api/ai-core/presence`. `symbol` is the MEASURED
 * symbol and is null until a quote has arrived; that is a reason, never a quote.
 */
export function mapMarket(block: unknown): Reading<MarketValue> {
  if (!block || typeof block !== 'object') return reading<MarketValue>('unavailable', null, MARKET_SOURCE, null, 'Unavailable: no market block in the presence response');
  const b = block as { status?: unknown; value?: Record<string, unknown> | null; reason?: unknown };
  if (b.status !== 'measured' || !b.value) return reading<MarketValue>('unmeasured', null, MARKET_SOURCE, null, `Unmeasured: ${str(b.reason) || 'the market block is not measured'}`);
  const v = b.value;
  if (typeof v.symbol !== 'string' || !v.symbol) return reading<MarketValue>('unmeasured', null, MARKET_SOURCE, null, 'Unmeasured: No quote has arrived');
  return reading<MarketValue>('live', {
    symbol: v.symbol,
    freshness: typeof v.freshness === 'string' ? v.freshness : null,
    live_count: typeof v.live_count === 'number' ? v.live_count : null,
    universe_size: typeof v.universe_size === 'number' ? v.universe_size : null,
  }, MARKET_SOURCE, null, '');
}

/**
 * Panels the prototype drew whose routes this port has not bound yet. Each is
 * shown as "Unavailable" with this reason, never a figure (REMAINING B-6, K-2).
 */
export const UNBOUND_PANELS = ['attacks', 'geopolitical', 'geospatial', 'devices'] as const;
export type UnboundPanel = (typeof UNBOUND_PANELS)[number];

const UNBOUND_REASON: Record<UnboundPanel, string> = {
  attacks: 'Unavailable: the security attacks route is not bound in the world yet',
  geopolitical: 'Unavailable: the geopolitical events route is not bound in the world yet',
  geospatial: 'Unavailable: the geospatial surface route is not bound in the world yet',
  devices: 'Unavailable: no device feed is bound in the world',
};

export function notBound(panel: UnboundPanel): Reading {
  return reading('unavailable', null, 'not bound', null, UNBOUND_REASON[panel]);
}

export interface PanelInputs {
  signals?: unknown;
  chat?: unknown;
  notices?: unknown;
  /** The `market` block of `GET /api/ai-core/presence`. */
  market?: unknown;
}

export interface WorldPanels {
  presence: Reading;
  refusals: Reading;
  risk: Reading;
  learning: Reading;
  vision: Reading;
  unrecorded: UnrecordedSource[];
  route: Reading<ChatRoute>;
  alerts: Reading<Notice[]>;
  market: Reading<MarketValue>;
  attacks: Reading;
  geopolitical: Reading;
  geospatial: Reading;
  devices: Reading;
}

/** One call for the panels: each route body -> a reading per panel. */
export function toPanels(inp: PanelInputs, nowMs: number): WorldPanels {
  const s = mapSignals(inp.signals, nowMs);
  const d = s.denied;
  return {
    presence: d ?? s.latest_event!,
    refusals: d ?? s.refusals!,
    risk: d ?? s.risk!,
    learning: d ?? s.learning_loop!,
    vision: d ?? s.vision!,
    unrecorded: d ? [] : s.unrecorded ?? [],
    route: mapChatStatus(inp.chat, nowMs),
    alerts: mapNotices(inp.notices),
    market: mapMarket(inp.market),
    attacks: notBound('attacks'),
    geopolitical: notBound('geopolitical'),
    geospatial: notBound('geospatial'),
    devices: notBound('devices'),
  };
}
