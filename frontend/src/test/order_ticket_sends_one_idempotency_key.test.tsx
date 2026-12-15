/**
 * The order ticket sends an Idempotency-Key, and keeps it while the outcome is
 * unknown (MASTER_OUTSTANDING §A31 item 7; CLAUDE.md "An ambiguous broker
 * outcome keeps the Idempotency-Key reserved").
 *
 * Before this change no frontend order path sent the header, so the server's
 * duplicate guard protected nobody using the app: a timeout followed by a
 * second click reached the broker twice.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import {
  orderKeyFor, settleOrderKey, submitOutcomeUnknown, ticketOutcomeUnknown, _resetOrderKeys,
} from '../lib/orderIdempotency';

beforeEach(() => { _resetOrderKeys(); });

describe('one key per ticket', () => {
  it('a ticket keeps its key while the outcome is unknown and forgets it once known', () => {
    const k1 = orderKeyFor('t');
    settleOrderKey('t', true);
    expect(ticketOutcomeUnknown('t')).toBe(true);
    expect(orderKeyFor('t')).toBe(k1);
    settleOrderKey('t', false);
    expect(orderKeyFor('t')).not.toBe(k1);
    expect(orderKeyFor('other')).not.toBe(orderKeyFor('t'));
  });

  it('reads which failures leave the outcome unknown', () => {
    expect(submitOutcomeUnknown({ request: {} })).toBe(true);                       // timeout / no answer
    expect(submitOutcomeUnknown({ response: { status: 502 } })).toBe(true);
    expect(submitOutcomeUnknown({ response: { status: 504 } })).toBe(true);
    expect(submitOutcomeUnknown({ response: { status: 409, data: { detail: 'Order outcome UNKNOWN — do not retry' } } })).toBe(true);
    expect(submitOutcomeUnknown({ response: { status: 409, data: { detail: 'hedge refused on a netting venue' } } })).toBe(false);
    expect(submitOutcomeUnknown({ response: { status: 400 } })).toBe(false);
    expect(submitOutcomeUnknown({ response: { status: 403 } })).toBe(false);
    expect(submitOutcomeUnknown(new Error('config'))).toBe(false);
  });
});

describe('OrderEntryForm sends the key', () => {
  it('reuses the key after a timeout and starts a new one after a known outcome', async () => {
    const placeOrder = vi.fn()
      .mockRejectedValueOnce({ request: {}, message: 'timeout of 30000ms exceeded' })
      .mockResolvedValue({ data: { status: 'filled', filled_quantity: 0.01, fill_price: 2350.3, order_id: 'o1' } });
    vi.resetModules();
    vi.doMock('../hooks/useApi', async () => {
      const actual = await vi.importActual<Record<string, unknown>>('../hooks/useApi');
      return { ...actual, tradingApi: { ...(actual.tradingApi as object), placeOrder } };
    });
    const { OrderEntryForm } = await import('../components/panels/OrderEntryForm');
    const { useStore } = await import('../store');
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
    const { ConfirmDialogProvider: Provider } = await import('../components/ConfirmDialog');
    const lib = await import('../lib/orderIdempotency');
    lib._resetOrderKeys();

    useStore.setState({
      wsStatus: 'connected', feedStale: false, lastDataAt: Date.now(),
      prices: { 'XAU/USD': { symbol: 'XAU/USD', bid: 2350, ask: 2350.3, mid: 2350.15, spread: 0.3, timestamp: Date.now(), change_pct: 0 } },
    } as never);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}><Provider><OrderEntryForm /></Provider></QueryClientProvider>,
    );
    const form = container.querySelector('form');
    expect(form, 'order form not rendered').toBeTruthy();

    const submitAndConfirm = async () => {
      await act(async () => { fireEvent.submit(form!); });
      const dialog = await screen.findByRole('dialog');
      await userEvent.click(within(dialog).getByRole('button', { name: /^(buy|sell) [\d.]+ \S+$/i }));
    };

    await submitAndConfirm();
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1));
    const firstKey = placeOrder.mock.calls[0]![1];
    expect(typeof firstKey).toBe('string');
    expect(firstKey).toMatch(/^ticket-/);

    // Same ticket again after the timeout: same key, so the server can refuse the duplicate.
    await submitAndConfirm();
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(2));
    expect(placeOrder.mock.calls[1]![1]).toBe(firstKey);

    // That one was answered (filled), so the next order is a new order with a new key.
    await submitAndConfirm();
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(3));
    expect(placeOrder.mock.calls[2]![1]).not.toBe(firstKey);
  });
});
