/**
 * A headline figure must answer where it was clicked, not send the reader away.
 *
 * Measured, not assumed: `audit-2026-10/browser/drilldown.mjs` signed in through the app's own
 * form and clicked the dashboard's controls one at a time, recording whether the result appeared
 * **on that page** or the browser left it. `/dashboard` scored **1 in place, 7 away** — and all
 * seven were headline figures rendered as `<a href>`: clicking "EQUITY $100,000" to ask what moved
 * it went to `/wallet`, clicking the Sharpe tile went to `/performance`. That is the owner's own
 * complaint in a different place on the page ("I click replay and it sends me to strategy").
 *
 * The repair keeps the door and moves it inside the answer: a figure is now a disclosure button
 * that opens a panel on the same route, built only from what the page has already loaded, ending
 * with the same route as a real link for the reader who wants the whole history.
 *
 * What this file holds:
 *   1. clicking a figure does **not** navigate;
 *   2. the answer appears inside `role="region"`, named for the figure;
 *   3. the door survives, as an `a[href]` inside the panel (openable in a new tab);
 *   4. one figure at a time, and the second click closes it;
 *   5. unmeasured is `—`, never `0.00` — the arithmetic rule the whole panel rests on;
 *   6. a total over part of the book says how many rows it covers.
 */
import React from 'react';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, cleanup, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useStore } from '../store';
import { CommandStrip } from '../components/dashboard/CommandStrip';
import {
  NOT_MEASURED,
  accountAnswerRows,
  bookAnswerRows,
  pnlAnswerRows,
  winRateAnswerRows,
} from '../components/figureAnswerRows';
import type { Position } from '../types/trading';

const position = (over: Partial<Position> = {}): Position => ({
  id: '4e012dc3-49ea-4f1e-9a4f-000000000001',
  symbol: 'XAUUSD',
  side: 'long',
  size: 0.1,
  entry_price: 3300,
  current_price: 3301,
  unrealized_pnl: 12.5,
  realized_pnl: 0,
  opened_at: '2026-10-16T01:00:00+00:00',
  ...over,
});

/** The route the reader is on, so "did the click leave the page" is measured, not inferred. */
const PathProbe: React.FC<{ onChange: (path: string) => void }> = ({ onChange }) => {
  const { pathname } = useLocation();
  onChange(pathname);
  return null;
};

