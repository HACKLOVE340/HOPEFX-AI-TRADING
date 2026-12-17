/**
 * A wallet never claims an unreconciled balance.
 *
 * Ported from the October branch, whose test pinned this on a spatial wallet
 * scene that directive 1 retired. The behaviour belongs to the real /wallet page.
 *
 * The awkward payload: the broker reports $100,000, the ledger is empty
 * (`ledger_balance: null`) and `sources_agree` is `null` — nothing was
 * compared. Before, the page printed the broker figure and its source and said
 * nothing about the ledger, so silence read as agreement. `null` means "not
 * compared", never "agrees", and an empty ledger is stated, not left blank.
 */
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describeWalletBalance, type BalancePayload } from '../lib/walletBalance';

const getMock = vi.fn();

vi.mock('../hooks/useWebSocket', () => ({ useWebSocket: vi.fn(() => ({ send: vi.fn() })) }));
vi.mock('../hooks/useApi', () => ({
  api: {
    get: (...args: unknown[]) => getMock(...args),
    post: vi.fn().mockResolvedValue({ data: {} }),
    put: vi.fn(), patch: vi.fn(), delete: vi.fn(),
  },
  getCsrfToken: vi.fn().mockResolvedValue('t'),
  prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
  resetCsrfCache: vi.fn(),
}));

const uncompared: BalancePayload = {
  balance: 100000, frozen: 0, pending: null, currency: 'USD', balance_known: true,
  source: 'broker', ledger_balance: null, sources_agree: null,
};

beforeEach(() => {
  getMock.mockReset();
  getMock.mockImplementation((url: string) => {
    if (url.includes('/billing/balance')) return Promise.resolve({ data: uncompared });
    if (url.includes('/billing/transactions')) return Promise.resolve({ data: { transactions: [] } });
    if (url.includes('/billing/payment-methods')) return Promise.resolve({ data: { methods: [] } });
    return Promise.resolve({ data: {} });
  });
});
afterEach(cleanup);

describe('a wallet never claims an unreconciled balance', () => {
  it('reads sources_agree: null as "not compared", never as agreement', () => {
    const v = describeWalletBalance(uncompared);
    expect(v.disagree).toBe(false);
    expect(v.notes.join(' ')).toMatch(/not compared/i);
  });

  it('a ledger that is itself the source needs no comparison note', () => {
    const v = describeWalletBalance({ balance: 5, balance_known: true, source: 'wallet_ledger', ledger_balance: 5, sources_agree: true });
    expect(v.notes.join(' ')).not.toMatch(/not compared/i);
  });

  it('the /wallet page states the ledger was not compared and does not draw a missing figure as zero', async () => {
    const Wallet = (await import('../pages/Wallet')).default;
    render(<MemoryRouter><Wallet /></MemoryRouter>);
    await waitFor(() => expect(screen.getByTestId('wallet-balance').textContent).toBe('$100,000.00'));
    expect(screen.getByText(/not compared/i)).toBeInTheDocument();
    expect(screen.queryByTestId('wallet-ledger-balance')).toBeNull();
    expect(screen.queryByText(/Pending:/)).toBeNull();
  });
});
