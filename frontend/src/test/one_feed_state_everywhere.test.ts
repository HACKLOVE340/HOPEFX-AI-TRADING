/**
 * iPad defects (owner, 2026-12-01): "feed is live" was printed next to a STALE /
 * outage card, and "BTCUSD (2/2 live)" next to STALE. The presence sentence
 * assumed liveness whenever the socket watchdog had not tripped, and the market
 * label counted per-quote `market_live` while the feed state said stale. Both
 * now follow the ONE measured feed state (`market.value.freshness`, the data
 * layer's healthy | degraded | outage).
 */
import { describe, expect, it } from 'vitest';

import { derivePresence, type PresenceInputs } from '../hub/presence';
import { marketLabelFor } from '../lib/marketLabel';

const base: PresenceInputs = {
  wsStatus: 'connected', feedStale: false, micOpen: false, speaking: false,
  jobsRunning: 0, jobsQueued: 0, riskHeadroom: 1, alert: null, providersReachable: 1,
};

describe('the presence sentence follows the measured feed state', () => {
  it('says the feed is live only when the measured state is live', () => {
    expect(derivePresence({ ...base, feedFreshness: 'healthy' }).reason).toMatch(/feed is live/);
  });

  it('never says live when the measured state is stale or outage', () => {
    for (const f of ['outage', 'degraded']) {
      const p = derivePresence({ ...base, feedFreshness: f });
      expect(p.reason).not.toMatch(/live/);
      expect(p.state).toBe('degraded');
      expect(p.reason).toContain(f);
    }
  });

  it('says the feed is unmeasured when nothing measured it', () => {
    const p = derivePresence({ ...base, feedFreshness: null });
    expect(p.reason).not.toMatch(/feed is live/);
    expect(p.reason).toMatch(/not been measured/);
  });
});

describe('the market label follows the same state', () => {
  it('prints live counts only when the feed is live', () => {
    expect(marketLabelFor({ symbol: 'BTCUSD', freshness: 'healthy', live_count: 2, universe_size: 2 })).toBe('BTCUSD (2/2 live)');
  });

  it('never prints "live" beside a stale or outage feed', () => {
    const l = marketLabelFor({ symbol: 'BTCUSD', freshness: 'outage', live_count: 2, universe_size: 2 });
    expect(l).not.toMatch(/live/);
    expect(l).toBe('BTCUSD (feed outage)');
  });

  it('is null without a measured symbol', () => {
    expect(marketLabelFor({ symbol: null, freshness: 'healthy', live_count: 1, universe_size: 1 })).toBeNull();
  });
});
