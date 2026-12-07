/**
 * T-10 — /trade "Trade History" tab "does nothing".
 *
 * Reproduced 2026-12-07 in a real browser (Playwright, vite + `run.py --mode
 * api`). The tab is NOT covered: `elementFromPoint` at its centre is the tab
 * button itself, the click switches the tab and fires
 * `GET /api/trading/trades?limit=30`. What the person saw as "nothing" was the
 * panel when that request failed: in the audit environment every authenticated
 * call returned 503 ("the token-revocation store cannot be reached"), and the
 * app-wide retry policy retries a 503 three times with 2 s / 4 s / 8 s delays,
 * so the panel sat on a skeleton for ~14 s and then said only "Failed to load
 * trade history", with the server's reason thrown away.
 *
 * With a working backend the same click renders "No closed trades yet"
 * (measured in the same browser run once Redis was reachable).
 *
 * These tests click the tab and assert the history panel renders in each case,
 * and that a refusal is shown at once, with the server's own reason.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const trades = vi.fn();

vi.mock('../hooks/useApi', async (orig) => {
  const real = await orig<typeof import('../hooks/useApi')>();
  return { ...real, tradingApi: { ...real.tradingApi, trades: (...a: unknown[]) => trades(...a) } };
});

vi.mock('../components/panels/PositionsTable', () => ({
  PositionsTable: () => <div>positions-table</div>,
}));

vi.mock('../store', async (orig) => {
  const real = await orig<typeof import('../store')>();
  return { ...real, useHasHydrated: () => true };
});

import { useStore } from '../store';
import { TradeBottomSection } from '../pages/Trade';

/** The app's own retry policy (src/App.tsx), so the test sees what a user sees. */
function appLikeClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failureCount, error) => {
          const status = (error as { response?: { status?: number } })?.response?.status;
          if (status === 401 || status === 403 || status === 404) return false;
          if (status === 503) return failureCount < 3;
          return failureCount < 2;
        },
        retryDelay: (attempt) => Math.min(1_000 * 2 ** attempt, 10_000),
        refetchOnWindowFocus: false,
      },
    },
  });
}

function renderSection() {
  return render(
    <QueryClientProvider client={appLikeClient()}>
      <MemoryRouter>
        <TradeBottomSection />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  trades.mockReset();
  useStore.setState({
    user: { id: 'u-1', email: 't@x', username: 't', role: 'trader' } as never,
    token: 'tok',
    isAuthenticated: true,
  } as never);
});
afterEach(cleanup);

describe('T-10: the Trade History tab answers the click', () => {
  it('switches to the history panel and shows an empty book as empty', async () => {
    trades.mockResolvedValue({ data: { trades: [], count: 0 } });
    renderSection();
    expect(screen.getByText('positions-table')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Trade History' }));
    expect(await screen.findByText('No closed trades yet')).toBeTruthy();
    expect(screen.queryByText('positions-table')).toBeNull();
    expect(trades).toHaveBeenCalledWith({ limit: 30 });
  });

  it('renders closed trades as rows', async () => {
    trades.mockResolvedValue({
      data: {
        trades: [{
          id: 't1', symbol: 'XAU/USD', side: 'buy', size: 0.1, entry_price: 2000,
          exit_price: 2010, realized_pnl: 10, opened_at: '2026-12-01T10:00:00Z',
          closed_at: '2026-12-01T11:00:00Z',
        }],
      },
    });
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'Trade History' }));
    expect(await screen.findByText('XAU/USD')).toBeTruthy();
  });

  it('shows a 503 refusal at once, with the server reason, not a 14 s skeleton', async () => {
    const reason =
      'Authentication service temporarily unavailable: the token-revocation store cannot be reached';
    trades.mockRejectedValue(
      Object.assign(new Error('Request failed with status code 503'), {
        isAxiosError: true,
        response: { status: 503, data: { detail: reason } },
      }),
    );
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'Trade History' }));
    // 1.5 s is well inside the first app-level retry delay (2 s).
    expect(await screen.findByText(new RegExp(reason), {}, { timeout: 1500 })).toBeTruthy();
    expect(trades).toHaveBeenCalledTimes(1);
  });
});
