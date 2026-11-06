/**
 * `/backtest` runs a backtest or says why it could not — the alias it replaced did neither.
 *
 * The route existed and redirected to `/ai-strategy`, which generates a strategy and shows the
 * backtest the generator happened to run. Four pages link here promising a run, so asking for
 * one returned the reader to the page they came from (F-39).
 *
 * These tests hold the three states apart, because the shape that must not come back is the
 * one the API shipped for months: a failed run answering `201` with `final_equity` equal to
 * the request's own `initial_capital` and every other metric `0.0`.
 */
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// `vi.hoisted` because the factory below is lifted above this line by vitest — a plain
// `const` here is a ReferenceError at import time, not a test failure.
const { strategies, list, run, results } = vi.hoisted(() => ({
  strategies: vi.fn(),
  list: vi.fn(),
  run: vi.fn(),
  results: vi.fn(),
}));

vi.mock('../hooks/useApi', async (importOriginal) => {
  const mod = await importOriginal<typeof import('../hooks/useApi')>();
  return { ...mod, backtestApi: { strategies, list, run, results } };
});

import Backtest from '../pages/Backtest';

const COMPLETED = {
  run_id: 'r-1',
  strategy: 'bollinger',
  symbol: 'XAUUSD',
  start_date: '2022-01-03',
  end_date: '2022-12-31',
  initial_capital: 10000,
  final_equity: 10295.66,
  total_return_pct: 2.9566,
  max_drawdown_pct: 8.98,
  sharpe_ratio: 0.5944,
  total_trades: 16,
  win_rate_pct: 50,
  status: 'completed',
  error: null,
  created_at: '2026-10-14T18:00:00Z',
};

const mount = async () => {
  await act(async () => {
    render(
      <MemoryRouter>
        <Backtest />
      </MemoryRouter>,
    );
  });
};

beforeEach(() => {
  vi.clearAllMocks();
  strategies.mockResolvedValue({ data: { strategies: ['bollinger', 'rsi'] } });
  list.mockResolvedValue({ data: [] });
});

describe('the backtest surface', () => {
  it('offers the strategies the API can build, and runs one', async () => {
    run.mockResolvedValue({ data: COMPLETED });
    await mount();

    const select = screen.getByLabelText('Strategy') as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(['bollinger', 'rsi']);

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /run backtest/i }));
    });

    const card = screen.getByTestId('backtest-result');
    // Units, not bare numbers: a percent column that does not say percent is the defect
    // this audit keeps finding in the metric surfaces.
    expect(card).toHaveTextContent('+2.96');
    expect(card).toHaveTextContent('% over the range');
    expect(card).toHaveTextContent('0.59');
    expect(card).toHaveTextContent('ratio');
    expect(card).toHaveTextContent('16');
    expect(card).toHaveTextContent('50.0');
    expect(screen.queryByTestId('backtest-refusal')).toBeNull();
  });

  it('renders a structured refusal with its remedies, and no metrics at all', async () => {
    run.mockRejectedValue({
      response: {
        status: 422,
        data: {
          detail: {
            error: 'backtest_data_unavailable',
            message: 'No data for EURUSD 2022-01-03→2022-12-31 at 1d.',
            remedy: ['Run XAUUSD over a range the local daily CSV covers.', 'Or attach a market-data feed.'],
          },
        },
      },
    });
    await mount();

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /run backtest/i }));
    });

    const panel = screen.getByTestId('backtest-refusal');
    expect(panel).toHaveTextContent('No data for EURUSD');
    expect(panel).toHaveTextContent('backtest_data_unavailable');
    expect(panel).toHaveTextContent('attach a market-data feed');
    expect(panel).toHaveTextContent('No metrics are shown because nothing ran');
    expect(screen.queryByTestId('backtest-result')).toBeNull();
  });

  it('never presents a stored failure as a result', async () => {
    // The exact row the old endpoint persisted: status "error", every metric zero-filled
    // from the request. It must not read as a flat, risk-free performance.
    run.mockResolvedValue({
      data: { ...COMPLETED, status: 'error', error: 'Backtest failed — check server logs', total_return_pct: 0, sharpe_ratio: 0, total_trades: 0 },
    });
    await mount();

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /run backtest/i }));
    });

    const failed = screen.getByTestId('backtest-failed');
    expect(failed).toHaveTextContent('Backtest failed');
    expect(failed).toHaveTextContent('no return, no drawdown and no Sharpe');
    expect(screen.queryByTestId('backtest-result')).toBeNull();
  });

  it('lists what has been run, and shows a failure’s message instead of its zeros', async () => {
    list.mockResolvedValue({
      data: [
        COMPLETED,
        { ...COMPLETED, run_id: 'r-0', status: 'error', error: 'No data for EURUSD', total_return_pct: 0, total_trades: 0 },
      ],
    });
    await mount();

    const table = screen.getByTestId('backtest-runs');
    expect(table).toHaveTextContent('bollinger');
    expect(table).toHaveTextContent('2.96');
    expect(table).toHaveTextContent('No data for EURUSD');
    // the failed row's return cell is an em dash, not 0.00
    const rows = table.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(2);
    const failedRow = rows[1];
    expect(failedRow).toBeDefined();
    const cells = failedRow!.querySelectorAll('td');
    expect(cells[5]?.textContent).toContain('—');
    expect(cells[6]?.textContent).toBe('—');
  });

  it('says nothing was run rather than showing an empty result', async () => {
    await mount();
    expect(screen.getByText(/Nothing has been run in this session/i)).toBeInTheDocument();
    expect(screen.queryByTestId('backtest-result')).toBeNull();
    expect(screen.queryByTestId('backtest-refusal')).toBeNull();
  });
});
