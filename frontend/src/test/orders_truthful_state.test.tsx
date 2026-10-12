import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import React from 'react';

const ordersMock = vi.fn();
vi.mock('../hooks/useApi', () => ({
  tradingApi: { orders: (params: unknown) => ordersMock(params) },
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
  return render(
    <MemoryRouter>
      <Orders />
    </MemoryRouter>,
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
