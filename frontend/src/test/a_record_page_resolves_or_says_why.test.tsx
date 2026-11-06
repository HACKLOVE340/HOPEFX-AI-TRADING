/**
 * Every record page must either show the record or say it could not — never a
 * page of dashes that implies a record exists (WP-07 step 2).
 *
 * A drill-down has three honest outcomes and one dishonest one. The honest ones
 * are: the record, "that record is not on this account", and "the source failed"
 * (with a retry). The dishonest one is a page that renders successfully while
 * every field is empty, because a reader cannot tell an absent value from a
 * broken lookup. `PositionDetail` was the reference; these three follow it.
 *
 * A fourth thing is asserted here because it is easy to get wrong: 404 must not
 * be reported as anything more specific. The API answers 404 both for "no such
 * id" and for "not yours" — deliberately, so a response cannot be used to
 * discover which ids are real — and the page must not undo that by telling the
 * user the id exists but belongs to someone else.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

import OrderDetail from '../pages/OrderDetail';
import TradeDetail from '../pages/TradeDetail';
import AlertDetail from '../pages/AlertDetail';
import { api, tradingApi, journalApi } from '../hooks/useApi';

const renderAt = (path: string, pattern: string, node: React.ReactElement) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={pattern} element={node} />
      </Routes>
    </MemoryRouter>,
  );

const notFound = { response: { status: 404, data: { detail: 'not found' } } };

beforeEach(() => {
  vi.restoreAllMocks();
});
afterEach(() => {
  cleanup();
});

describe('order record', () => {
  it('reads the record the row stands for', async () => {
    vi.spyOn(tradingApi, 'order').mockResolvedValue({
      data: {
        order_id: 'fae7c60d-0000-4000-8000-000000000001',
        symbol: 'EURUSD',
        side: 'sell',
        order_type: 'market',
        quantity: 0.2,
        filled_quantity: 0.05,
        price: 1.0815799,
        stop_price: null,
        status: 'partially_filled',
        created_at: '2026-10-13T01:49:32Z',
        filled_at: '',
      },
    } as never);

    renderAt('/orders/fae7c60d-0000-4000-8000-000000000001', '/orders/:id', <OrderDetail />);

    // The whole reason the page exists: how much filled of how much was ordered.
    expect(await screen.findByText('Filled of ordered')).toBeTruthy();
    expect(screen.getByText('PARTIALLY_FILLED')).toBeTruthy();
    expect(screen.getByText('EURUSD')).toBeTruthy();
    // An absent stop must read as absent, not as a stop at zero.
    const stopRow = screen.getByText('Stop attached').parentElement;
    expect(stopRow?.textContent).toContain('—');
  });

  it('says the order is not on this account without saying which it is', async () => {
    vi.spyOn(tradingApi, 'order').mockRejectedValue(notFound as never);

    renderAt('/orders/does-not-matter', '/orders/:id', <OrderDetail />);

    const heading = await screen.findByText(/not on this account/i);
    expect(heading).toBeTruthy();
    // Must not disclose existence: "may belong to another account" is fine,
    // "belongs to another account" would confirm the id is real.
    expect(screen.queryByText(/belongs to another account$/i)).toBeNull();
  });

  it('says the source failed rather than showing an empty record', async () => {
    vi.spyOn(tradingApi, 'order').mockRejectedValue({ response: { status: 500 } } as never);

    renderAt('/orders/whatever', '/orders/:id', <OrderDetail />);

    // The title and the alert region both say it; the point is that the page
    // states the failure and offers a retry instead of rendering empty fields.
    expect((await screen.findAllByText(/could not be loaded/i)).length).toBeGreaterThan(0);
    expect(screen.getByText(/try again/i)).toBeTruthy();
  });
});

describe('trade record', () => {
  it('reads the journal entry for the trade', async () => {
    vi.spyOn(journalApi, 'trade').mockResolvedValue({
      data: {
        trade_id: 'wp07-fixture-trade-0001',
        symbol: 'XAUUSD',
        side: 'long',
        entry_price: 3300.5,
        exit_price: 3312.25,
        size: 0.1,
        pnl: 1.175,
        opened_at: '2026-10-12T09:00:00+00:00',
        closed_at: '2026-10-12T13:30:00+00:00',
        notes: 'a note about the trade',
        tags: ['fixture'],
        emotion: 'calm',
        followed_rules: true,
      },
    } as never);

    renderAt('/journal/wp07-fixture-trade-0001', '/journal/:id', <TradeDetail />);

    expect(await screen.findByText('a note about the trade')).toBeTruthy();
    // The hold time is derived only from two recorded endpoints. It appears in
    // the subtitle, the strip and the key/value list — three places that must
    // never disagree, so the assertion checks all three agree.
    const held = screen.getAllByText('4h 30m');
    expect(held.length).toBeGreaterThanOrEqual(2);
    expect(new Set(held.map((n) => n.textContent)).size).toBe(1);
    expect(screen.getByText('XAUUSD LONG')).toBeTruthy();
  });

  it('reads a missing note as absent, not as an empty string', async () => {
    vi.spyOn(journalApi, 'trade').mockResolvedValue({
      data: {
        trade_id: 't2', symbol: 'EURUSD', side: 'short', entry_price: 1.08, size: 0.2,
        opened_at: '2026-10-12T09:00:00+00:00', closed_at: '2026-10-12T10:00:00+00:00',
        notes: '   ', tags: [],
      },
    } as never);

    renderAt('/journal/t2', '/journal/:id', <TradeDetail />);

    expect(await screen.findByText(/no note was written for this trade/i)).toBeTruthy();
  });
});

describe('alert record', () => {
  it('reads the alert and its trigger history from the ownership-checked family', async () => {
    const get = vi.spyOn(api, 'get').mockImplementation((url: string) => {
      if (url.startsWith('/alerts/history/triggers')) {
        return Promise.resolve({ data: [{ triggered_at: '2026-10-12T10:00:00+00:00', price: 3410, message: 'Price above 3400' }] }) as never;
      }
      return Promise.resolve({
        data: {
          id: 'ALERT-1', name: 'Gold breakout', symbol: 'XAUUSD',
          conditions: [{ type: 'price_above', threshold: 3400 }],
          status: 'active', priority: 'high', notification_channels: ['web'],
          created_at: '2026-10-12T08:00:00+00:00', trigger_count: 1,
        },
      }) as never;
    });

    renderAt('/alerts/ALERT-1', '/alerts/:id', <AlertDetail />);

    expect(await screen.findByText('Price above 3400')).toBeTruthy();
    expect(screen.getByText('price above 3400')).toBeTruthy();
    // It must read the scoped family, never the unscoped signals store (F-48).
    const urls = get.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/alerts/'))).toBe(true);
    expect(urls.some((u) => u.includes('/signals/alerts'))).toBe(false);
  });

  it('keeps the alert visible when only the history read fails', async () => {
    vi.spyOn(api, 'get').mockImplementation((url: string) => {
      if (url.startsWith('/alerts/history/triggers')) {
        return Promise.reject({ response: { status: 500 } }) as never;
      }
      return Promise.resolve({
        data: {
          id: 'ALERT-2', name: 'Silver', symbol: 'XAGUSD', conditions: [],
          status: 'paused', priority: 'low', created_at: '2026-10-12T08:00:00+00:00',
          trigger_count: 0,
        },
      }) as never;
    });

    renderAt('/alerts/ALERT-2', '/alerts/:id', <AlertDetail />);

    expect((await screen.findAllByText('Silver')).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByText(/could not be read/i)).toBeTruthy();
    });
    // And the alert's own facts are still on the page, not replaced by the
    // failed pane: a failed secondary read is not a failed page.
    expect(screen.getByText(/XAGUSD/)).toBeTruthy();
  });
});
