/**
 * Page audit 2026-11-24: the order confirmation said "the price feed is not
 * live" and still let the person press Buy in one step, so a warning they
 * could skim was the only thing between them and an order at a stale price.
 *
 * Now, when the feed is not live, Confirm stays disabled until the person ticks
 * an explicit acknowledgement. Nothing is loosened: the server's own stale
 * refusal (409) is unchanged, and a live feed keeps the one-step confirm.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { tradingApi } from '../hooks/useApi';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import { ConfirmDialogProvider } from '../components/ConfirmDialog';
import { useStore } from '../store';

function setFeed(live: boolean) {
  useStore.setState({
    user: { id: 'alice', role: 'superadmin', email: 'alice@example.test' },
    wsStatus: 'connected', feedStale: !live, lastDataAt: Date.now(), account: null, macro: null,
    prices: {
      // selectFeedLive reads the 'XAU/USD' key; without it the feed reads as not live.
      'XAU/USD': { symbol: 'XAU/USD', bid: 2000, ask: 2000, mid: 2000, spread: 0, timestamp: Date.now(), change_pct: 0 },
      XAUUSD: { symbol: 'XAUUSD', bid: 2000, ask: 2000, mid: 2000, spread: 0, timestamp: Date.now(), change_pct: 0 } },
  } as never);
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><ConfirmDialogProvider>
    <OrderEntryForm symbol="XAUUSD" defaultQty="1" />
  </ConfirmDialogProvider></QueryClientProvider>);
  return new Promise((r) => setTimeout(r, 20));
}

// PAPER mode: the acknowledgement path. LIVE (and unknown) block outright;
// see stale_market_order_blocked_in_live.test.tsx.
beforeEach(() => {
  vi.restoreAllMocks();
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ trading_mode: 'paper' }) })));
});

describe('an order on a stale price needs an explicit acknowledgement', () => {
  it('Confirm is disabled until the stale price is acknowledged', async () => {
    setFeed(false);
    const place = vi.spyOn(tradingApi, 'placeOrder').mockResolvedValue({ data: { order_id: 'o', status: 'success', filled_quantity: 1, filled_price: 2000 } } as never);
    await mount();
    await userEvent.click(screen.getByRole('button', { name: /buy 1 XAUUSD/i }));
    await screen.findByText('Place this order?');
    const confirm = screen.getByRole('button', { name: /^buy [\d.]+ \S+$/i });
    expect(confirm).toBeDisabled();
    await userEvent.click(confirm);
    expect(place).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('checkbox', { name: /price feed is not live/i }));
    expect(confirm).not.toBeDisabled();
    await userEvent.click(confirm);
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1));
  });

  it('a live feed keeps the one-step confirm (no acknowledgement shown)', async () => {
    setFeed(true);
    const place = vi.spyOn(tradingApi, 'placeOrder').mockResolvedValue({ data: { order_id: 'o', status: 'success', filled_quantity: 1, filled_price: 2000 } } as never);
    await mount();
    await userEvent.click(screen.getByRole('button', { name: /buy 1 XAUUSD/i }));
    await screen.findByText('Place this order?');
    expect(screen.queryByRole('checkbox')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: /^buy [\d.]+ \S+$/i }));
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1));
  });
});
