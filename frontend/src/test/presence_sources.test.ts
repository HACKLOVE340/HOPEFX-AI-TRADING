import { describe, expect, it, vi } from 'vitest';
import { loadPresenceSources } from '../hub/presenceSources';

const response = (body: unknown, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
}) as Response;
const freshFeed = { state: 'healthy', is_live: true, age_s: 2, sources_up: 2, sources_total: 3 };
const risk = { available: true, risk_score: 4, open_risk_pct: 2 };

describe('presence source measurements', () => {
  it('accepts a fresh feed and does not invent risk headroom', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(freshFeed)).mockResolvedValueOnce(response(risk));
    const result = await loadPresenceSources(fetcher as typeof fetch);
    expect(result.feedStale).toBe(false);
    expect(result.providersReachable).toBeNull();
    expect(result.riskHeadroom).toBeNull();
    expect(result.riskReason).toMatch(/not published/);
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      '/api/data-layer/feed-status', '/api/trading/risk',
    ]);
  });

  it('reports unavailable/403 responses as unknown rather than healthy or zero risk', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response({}, 403)).mockResolvedValueOnce(response({
      available: false, reason: 'no broker', risk_score: 0, open_risk_pct: 0,
    }));
    const result = await loadPresenceSources(fetcher as typeof fetch);
    expect(result.feedStale).toBe(true);
    expect(result.feedReason).toMatch(/403/);
    expect(result.riskHeadroom).toBeNull();
    expect(result.riskReason).toBe('no broker');
  });

  it('treats stale feed measurements and failed risk requests as unavailable', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response({ ...freshFeed, age_s: 31 })).mockRejectedValueOnce(new Error('offline'));
    const result = await loadPresenceSources(fetcher as typeof fetch);
    expect(result.feedStale).toBe(true);
    expect(result.feedReason).toMatch(/stale/);
    expect(result.riskHeadroom).toBeNull();
    expect(result.riskReason).toMatch(/request failed/);
  });
});
