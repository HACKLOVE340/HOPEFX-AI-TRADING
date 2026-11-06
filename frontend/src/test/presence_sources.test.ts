import { describe, expect, it, vi } from 'vitest';
import { loadAiCorePresenceEvidence, loadPresenceSources } from '../hub/presenceSources';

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

  it('accepts validated server-owned AI Core evidence for the Presence overlay', async () => {
    const fetcher = vi.fn().mockResolvedValue(response({
      version: 1,
      model_route: { status: 'healthy', value: { providers_reachable: ['ollama'] }, source: '/api/ai-core/chain', observed_at: 10, age_s: 0, ttl_s: 60, freshness: 'request-time', reason_codes: [] },
      risk: { status: 'degraded', value: { headroom: 0.24 }, source: '/api/risk', observed_at: 10, age_s: 0, ttl_s: 60, freshness: 'request-time', reason_codes: ['risk_headroom_low'] },
      market: { status: 'healthy', value: { freshness: 'healthy' }, source: '/api/data-layer/feed-status', observed_at: 10, age_s: 0, ttl_s: 60, freshness: 'request-time', reason_codes: [] },
    }));
    const result = await loadAiCorePresenceEvidence(fetcher as typeof fetch);
    expect(result).toMatchObject({ feedStale: false, providersReachable: 1, riskHeadroom: 0.24, riskHttpStatus: 200 });
    expect(result?.riskReason).toMatch(/risk_headroom_low/);
  });

  it('rejects malformed server evidence instead of fabricating a healthy reading', async () => {
    const fetcher = vi.fn().mockResolvedValue(response({ version: 1, risk: { status: 'healthy', value: { headroom: 2 } } }));
    await expect(loadAiCorePresenceEvidence(fetcher as typeof fetch)).resolves.toBeNull();
  });
});
