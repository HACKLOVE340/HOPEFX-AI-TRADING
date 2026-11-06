export interface PresenceSourceData {
  feedStale: boolean;
  providersReachable: number | null;
  feedReason: string;
  riskHeadroom: number | null;
  riskReason: string;
  /** HTTP status of the feed and risk responses, or null when no response arrived. Lets the cards tell expired and denied sessions apart. */
  feedHttpStatus: number | null;
  riskHttpStatus: number | null;
}

type EvidenceStatus = 'healthy' | 'degraded' | 'critical' | 'unavailable' | 'unknown' | 'exhausted' | 'available';
interface PresenceEvidenceBlock<T> {
  status: EvidenceStatus; value: T; source: string; observed_at: number; age_s: number; ttl_s: number; freshness: string; reason_codes: string[];
}
function isRecord(value: unknown): value is Record<string, unknown> { return typeof value === 'object' && value !== null; }
function isEvidenceBlock<T>(value: unknown): value is PresenceEvidenceBlock<T> {
  return isRecord(value) && typeof value.status === 'string' && typeof value.source === 'string'
    && typeof value.observed_at === 'number' && typeof value.age_s === 'number' && typeof value.ttl_s === 'number'
    && typeof value.freshness === 'string' && Array.isArray(value.reason_codes);
}
/** Read the joined server-owned snapshot; malformed evidence is not trusted. */
export async function loadAiCorePresenceEvidence(fetcher: typeof fetch = fetch): Promise<PresenceSourceData | null> {
  try {
    const response = await fetcher('/api/ai-core/presence', { credentials: 'include' });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    if (!isRecord(body) || body.version !== 1 || !isEvidenceBlock(body.model_route)
      || !isEvidenceBlock(body.risk) || !isEvidenceBlock(body.market)) return null;
    const route = body.model_route.value; const risk = body.risk.value; const market = body.market.value;
    if (!isRecord(route) || !Array.isArray(route.providers_reachable)
      || !route.providers_reachable.every((provider) => typeof provider === 'string')
      || !isRecord(risk) || (risk.headroom !== null && (typeof risk.headroom !== 'number' || !Number.isFinite(risk.headroom) || risk.headroom < 0 || risk.headroom > 1))
      || !isRecord(market) || typeof market.freshness !== 'string') return null;
    const marketFresh = body.market.status === 'healthy' && market.freshness === 'healthy';
    return {
      feedStale: !marketFresh,
      providersReachable: route.providers_reachable.length,
      feedReason: body.market.reason_codes.length ? `Market evidence: ${body.market.reason_codes.join(', ')}.` : '',
      riskHeadroom: risk.headroom,
      riskReason: body.risk.reason_codes.length ? `Risk evidence: ${body.risk.reason_codes.join(', ')}.` : (risk.headroom === null ? 'Risk headroom is unmeasured.' : ''),
      feedHttpStatus: response.status,
      riskHttpStatus: response.status,
    };
  } catch { return null; }
}

const unavailable = (reason: string): PresenceSourceData => ({
  feedStale: true,
  providersReachable: null,
  feedReason: reason,
  riskHeadroom: null,
  riskReason: reason,
  feedHttpStatus: null,
  riskHttpStatus: null,
});

/** Reads only user-authenticated status endpoints; any absent or invalid datum stays unknown. */
export async function loadPresenceSources(fetcher: typeof fetch = fetch): Promise<PresenceSourceData> {
  const [feedResult, riskResult] = await Promise.allSettled([
    fetcher('/api/data-layer/feed-status', { credentials: 'include' }),
    fetcher('/api/trading/risk', { credentials: 'include' }),
  ]);
  const result = unavailable('Presence source unavailable.');
  if (feedResult.status === 'fulfilled') result.feedHttpStatus = feedResult.value.status;
  if (riskResult.status === 'fulfilled') result.riskHttpStatus = riskResult.value.status;
  if (feedResult.status !== 'fulfilled' || !feedResult.value.ok) {
    result.feedReason = feedResult.status === 'fulfilled'
      ? `Feed status unavailable (HTTP ${feedResult.value.status}).`
      : 'Feed status unavailable (request failed).';
  } else {
    try {
      const body = await feedResult.value.json();
      const age = body?.age_s;
      const sources = body?.sources_up;
      const fresh = body?.state === 'healthy' && body?.is_live === true &&
        typeof age === 'number' && Number.isFinite(age) && age >= 0 && age <= 30 &&
        Number.isInteger(sources) && sources > 0;
      result.feedStale = !fresh;
      result.providersReachable = null; // Feed providers are not model vendors.
      result.feedReason = fresh ? '' : `Feed status is ${typeof body?.state === 'string' ? body.state : 'unknown'} or stale.`;
    } catch {
      result.feedReason = 'Feed status unavailable (invalid response).';
    }
  }
  if (riskResult.status !== 'fulfilled' || !riskResult.value.ok) {
    result.riskReason = riskResult.status === 'fulfilled'
      ? `Risk status unavailable (HTTP ${riskResult.value.status}).`
      : 'Risk status unavailable (request failed).';
  } else {
    try {
      const body = await riskResult.value.json();
      // Current API does not publish a risk-limit/headroom value; risk_score and
      // open_risk_pct are not interchangeable with headroom, so leave it unknown.
      result.riskHeadroom = null;
      result.riskReason = body?.available === true
        ? 'Risk headroom is not published by the risk snapshot.'
        : (typeof body?.reason === 'string' ? body.reason : 'Risk snapshot unavailable.');
    } catch {
      result.riskReason = 'Risk status unavailable (invalid response).';
    }
  }
  return result;
}

/** Model route: how many vendors are configured, and how many models they serve. Null when not measured. */
export interface ModelRouteReading {
  configured: number;
  providers: number;
  models: number;
  /** Configured vendors whose breaker is open (out of rotation). Null when the endpoint gave no circuit state. */
  down: number | null;
}

export async function loadModelRoute(fetcher: typeof fetch = fetch): Promise<ModelRouteReading | null> {
  try {
    const res = await fetcher('/api/ai-core/models', { credentials: 'include' });
    if (!res.ok) return null;
    const body = await res.json();
    const rows = body?.providers;
    if (!Array.isArray(rows)) return null;
    const configured = rows.filter((row: { configured?: unknown }) => row?.configured === true).length;
    const models = rows.reduce(
      (sum: number, row: { models?: unknown }) => sum + (Array.isArray(row?.models) ? row.models.length : 0),
      0,
    );
    // Only a row that carries a circuit state can say a vendor is down. Without one the count is not measured.
    const hasCircuit = rows.some((row: { circuit?: unknown }) => typeof row?.circuit === 'string');
    const down = hasCircuit
      ? rows.filter((row: { configured?: unknown; circuit?: unknown }) => row?.configured === true && row?.circuit === 'open').length
      : null;
    return { configured, providers: rows.length, models, down };
  } catch {
    return null;
  }
}

/** Agents: how many declared department actions have a handler wired. Null when not measured. */
export interface AgentReading {
  implemented: number;
  declared: number;
}

export async function loadAgentReading(fetcher: typeof fetch = fetch): Promise<AgentReading | null> {
  try {
    const res = await fetcher('/api/ai-core/departments', { credentials: 'include' });
    if (!res.ok) return null;
    const body = await res.json();
    const declared = body?.actions_declared;
    const implemented = body?.actions_implemented;
    if (typeof declared !== 'number' || typeof implemented !== 'number') return null;
    if (!Number.isInteger(declared) || !Number.isInteger(implemented) || declared <= 0) return null;
    return { implemented, declared };
  } catch {
    return null;
  }
}