const renderStrip = (positions: readonly Position[] = []) => {
  let path = '';
  const ui = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/dashboard']}>
        <PathProbe onChange={(p) => { path = p; }} />
        <Routes>
          <Route
            path="/dashboard"
            element={
              <CommandStrip
                ranges={[{ key: 'ALL', label: 'All' }]}
                activeRange="ALL"
                onRange={() => {}}
                windowed={[
                  { timestamp: '2026-10-16T00:00:00+00:00', equity: 100000, drawdown: 0 },
                  { timestamp: '2026-10-16T06:00:00+00:00', equity: 100250, drawdown: 0 },
                ]}
                heldCount={2}
                positions={positions}
              />
            }
          />
          <Route path="/wallet" element={<div>wallet page</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...ui, route: () => path };
};

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({
    token: 't',
    isAuthenticated: true,
    user: { id: 'u', email: 'a@b.c', username: 'x', role: 'trader' } as never,
    account: {
      balance: 100000,
      equity: 100250,
      daily_pnl: 250,
      daily_pnl_pct: 0.25,
      total_pnl: 1250,
      win_rate: 62.5,
      sharpe_ratio: 1.4,
      sortino_ratio: 1.9,
      max_drawdown: 4.2,
      open_trades: 1,
      cvar_95: 800,
      open_risk_pct: 0.8,
    },
  });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe('a dashboard figure answers on the page that asked', () => {
  it('opens its answer without navigating away', () => {
    const { getByRole, route, queryByRole } = renderStrip([position()]);

    const equity = getByRole('button', { name: /^Equity: / });
    expect(equity.getAttribute('aria-expanded')).toBe('false');
    expect(queryByRole('region')).toBeNull();

    fireEvent.click(equity);

    // The whole point: the reader is still on /dashboard, and the answer is here.
    expect(route()).toBe('/dashboard');
    const panel = getByRole('region');
    expect(equity.getAttribute('aria-expanded')).toBe('true');
    expect(panel.getAttribute('aria-label')).toMatch(/Equity/);
    // The reading that was clicked is restated, and the samples behind it are named.
    expect(panel.textContent).toMatch(/100,250/);
    expect(panel.textContent).toMatch(/2 of 2/);
  });

  it('keeps the door — as a real link inside the answer', () => {
    const { getByRole } = renderStrip([position()]);
    fireEvent.click(getByRole('button', { name: /^Equity: / }));

    const door = getByRole('link', { name: /^Equity: .*— open the balance and every movement in it/ });
    // An anchor with an href, not an onClick: it can be opened in a new tab, copied,
    // and found by a link inventory — the same standard WP-07 applied to position rows.
    expect(door.getAttribute('href')).toBe('/wallet');
    expect(door.textContent).not.toContain('/wallet');
  });

  it('shows one figure at a time, and the same figure twice closes it', () => {
    const { getByRole, queryByRole } = renderStrip([position()]);

    fireEvent.click(getByRole('button', { name: /^Equity: / }));
    expect(getByRole('region').getAttribute('aria-label')).toMatch(/Equity/);

    fireEvent.click(getByRole('button', { name: /^Daily P&L: / }));
    const regions = queryByRole('region');
    expect(regions).not.toBeNull();
    expect(getByRole('region').getAttribute('aria-label')).toMatch(/Daily P&L/);

    fireEvent.click(getByRole('button', { name: /^Daily P&L: / }));
    expect(queryByRole('region')).toBeNull();
  });

  it('gives the book one answer shared by the three figures that describe it', () => {
    const { getByRole } = renderStrip([
      position(),
      position({ id: 'fae7c60d-0000-4000-8000-000000000002', symbol: 'EURUSD', side: 'short', size: 0.2, unrealized_pnl: -3.5 }),
    ]);

    fireEvent.click(getByRole('button', { name: /^Open Trades: / }));
    const panel = getByRole('region');
    // The positions themselves, not a count of them: a reader asking "which trades" gets
    // the rows, and each row names its symbol, side and size.
    expect(panel.textContent).toMatch(/XAUUSD · LONG · 0.1/);
    expect(panel.textContent).toMatch(/EURUSD · SHORT · 0.2/);
    expect(panel.textContent).toMatch(/\+\$12\.50/);
  });
});

describe('the rows a figure answers with never invent a number', () => {
  it('renders an unmeasured reading as an em dash, not as zero', () => {
    // A fresh account: no closed trade, so no win rate to state.
    const rows = winRateAnswerRows({ balance: 100000 }, 0);
    const winRate = rows.find((r) => r.label === 'Win rate');
    expect(winRate?.value).toBe(NOT_MEASURED);
    expect(winRate?.value).not.toMatch(/0/);

    const pnl = pnlAnswerRows({}).find((r) => r.label === 'Total P&L');
    expect(pnl?.value).toBe(NOT_MEASURED);

    const account = accountAnswerRows({ balance: 10 }).find((r) => r.label === 'Equity');
    expect(account?.value).toBe(NOT_MEASURED);
  });

  it('says how much of the book an exposure total covers', () => {
    const { rows, note } = bookAnswerRows([
      position(),
      // A position with no mark: `unrealized_pnl` is not a number, so it is not summed.
      position({ id: '0b91f4a2-0000-4000-8000-000000000003', symbol: 'GBPUSD', unrealized_pnl: Number.NaN }),
    ]);
    const unrealised = rows.find((r) => r.label === 'Unrealised P&L');
    expect(unrealised?.value).toMatch(/1 of 2 marked/);
    expect(note).toMatch(/covers 1 of 2/);
  });

  it('states an empty book rather than showing a blank panel', () => {
    const { rows, note } = bookAnswerRows([]);
    expect(rows).toEqual([{ label: 'Open positions', value: '0' }]);
    expect(note).toMatch(/holds no open position/);
  });
});
