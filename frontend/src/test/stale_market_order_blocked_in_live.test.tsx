/**
 * Owner decision 2026-11-24: a MARKET order on a stale feed is acknowledged in
 * PAPER and BLOCKED in LIVE (Confirm disabled, with the reason). When the mode
 * cannot be read it is treated as live: the unknown case must not be the loose
 * one. The server's own stale-price refusal is unchanged.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { tradingApi } from '../hooks/useApi';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import { ConfirmDialogProvider } from '../components/ConfirmDialog';
import { useStore } from '../store';

function staleFeed() {
  useStore.setState({
    user: { id: 'alice', role: 'superadmin', email: 'alice@example.test' },
    wsStatus: 'connected', feedStale: true, lastDataAt: Date.now(), account: null, macro: null,
    prices: {
      'XAU/USD': { symbol: 'XAU/USD', bid: 2000, ask: 2000, mid: 2000, spread: 0, timestamp: Date.now(), change_pct: 0 },
      XAUUSD: { symbol: 'XAUUSD', bid: 2000, ask: 2000, mid: 2000, spread: 0, timestamp: Date.now(), change_pct: 0 } },
  } as never);
}

function mode(body: unknown, ok = true) {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok, json: async () => body })));
}

async function openConfirm() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><ConfirmDialogProvider>
    <OrderEntryForm symbol="XAUUSD" defaultQty="1" />
  </ConfirmDialogProvider></QueryClientProvider>);
  // Let the trading-mode read settle before the order is attempted.
  await new Promise((r) => setTimeout(r, 20));
  await userEvent.click(screen.getByRole('button', { name: /buy 1 XAUUSD/i }));
  await screen.findByText('Place this order?');
}

beforeEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); staleFeed(); });

describe('a market order on a stale feed', () => {
  it('LIVE: Confirm is disabled with the reason, and there is no acknowledgement to tick', async () => {
    mode({ trading_mode: 'live' });
    const place = vi.spyOn(tradingApi, 'placeOrder');
    await openConfirm();
    expect(screen.getByRole('button', { name: /^buy [\d.]+ \S+$/i })).toBeDisabled();
    expect(screen.getByText(/live trading.*not live|cannot be placed/i)).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(place).not.toHaveBeenCalled();
  });

  it('mode unknown: treated as live and blocked', async () => {
    mode({}, false);
    await openConfirm();
    expect(screen.getByRole('button', { name: /^buy [\d.]+ \S+$/i })).toBeDisabled();
    expect(screen.queryByRole('checkbox')).toBeNull();
  });

  it('PAPER: acknowledgement, as before', async () => {
    mode({ trading_mode: 'paper' });
    await openConfirm();
    expect(screen.getByRole('checkbox', { name: /price feed is not live/i })).toBeTruthy();
  });
});
