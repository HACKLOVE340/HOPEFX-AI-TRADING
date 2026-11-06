/**
 * The pre-trade risk panel must state the cost of an order, or say why it cannot.
 *
 * F-141. The order ticket used to state the cost of an order only after submitting it: the
 * first sign of the 2% per-position ceiling was `403 Risk check failed: Size 4250.00 exceeds
 * maximum 2000.00`. The panel now renders the server's own limits above the submit button —
 * and a panel that states a cost has to be right about it, because it sits one keystroke from
 * the button.
 *
 * The defect this file exists to prevent was found live, in the running app, on 2026-10-15:
 * with XAU/USD selected and no tick for the symbol, the ticket passes `entryPrice = 0`, the
 * panel accepted that as a finite price and rendered `Notional $0.00 · Of equity 0.00% ·
 * Risk (no stop set) $0.00` — an order that costs nothing, directly above its own warning
 * that the full notional is what the gate will check. Unmeasured is absent, never zero.
 *
 * Controls:
 *   * an unpriced order renders NO figure and says which price is missing;
 *   * a priced order renders the arithmetic (notional, % of equity, margin, risk at stop);
 *   * a missing stop is the gate's conservative case and says so — the full notional counts;
 *   * a limit the server did not report is not drawn as `0%`;
 *   * the panel renders the limit the server named (`2%`), not one of its own.
 */
import React from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const riskLimits = vi.fn();

vi.mock('../hooks/useApi', () => ({
  api: { get: (...args: unknown[]) => riskLimits(...args) },
}));

import { PreTradeRisk } from '../components/panels/PreTradeRisk';

const LIMITS_OK = {
  data: {
    limits: [
      { key: 'max_position_size_pct', label: 'Max position size', value: 2, unit: '% of balance', source: 'risk.manager.RiskConfig (env or default)', measured: true, note: '' },
      { key: 'max_open_positions', label: 'Max open positions', value: 3, unit: 'positions', source: 'risk.manager.RiskConfig (env or default)', measured: true, note: '' },
      { key: 'max_daily_loss_pct', label: 'Max daily loss', value: 5, unit: '% of balance', source: 'risk.manager.RiskConfig (env or default)', measured: true, note: '' },
      { key: 'max_drawdown_pct', label: 'Max drawdown', value: 10, unit: '% from peak', source: 'risk.manager.RiskConfig (env or default)', measured: true, note: '' },
      { key: 'risk_per_trade_cap', label: 'Hard risk per trade', value: 1, unit: '% of equity', source: 'risk.pre_trade_gate._MAX_RISK_PCT_PER_TRADE', measured: true, note: '' },
    ],
    used: { equity: 100_000, open_positions: 2, gross_notional: 1_704.1 },
    checks: [],
    account: { isolated: true, source: 'per-user paper account' },
    measured_at: new Date().toISOString(),
  },
};

const renderPanel = (over: Partial<React.ComponentProps<typeof PreTradeRisk>> = {}) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <PreTradeRisk symbol="XAUUSD" side="buy" quantity={0.01} entryPrice={3300} {...over} />
    </QueryClientProvider>,
  );
};

const panelText = () => screen.getByTestId('pre-trade-risk').textContent ?? '';

