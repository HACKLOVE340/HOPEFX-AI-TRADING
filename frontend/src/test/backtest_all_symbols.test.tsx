/**
 * Backtest ALL available symbols — owner directive 2026-10-15.
 *
 * The page used to offer one free-text symbol box over an engine that only
 * shipped daily history for XAUUSD. The universe now comes from the backend
 * (GET /trading/symbols — never a hardcoded list), every symbol is selectable,
 * and the pooled multi-symbol run reports per-symbol truth: completed vs
 * failed, an unmeasured SE shown as "unmeasured" (never 0), the credibility
 * gate, and refusals (plan gate, unknown symbol) rendered as refusals — never
 * as zero-filled results.
 */
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { strategies, list, run, results, multiSymbol, symbols } = vi.hoisted(() => ({
  strategies: vi.fn(),
  list: vi.fn(),
  run: vi.fn(),
  results: vi.fn(),
  multiSymbol: vi.fn(),
  symbols: vi.fn(),
}));

vi.mock('../hooks/useApi', async (importOriginal) => {
  const mod = await importOriginal<typeof import('../hooks/useApi')>();
  return {
    ...mod,
    backtestApi: { strategies, list, run, results, multiSymbol, multiSymbolLatest: vi.fn() },
    tradingApi: { ...mod.tradingApi, symbols },
  };
});

import Backtest from '../pages/Backtest';

const UNIVERSE = [
  { symbol: 'XAUUSD', description: 'Gold vs US Dollar', category: 'metals', pip_size: 0.01, lot_size: 100, min_lot: 0.01, max_lot: 50, margin_rate: 0.02 },
  { symbol: 'EURUSD', description: 'Euro vs US Dollar', category: 'forex', pip_size: 0.0001, lot_size: 100000, min_lot: 0.01, max_lot: 100, margin_rate: 0.02 },
  { symbol: 'BTCUSD', description: 'Bitcoin vs US Dollar', category: 'crypto', pip_size: 1, lot_size: 1, min_lot: 0.001, max_lot: 10, margin_rate: 0.5 },
];

const MS_RESULT = {
  run_id: 'ms-1',
  status: 'completed',
  run_at: '2026-10-15T20:00:00+00:00',
  years: 10,
  oos_frac: 0.3,
  extended: false,
  n_symbols: 2,
  pooled_n_trades: 486,
  pooled_sharpe: 1.234,
  pooled_sharpe_se: 0.07,
  sharpe_gate_passed: true,
  sharpe_credible: true,
  message: 'Gate passed at target N',
  report_path: 'backtest/results/multi_symbol_report.json',
  symbols_requested: ['XAUUSD', 'EURUSD', 'BTCUSD'],
  symbols_ok: ['XAUUSD', 'EURUSD'],
  symbols_failed: ['BTCUSD'],
};

function renderPage() {
  return render(
    <MemoryRouter>
      <Backtest />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  strategies.mockResolvedValue({ data: { strategies: ['bollinger'] } });
  list.mockResolvedValue({ data: [] });
  symbols.mockResolvedValue({ data: UNIVERSE });
  multiSymbol.mockResolvedValue({ data: MS_RESULT });
});

describe('backtest all available symbols', () => {
  it('offers the whole backend universe, all selected by default', async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: 'XAUUSD' })).toBeInTheDocument());

    for (const s of UNIVERSE) {
      expect(screen.getByRole('button', { name: s.symbol })).toHaveAttribute('aria-pressed', 'true');
    }
    expect(screen.getByText('3/3 selected')).toBeInTheDocument();
    // the single-run input offers the universe too
    expect(document.getElementById('bt-universe')).not.toBeNull();
  });

  it('toggles a symbol out and back in', async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: 'BTCUSD' })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'BTCUSD' }));
    expect(screen.getByRole('button', { name: 'BTCUSD' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByText('2/3 selected')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Select all' }));
    expect(screen.getByRole('button', { name: 'BTCUSD' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('runs the pooled backtest with the selected universe', async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: /Run 3 symbols/ })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /Run 3 symbols/ }));
    await waitFor(() => expect(multiSymbol).toHaveBeenCalled());

    expect(multiSymbol.mock.calls[0]?.[0]).toMatchObject({
      symbols: ['XAUUSD', 'EURUSD', 'BTCUSD'],
      years: 10,
      smoke: false,
    });

    // per-symbol truth renders
    await waitFor(() => expect(screen.getByTestId('backtest-multi-result')).toBeInTheDocument());
    expect(screen.getByText('486')).toBeInTheDocument(); // pooled OOS trades
    expect(screen.getByText('PASSED')).toBeInTheDocument(); // gate
    expect(screen.getByText(/Completed \(2\)/)).toBeInTheDocument();
    expect(screen.getByText(/Failed — reported, never substituted \(1\)/)).toBeInTheDocument();
  });

  it('shows an unmeasured SE as unmeasured, never as zero', async () => {
    multiSymbol.mockResolvedValue({
      data: { ...MS_RESULT, n_symbols: 0, pooled_n_trades: 0, pooled_sharpe_se: null, sharpe_gate_passed: false, sharpe_credible: false, symbols_ok: [], symbols_failed: MS_RESULT.symbols_requested },
    });
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: /Run 3 symbols/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Run 3 symbols/ }));

    await waitFor(() => expect(screen.getByTestId('backtest-multi-result')).toBeInTheDocument());
    expect(screen.getByText('unmeasured')).toBeInTheDocument();
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();
    expect(screen.getByText(/None — no symbol had fetchable history/)).toBeInTheDocument();
  });

  it('renders the plan-gate 403 as a refusal, not as zeros', async () => {
    multiSymbol.mockRejectedValue({
      response: {
        data: {
          detail: {
            error: 'PLAN_LIMIT_EXCEEDED',
            required_plan: 'professional',
            current_plan: 'free',
            message: 'This feature requires the professional plan.',
          },
        },
      },
    });
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: /Run 3 symbols/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Run 3 symbols/ }));

    await waitFor(() => expect(screen.getByTestId('backtest-multi-refusal')).toBeInTheDocument());
    expect(screen.getByText(/Refused \(PLAN_LIMIT_EXCEEDED\)/)).toBeInTheDocument();
    expect(screen.getByText('This feature requires the professional plan.')).toBeInTheDocument();
  });

  it('labels a smoke run as a pipeline check, not an evaluation', async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: /Run 3 symbols/ })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('checkbox', { name: /Smoke run/ }));
    fireEvent.click(screen.getByRole('button', { name: /Run 3 symbols/ }));
    await waitFor(() => expect(multiSymbol).toHaveBeenCalled());
    expect(multiSymbol.mock.calls[0]?.[0]).toMatchObject({ smoke: true });

    await waitFor(() => expect(screen.getByTestId('backtest-multi-result')).toBeInTheDocument());
    expect(screen.getByText(/Smoke run: symbols without a reachable feed ran on synthetic bars/)).toBeInTheDocument();
  });
});
