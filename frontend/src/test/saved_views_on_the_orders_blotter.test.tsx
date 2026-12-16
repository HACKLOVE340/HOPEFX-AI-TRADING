/**
 * Saved views on /orders (WP-10, UI half; ported from arena/340fc2bc onto the
 * current, URL-driven blotter).
 *
 * The backend held a saved-view store and the orders route already merged a
 * view into its scope, but no page called /api/saved-views. The rules held
 * here:
 *
 *   - a save stores every filter the URL carries, under the route's own keys,
 *     and the visible columns under the store's names (never `actions`);
 *   - applying a view writes its filters into the URL, so the request the
 *     page sends is one explicit scope, and records view=<id>;
 *   - changing a filter or tab afterwards drops the marker — the page must
 *     not name a view it no longer shows;
 *   - the default view applies on load only when the link carried no
 *     filters of its own;
 *   - an unreadable store is stated as absence, not as an empty picker.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import React from 'react';
import {
  filtersFromParams,
  hasExplicitFilters,
  pageColumnsFromView,
  paramsWithView,
  viewColumnsFromPage,
} from '../lib/orderViews';

const ordersMock = vi.fn();
const getMock = vi.fn();
const postMock = vi.fn();
vi.mock('../hooks/useApi', () => ({
  tradingApi: { orders: (params: unknown) => ordersMock(params) },
  api: {
    delete: vi.fn(),
    get: (url: string, cfg: unknown) => getMock(url, cfg),
    post: (url: string, body: unknown) => postMock(url, body),
    patch: vi.fn(),
  },
}));

import Orders from '../pages/Orders';

const SearchProbe = () => <output data-testid="route-search">{useLocation().search}</output>;

const DEFAULTS = ['time', 'symbol', 'side', 'type', 'quantity', 'limit', 'filled', 'status', 'actions'];

const VIEW = {
  view_id: 'sv_1',
  resource: 'orders',
  name: 'Gold buys',
  filters: { symbol: 'XAUUSD', side: 'buy', quantity_min: '1', created_from: '2026-10-01' },
  columns: ['created_at', 'symbol', 'quantity', 'status'],
  sort: null,
  is_default: false,
  revision: 1,
  created_at: null,
  updated_at: null,
};

function listResponse(views: unknown[]) {
  return {
    data: {
      views,
      total: views.length,
      owner: 'trader-1',
      scope: 'your own saved views',
      resources: { orders: { filters: [], columns: ['order_id', 'created_at', 'symbol', 'side', 'type', 'quantity', 'price', 'filled', 'status'] } },
    },
  };
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/orders" element={<><Orders /><SearchProbe /></>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('the URL ↔ saved view mapping', () => {
  it('stores every URL filter under the route key, and nothing that is not a filter', () => {
    const params = new URLSearchParams('status=open&symbol=XAUUSD&quantityMin=1&createdTo=2026-10-31&page=3&sort=symbol&view=x');
    expect(filtersFromParams(params)).toEqual({
      status: 'open', symbol: 'XAUUSD', quantity_min: '1', created_to: '2026-10-31',
    });
    expect(hasExplicitFilters(params)).toBe(true);
    expect(hasExplicitFilters(new URLSearchParams('page=2&sort=symbol'))).toBe(false);
  });

  it('round-trips a view through the URL and back', () => {
    const next = paramsWithView(new URLSearchParams('symbol=EURUSD&side=sell&page=4&keep=1'), VIEW);
    expect(next.get('symbol')).toBe('XAUUSD');
    expect(next.get('side')).toBe('buy');
    expect(next.get('quantityMin')).toBe('1');
    expect(next.get('createdFrom')).toBe('2026-10-01');
    expect(next.get('view')).toBe('sv_1');
    expect(next.get('page')).toBeNull();
    expect(next.get('keep')).toBe('1');
    expect(filtersFromParams(next)).toEqual(VIEW.filters);
  });

  it('clearing the view removes only the marker', () => {
    const next = paramsWithView(new URLSearchParams('symbol=XAUUSD&view=sv_1'), null);
    expect(next.get('view')).toBeNull();
    expect(next.get('symbol')).toBe('XAUUSD');
  });

  it('maps columns both ways, never storing actions and always showing it', () => {
    expect(viewColumnsFromPage(DEFAULTS)).toEqual(['created_at', 'symbol', 'side', 'type', 'quantity', 'price', 'filled', 'status']);
    expect(pageColumnsFromView(['status', 'created_at', 'price'], DEFAULTS)).toEqual(['time', 'limit', 'status', 'actions']);
    expect(pageColumnsFromView([], DEFAULTS)).toEqual(DEFAULTS);
    expect(pageColumnsFromView(['order_id'], DEFAULTS)).toEqual(DEFAULTS);
  });
});

describe('saved views on the orders page', () => {
  beforeEach(() => {
    // The page remembers columns per user in localStorage; each test starts clean.
    localStorage.clear();
    ordersMock.mockReset();
    getMock.mockReset();
    postMock.mockReset();
    ordersMock.mockResolvedValue({ data: { orders: [], total: 0 } });
  });

  it('applies a picked view as explicit filters on the request, and names it in the URL', async () => {
    getMock.mockResolvedValue(listResponse([VIEW]));
    const user = userEvent.setup();
    renderAt('/orders');

    await user.selectOptions(await screen.findByTestId('view-picker'), 'sv_1');
    await waitFor(() => expect(screen.getByTestId('route-search')).toHaveTextContent(/view=sv_1/));
    await waitFor(() => expect(ordersMock).toHaveBeenLastCalledWith(expect.objectContaining({
      symbol: 'XAUUSD', side: 'buy', quantityMin: 1, createdFrom: '2026-10-01',
    })));
    // The view's columns are what the table shows; Actions stays.
    expect(screen.queryByRole('columnheader', { name: /^side$/i })).toBeNull();
    expect(screen.getByTestId('view-picker')).toHaveValue('sv_1');
  });

  it('stops naming the view once a tab is changed', async () => {
    getMock.mockResolvedValue(listResponse([VIEW]));
    const user = userEvent.setup();
    renderAt('/orders?symbol=XAUUSD&view=sv_1');

    await user.click(await screen.findByRole('tab', { name: 'Open' }));
    await waitFor(() => expect(screen.getByTestId('route-search')).toHaveTextContent(/status=open/));
    expect(screen.getByTestId('route-search')).not.toHaveTextContent(/view=/);
    expect(screen.getByTestId('route-search')).toHaveTextContent(/symbol=XAUUSD/);
  });

  it('applies the default view on a bare link, and not over a deep link', async () => {
    getMock.mockResolvedValue(listResponse([{ ...VIEW, is_default: true }]));
    const first = renderAt('/orders');
    await waitFor(() => expect(screen.getByTestId('route-search')).toHaveTextContent(/view=sv_1/));
    first.unmount();

    renderAt('/orders?symbol=EURUSD');
    await screen.findByTestId('view-picker');
    await waitFor(() => expect(getMock).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId('route-search')).toHaveTextContent(/symbol=EURUSD/);
    expect(screen.getByTestId('route-search')).not.toHaveTextContent(/view=/);
  });

  it('saves the URL filters under the route keys and the visible columns under the store names', async () => {
    getMock.mockResolvedValue(listResponse([]));
    postMock.mockResolvedValue({ data: { view: VIEW, created: true } });
    const user = userEvent.setup();
    renderAt('/orders?symbol=XAUUSD&priceMax=2400&status=open');

    await user.click(await screen.findByTestId('open-save-view'));
    await user.type(screen.getByTestId('save-view-name'), 'Gold opens');
    await user.click(screen.getByTestId('save-view-submit'));
    await waitFor(() => expect(postMock).toHaveBeenCalled());
    const [url, body] = postMock.mock.calls[0] as [string, unknown];
    expect(url).toBe('/saved-views');
    expect(body).toMatchObject({
      resource: 'orders',
      name: 'Gold opens',
      filters: { symbol: 'XAUUSD', price_max: '2400', status: 'open' },
      columns: ['created_at', 'symbol', 'side', 'type', 'quantity', 'price', 'filled', 'status'],
    });
  });

  it('states an unreadable store as absence, not as an empty picker', async () => {
    getMock.mockRejectedValue({ response: { status: 503, data: { detail: 'saved_view_store_unavailable: disk' } } });
    renderAt('/orders');
    const banner = await screen.findByTestId('saved-views-unavailable');
    expect(banner.textContent).toMatch(/not a claim that you have no views/i);
    expect(screen.queryByTestId('view-picker')).toBeNull();
  });

  it('shows one column chooser, the page\'s own', async () => {
    getMock.mockResolvedValue(listResponse([]));
    renderAt('/orders');
    await screen.findByTestId('view-picker');
    expect(screen.queryByTestId('open-columns')).toBeNull();
    expect(screen.getByRole('button', { name: /^columns$/i })).toBeTruthy();
  });
});