describe('the pre-trade risk panel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    riskLimits.mockResolvedValue(LIMITS_OK);
  });

  it('states the order cost when it has a price', async () => {
    renderPanel({ quantity: 0.5, entryPrice: 3300 });
    // Wait for the server's limits, not for the local arithmetic: before the query resolves
    // equity is null and the derived percentages are genuinely absent.
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/1,650\.00/);
    // 0.5 × 3300 = 1650 → 1.65% of 100k, margin 1:100 = 16.50
    expect(panelText()).toMatch(/1\.65%/);
    expect(panelText()).toMatch(/16\.50/);
  });

  it('renders no figure for an order with no price, and names the missing price', async () => {
    renderPanel({ quantity: 0.01, entryPrice: 0 });
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/no live XAUUSD price yet/);
    // The defect, asserted directly: an unpriced order must not read as costing nothing.
    expect(panelText()).not.toMatch(/\$0\.00/);
    expect(screen.getByTestId('risk-at-stop').textContent).toMatch(/—/);
  });

  it('treats a missing stop as the gate does: the full notional counts', async () => {
    renderPanel({ quantity: 0.5, entryPrice: 3300, stopLoss: undefined });
    await waitFor(() => expect(panelText()).toMatch(/Risk \(no stop set\)/));
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/full notional/);
    expect(panelText()).toMatch(/1,650\.00/);
  });

  it('measures the risk at the stop when a stop is set', async () => {
    renderPanel({ quantity: 1, entryPrice: 3300, stopLoss: 3280 });
    await waitFor(() => expect(panelText()).toMatch(/Risk at stop/));
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/20\.00/);   // 1 × (3300 − 3280)
  });

  it('does not draw a limit the server did not report', async () => {
    riskLimits.mockResolvedValue({
      data: {
        ...LIMITS_OK.data,
        limits: LIMITS_OK.data.limits.map((l) =>
          l.key === 'max_position_size_pct' ? { ...l, value: null, measured: false, source: 'unreadable' } : l,
        ),
      },
    });
    renderPanel();
    await waitFor(() => expect(panelText()).toMatch(/did not report a position limit|unreadable|not reported/i));
    expect(screen.getByTestId('utilisation-this-order-vs-position-limit').textContent).not.toMatch(/limit 0%/);
  });

  it('blames the missing half, not the server, when the limit is known', async () => {
    // The live capture read `— / limit 2% · not reported by the server` — a false statement
    // about a server that had just reported 2%. The sentence must name what is actually
    // missing: the order's size.
    renderPanel({ quantity: 0, entryPrice: 0 });
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    const bar = screen.getByTestId('utilisation-this-order-vs-position-limit').textContent ?? '';
    expect(bar).toMatch(/size is not known yet/i);
    expect(bar).not.toMatch(/not reported by the server/i);
  });

  it('blames the server when the server really did not report the limit', async () => {
    riskLimits.mockResolvedValue({
      data: {
        ...LIMITS_OK.data,
        limits: LIMITS_OK.data.limits.map((l) =>
          l.key === 'max_position_size_pct' ? { ...l, value: null, measured: false, source: 'unreadable' } : l,
        ),
      },
    });
    renderPanel({ quantity: 0.5, entryPrice: 3300 });
    await waitFor(() => expect(panelText()).toMatch(/limit 1%/));
    const bar = screen.getByTestId('utilisation-this-order-vs-position-limit').textContent ?? '';
    expect(bar).toMatch(/did not report the per-position limit/i);
  });

  it('reports the limit the server named, not one of its own', async () => {
    renderPanel();
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/limit 1%/);
    expect(panelText()).toMatch(/2 open \/ limit 3/);
  });

  it('renders through a partial payload instead of taking the ticket down', async () => {
    // The full frontend suite caught this: `f1_runtime_failure_matrix.test.tsx` stubs a backend
    // that answers with a body missing `account`, and `data.account.source` threw inside the
    // render. A panel that crashes the order ticket is worse than a panel with no footnote.
    riskLimits.mockResolvedValue({ data: { limits: LIMITS_OK.data.limits, used: LIMITS_OK.data.used } });
    renderPanel({ quantity: 0.5, entryPrice: 3300 });
    await waitFor(() => expect(panelText()).toMatch(/limit 2%/));
    expect(panelText()).toMatch(/did not name the source/i);
  });

  it('says the server did not report its limits rather than showing none as zero', async () => {
    riskLimits.mockRejectedValue(new Error('503'));
    renderPanel();
    await waitFor(() => expect(panelText()).toMatch(/did not report its limits/i));
    expect(panelText()).not.toMatch(/limit 0%/);
  });
});
