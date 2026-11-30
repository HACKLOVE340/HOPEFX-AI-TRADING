/**
 * The market label shown beside the presence (AI Core), derived from the ONE
 * measured feed state (`market.value.freshness` of GET /api/ai-core/presence).
 *
 * It counted per-quote `market_live` ("BTCUSD (2/2 live)") even when the feed
 * state said stale, so the page showed "live" next to STALE (owner report,
 * iPad, 2026-12-01). The count is shown only when the feed itself is live.
 */
export interface MarketReading {
  symbol: string | null | undefined;
  freshness: string | null | undefined;
  live_count?: number | null;
  universe_size?: number | null;
}

/** The data layer's live state is 'healthy' (data_layer/outage.py FeedState: healthy | degraded | outage). */
export function feedIsLive(freshness: string | null | undefined): boolean {
  return freshness === 'healthy' || freshness === 'live';
}

export function marketLabelFor(m: MarketReading): string | null {
  if (!m.symbol) return null;
  if (!feedIsLive(m.freshness)) return `${m.symbol} (feed ${m.freshness || 'not measured'})`;
  const live = m.live_count;
  const size = m.universe_size;
  return typeof live === 'number' && typeof size === 'number' && size > 1 ? `${m.symbol} (${live}/${size} live)` : m.symbol;
}
