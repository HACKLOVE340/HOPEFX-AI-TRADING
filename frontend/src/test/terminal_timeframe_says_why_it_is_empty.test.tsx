/**
 * Batch item 2 — /trading-terminal "15m does nothing".
 *
 * Browser run 2026-12-07 (Playwright, vite + `run.py --mode api`, no market
 * feed): the 15m button is not covered and the click works — it fires
 * `GET /api/trading/ohlcv/XAU%2FUSD?timeframe=15m` THREE times (the hook's
 * `retry: 2`), each answered 503 with
 *   detail.error = "ohlcv_unavailable",
 *   detail.message = "No real OHLCV data available for XAUUSD 15m ...",
 *   detail.available_timeframes = ["1d", "1w"].
 * The panel sat on "Loading price history…" through the retries and then said
 * only "The market feed has not returned bars", dropping the server's reason
 * and the timeframes that DO have data. No intraday feed is licensed (owner,
 * directive 91/105), so the honest answer is the reason, not a fix.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const fetchOHLCV = vi.fn();
vi.mock('../features/chart-bot/services/chart-api', async (orig) => {
  const real = await orig<typeof import('../features/chart-bot/services/chart-api')>();
  return { ...real, fetchOHLCV: (...a: unknown[]) => fetchOHLCV(...a) };
});
vi.mock('../components/CandleChart', () => ({
  CandleChart: ({ data }: { data: unknown[] }) => <div>candle-chart {data.length} bars</div>,
}));

import { TerminalChartPanel } from '../pages/TraderTerminal';

const MESSAGE =
  'No real OHLCV data available for XAUUSD 15m. The price engine and all fallback feeds are currently unavailable.';

function unavailable(tf: string) {
  return Object.assign(new Error('Request failed with status code 503'), {
    isAxiosError: true,
    response: {
      status: 503,
      data: { detail: { error: 'ohlcv_unavailable', message: MESSAGE.replace('15m', tf), timeframe: tf, available_timeframes: ['1d', '1w'] } },
    },
  });
}

function client() {
  return new QueryClient({
    defaultOptions: { queries: { retryDelay: (a) => Math.min(1_000 * 2 ** a, 10_000), refetchOnWindowFocus: false } },
  });
}

beforeEach(() => {
  fetchOHLCV.mockReset();
  fetchOHLCV.mockImplementation(async ({ timeframe }: { timeframe: string }) => {
    if (timeframe === '1d') return [{ time: 1_700_000_000, open: 1, high: 2, low: 0.5, close: 1.5 }];
    throw unavailable(timeframe);
  });
});
afterEach(cleanup);

function renderPanel() {
  return render(
    <QueryClientProvider client={client()}>
      <MemoryRouter>
        <TerminalChartPanel symbol="XAU/USD" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('a timeframe with no data says why, at once', () => {
  it('shows the server reason for 15m without retrying a definitive 503', async () => {
    renderPanel();
    const group = screen.getByRole('group', { name: 'Timeframe' });
    fireEvent.click(within(group).getByRole('button', { name: /^15m/ }));
    expect(await screen.findByText(/No real OHLCV data available for XAUUSD 15m/, {}, { timeout: 1500 })).toBeTruthy();
    const calls15 = fetchOHLCV.mock.calls.filter(([p]) => (p as { timeframe: string }).timeframe === '15m');
    expect(calls15).toHaveLength(1);
  });

  it('offers the timeframes the server says have data, and switching works', async () => {
    renderPanel();
    const offer = await screen.findByRole('button', { name: /show 1d/i }, { timeout: 1500 });
    fireEvent.click(offer);
    expect(await screen.findByText('candle-chart 1 bars')).toBeTruthy();
  });

  it('marks a timeframe the server reported as unavailable on its button', async () => {
    renderPanel();
    await screen.findByText(/No real OHLCV data/, {}, { timeout: 1500 });
    const group = screen.getByRole('group', { name: 'Timeframe' });
    const b5 = within(group).getByRole('button', { name: /^5m/ });
    expect(b5.getAttribute('title') ?? '').toMatch(/no data/i);
  });
});
