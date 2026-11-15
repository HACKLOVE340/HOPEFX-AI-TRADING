/**
 * The pickers must offer what the deployment can actually serve.
 *
 * Two complaints, one cause:
 *
 *   "all candles that have been displayed do not have long history"
 *   "some of the symbols did not have enough history to display a candle"
 *
 * The terminal's symbol list held six instruments while the order allowlist held
 * eight — AUD/USD and USD/CHF were tradable but not chartable. Its timeframe row
 * offered 1m/5m/15m, which the bundled exports cannot serve (they hold no
 * minutes) and which therefore answered 503 on every install without a live
 * intraday feed, while omitting 1w and 1M, the two that do show years. And the
 * chart asked for a flat 300 bars regardless of timeframe, so even `1h` — a
 * series holding ~5,000 bars — showed about a fortnight.
 *
 * The server already knew all of this: `GET /api/data-layer/history-coverage`
 * reads the export directory, and `/trading/ohlcv` is bounded by the export's own
 * depth. Nothing consumed it. These tests pin the consumption, and pin the
 * labelling of history as history: every bundled bar carries
 * `historical_only: true` and `as_of`, and a week-old close must never read as
 * the current price.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useStore } from '../store';
import { resetChartCoverageCache } from '../hooks/useChartCoverage';
import {
  CHART_SYMBOLS,
  FALLBACK_COVERAGE,
  canonicalSymbol,
  describeProvenance,
  exportTimeframesFor,
  normalizeCoverage,
  provenanceOf,
  servableTimeframes,
  symbolChoices,
  timeframeChoices,
  withChartSpelling,
} from '../lib/chartCoverage';

// ── Pure rules ────────────────────────────────────────────────────────────────

const COVERAGE = {
  symbol_count: 8,
  symbols: {
    EURUSD: ['D1', 'H1', 'H4', 'MN1', 'Q1', 'W1'],
    GBPUSD: ['D1', 'H1', 'H4', 'MN1', 'Q1', 'W1'],
    USDJPY: ['D1', 'H1', 'H4', 'MN1', 'Q1', 'W1'],
    XAUUSD: ['D1', 'H1', 'H4', 'MN1', 'Q1', 'W1'],
    AUDUSD: ['D1', 'H1', 'H4', 'W1'],
    USDCHF: ['D1', 'H1', 'W1'],
    BTCUSD: ['H1', 'H4'],
    ETHUSD: ['D1', 'H1'],
  },
  chart_timeframes: ['1h', '4h', '1d', '1w', '1M'],
  minutes_available: false,
};

describe('chartCoverage — what the deployment can serve', () => {
  it('maps export granularities onto chart spellings, including MN1 → 1M', () => {
    const coverage = normalizeCoverage(COVERAGE)!;
    expect(exportTimeframesFor('EUR/USD', coverage)).toEqual(['1h', '4h', '1d', '1w', '1M']);
    // Q1 has no chart spelling and must not invent one.
    expect(exportTimeframesFor('EUR/USD', coverage)).not.toContain('Q1');
  });

  it('marks sub-hourly timeframes as needing a feed rather than dropping them', () => {
    const choices = timeframeChoices('XAU/USD', FALLBACK_COVERAGE);
    const byTimeframe = Object.fromEntries(choices.map((c) => [c.timeframe, c.needsFeed]));
    expect(byTimeframe['1m']).toBe(true);
    expect(byTimeframe['5m']).toBe(true);
    expect(byTimeframe['15m']).toBe(true);
    expect(byTimeframe['1h']).toBe(false);
    expect(byTimeframe['4h']).toBe(false);
    expect(byTimeframe['1d']).toBe(false);
    // 1w and 1M were absent from every picker, and are the two that show years.
    expect(byTimeframe['1w']).toBe(false);
    expect(byTimeframe['1M']).toBe(false);
  });

  it('offers the timeframes in one canonical order, finest first', () => {
    expect(timeframeChoices('XAU/USD', FALLBACK_COVERAGE).map((c) => c.timeframe)).toEqual([
      '1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M',
    ]);
  });

  it('answers per symbol, not per deployment', () => {
    const coverage = normalizeCoverage(COVERAGE)!;
    expect(servableTimeframes('AUD/USD', coverage)).toEqual(['1h', '4h', '1d', '1w']);
    expect(servableTimeframes('USD/CHF', coverage)).toEqual(['1h', '1d', '1w']);
    expect(servableTimeframes('BTC/USD', coverage)).toEqual(['1h', '4h']);
  });

  it('keeps every tradable symbol in the picker, including the two that were missing', () => {
    const symbols = symbolChoices(FALLBACK_COVERAGE);
    expect(symbols).toContain('AUD/USD');
    expect(symbols).toContain('USD/CHF');
    expect(symbols).toHaveLength(CHART_SYMBOLS.length);
    // Server-side spellings are normalised to the chart's, not shown raw.
    expect(symbols).not.toContain('AUDUSD');
  });

  it('adds a symbol the server knows about and the client does not', () => {
    const coverage = normalizeCoverage({ ...COVERAGE, symbols: { ...COVERAGE.symbols, NZDUSD: ['D1'] } })!;
    expect(symbolChoices(coverage)).toContain('NZD/USD');
  });

  it('falls back instead of rendering an empty picker when the endpoint is garbage', () => {
    expect(normalizeCoverage(undefined)).toBeNull();
    expect(normalizeCoverage('<html>404</html>')).toBeNull();
    expect(normalizeCoverage({ symbols: [] })).toBeNull();
    expect(normalizeCoverage({ symbols: {} })).toBeNull();
  });

  it('reads symbol spellings the same way everywhere', () => {
    expect(canonicalSymbol('xau/usd')).toBe('XAUUSD');
    expect(canonicalSymbol('XAU_USD')).toBe('XAUUSD');
    expect(withChartSpelling('EURUSD')).toBe('EUR/USD');
    expect(withChartSpelling('XAUUSD')).toBe('XAU/USD');
  });
});

describe('chartCoverage — labelling history as history', () => {
  const BAR = { time: 1, open: 1, high: 1, low: 1, close: 1, historical_only: true, as_of: '2026-10-30T13:00:00+00:00', source: 'bundled_history' };

  it('says HISTORICAL and names the date the export ends', () => {
    const provenance = provenanceOf([BAR, BAR])!;
    expect(provenance.historicalOnly).toBe(true);
    expect(provenance.asOf).toBe('2026-10-30T13:00:00+00:00');
    expect(describeProvenance(provenance)).toBe(
      'HISTORICAL · bundled history ends 2026-10-30 — not a live price',
    );
  });

  it('says nothing when the bars are live', () => {
    expect(provenanceOf([{ time: 1, open: 1, high: 1, low: 1, close: 1 }])!.historicalOnly).toBe(false);
    expect(describeProvenance(provenanceOf([{ time: 1, open: 1, high: 1, low: 1, close: 1 }]))).toBeNull();
    expect(describeProvenance(null)).toBeNull();
  });

  it('still says HISTORICAL when the server omits the date', () => {
    expect(describeProvenance(provenanceOf([{ ...BAR, as_of: undefined }]))).toBe(
      'HISTORICAL · bundled export — not a live price',
    );
  });
});

// ── The terminal ──────────────────────────────────────────────────────────────

vi.mock('lightweight-charts', () => ({
  createChart: vi.fn(() => ({
    addSeries: vi.fn(() => ({ setData: vi.fn(), update: vi.fn(), applyOptions: vi.fn() })),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
    timeScale: vi.fn(() => ({ fitContent: vi.fn(), applyOptions: vi.fn(), scrollToRealTime: vi.fn() })),
    applyOptions: vi.fn(),
    remove: vi.fn(),
  })),
  CandlestickSeries: 'CandlestickSeries',
  LineSeries: 'LineSeries',
  HistogramSeries: 'HistogramSeries',
}));

vi.mock('../hooks/useWebSocket', () => ({ useWebSocket: vi.fn(() => ({ send: vi.fn() })) }));

const historyCoverageMock = vi.fn();
const ohlcvMock = vi.fn();
const tickMock = vi.fn();

vi.mock('../hooks/useApi', () => {
  const ok = (data: unknown) => vi.fn().mockResolvedValue({ data });
  return {
    api: {
      get: ok({}), post: ok({}), put: ok({}), patch: ok({}), delete: ok({}),
      defaults: { baseURL: '/api' },
      interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } },
    },
    tradingApi: {
      ohlcv: (...args: unknown[]) => ohlcvMock(...args),
      positions: ok([]), signals: ok([]), account: ok(null),
      trades: ok([]), placeOrder: ok({}), closePosition: ok({}), closeAllPositions: ok({}),
      regime: ok({ regime: 'BULLISH', confidence: 0.8, volatility: 'LOW', trend: 'UP' }),
      brainState: ok({ status: 'active', mode: 'paper', active_strategies: [] }),
      aiAnalysis: ok({ direction: 'long', confidence: 0.7, reasoning: '' }),
      riskMetrics: ok({}), emergencyStop: ok({}),
    },
    dataLayerApi: {
      historyCoverage: (...args: unknown[]) => historyCoverageMock(...args),
      tick: (...args: unknown[]) => tickMock(...args),
      health: ok({}), feeds: ok([]),
      sentiment: ok({ signal: {}, recent_articles: [] }), macro: ok({}),
      microstructure: ok({}), quality: ok({}), lineage: ok([]),
      providerConfiguration: ok({}),
    },
    mlApi: { accuracy: ok({}), models: ok([]), features: ok({ features: [] }), predict: vi.fn() },
    mlExtendedApi: { health: ok({ status: 'ok' }) },
    signalsApi: { active: ok([]), latest: ok([]), history: ok([]), summary: ok({}), analytics: ok({}) },
    performanceApi: { summary: ok({}), equityCurve: ok([]), trades: ok({ trades: [] }) },
    authApi: { me: vi.fn(), login: vi.fn(), logout: vi.fn() },
    getCsrfToken: vi.fn().mockResolvedValue('csrf'),
    prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
    resetCsrfCache: vi.fn(),
  };
});

const BAR_1D = (time: number) => ({
  timestamp: time,
  open: 4300 + time % 7,
  high: 4310 + time % 7,
  low: 4290 + time % 7,
  close: 4305 + time % 7,
  volume: 1000,
  historical_only: true,
  as_of: '2026-10-30T22:00:00+00:00',
  source: 'bundled_history',
});

function renderTerminal() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/trading']}>
        <Routes>
          <Route path="*" element={<Terminal />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

let Terminal: React.ComponentType;

beforeEach(async () => {
  Terminal = (await import('../pages/Trading')).default;
  resetChartCoverageCache();
  historyCoverageMock.mockReset();
  historyCoverageMock.mockResolvedValue({ data: COVERAGE });
  tickMock.mockReset();
  tickMock.mockResolvedValue({ data: { available: false } });
  ohlcvMock.mockReset();
  ohlcvMock.mockResolvedValue({
    data: Array.from({ length: 500 }, (_, i) => BAR_1D(1_760_000_000 + i * 86_400)),
  });
  useStore.setState({
    token: 'tok',
    user: { id: '1', email: 'a@b.com', username: 'trader1', role: 'trader' as const },
    isAuthenticated: true,
    prices: {}, priceHistory: {},
    positions: [], signals: [], account: null,
    wsStatus: 'disconnected', lastHeartbeat: null,
  });
});

afterEach(cleanup);

describe('the trading terminal picker', () => {
  it('lists every tradable symbol, not six of eight', async () => {
    renderTerminal();
    const select = (await screen.findByRole('combobox', { name: 'Chart symbol' })) as HTMLSelectElement;
    const options = within(select).getAllByRole('option').map((o) => (o as HTMLOptionElement).value);
    expect(options).toEqual(expect.arrayContaining(['AUD/USD', 'USD/CHF']));
    expect(options).toHaveLength(8);
    expect(select.value).toBe('XAU/USD');
  });

  it('offers the long timeframes and marks the ones that need a feed', async () => {
    renderTerminal();
    for (const tf of ['1w', '1M']) {
      expect(await screen.findByRole('button', { name: tf })).toBeTruthy();
    }
    const minute = screen.getByRole('button', { name: '1m' });
    expect(minute.getAttribute('title')).toMatch(/needs a live intraday feed/i);
    const daily = screen.getByRole('button', { name: '1d' });
    expect(daily.getAttribute('title')).toMatch(/bundled history/i);
  });

  it('asks for the depth the timeframe has, not a flat 300 bars', async () => {
    renderTerminal();
    await waitFor(() => expect(ohlcvMock).toHaveBeenCalled());
    // 1h is the default: 13,000 requested, and the export's own depth answers.
    expect(ohlcvMock).toHaveBeenCalledWith('XAU/USD', '1h', 13_000);

    await userEvent.click(screen.getByRole('button', { name: '1d' }));
    await waitFor(() => expect(ohlcvMock).toHaveBeenLastCalledWith('XAU/USD', '1d', 8_000));
  });

  it('labels bundled history with the date it ends', async () => {
    renderTerminal();
    const badge = await screen.findByText(/HISTORICAL · ends 2026-10-30/);
    expect(badge.getAttribute('title')).toMatch(/not a live price/i);
  });

  it('does not label live bars as historical', async () => {
    ohlcvMock.mockResolvedValue({
      data: Array.from({ length: 300 }, (_, i) => {
        const bar = BAR_1D(1_760_000_000 + i * 3_600) as Record<string, unknown>;
        delete bar.historical_only;
        delete bar.as_of;
        return { ...bar, source: 'price_engine' };
      }),
    });
    renderTerminal();
    await waitFor(() => expect(ohlcvMock).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByText(/HISTORICAL/)).toBeNull());
  });

  it('says WHY there is no tick instead of only STALLED', async () => {
    tickMock.mockResolvedValue({
      data: {
        available: false,
        diagnosis: {
          reason_code: 'no_source_configured',
          reason: 'no provider can price this symbol: set TWELVE_API_KEY or ALPHA_VANTAGE_KEY',
          hint: 'TWELVE_API_KEY / ALPHA_VANTAGE_KEY',
        },
      },
    });
    renderTerminal();

    // The banner names the symbol, the machine-readable code and the variable.
    expect(await screen.findByText(/XAU\/USD — no live tick/i)).toBeTruthy();
    expect(screen.getByText(/no_source_configured/)).toBeTruthy();
    expect(screen.getByText(/Set TWELVE_API_KEY/)).toBeTruthy();
  });

  it('says nothing extra when the feed is live', async () => {
    useStore.setState({ prices: { 'XAU/USD': {
      symbol: 'XAU/USD', bid: 4300, ask: 4300.2, mid: 4300.1, source: 'twelve_data',
      timestamp: new Date().toISOString(), change_pct: 0.1,
    } as never } });
    renderTerminal();
    await waitFor(() => expect(ohlcvMock).toHaveBeenCalled());
    expect(screen.queryByText(/no live tick/i)).toBeNull();
  });

  it('still renders the pickers when the coverage endpoint is unreachable', async () => {
    historyCoverageMock.mockRejectedValue(new Error('404'));
    renderTerminal();
    const select = (await screen.findByRole('combobox', { name: 'Chart symbol' })) as HTMLSelectElement;
    expect(within(select).getAllByRole('option')).toHaveLength(8);
    expect(await screen.findByRole('button', { name: '1M' })).toBeTruthy();
  });
});
