/**
 * The affiliate balance is never a fabricated zero.
 *
 * Finding `FRONTEND-DRAWS-AN-UNAVAILABLE-VALUE-AS-ZERO` (P1, UI). The server half of this was
 * repaired first: `GET /monetization/affiliate/{user_id}` answers `metrics: null` with
 * `metrics_available: false` when the commissions ledger has no row, instead of handing back `0`
 * for every field — "you are owed nothing" and "the ledger could not be read" are different
 * statements and only the second one is ever true from a route's point of view.
 *
 * The client half was `metrics?.pending_commissions ?? 0`, which threw that distinction away again
 * and put a currency figure in its place, in the one sentence a user reconciles against their
 * statement: "You have $0.00 available to withdraw." These tests pin all four reachable shapes:
 *
 *   ledger has no reading  → "not available", and no "$0.00" anywhere on the page;
 *   ledger says zero        → "$0.00" — a real zero must still render as the number, or this fix
 *                             has merely traded one lie for a scarier one;
 *   withdrawal with no figure read → refused, `withdraw` never called, wording says "not available";
 *   withdrawal against a real 0    → refused, and the message quotes the number it measured.
 *
 * The pair matters more than the first half. A test suite that only asserts "unavailable renders as
 * not available" is satisfied by a page that never renders a number at all.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';
import { useStore } from '../store';

const { mockApiGet, mockApiPost } = vi.hoisted(() => ({
  mockApiGet: vi.fn(),
  mockApiPost: vi.fn(),
}));

const mockWithdraw = vi.hoisted(() => vi.fn());

vi.mock('../hooks/useApi', () => ({
  api: {
    get: mockApiGet,
    post: mockApiPost,
    patch: vi.fn().mockResolvedValue({ data: {} }),
    delete: vi.fn().mockResolvedValue({ data: {} }),
    defaults: { baseURL: '/api', timeout: 15000, headers: { 'Content-Type': 'application/json' } },
    interceptors: {
      request: { handlers: [{}], use: vi.fn() },
      response: { handlers: [{}], use: vi.fn() },
    },
  },
  affiliateApi: {
    account: (userId: string) => mockApiGet(`/monetization/affiliate/${userId}`),
    signup: (payload: unknown) => mockApiPost('/monetization/affiliate/signup', payload),
    referrals: (affiliateId: string) => mockApiGet(`/monetization/affiliate/${affiliateId}/referrals`),
    commissions: (affiliateId: string) => mockApiGet(`/monetization/affiliate/${affiliateId}/commissions`),
    leaderboard: () => mockApiGet('/monetization/affiliate/leaderboard'),
    withdraw: mockWithdraw,
    updatePayment: () => mockApiGet('/monetization/affiliate/payment-method'),
  },
}));

const ACCOUNT = {
  affiliate_id: 'aff1',
  code: 'TRADER123',
  level: 'gold',
  commission_rate: 0.2,
  status: 'active',
};

const METRICS = (pending: number | null) => ({
  total_referrals: 18,
  converted_referrals: 12,
  total_revenue: 4800,
  total_commissions: 960,
  pending_commissions: pending,
  conversion_rate: 66.7,
});

function respondWith(payload: unknown) {
  mockApiGet.mockImplementation((url: string) => {
    if (String(url).includes('/referrals') || String(url).includes('/commissions') || String(url).includes('/leaderboard')) {
      return Promise.resolve({ data: [] });
    }
    return Promise.resolve({ data: payload });
  });
}

async function renderAffiliate() {
  useStore.setState({
    token: 'tok',
    user: { id: 'u1', email: 'a@b.c', username: 'trader', role: 'trader' },
    isAuthenticated: true,
    prices: {},
    priceHistory: {},
    positions: [],
    signals: [],
    account: null,
    wsStatus: 'disconnected',
    lastHeartbeat: null,
  });
  const Affiliate = (await import('../pages/Affiliate')).default;
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/affiliate']}>
        <Routes>
          <Route path="*" element={<Affiliate />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** The overview panel renders only once `metrics` exists — see the `!metrics` sibling branch. */
async function openWithdrawForm() {
  const view = await renderAffiliate();
  await waitFor(() => expect(screen.getByText('Request Commission Withdrawal')).toBeTruthy());
  return view;
}

