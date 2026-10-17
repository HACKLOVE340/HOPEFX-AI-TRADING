/**
 * The wallet attaches a card where it stands.
 *
 * The control was a `<Link to="/settings?tab=billing">` labelled "Add Payment
 * Method": a click left the wallet, and the label never said where it went. It
 * is the exact shape the F-35 census counts as an undeclared departure, and the
 * owner's rule for every page is that it acts in place.
 *
 * What replaces it is not a prettier link. It is a panel that asks the server a
 * real question — `GET /billing/stripe/config` — and prints whichever answer is
 * true. This file pins both answers, because either one alone is a test that
 * passes on a page which never reads the server:
 *
 *   * refused  → the panel states the refusal, says nothing was charged, and
 *     keeps the reader on this page;
 *   * allowed  → the panel accepts a `pm_…` token and posts it to the attach
 *     endpoint, then re-reads the list from the server.
 *
 * The third assertion is the one the old page failed: there is no link to
 * `/settings?tab=billing` in the card panel at all, so no click can leave
 * without saying so.
 */
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useStore } from '../store';

const getMock = vi.fn();
const postMock = vi.fn();

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: vi.fn(() => ({ send: vi.fn() })),
}));

vi.mock('../hooks/useApi', () => ({
  api: {
    defaults: { baseURL: '/api', timeout: 15000, headers: { 'Content-Type': 'application/json' } },
    interceptors: { request: { handlers: [{}], use: vi.fn() }, response: { handlers: [{}], use: vi.fn() } },
    get: (...args: unknown[]) => getMock(...args),
    post: (...args: unknown[]) => postMock(...args),
    put: vi.fn().mockResolvedValue({ data: {} }),
    patch: vi.fn().mockResolvedValue({ data: {} }),
    delete: vi.fn().mockResolvedValue({ data: {} }),
  },
  getCsrfToken: vi.fn().mockResolvedValue('test-csrf-token'),
  prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
  resetCsrfCache: vi.fn(),
}));

const mockUser = { id: '1', email: 'a@b.com', username: 'trader1', role: 'trader' as const };

function wrap(element: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/wallet']}>
        <Routes>
          <Route path="/wallet" element={element} />
          <Route path="/settings" element={<div>Settings page</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Every read the page makes, with the card configuration answer under test. */
function withConfig(answer: 'refused' | 'allowed') {
  getMock.mockImplementation((url: string) => {
    if (typeof url === 'string' && url.includes('/billing/stripe/config')) {
      if (answer === 'refused') {
        return Promise.reject({
          response: { status: 503, data: { detail: 'Payments are not configured on this deployment.' } },
        });
      }
      return Promise.resolve({ data: { mode: 'test', publishable_key: 'pk_test_x' } });
    }
    if (typeof url === 'string' && url.includes('/billing/balance')) {
      return Promise.resolve({ data: { balance: 1000, frozen: 0, pending: 0 } });
    }
    if (typeof url === 'string' && url.includes('/billing/transactions')) {
      return Promise.resolve({ data: { transactions: [] } });
    }
    if (typeof url === 'string' && url.includes('/billing/subscription')) {
      return Promise.resolve({ data: { plan: 'free', status: 'active', features: [] } });
    }
    if (typeof url === 'string' && url.includes('/billing/payment-methods')) {
      return Promise.resolve({ data: { methods: [] } });
    }
    return Promise.resolve({ data: {} });
  });
}

async function openTheCardPanel() {
  const Wallet = (await import('../pages/Wallet')).default;
  wrap(<Wallet />);
  // The panel lives on the Payment Methods tab, which is a tab on this page —
  // clicking it is not a navigation either.
  // The wallet workspace board also offers a "Payment Methods" control, so pick
  // the tab by its exact label inside the tab strip rather than by fuzzy match.
  const tabs = screen.getAllByRole('button', { name: /^payment methods$/i });
  const tab = tabs[tabs.length - 1];
  if (!tab) throw new Error('the payment-methods tab is not rendered');
  fireEvent.click(tab);
  const opener = await screen.findByRole('button', { name: /add payment method/i });
  expect(opener).toHaveAttribute('aria-expanded', 'false');
  fireEvent.click(opener);
  expect(opener).toHaveAttribute('aria-expanded', 'true');
  return opener;
}

beforeEach(() => {
  getMock.mockReset();
  postMock.mockReset();
  postMock.mockResolvedValue({ data: { method: { id: 'pm_1' } } });
  useStore.setState({
    token: 'tok',
    user: mockUser,
    isAuthenticated: true,
    prices: {},
    priceHistory: {},
    positions: [],
    signals: [],
    account: null,
  });
});

afterEach(cleanup);

describe('the wallet attaches a card where it stands', () => {
  it('opens a panel on this page instead of linking the reader to another one', async () => {
    withConfig('refused');
    await openTheCardPanel();

    // The old control was an anchor to the billing tab. Whatever the server
    // says, the panel is not a door out of the wallet.
    const panel = document.getElementById('wallet-add-card');
    expect(panel).not.toBeNull();
    expect(panel!.querySelector('a[href*="settings"]')).toBeNull();
    expect(screen.queryByText('Settings page')).toBeNull();
  });

  it('prints the server’s refusal, and says nothing was charged', async () => {
    withConfig('refused');
    await openTheCardPanel();

    await waitFor(() => {
      expect(screen.getByText(/no card can be attached on this deployment/i)).toBeInTheDocument();
    });
    const panel = document.getElementById('wallet-add-card')!;
    expect(panel.textContent).toMatch(/payments are not configured/i);
    expect(panel.textContent).toMatch(/nothing was charged and no card was stored/i);
    // A refusal is not a form: there is no field pretending the action is available.
    expect(panel.querySelector('input')).toBeNull();
  });

  it('accepts the provider’s token and posts it to the attach endpoint', async () => {
    withConfig('allowed');
    await openTheCardPanel();

    const field = await screen.findByLabelText(/card token/i);
    fireEvent.change(field, { target: { value: 'not-a-token' } });
    fireEvent.click(screen.getByRole('button', { name: /attach card/i }));
    await waitFor(() => {
      expect(screen.getByText(/begins with pm_/i)).toBeInTheDocument();
    });
    expect(postMock).not.toHaveBeenCalled();

    fireEvent.change(field, { target: { value: 'pm_card_visa' } });
    fireEvent.click(screen.getByRole('button', { name: /attach card/i }));

    await waitFor(() => {
      expect(postMock).toHaveBeenCalledWith('/billing/payment-methods', { payment_method_id: 'pm_card_visa' });
    });
    await waitFor(() => {
      expect(screen.getByText(/stripe attached the card/i)).toBeInTheDocument();
    });
    // The list is re-read from the server rather than patched in the client.
    const reads = getMock.mock.calls.filter(([url]) => String(url).includes('/billing/payment-methods'));
    expect(reads.length).toBeGreaterThanOrEqual(2);
  });

  it('reports the server’s refusal when the attach is rejected', async () => {
    withConfig('allowed');
    postMock.mockRejectedValue({
      response: { status: 400, data: { detail: 'Stripe is not configured.' } },
    });
    await openTheCardPanel();

    const field = await screen.findByLabelText(/card token/i);
    fireEvent.change(field, { target: { value: 'pm_card_visa' } });
    fireEvent.click(screen.getByRole('button', { name: /attach card/i }));

    await waitFor(() => {
      expect(screen.getByText(/stripe is not configured/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/stripe attached the card/i)).toBeNull();
  });
});
