/** Regression coverage for weekly financial truth (F-D08). */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Performance weekly report truth (F-D08)', () => {
  beforeEach(() => vi.resetModules());

  async function renderPage(weekly: unknown) {
    vi.doMock('../hooks/useApi', async () => {
      const actual = await vi.importActual<Record<string, unknown>>('../hooks/useApi');
      return {
        ...actual,
        performanceApi: {
          ...(actual.performanceApi as object),
          summary: vi.fn(async () => ({ data: {} })),
          equityCurve: vi.fn(async () => ({ data: [] })),
          weekly: typeof weekly === 'function' ? weekly : vi.fn(async () => ({ data: weekly })),
        },
        tradingApi: {
          ...(actual.tradingApi as object),
          trades: vi.fn(async () => ({ data: { trades: [], count: 0 } })),
        },
      };
    });
    const { default: Performance } = await import('../pages/Performance');
    wrap(<Performance />);
    fireEvent.click(screen.getByRole('tab', { name: 'Weekly' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Weekly Performance Report' })).toBeTruthy());
  }

  it('renders nullable financial fields as unavailable while preserving measured zero', async () => {
    await renderPage({
      period: '2026-W01', net_pnl: null, total_trades: 0, win_rate: null,
      sharpe_ratio: null, max_drawdown_pct: null, best_trade_pnl: null, worst_trade_pnl: 0,
    });
    await waitFor(() => expect(screen.getByText('$0.00')).toBeTruthy());
    expect(screen.getAllByText('— (unavailable)').length).toBeGreaterThanOrEqual(4);
    expect(screen.queryByText('$0.00', { selector: 'div' })).toBeTruthy();
    expect(screen.queryByText('0.0%')).toBeNull();
  });

  it.each([
    ['null', null],
    ['missing', undefined],
    ['NaN', Number.NaN],
    ['positive infinity', Number.POSITIVE_INFINITY],
    ['negative infinity', Number.NEGATIVE_INFINITY],
  ])('renders %s Sharpe as explicitly unavailable', async (_description, sharpe) => {
    const weekly: Record<string, unknown> = { period: '2026-W01' };
    if (sharpe !== undefined) weekly.sharpe_ratio = sharpe;
    await renderPage(weekly);
    const label = await screen.findByText('Sharpe', { exact: true });
    expect(label.nextElementSibling?.textContent).toBe('— (unavailable)');
  });

  it('falls back from a null sharpe_ratio to the sharpe alias', async () => {
    await renderPage({ period: '2026-W01', sharpe_ratio: null, sharpe: 0.987 });
    const label = await screen.findByText('Sharpe', { exact: true });
    expect(label.nextElementSibling?.textContent).toBe('0.99');
  });

  it('formats a finite sharpe_ratio as a ratio with two decimals', async () => {
    await renderPage({ period: '2026-W01', sharpe_ratio: 1.234 });
    const label = await screen.findByText('Sharpe', { exact: true });
    expect(label.nextElementSibling?.textContent).toBe('1.23');
  });

  it('distinguishes a query error from a successful no-report response', async () => {
    await renderPage(vi.fn(async () => { throw new Error('backend unavailable'); }));
    await waitFor(() => expect(screen.getByText(/could not load the weekly report/i)).toBeTruthy());
    expect(screen.queryByText(/no weekly report is available yet/i)).toBeNull();
  });

  it('reports a successful null response as no report, not as an error', async () => {
    await renderPage(null);
    await waitFor(() => expect(screen.getByText(/no weekly report is available yet/i)).toBeTruthy());
    expect(screen.queryByText(/could not load the weekly report/i)).toBeNull();
  });
});
