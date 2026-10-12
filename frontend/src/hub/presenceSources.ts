export interface PresenceSourceData {
  feedStale: boolean;
  providersReachable: number | null;
  feedReason: string;
  riskHeadroom: number | null;
  riskReason: string;
}

const unavailable = (reason: string): PresenceSourceData => ({
  feedStale: true,
  providersReachable: null,
  feedReason: reason,
  riskHeadroom: null,
  riskReason: reason,
});

/** Reads only user-authenticated status endpoints; any absent or invalid datum stays unknown. */
export async function loadPresenceSources(fetcher: typeof fetch = fetch): Promise<PresenceSourceData> {
  const [feedResult, riskResult] = await Promise.allSettled([
    fetcher('/api/data-layer/feed-status', { credentials: 'include' }),
    fetcher('/api/trading/risk', { credentials: 'include' }),
  ]);
  const result = unavailable('Presence source unavailable.');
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
