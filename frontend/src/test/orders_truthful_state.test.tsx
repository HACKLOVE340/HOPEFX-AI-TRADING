import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import React from 'react';

const ordersMock = vi.fn();
vi.mock('../hooks/useApi', () => ({
  tradingApi: { orders: (params: unknown) => ordersMock(params) },
  api: { delete: vi.fn() },
}));

import Orders from '../pages/Orders';

const LocationProbe = () => <output data-testid="route-path">{useLocation().pathname}</output>;
const SearchProbe = () => <output data-testid="route-search">{useLocation().search}</output>;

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

  it('switches status tabs in the URL while resetting only the page parameter', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [], total: 0 } });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/orders?page=3&keep=1']}>
        <Routes>
          <Route path="/orders" element={<><Orders /><SearchProbe /></>} />
        </Routes>
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole('tab', { name: 'Open' }));
    await waitFor(() => expect(screen.getByTestId('route-search')).toHaveTextContent(/status=open/));
    expect(screen.getByTestId('route-search')).not.toHaveTextContent(/page=/);
    expect(screen.getByTestId('route-search')).toHaveTextContent(/keep=1/);
    expect(ordersMock).toHaveBeenLastCalledWith({ status: 'open', limit: 50, offset: 0 });
  });

  it('sorts the visible page and exports it as CSV', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [
      { order_id: 'o-2', symbol: 'ZAR_USD', side: 'sell', type: 'limit', quantity: 2, limit_price: 1.2, filled_quantity: 0, status: 'open' },
      { order_id: 'o-1', symbol: 'EUR_USD', side: 'buy', type: 'market', quantity: 1, limit_price: null, filled_quantity: 1, status: 'filled' },
    ], total: 2 } });
    render(
      <MemoryRouter initialEntries={['/orders']}>
        <Routes>
          <Route path="/orders" element={<><Orders /><SearchProbe /></>} />
        </Routes>
      </MemoryRouter>,
    );

    const symbolSort = await screen.findByRole('button', { name: /symbol/i });
    await userEvent.click(symbolSort);
    expect(screen.getByTestId('route-search')).toHaveTextContent(/sort=symbol/);
    const symbols = Array.from(document.querySelectorAll('tbody tr')).map((row) => row.querySelector('td:nth-child(2)')?.textContent);
    expect(symbols).toEqual(['EUR_USD', 'ZAR_USD']);

    const capturedBlobs: Blob[] = [];
    const createObjectURL = vi.fn((blob: Blob) => { capturedBlobs.push(blob); return 'blob:orders-test'; });
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURL });
    await userEvent.click(screen.getByRole('button', { name: /export page csv/i }));
    expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
    const blob = capturedBlobs[0];
    if (!blob) throw new Error('CSV export did not capture a Blob');
    expect(blob).toBeInstanceOf(Blob);
    expect(await blob.text()).toContain('EUR_USD');
    expect(await blob.text()).toContain('ZAR_USD');
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:orders-test');
  });

  it('does not render unavailable price or fill values as zero', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [{ order_id: 'unknown-values', symbol: 'EUR_USD', side: 'buy', quantity: 2, status: 'open' }], total: 1 } });
    renderPage();

    const row = await screen.findByRole('link', { name: 'Inspect order unknown-values' }).then((link) => link.closest('tr'));
    expect(row).toBeTruthy();
    const cells = Array.from(row?.querySelectorAll('td') ?? []).map((cell) => cell.textContent?.trim());
    expect(cells).toContain('—');
    expect(cells).not.toContain('0');
  });

  it('persists an account-scoped column chooser and exposes order details in a dismissible drawer', async () => {
    localStorage.clear();
    ordersMock.mockResolvedValue({ data: { orders: [ORDER], total: 1 } });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/orders']}>
        <Orders />
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole('button', { name: 'Columns' }));
    await user.click(screen.getByRole('checkbox', { name: 'Show Type column' }));
    expect(screen.queryByRole('columnheader', { name: /type/i })).toBeNull();
    expect(localStorage.getItem('hopefx:orders:columns:anonymous')).toContain('symbol');
    expect(localStorage.getItem('hopefx:orders:columns:anonymous')).not.toContain('type');

    const details = screen.getByRole('button', { name: 'Quick view order O-1' });
    await user.click(details);
    expect(screen.getByRole('complementary', { name: 'Order details' })).toBeTruthy();
    expect(screen.getAllByText('Unavailable in this order record').length).toBeGreaterThan(0);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('complementary', { name: 'Order details' })).toBeNull();
    expect(details).toHaveFocus();
  });

  it('sends numeric range and inclusive date filters from URL state to the server', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [], total: 0 } });
    render(
      <MemoryRouter initialEntries={['/orders?quantityMin=1&quantityMax=4&priceMin=1.1&priceMax=1.4&filledMin=0.5&filledMax=3&createdFrom=2026-10-01&createdTo=2026-10-31']}>
        <Orders />
      </MemoryRouter>,
    );

    await waitFor(() => expect(ordersMock).toHaveBeenLastCalledWith({
      quantityMin: 1, quantityMax: 4, priceMin: 1.1, priceMax: 1.4,
      filledMin: 0.5, filledMax: 3, createdFrom: '2026-10-01', createdTo: '2026-10-31',
      limit: 50, offset: 0,
    }));
    expect(screen.getByRole('spinbutton', { name: 'Minimum order quantity' })).toHaveValue(1);
    expect(screen.getByLabelText('Orders created on or after')).toHaveValue('2026-10-01');
  });

  it('supports roving keyboard navigation across order status tabs', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [], total: 0 } });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/orders']}>
        <Orders />
      </MemoryRouter>,
    );

    const all = await screen.findByRole('tab', { name: 'All' });
    all.focus();
    await user.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Open' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Open' })).toHaveFocus();
    expect(ordersMock).toHaveBeenLastCalledWith({ status: 'open', limit: 50, offset: 0 });

    await user.keyboard('{End}');
    expect(screen.getByRole('tab', { name: 'Cancelled' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Cancelled' })).toHaveFocus();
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

  it('opens an order detail with client-side navigation from the blotter', async () => {
    ordersMock.mockResolvedValue({ data: { orders: [ORDER], total: 1 } });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/orders']}>
        <Routes>
          <Route path="/orders" element={<Orders />} />
          <Route path="/orders/:id" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole('link', { name: 'Inspect order O-1' }));
    expect(screen.getByTestId('route-path')).toHaveTextContent('/orders/O-1');
  });

  it('ignores an older response after a newer refresh completes', async () => {
    let resolveAll!: (value: unknown) => void;
    ordersMock
      .mockReturnValueOnce(new Promise((resolve) => { resolveAll = resolve; }))
      .mockResolvedValueOnce({ data: { orders: [{ ...ORDER, order_id: 'O-OPEN', status: 'open' }], total: 1 } });
    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: /refresh/i }));
    await waitFor(() => expect(ordersMock).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole('link', { name: 'Inspect order O-OPEN' })).toBeTruthy();
    resolveAll({ data: { orders: [{ ...ORDER, order_id: 'O-OLD' }], total: 1 } });

    await waitFor(() => expect(ordersMock).toHaveBeenCalledTimes(2));
    expect(screen.getByRole('link', { name: 'Inspect order O-OPEN' })).toBeTruthy();
    expect(screen.queryByRole('link', { name: 'Inspect order O-OLD' })).toBeNull();
  });

  it('keeps source failure distinct from an empty result', async () => {
    ordersMock.mockRejectedValue(new Error('network down'));
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent(/network down|could not be loaded/i);
    expect(screen.getByTestId('orders-source')).toHaveTextContent(/source did not respond/i);
    expect(screen.queryByText(/no orders here yet/i)).toBeNull();
  });
});