beforeEach(() => {
  mockApiGet.mockReset();
  mockApiPost.mockReset();
  mockWithdraw.mockReset();
  mockWithdraw.mockResolvedValue({ data: { ok: true } });
});

describe('Affiliate — an unreadable balance is not a zero', () => {
  it('says the balance is not available when the ledger has no reading', async () => {
    respondWith({ has_affiliate_account: true, affiliate: ACCOUNT, metrics: null, metrics_available: false });
    await renderAffiliate();

    await waitFor(() => expect(screen.getByText(/not available/i)).toBeTruthy());
    expect(screen.getByText(/this is not a zero/i)).toBeTruthy();
    // The claim this file exists for: no currency figure anywhere on the page.
    expect(screen.queryByText(/\$0\.00/)).toBeNull();
    expect(screen.queryByText('Pending payout')).toBeNull();
  });

  it('renders a measured zero as the number, not as a warning', async () => {
    respondWith({
      has_affiliate_account: true,
      affiliate: ACCOUNT,
      metrics: METRICS(0),
      metrics_available: true,
    });
    await openWithdrawForm();

    expect(screen.getByText('$0.00')).toBeTruthy();
    expect(screen.queryByText(/not available/i)).toBeNull();
    expect(screen.getByText('Next payout: 1st of month')).toBeTruthy();
  });

  it('refuses to size a withdrawal against a balance it does not have', async () => {
    respondWith({
      has_affiliate_account: true,
      affiliate: ACCOUNT,
      // A metrics object that exists but carries no pending figure: the shape the type now allows,
      // and the one the `?? 0` fallback used to turn into "$0.00 available".
      metrics: { ...METRICS(null), monthly_breakdown: [] },
      metrics_available: true,
    });
    await openWithdrawForm();

    expect(screen.getByText('Not available')).toBeTruthy();
    const input = screen.getByLabelText('Amount (USD)') as HTMLInputElement;
    fireEvent.change(input, { target: { value: '120' } });
    fireEvent.click(screen.getByRole('button', { name: /withdraw/i }));

    await waitFor(() => expect(screen.getByText(/pending balance is not available/i)).toBeTruthy());
    expect(mockWithdraw).not.toHaveBeenCalled();
    expect(screen.getByText(/nothing was submitted/i)).toBeTruthy();
  });

  it('refuses a withdrawal against a real zero by quoting the zero it measured', async () => {
    respondWith({ has_affiliate_account: true, affiliate: ACCOUNT, metrics: METRICS(0), metrics_available: true });
    await openWithdrawForm();

    const input = screen.getByLabelText('Amount (USD)') as HTMLInputElement;
    fireEvent.change(input, { target: { value: '120' } });
    fireEvent.click(screen.getByRole('button', { name: /withdraw/i }));

    await waitFor(() => expect(screen.getByText(/You have \$0\.00 available to withdraw/i)).toBeTruthy());
    expect(mockWithdraw).not.toHaveBeenCalled();
  });

  it('lets a measured balance through the guard it used to fake', async () => {
    respondWith({ has_affiliate_account: true, affiliate: ACCOUNT, metrics: METRICS(500), metrics_available: true });
    await openWithdrawForm();

    const input = screen.getByLabelText('Amount (USD)') as HTMLInputElement;
    fireEvent.change(input, { target: { value: '120' } });
    fireEvent.click(screen.getByRole('button', { name: /withdraw/i }));

    await waitFor(() => expect(mockWithdraw).toHaveBeenCalledWith('aff1', 120));
    // And the over-balance case still binds, so the guard was not simply deleted.
    fireEvent.change(input, { target: { value: '900' } });
    fireEvent.click(screen.getByRole('button', { name: /withdraw/i }));
    await waitFor(() => expect(screen.getByText(/You have \$500\.00 available to withdraw/i)).toBeTruthy());
  });

  it('shows the route refusal when the account call itself fails, without inventing a figure', async () => {
    mockApiGet.mockRejectedValue({
      response: { status: 503, data: { detail: 'The commissions ledger is temporarily unavailable.' } },
    });
    await renderAffiliate();

    await waitFor(() => expect(screen.getByText(/commissions ledger is temporarily unavailable/i)).toBeTruthy());
    expect(screen.queryByText(/\$0\.00/)).toBeNull();
    expect(screen.queryByText(/Pending payout/)).toBeNull();
  });
});
