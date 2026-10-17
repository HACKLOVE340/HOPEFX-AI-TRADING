/**
 * WP-10 — saved views on the orders blotter, UI half.
 *
 * The flow prototype (docs/audit/prototypes/WP-10-saved-views/saved-views.html)
 * was traversed with 61 checks and 15 injected defects, none surviving. These
 * are the same rules against the REAL page and the REAL bar component, so the
 * classes of defect the harness caught stay caught after the prototype is gone:
 *
 *  - the counts line pages, totals and books from ONE response (never one set
 *    paged and another totaled);
 *  - loading and store-unavailable print "not measured", never a zero;
 *  - 0-match names the account total and offers the way back, and is not the
 *    empty-account sentence;
 *  - the applied row renders the SERVER'S echo, not local input state;
 *  - explicit filters travel alongside the view (the server merges; explicit
 *    wins there), and clearing the picker removes the view parameter entirely;
 *  - a refused save shows invalid_saved_view and keeps the modal open;
 *  - a stale write shows the NAMED revision_conflict and re-reads the list;
 *  - column configuration emits canonical order whatever the click order, and
 *    the rendered headers are exactly the selection.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';

const ordersMock = vi.fn();
const apiGet = vi.fn();
const apiPost = vi.fn();
const apiPatch = vi.fn();
const apiDelete = vi.fn();

vi.mock('../hooks/useApi', () => ({
  tradingApi: {
    orders: (params: unknown) => ordersMock(params),
    riskDecisions: () => Promise.resolve({ data: { decisions: [] } }),
  },
  api: {
    get: (url: string, cfg?: unknown) => apiGet(url, cfg),
    post: (url: string, body?: unknown) => apiPost(url, body),
    patch: (url: string, body?: unknown) => apiPatch(url, body),
    delete: (url: string) => apiDelete(url),
  },
}));

import Orders from '../pages/Orders';

const CANONICAL = ['order_id', 'symbol', 'side', 'quantity', 'price', 'status', 'created_at'];

const row = (id: string, over: Record<string, unknown> = {}) => ({
  order_id: id,
  symbol: 'BTCUSD',
  side: 'buy',
  quantity: 1,
  limit_price: 65000,
  status: 'open',
  created_at: '2026-10-11T10:00:00Z',
  ...over,
});

const ordersPage = (over: Record<string, unknown> = {}) => ({
  data: {
    orders: [row('O-1'), row('O-2'), row('O-3')],
    count: 3,
    total: 7,
    total_unfiltered: 20,
    offset: 0,
    limit: 50,
    applied_filters: {},
    scope: { resource: 'orders', user: 'u1', view_id: null, view_name: null, counted_from: 'the same filtered collection this page was sliced from' },
    ...over,
  },
});

const viewsList = (views: Record<string, unknown>[] = []) => ({
  data: {
    views,
    total: views.length,
    owner: 'u1',
    scope: 'your own saved views; they are not shared and are not visible to operators',
    resources: { orders: { filters: ['side', 'status', 'symbol'], columns: CANONICAL } },
  },
});

const view = (over: Record<string, unknown> = {}) => ({
  view_id: 'sv_1',
  resource: 'orders',
  name: 'Morning book',
  filters: {},
  columns: [],
  sort: null,
  is_default: false,
  revision: 1,
  created_at: null,
  updated_at: null,
  ...over,
});

const httpError = (status: number, detail: string) => ({ response: { status, data: { detail } } });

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

const headers = () => screen.getAllByRole('columnheader').map((th) => th.textContent);

describe('WP-10 · saved views on the orders blotter', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    ordersMock.mockResolvedValue(ordersPage());
    apiGet.mockResolvedValue(viewsList());
  });

  it('prints the counts rule from ONE response: shown rows = count, then the scope total, then the book', async () => {
    renderPage();
    const counts = await screen.findByTestId('orders-counts');
    await waitFor(() => expect(counts.textContent).toBe('3 shown · 7 match this scope · 20 in the account'));
    // The rendered rows are the response's own rows: shown == count == rows.
    expect(screen.getAllByTestId('order-row')).toHaveLength(3);
    // And the read that produced them is the unscoped bounded contract.
    expect(ordersMock).toHaveBeenCalledWith({ limit: 50, offset: 0 });
  });

  it('sends explicit filters as query parameters and renders the applied row from the SERVER echo', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByTestId('orders-counts');

    await user.type(screen.getByTestId('filter-symbol'), 'btcusd');
    await user.click(screen.getByTestId('apply-filters'));
    await waitFor(() =>
      expect(ordersMock).toHaveBeenLastCalledWith({ symbol: 'BTCUSD', limit: 50, offset: 0 }),
    );

    // The server decides what was applied; the page renders that echo.
    ordersMock.mockResolvedValue(
      ordersPage({ orders: [row('O-9', { side: 'sell' })], count: 1, total: 1, applied_filters: { symbol: 'BTCUSD', side: 'sell' } }),
    );
    await user.selectOptions(screen.getByTestId('filter-side'), 'sell');
    await waitFor(() =>
      expect(ordersMock).toHaveBeenLastCalledWith({ symbol: 'BTCUSD', side: 'sell', limit: 50, offset: 0 }),
    );
    const applied = await screen.findByTestId('orders-applied');
    expect(applied.textContent).toContain('symbol=BTCUSD');
    expect(applied.textContent).toContain('side=sell');
  });

  it('keeps 0-match distinct from an empty account, names the book, and offers the way back', async () => {
    ordersMock.mockResolvedValue(ordersPage({ orders: [], count: 0, total: 0 }));
    renderPage();

    expect(await screen.findByText(/no orders match this scope/i)).toBeTruthy();
    const counts = screen.getByTestId('orders-counts');
    await waitFor(() => expect(counts.textContent).toBe('0 shown · 0 match this scope · 20 in the account'));
    // The account is NOT claimed empty, and the way back is on the panel.
    expect(screen.queryByText(/no orders here yet/i)).toBeNull();
    expect(screen.getByRole('button', { name: /clear filters and view/i })).toBeTruthy();
  });

  it('prints the empty-account sentence only when the book itself is empty', async () => {
    ordersMock.mockResolvedValue(ordersPage({ orders: [], count: 0, total: 0, total_unfiltered: 0 }));
    renderPage();

    expect(await screen.findByText(/no orders here yet/i)).toBeTruthy();
    expect(screen.queryByText(/no orders match this scope/i)).toBeNull();
  });

  it('never prints a zero while the read is in flight', async () => {
    ordersMock.mockReturnValue(new Promise(() => {})); // in flight, forever
    renderPage();

    const counts = screen.getByTestId('orders-counts');
    expect(counts.textContent).toBe('count not measured yet — the read is in flight');
    expect(counts.textContent).not.toMatch(/\d/);
  });

  it('prints absence — not an empty picker, not a zero — when the view store cannot be read', async () => {
    apiGet.mockRejectedValue(
      httpError(503, 'saved_view_store_unavailable: disk full; this is not a claim that you have no views'),
    );
    renderPage();

    const banner = await screen.findByTestId('saved-views-unavailable');
    expect(banner.textContent).toMatch(/not a claim that you have no views/i);
    // The picker does not render "no views" from a read that failed…
    expect(screen.queryByTestId('view-picker')).toBeNull();
    // …and the blotter's own counts stay measured: the store being down is not
    // a claim about the orders.
    const counts = screen.getByTestId('orders-counts');
    await waitFor(() => expect(counts.textContent).toBe('3 shown · 7 match this scope · 20 in the account'));
  });

  it('applies the default view on first load, with the view parameter and the view\'s columns', async () => {
    apiGet.mockResolvedValue(
      viewsList([view({ view_id: 'sv_d', name: 'Morning book', is_default: true, revision: 2, columns: ['symbol', 'side', 'status'] })]),
    );
    ordersMock.mockResolvedValue(
      ordersPage({ scope: { resource: 'orders', user: 'u1', view_id: 'sv_d', view_name: 'Morning book', counted_from: '…' } }),
    );
    renderPage();

    await waitFor(() =>
      expect(ordersMock).toHaveBeenLastCalledWith(expect.objectContaining({ view: 'sv_d' })),
    );
    // The rendered headers are exactly the view's selection, in canonical
    // order, plus the permanent actions cell.
    await waitFor(() => expect(headers()).toEqual(['Symbol', 'Side', 'Status', 'Actions']));
    // The pill names the view from the server's scope echo, with its revision.
    const pill = await screen.findByTestId('orders-view-pill');
    expect(pill.textContent).toContain('view: Morning book');
    expect(pill.textContent).toContain('revision 2');
  });

  it('sends explicit filters ALONGSIDE the view — the server merges, explicit wins there', async () => {
    const user = userEvent.setup();
    apiGet.mockResolvedValue(viewsList([view()]));
    renderPage();
    await screen.findByTestId('orders-counts');

    await user.selectOptions(await screen.findByTestId('view-picker'), 'sv_1');
    await waitFor(() => expect(ordersMock).toHaveBeenLastCalledWith({ view: 'sv_1', limit: 50, offset: 0 }));

    await user.type(screen.getByTestId('filter-symbol'), 'ethusd');
    await user.click(screen.getByTestId('apply-filters'));
    await waitFor(() =>
      expect(ordersMock).toHaveBeenLastCalledWith({ view: 'sv_1', symbol: 'ETHUSD', limit: 50, offset: 0 }),
    );

    // Clearing the picker removes the view parameter entirely.
    await user.selectOptions(screen.getByTestId('view-picker'), '');
    await waitFor(() =>
      expect(ordersMock).toHaveBeenLastCalledWith({ symbol: 'ETHUSD', limit: 50, offset: 0 }),
    );
  });

  it('saves the view the server just applied: filters from the echo, columns from the selection', async () => {
    const user = userEvent.setup();
    ordersMock.mockResolvedValue(ordersPage({ applied_filters: { symbol: 'BTCUSD' } }));
    apiPost.mockResolvedValue({ data: { view: view({ name: 'BTC book' }), created: true } });
    renderPage();
    await screen.findByTestId('orders-counts');

    await user.click(screen.getByTestId('open-save-view'));
    await user.type(screen.getByTestId('save-view-name'), 'BTC book');
    await user.click(screen.getByTestId('save-view-submit'));

    await waitFor(() =>
      expect(apiPost).toHaveBeenCalledWith('/saved-views', {
        resource: 'orders',
        name: 'BTC book',
        filters: { symbol: 'BTCUSD' },
        columns: CANONICAL,
        is_default: false,
      }),
    );
    // Saved means the row exists: the list is re-read, the modal is gone.
    await waitFor(() => expect(screen.queryByTestId('save-view-submit')).toBeNull());
    expect(apiGet).toHaveBeenCalledTimes(2);
  });

  it('a refused save keeps the modal open and shows the server\'s invalid_saved_view message', async () => {
    const user = userEvent.setup();
    apiPost.mockRejectedValue(httpError(400, "invalid_saved_view: filter 'status' value 'weird' is not one of (open, filled, cancelled, pending, rejected)"));
    renderPage();
    await screen.findByTestId('orders-counts');

    await user.click(screen.getByTestId('open-save-view'));
    await user.type(screen.getByTestId('save-view-name'), 'Bad view');
    await user.click(screen.getByTestId('save-view-submit'));

    const err = await screen.findByTestId('save-view-error');
    expect(err.textContent).toContain('invalid_saved_view');
    // The filters are not silently dropped — the modal stays open.
    expect(screen.getByTestId('save-view-submit')).toBeTruthy();
  });

  it('a stale write shows the NAMED revision_conflict and re-reads the list', async () => {
    const user = userEvent.setup();
    apiGet.mockResolvedValue(viewsList([view()]));
    apiPatch.mockRejectedValue(httpError(409, 'revision_conflict: stored revision is 2, you sent 1'));
    renderPage();
    await screen.findByTestId('orders-counts');

    await user.click(screen.getByRole('button', { name: /make Morning book the default/i }));
    await waitFor(() =>
      expect(apiPatch).toHaveBeenCalledWith('/saved-views/sv_1', { revision: 1, is_default: true }),
    );

    const err = await screen.findByTestId('saved-views-action-error');
    expect(err.textContent).toContain('revision_conflict');
    // The re-read means the next attempt carries the new revision.
    await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2));
  });

  it('column configuration lists canonical order and the table renders exactly the selection', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByTestId('orders-counts');
    expect(headers()).toEqual(['Order', 'Symbol', 'Side', 'Qty', 'Price', 'Status', 'Created', 'Actions']);

    await user.click(screen.getByTestId('open-columns'));
    const config = screen.getByTestId('column-config');
    // The checkboxes are the canonical columns, in canonical order.
    expect(within(config).getAllByRole('checkbox')).toHaveLength(CANONICAL.length);
    expect(within(config).getAllByRole('checkbox').map((b) => b.closest('label')?.textContent)).toEqual(CANONICAL);

    await user.click(within(config).getByRole('checkbox', { name: 'Show column symbol' }));
    await user.click(screen.getByTestId('apply-columns'));

    await waitFor(() =>
      expect(headers()).toEqual(['Order', 'Side', 'Qty', 'Price', 'Status', 'Created', 'Actions']),
    );
    expect(screen.queryByRole('columnheader', { name: 'Symbol' })).toBeNull();
  });
});
