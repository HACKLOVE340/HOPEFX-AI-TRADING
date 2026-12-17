/**
 * An order page that shows the fill but not the gate is showing half the record.
 *
 * `GET /trading/orders/{id}/risk-decision` (F-77) answers three different things
 * and the difference between them is the point:
 *
 *   * the decision — every gate that ran, what each decided, why, when;
 *   * `recorded: false` with a reason — the order predates the ledger, or a path
 *     placed it that does not run the gates. The response says, in its own body,
 *     that this is not a claim that nothing was checked;
 *   * a failed read (503) — which is not the absence of a decision.
 *
 * Collapsing those into "no decision" would be a false statement about risk
 * control on the page where it matters most, so they are pinned separately here.
 * The board's own state is not asserted — the panel is what a reader acts on.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

import OrderDetail from '../pages/OrderDetail';
import { tradingApi } from '../hooks/useApi';

const renderAt = (path: string, pattern: string, node: React.ReactElement) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={pattern} element={node} />
      </Routes>
    </MemoryRouter>,
  );

const ORDER = {
  order_id: 'fae7c60d-0000-4000-8000-000000000001',
  symbol: 'XAU/USD',
  side: 'buy',
  order_type: 'market',
  quantity: 1,
  filled_quantity: 1,
  price: 2400,
  status: 'filled',
  created_at: '2026-10-17T10:00:00Z',
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(tradingApi, 'order').mockResolvedValue({ data: ORDER } as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('the order page names the gate that decided it', () => {
  it('lists every gate the decision recorded, with its reason', async () => {
    vi.spyOn(tradingApi, 'orderRiskDecision').mockResolvedValue({
      data: {
        recorded: true,
        decision: {
          outcome: 'refused',
          refused_by: 'cvar_gate',
          decided_at: '2026-10-17T10:00:01Z',
          inputs_hash: 'mock-hash-for-this-test-only',
          gates: [
            { gate: 'kill_switch', decision: 'permit', reason: 'no halt is active' },
            { gate: 'cvar_gate', decision: 'refuse', reason: 'portfolio CVaR would exceed the 4% cap' },
          ],
        },
      },
    } as never);

    renderAt('/orders/fae7c60d-0000-4000-8000-000000000001', '/orders/:id', <OrderDetail />);

    expect(await screen.findByText('The gate that decided it')).toBeTruthy();
    expect(await screen.findByText('kill_switch')).toBeTruthy();
    // Named twice on purpose: once as the refusing gate, once in the gate list.
    expect((await screen.findAllByText('cvar_gate')).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText(/portfolio CVaR would exceed the 4% cap/)).toBeTruthy();
    expect(screen.getByText('REFUSED')).toBeTruthy();
  });

  it('repeats the ledger\'s own reason when nothing is linked', async () => {
    vi.spyOn(tradingApi, 'orderRiskDecision').mockResolvedValue({
      data: {
        recorded: false,
        reason: 'it was placed before the decision ledger existed',
        not_a_claim: 'this is not a claim that no risk check ran',
      },
    } as never);

    renderAt('/orders/fae7c60d-0000-4000-8000-000000000001', '/orders/:id', <OrderDetail />);

    expect(await screen.findByText(/No pre-trade decision is linked to this order/)).toBeTruthy();
    expect(screen.getByText(/placed before the decision ledger existed/)).toBeTruthy();
    expect(screen.getByText(/not a claim that no risk check ran/)).toBeTruthy();
  });

  it('a failed read is a failed read, not a missing decision', async () => {
    vi.spyOn(tradingApi, 'orderRiskDecision').mockRejectedValue({
      response: {
        status: 503,
        data: { detail: { message: 'the pre-trade decision ledger could not be read' } },
      },
    } as never);

    renderAt('/orders/fae7c60d-0000-4000-8000-000000000001', '/orders/:id', <OrderDetail />);

    expect(
      await screen.findByText(/The pre-trade decision ledger could not be read/),
    ).toBeTruthy();
    expect(screen.getByText(/not a claim that no gate ran/)).toBeTruthy();
    // The order itself is still on screen: a gate read failing must not hide the record.
    expect(await screen.findByText('Filled of ordered')).toBeTruthy();
  });
});
