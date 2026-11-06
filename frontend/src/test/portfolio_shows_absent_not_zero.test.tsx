/**
 * WP-02 — Portfolio: an unmeasured figure is absent, never zero.
 *
 * Rule 2 of AGENTS.md, and the same sentence PositionDetail.tsx already
 * enforces on its own fields. The Portfolio tiles applied `?? 0` to every
 * performance field, so a paper account with no closed trades rendered
 * `Sharpe 0.00`, `CVaR $0.00`, `Win Rate +0.00%` — twelve real-looking
 * readings carrying a green/red direction claim, where the API had sent
 * `null`. `api/trading.py::get_performance_summary` returns `None` for all of
 * them when there is nothing to measure, so the page was the outlier.
 *
 * The second half of the file pins the units. `total_return_pct`, `win_rate`
 * and `max_drawdown_pct` arrive already multiplied by 100 (the endpoint
 * rounds them after `* 100`, and `types/trading.ts` documents "Win rate as a
 * percentage 0–100 … API sends it pre-multiplied"). The page ran them through
 * `lib/utils.fmtPct`, which multiplies by 100 again: the live 12.5% return
 * would have rendered as "+1250.00%". `cvar_95` is the one field that is a
 * fraction, and it was rendered as money.
 *
 * The `useOrchestratorData` hooks are stubbed: this file is about what the
 * page DISPLAYS, and the hook-to-store path has its own coverage. The store is
 * the page's real input (Portfolio reads `selectPerformanceSummary` /
 * `selectAccount`), so setting it directly is the shortest honest path to the
 * render contract.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';
import { useStore } from '../store';
import { ToastProvider } from '../components/Toast';

// ─── Mocks ────────────────────────────────────────────────────────────────────

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: vi.fn(() => ({ send: vi.fn() })),
}));

vi.mock('../hooks/useApi', () => ({
  tradingApi: {
    trades:    vi.fn().mockResolvedValue({ data: { trades: [] } }),
    positions: vi.fn().mockResolvedValue({ data: { positions: [] } }),
    account:   vi.fn().mockResolvedValue({ data: null }),
    orderbook: vi.fn().mockResolvedValue({ data: {} }),
  },
  performanceApi: {
    tradingSummary: vi.fn().mockResolvedValue({ data: {} }),
    equityCurve:    vi.fn().mockResolvedValue({ data: [] }),
  },
}));

vi.mock('../hooks/useOrchestratorData', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../hooks/useOrchestratorData')>();
  const noop = () => ({ data: undefined });
  return {
    ...actual,
    useAccount:            noop,
    usePerformanceSummary: noop,
    useEquityCurve:        noop,
    usePositions:          noop,
  };
});

// ─── Helpers ──────────────────────────────────────────────────────────────────

function wrap(element: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter>
          <Routes><Route path="*" element={element} /></Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

async function renderPortfolio() {
  const Portfolio = (await import('../pages/Portfolio')).default;
  return wrap(<Portfolio />);
}

/**
 * The value element of the tile whose caption is `label`. StatTile renders
 * `<caption><value data-measured><sub>` inside the tile root, so the caption's
 * parent is the tile and the value element is the only `[data-measured]` in it.
 */
function tile(label: string): HTMLElement {
  const caption = screen.getByText(label);
  const root = caption.parentElement;
  const value = root?.querySelector('[data-measured]');
  if (!(value instanceof HTMLElement)) throw new Error(`no value element for tile "${label}"`);
  return value;
}

const NUMERIC_FIELDS = {
  total_return_pct: 12.5,
  sharpe_ratio:     1.8,
  sortino_ratio:    2.1,
  max_drawdown_pct: 8.5,
  win_rate:         62.5,
  profit_factor:    1.6,
  total_trades:     42,
  avg_trade_pnl:    45,
  best_trade:       320,
  worst_trade:      -180,
  cvar_95:          0.023,
};

beforeEach(() => {
  useStore.setState({
    token: 'tok',
    user: { id: 'u1', email: 'a@b.com', username: 'trader1', role: 'trader' } as never,
    isAuthenticated: true,
    account: null,
    performanceSummary: undefined,
    positions: [],
    equityCurve: [],
  });
});

// ─── Absent is not zero ───────────────────────────────────────────────────────

