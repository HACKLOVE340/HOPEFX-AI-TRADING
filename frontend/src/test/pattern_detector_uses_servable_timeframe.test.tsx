/**
 * The pattern detector must open on a timeframe the deployment can actually
 * serve, and must offer one when it cannot.
 *
 * Measured on 2026-10-08 against the running stack: `/api/trading/patterns` for
 * XAUUSD at `1h` answers `200` with an empty list and a note, because intraday
 * needs a live feed this deployment has not been given — while the same symbol
 * at `1d` returns **27 patterns** (confidence 0.93–0.98), 38 support/resistance
 * levels and 2 trendlines from the gold history that ships in `data/`.
 *
 * The page defaulted to `1h`, so a fresh install looked like a broken detector:
 * "insufficient price history", with no way to discover that another timeframe
 * was sitting right there. The backend had already made the refusal
 * machine-readable (`available_timeframes`, "so a chart can offer the switch
 * rather than making the operator parse a sentence") and nothing consumed it.
 *
 * These tests pin both halves of the repair: the default scan, and the offered
 * switch when a timeframe genuinely has no bars.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const patternsMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  tradingApi: {
    patterns: (...a: unknown[]) => patternsMock(...a),
    // The detector now offers the server's instrument catalogue rather than six
    // literals, so the harness has to answer the catalogue call too.
    symbols: () => Promise.resolve({
      data: [
        { symbol: 'XAUUSD', description: 'Gold vs US Dollar', category: 'metals', pip_size: 0.01, lot_size: 100 },
      ],
    }),
  },
}));

import PatternDetector from '../pages/PatternDetector';

const ok = (data: unknown) => Promise.resolve({ data });

const PATTERN = {
  pattern_type: 'double_bottom',
  direction: 'bullish',
  confidence: 0.9849,
  entry_price: 4336.4,
  target_price: 4726.6,
  stop_loss: 4200.0,
};

const NO_BARS = {
  patterns: [],
  symbol: 'XAUUSD',
  count: 0,
  note: 'No OHLCV data available for this symbol/timeframe yet. Pattern detection needs at least ~20 bars of history.',
};

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <PatternDetector />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  // Reset, then install a default immediately: a window with no implementation
  // returns `undefined` where the page expects `{ data }`, and the rejection
  // that follows is reported as an unhandled error even though the page catches
  // it. Each test overrides this.
  patternsMock.mockReset();
  patternsMock.mockImplementation(() => ok({ patterns: [], symbol: 'XAUUSD', count: 0 }));
});
afterEach(cleanup);

describe('the pattern detector', () => {
  it('opens on the timeframe the bundled history serves, not one needing a feed', async () => {
    patternsMock.mockImplementation(() => ok({ patterns: [PATTERN], symbol: 'XAUUSD', count: 1 }));
    renderPage();

    await waitFor(() => expect(patternsMock).toHaveBeenCalled());
    expect(patternsMock).toHaveBeenCalledWith('XAU/USD', '1d', 200, 0.5);
    // And the detected pattern is rendered, not just fetched.
    expect(await screen.findByText(/double bottom/i)).toBeTruthy();
  });

  it('offers the servable timeframe when the chosen one has no bars', async () => {
    patternsMock.mockImplementation((_symbol: string, timeframe: string) =>
      timeframe === '1d'
        ? ok({ patterns: [PATTERN], symbol: 'XAUUSD', count: 1 })
        : ok(NO_BARS),
    );

    renderPage();
    expect(await screen.findByText(/double bottom/i)).toBeTruthy();

    // A reader picks an intraday timeframe the deployment cannot serve.
    await userEvent.click(screen.getByRole('button', { name: '1h' }));

    // The page says why, and offers the one that works rather than a dead end.
    expect(await screen.findByText(/need a live data feed/i)).toBeTruthy();
    const switchButton = await screen.findByRole('button', { name: /scan 1d instead/i });

    await userEvent.click(switchButton);
    await waitFor(() => expect(patternsMock).toHaveBeenLastCalledWith('XAU/USD', '1d', 200, 0.5));
    expect(await screen.findByText(/double bottom/i)).toBeTruthy();
  });

  it('offers whatever the API names when it refuses with a 503', async () => {
    // Reject through a thenable rather than a native promise: `await` calls
    // `then(resolve, reject)`, the page's try/catch handles the rejection, and
    // nothing is left for the runner to report as an unhandled error.
    const refusal = Object.assign(new Error('Request failed with status code 503'), {
      response: {
        status: 503,
        data: {
          detail: {
            error: 'ohlcv_unavailable',
            message: 'No real OHLCV data available for XAU/USD 4h.',
            available_timeframes: ['1d'],
          },
        },
      },
    });
    patternsMock.mockImplementation((_symbol: string, timeframe: string) =>
      timeframe === '1d'
        ? Promise.resolve({ data: { patterns: [PATTERN], symbol: 'XAUUSD', count: 1 } })
        : { then: (_resolve: unknown, reject: (reason: unknown) => void) => reject(refusal) },
    );

    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '4h' }));

    // The API named `1d` in its refusal; that is the switch the page offers.
    expect(await screen.findByRole('button', { name: /scan 1d instead/i })).toBeTruthy();
  });
});
