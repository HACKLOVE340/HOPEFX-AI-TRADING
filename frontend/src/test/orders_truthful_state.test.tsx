import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';

const ordersMock = vi.fn();
vi.mock('../hooks/useApi', () => ({
  tradingApi: {
    orders: (params: unknown) => ordersMock(params),
    // The board opens the decisions the book was gated by. An empty list is a real answer here.
    riskDecisions: () => Promise.resolve({ data: { decisions: [] } }),
  },
  api: { delete: vi.fn() },
}));

import Orders from '../pages/Orders';

const ORDER = {
  order_id: 'O-1',
  symbol: 'XAUUSD',
  side: 'buy',
  order_type: 'market',
  quantity: 1,
  status: 'filled',
  created_at: '2026-10-11T10:00:00Z',
};

function renderPage() {
  // The page now carries the order-book board, which reads through react-query. The app always
  // mounts a provider; the test must give the page the same data layer it has in production.
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Orders />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Orders bounded result state', () => {
  beforeEach(() => {
    ordersMock.mockReset();
  });

  it('labels the account-scoped page and requests the supported offset contract', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [ORDER], count: 1, total: 51, offset: 0, limit: 50 } });
    renderPage();

    expect(await screen.findByText(/showing 1–1 of 51/i)).toBeTruthy();
    expect(screen.getByTestId('orders-source').textContent).toMatch(/account-scoped trading orders endpoint/i);
    expect(screen.getByText(/bounded pages/i)).toBeTruthy();
    expect(screen.queryByText(/every order/i)).toBeNull();
    expect(ordersMock).toHaveBeenCalledWith({ limit: 50, offset: 0 });
  });

  it('moves to the next bounded page without implying an unbounded list', async () => {
    ordersMock
      .mockResolvedValueOnce({ data: { orders: [ORDER], count: 1, total: 51, offset: 0, limit: 50 } })
      .mockResolvedValueOnce({ data: { orders: [{ ...ORDER, order_id: 'O-51' }], count: 1, total: 51, offset: 50, limit: 50 } });
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: /next order page/i }));
    await waitFor(() => expect(ordersMock).toHaveBeenLastCalledWith({ limit: 50, offset: 50 }));
    expect(await screen.findByText(/showing 51–51 of 51/i)).toBeTruthy();
  });

  it('keeps source failure distinct from an empty result', async () => {
    ordersMock.mockRejectedValue(new Error('network down'));
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent(/network down|could not be loaded/i);
    expect(screen.getByTestId('orders-source')).toHaveTextContent(/source did not respond/i);
    expect(screen.queryByText(/no orders here yet/i)).toBeNull();
  });
});