describe('Portfolio performance tiles: absent is not zero', () => {
  it('renders an em dash for every unmeasured field and claims no direction', async () => {
    act(() => {
      useStore.getState().setPerformanceSummary({
        total_return_pct: null,
        sharpe_ratio:     null,
        sortino_ratio:    null,
        max_drawdown_pct: null,
        win_rate:         null,
        profit_factor:    null,
        total_trades:     0,          // a real measurement: nothing has closed
        avg_trade_pnl:    null,
        best_trade:       null,
        worst_trade:      null,
        cvar_95:          null,
      } as never);
    });
    await renderPortfolio();

    const unmeasured = {
      'Total Return':  '—',
      'Sharpe Ratio':  '—',
      'Sortino Ratio': '—',
      'Max Drawdown':  '—',
      'Win Rate':      '—',
      'Profit Factor': '—',
      'Avg Trade P&L': '—',
      'Best Trade':    '—',
      'Worst Trade':   '—',
      'CVaR 95%':      '—',
    } as const;

    for (const [label, expected] of Object.entries(unmeasured)) {
      const value = tile(label);
      expect(value).toHaveTextContent(expected);
      expect(value.dataset.measured).toBe('false');
      // A direction is a measurement too. An unmeasured tile must not be
      // painted green or red as if the number had been read.
      expect(value.className).not.toContain('--bull');
      expect(value.className).not.toContain('--bear');
      expect(value.getAttribute('title')).toMatch(/not measured/i);
    }

    // The old rendering: twelve zero-defaults dressed as readings.
    for (const ghost of ['+0.00%', '0.00', '$0.00']) {
      expect(screen.queryByText(ghost)).toBeNull();
    }
    expect(screen.queryByText(/\$-?0\.00/)).toBeNull();
  });

  it('still shows a measured zero as a measurement, not as absent', async () => {
    act(() => {
      useStore.getState().setPerformanceSummary({
        ...NUMERIC_FIELDS,
        total_return_pct: 0,       // flat, but read
        win_rate:         0,       // no winners, but measured
        total_trades:     0,
      } as never);
    });
    await renderPortfolio();

    const totalReturn = tile('Total Return');
    expect(totalReturn).toHaveTextContent('+0.00%');
    expect(totalReturn.dataset.measured).toBe('true');
    expect(totalReturn.getAttribute('title') ?? '').not.toMatch(/not measured/i);

    const winRate = tile('Win Rate');
    expect(winRate).toHaveTextContent('+0.00%');
    expect(winRate.dataset.measured).toBe('true');

    const trades = tile('Total Trades');
    expect(trades).toHaveTextContent('0');
    expect(trades.dataset.measured).toBe('true');
  });
});

// ─── Units ────────────────────────────────────────────────────────────────────

describe('Portfolio performance tiles: units match the endpoint contract', () => {
  it('renders pre-multiplied percentages without multiplying again', async () => {
    act(() => {
      useStore.getState().setPerformanceSummary(NUMERIC_FIELDS as never);
    });
    await renderPortfolio();

    expect(tile('Total Return')).toHaveTextContent('+12.50%');
    expect(tile('Win Rate')).toHaveTextContent('+62.50%');
    // Drawdown is a loss: the endpoint sends the magnitude, the tile shows the
    // sign a trader reads it with.
    expect(tile('Max Drawdown')).toHaveTextContent('-8.50%');

    expect(screen.queryByText('+1250.00%')).toBeNull();
    expect(screen.queryByText('+6250.00%')).toBeNull();
  });

  it('converts the one fraction-valued field (cvar_95) into a percentage', async () => {
    act(() => {
      useStore.getState().setPerformanceSummary(NUMERIC_FIELDS as never);
    });
    await renderPortfolio();

    // 0.023 is a return fraction — 2.30% of equity, never "$0.02".
    const cvar = tile('CVaR 95%');
    expect(cvar).toHaveTextContent('-2.30%');
    expect(cvar.textContent).not.toContain('$');
  });

  it('formats the ratio and money fields as the type declares them', async () => {
    act(() => {
      useStore.getState().setPerformanceSummary(NUMERIC_FIELDS as never);
    });
    await renderPortfolio();

    expect(tile('Sharpe Ratio')).toHaveTextContent('1.80');
    expect(tile('Sortino Ratio')).toHaveTextContent('2.10');
    expect(tile('Profit Factor')).toHaveTextContent('1.60');
    expect(tile('Total Trades')).toHaveTextContent('42');
    expect(tile('Avg Trade P&L')).toHaveTextContent('$45.00');
  });
});

// ─── Account summary ──────────────────────────────────────────────────────────

describe('Portfolio account tiles: absent is not zero', () => {
  it('distinguishes an unread balance from a zero margin and a missing P&L', async () => {
    act(() => {
      useStore.getState().setAccount({
        balance:      10_000,
        equity:       10_000,
        margin_used:  0,        // read: nothing is committed
        margin_free:  10_000,
        margin_level: 0,
        daily_pnl:    null,     // never read: no daily close yet
        total_pnl:    null,
        currency:     'USD',
      } as never);
    });
    await renderPortfolio();

    const margin = tile('Margin Used');
    expect(margin).toHaveTextContent('$0.00');
    expect(margin.dataset.measured).toBe('true');

    const pnl = tile('Unrealized P&L');
    expect(pnl).toHaveTextContent('—');
    expect(pnl.dataset.measured).toBe('false');
    expect(pnl.className).not.toContain('--bull');
    expect(pnl.className).not.toContain('--bear');

    const daily = tile('Daily P&L');
    expect(daily).toHaveTextContent('—');
    expect(daily.dataset.measured).toBe('false');

    // The old page: `total_pnl ?? 0` painted a +$0.00 unrealized P&L green.
    expect(screen.queryByText('+$0.00')).toBeNull();
    expect(screen.queryByText('-$0.00')).toBeNull();
  });
});
