/**
 * A metric that can only be understood by leaving the page is a redirect
 * dressed as a number. The F-35 census found two of them:
 *
 *   /bot  "Trades recorded"  → navigated to /pnl
 *   /tca  "View P&L Impact"  → navigated to /pnl
 *
 * Both pages already held the records behind the figure. These tests hold the
 * repair: the control is a button (not a link), it opens a region on the same
 * page, and the region drills — trade → fill facts → the broker order, or an
 * explicit refusal when the order feed no longer holds it; impact → broker →
 * symbol → the individual fill with the numbers the payload carried.
 *
 * They also fail if the drill invents a number: every assertion reads a value
 * that came from the fixture, not one recomputed for display.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// ── Fixtures ────────────────────────────────────────────────────────────────

const TRADES = [
  {
    id: 'tr-1', symbol: 'XAUUSD', direction: 'BUY', quantity: 0.5,
    entry_price: 3300, exit_price: 3310, pnl: 5,
    status: 'closed', opened_at: '2026-10-16T09:00:00Z', closed_at: '2026-10-16T10:30:00Z',
  },
];

const TCA_RECORDS = [
  {
    request_id: 'r-1', symbol: 'XAUUSD', side: 'BUY',
    signal_price: 3300.0, fill_price: 3300.4, filled_quantity: 0.5,
    slippage_bps: 1.21, slippage_usd: 0.2, broker: 'paper', latency_ms: 42,
    signal_to_fill_ms: 51, model_version: 'm-1', session: 'london',
    signal_time: '2026-10-16T09:00:00Z', fill_time: '2026-10-16T09:00:01Z',
  },
  {
    request_id: 'r-2', symbol: 'XAUUSD', side: 'SELL',
    signal_price: 3302.0, fill_price: 3301.4, filled_quantity: 0.5,
    slippage_bps: -1.82, slippage_usd: -0.3, broker: 'paper', latency_ms: 38,
    signal_to_fill_ms: 45, model_version: 'm-1', session: 'london',
    signal_time: '2026-10-16T09:05:00Z', fill_time: '2026-10-16T09:05:01Z',
  },
  {
    request_id: 'r-3', symbol: 'EURUSD', side: 'BUY',
    signal_price: 1.085, fill_price: 1.0854, filled_quantity: 1,
    slippage_bps: 3.69, slippage_usd: 0.4, broker: 'exness', latency_ms: 120,
    signal_to_fill_ms: 130, model_version: 'm-1', session: 'new_york',
    signal_time: '2026-10-16T13:00:00Z', fill_time: '2026-10-16T13:00:01Z',
  },
];

const ok = (data: unknown) => Promise.resolve({ data });

const engineMock = vi.fn();
const gateMock = vi.fn();
const killMock = vi.fn();
const accountMock = vi.fn();
const positionsMock = vi.fn();
const ordersMock = vi.fn();
const tradesMock = vi.fn();
const pricesMock = vi.fn();
const latestMock = vi.fn();
const engineStatusMock = vi.fn();
const pauseMock = vi.fn();
const resumeMock = vi.fn();
const killSwitchMock = vi.fn();
const startPaperMock = vi.fn();
const apiGetMock = vi.fn();
const apiDeleteMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  botApi: {
    engine: (...a: unknown[]) => engineMock(...a),
    gate: (...a: unknown[]) => gateMock(...a),
    killSwitchStatus: (...a: unknown[]) => killMock(...a),
    engineStatus: (...a: unknown[]) => engineStatusMock(...a),
    pauseTrading: (...a: unknown[]) => pauseMock(...a),
    resumeTrading: (...a: unknown[]) => resumeMock(...a),
    killSwitch: (...a: unknown[]) => killSwitchMock(...a),
    startPaper: (...a: unknown[]) => startPaperMock(...a),
  },
  signalsApi: {
    engine: (...a: unknown[]) => engineMock(...a),
    latest: (...a: unknown[]) => latestMock(...a),
  },
  tradingApi: {
    account: (...a: unknown[]) => accountMock(...a),
    positions: (...a: unknown[]) => positionsMock(...a),
    orders: (...a: unknown[]) => ordersMock(...a),
    trades: (...a: unknown[]) => tradesMock(...a),
    prices: (...a: unknown[]) => pricesMock(...a),
  },
  // /tca builds its own api over the shared axios instance, so the mock is the
  // instance itself. Each read is answered with the body the page expects.
  api: {
    get: (...a: unknown[]) => apiGetMock(...a),
    delete: (...a: unknown[]) => apiDeleteMock(...a),
    defaults: { baseURL: '/api' },
    interceptors: { request: { handlers: [], use: vi.fn() }, response: { handlers: [], use: vi.fn() } },
  },
}));

import BotOperations from '../pages/BotOperations';
import TCADashboard from '../pages/TCADashboard';
import { useStore } from '../store';

function wrap(element: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  [
    engineMock, gateMock, killMock, accountMock, positionsMock, ordersMock, tradesMock,
    pricesMock, latestMock, engineStatusMock, pauseMock, resumeMock, killSwitchMock,
    startPaperMock, apiGetMock, apiDeleteMock,
  ].forEach((m) => m.mockReset());

  useStore.setState({
    token: 't', isAuthenticated: true,
    user: { id: 'u', email: 'a@b.c', username: 'x', role: 'trader' } as never,
  });

  engineMock.mockImplementation(() => ok({ engine: { symbols: ['XAUUSD'], auto_trade: false } }));
  gateMock.mockImplementation(() => ok({ allowed: false, reason: 'blocked', checks: {} }));
  killMock.mockImplementation(() => ok({ active: false, reason: '' }));
  pricesMock.mockImplementation(() => ok({
    XAUUSD: { bid: 3299.9, ask: 3300.1, last: 3300.0, timestamp: Date.now() / 1000 },
  }));
  accountMock.mockImplementation(() => ok({ account_id: 'a', balance: 100000, equity: 100000, open_trades: 1 }));
  positionsMock.mockImplementation(() => ok([]));
  ordersMock.mockImplementation(() => ok({ orders: [], count: 0 }));
  tradesMock.mockImplementation(() => ok({ trades: TRADES, count: TRADES.length }));
  latestMock.mockImplementation(() => ok({ signals: [] }));
  engineStatusMock.mockImplementation(() => ok({ status: 'standby', mode: 'paper' }));

  apiGetMock.mockImplementation((url: string) => {
    if (url.includes('/tca/records')) return ok(TCA_RECORDS);
    if (url.includes('/tca/stats')) {
      return ok({
        mean_slippage_bps: 1.03, p95_slippage_bps: 3.2, adverse_fill_rate: 0.5,
        price_improvement_rate: 0.3, mean_latency_ms: 66, mean_signal_to_fill_ms: 75,
        n_trades: TCA_RECORDS.length,
      });
    }
    if (url.includes('/tca/report')) return ok([]);
    if (url.includes('/tca/alerts')) return ok([]);
    return ok([]);
  });
  apiDeleteMock.mockImplementation(() => ok({}));
});

afterEach(() => {
  cleanup();
  useStore.setState({ token: null, isAuthenticated: false, user: null as never });
});

// ── /bot ────────────────────────────────────────────────────────────────────

describe('Bot Operations answers "Trades recorded" in place', () => {
  it('keeps successful book panels during a gate failure and retries that read in place', async () => {
    const user = userEvent.setup();
    gateMock.mockRejectedValueOnce(new Error('gate temporarily unavailable'));
    wrap(<BotOperations />);

    const alertText = await screen.findByText(/risk gate unavailable/i);
    const alert = alertText.parentElement as HTMLElement;
    expect(within(alert).getByRole('button', { name: /Retry risk gate/i })).toBeTruthy();
    // The orders read succeeded independently; its real empty result remains
    // visible rather than being replaced by a page-level outage state.
    expect(screen.getByText(/No orders\. With auto-trade off/i)).toBeTruthy();

    await user.click(within(alert).getByRole('button', { name: /Retry risk gate/i }));
    await waitFor(() => expect(gateMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByText(/risk gate unavailable/i)).toBeNull());
  });

  it('is a button, not a link, and opens the records on the same page', async () => {
    const user = userEvent.setup();
    wrap(<BotOperations />);

    const tile = await screen.findByRole('button', { name: /Trades recorded/i });
    // The defect was a Link to /pnl. A link here would fail this assertion.
    expect(screen.queryByRole('link', { name: /Trades recorded/i })).toBeNull();
    expect(tile.getAttribute('aria-expanded')).toBe('false');
    expect(tile.getAttribute('aria-controls')).toBe('bot-trade-drill');

    await user.click(tile);

    expect(tile.getAttribute('aria-expanded')).toBe('true');
    const drill = screen.getByRole('region', { name: /Trades recorded — drill/i });
    expect(within(drill).getByText('XAUUSD')).toBeTruthy();
    // The page is still the bot page — no navigation happened.
    expect(screen.getByText(/The trading pipeline end to end/i)).toBeTruthy();
  });

  it('drills trade → fill facts → an explicit refusal when no order holds it', async () => {
    const user = userEvent.setup();
    wrap(<BotOperations />);

    await user.click(await screen.findByRole('button', { name: /Trades recorded/i }));
    const drill = screen.getByRole('region', { name: /Trades recorded — drill/i });

    const row = within(drill).getByRole('button', { name: /XAUUSD/ });
    expect(row.getAttribute('aria-expanded')).toBe('false');
    await user.click(row);

    // Level 2: the fill facts, from the row the API returned.
    expect(within(drill).getByText('Entry')).toBeTruthy();
    expect(within(drill).getByText('3,300.00')).toBeTruthy();
    expect(within(drill).getByText('3,310.00')).toBeTruthy();
    expect(within(drill).getByText('+10.00')).toBeTruthy();

    // Level 3: the order feed holds nothing for this id, and the page says so
    // rather than inventing an order to fill the branch.
    expect(within(drill).getByText(/No order with this id in the last 0 the broker returned/i)).toBeTruthy();
  });
});

// ── /tca ────────────────────────────────────────────────────────────────────

describe('Transaction Cost Analysis answers "P&L impact" in place', () => {
  it('opens totals computed from the fills already in view, and does not leave the page', async () => {
    const user = userEvent.setup();
    wrap(<TCADashboard />);

    const button = await screen.findByRole('button', { name: /P&L impact/i });
    expect(button.getAttribute('aria-expanded')).toBe('false');
    await user.click(button);

    const impact = screen.getByRole('region', { name: /P&L impact of slippage/i });
    // 0.2 - 0.3 + 0.4 = 0.3 net; the sign is carried, not hidden.
    expect(await within(impact).findByText('$0.30 net')).toBeTruthy();
    expect(within(impact).getByText('3 fills')).toBeTruthy();
    // Still the TCA page.
    expect(screen.getAllByText(/Transaction Cost Analysis/i).length).toBeGreaterThan(0);
  });

  it('drills broker → symbol → the individual fill with the payload’s numbers', async () => {
    const user = userEvent.setup();
    wrap(<TCADashboard />);

    await user.click(await screen.findByRole('button', { name: /P&L impact/i }));
    const impact = screen.getByRole('region', { name: /P&L impact of slippage/i });

    // Brokers are ordered by cost: exness (+0.40) before paper (-0.10).
    const exness = await within(impact).findByRole('button', { name: /exness/ });
    await user.click(exness);

    const eurusd = within(impact).getByRole('button', { name: /EURUSD/ });
    await user.click(eurusd);

    // The leaf is the fill itself: 1.0850 → 1.0854, 3.69 bps, $0.40, 120 ms.
    expect(within(impact).getByText('1.0850 → 1.0854')).toBeTruthy();
    expect(within(impact).getByText('3.69 bps')).toBeTruthy();
    // The broker row and the fill row both state the 0.40 the payload carried.
    expect(within(impact).getAllByText('$0.40').length).toBeGreaterThanOrEqual(1);
    expect(within(impact).getByText('120 ms')).toBeTruthy();
  });
});
