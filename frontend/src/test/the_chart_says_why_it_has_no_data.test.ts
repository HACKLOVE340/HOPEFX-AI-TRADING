/**
 * The chart's empty state says WHY, and does not blame the reader for a server setting.
 *
 * Measured 2026-10-16 in Chromium on /ai-chart signed in as superadmin, with no
 * market-data provider configured: every instrument answered `503 ohlcv_unavailable`,
 * and the chart rendered
 *
 *     "No market data for XAG/USD 1h yet — fetching from the live price layer.
 *      If this persists, check your internet connection."
 *
 * Nothing was being fetched (no source is configured) and the connection had just
 * carried a successful authenticated request to the server. The copy sent the reader to
 * inspect their own network for an operator's missing setting — and, because every
 * instrument produced it, the single most likely real cause was invisible.
 *
 * These tests hold the distinction apart. The last one is the control: if connectivity
 * advice disappears from the one case where it belongs (a request that never completed),
 * then the repair has swapped one blanket claim for another.
 */
import { describe, expect, it } from 'vitest';

import { noDataReason, type OhlcvErrorLike } from '../features/chart-bot/utils/noDataReason';

const axiosLike = (status: number, data: unknown): OhlcvErrorLike => ({
  response: { status, data },
  message: `Request failed with status code ${status}`,
});

/**
 * The 503 body, copied from the live service on 2026-10-16 rather than written from the
 * type. The first version of this fixture was flat (`{error, message}`) and passed while
 * the page rendered `"[object Object]"`, because the real body nests the message under
 * `detail`. A fixture typed from the same misunderstanding as the parser proves nothing.
 */
const LIVE_503_BODY = {
  detail: {
    error: 'ohlcv_unavailable',
    message:
      'No real OHLCV data available for XAGUSD 1h. The price engine and all fallback feeds are '
      + 'currently unavailable. Configure a live data feed (GOLDAPI_IO_KEY, OANDA_API_KEY, etc.).',
    symbol: 'XAGUSD',
    timeframe: '1h',
    available_timeframes: [],
  },
};

describe('the chart explains its own empty state', () => {
  it('says a feed is not configured when the service answers 503 ohlcv_unavailable', () => {
    const r = noDataReason(axiosLike(503, LIVE_503_BODY), 'XAG/USD', '1h');
    expect(r.fault).toBe('server');
    expect(r.text).toContain('No market-data source is configured for XAG/USD 1h');
    // the service's own words, not a paraphrase — and not an object rendered as a string
    expect(r.text).toContain('No real OHLCV data available for XAGUSD 1h');
    expect(r.text).not.toContain('[object Object]');
    // and the one thing it must NOT do: send the reader to fix their own network.
    // (The sentence may *mention* the connection to rule it out — what it must not do
    // is instruct them to check it, which is what sent people to their wifi before.)
    expect(r.text.toLowerCase()).not.toContain('check your connection');
    expect(r.text.toLowerCase()).not.toContain('check your internet');
  });

  it('keeps the fault with the session when the request is refused', () => {
    const r = noDataReason(axiosLike(403, { detail: 'not permitted' }), 'XAU/USD', '1h');
    expect(r.fault).toBe('session');
    expect(r.text).toContain('403');
    expect(r.text.toLowerCase()).not.toContain('check your internet');
  });

  it('reports a server-side failure as a failure', () => {
    const r = noDataReason(axiosLike(500, { detail: 'internal error' }), 'XAU/USD', '1h');
    expect(r.fault).toBe('server');
    expect(r.text).toContain('500');
    expect(r.text.toLowerCase()).not.toContain('check your internet');
  });

  it('only mentions connectivity when nothing came back at all', () => {
    const r = noDataReason({ message: 'Network Error', code: 'ERR_NETWORK' }, 'XAU/USD', '1h');
    expect(r.fault).toBe('transport');
    expect(r.text.toLowerCase()).toContain('check your connection');
  });

  it('distinguishes "nothing recorded" from "something failed"', () => {
    const r = noDataReason(null, 'XAU/USD', '1h');
    expect(r.fault).toBe('unknown');
    expect(r.text.toLowerCase()).toContain('nothing failed');
  });
});
