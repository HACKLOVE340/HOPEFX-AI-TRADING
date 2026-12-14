/**
 * Position actions say the order they send, and the hedge reaches the server
 * (standard §D3; MASTER_OUTSTANDING §A31 item 6).
 *
 * Before this change PositionCard closed and partly closed with one click, and
 * its Hedge button called `tradingApi.hedgePosition`, which did not exist, so
 * every press showed "Hedge failed" without a request. A netting account now
 * shows "close the position instead" after the server's 409.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import {
  closeConfirm, hedgeConfirm, isNettingRefusal, partialCloseConfirm, positionSide,
} from '../lib/positionActions';

const long = {
  id: 'p1', symbol: 'XAUUSD', side: 'long', size: 0.5,
  entry_price: 2000, current_price: 2010, unrealized_pnl: 5, realized_pnl: 0, opened_at: '2026-12-14T00:00:00Z',
};

describe('confirm text', () => {
  it('names the order each action sends', () => {
    expect(hedgeConfirm(long).confirmLabel).toBe('Sell 0.5 XAUUSD');
    expect(hedgeConfirm({ ...long, side: 'short' }).confirmLabel).toBe('Buy 0.5 XAUUSD');
    expect(closeConfirm(long).confirmLabel).toBe('Sell 0.5 XAUUSD to close');
    expect(partialCloseConfirm(long, 0.2).confirmLabel).toBe('Sell 0.2 XAUUSD');
    expect(partialCloseConfirm(long, 0.2).description).toContain('0.3 stays open');
  });

  it('never guesses a side', () => {
    expect(positionSide({ ...long, side: undefined })).toBeNull();
    expect(positionSide({ ...long, side: undefined, direction: 'SHORT' })).toBe('short');
    expect(hedgeConfirm({ ...long, side: undefined }).blocked).toBeTruthy();
  });

  it('recognises only the netting refusal', () => {
    expect(isNettingRefusal(409, 'Hedging is not available on a netting venue: x')).toBe(true);
    expect(isNettingRefusal(409, 'Order outcome UNKNOWN')).toBe(false);
    expect(isNettingRefusal(400, 'netting venue')).toBe(false);
  });
});

describe('price precision (§D8)', () => {
  it('follows the pip size, not a literal 2', async () => {
    const { priceDecimals, formatInstrumentPrice, BUILTIN_SPECS } = await import('../hooks/useInstrumentSpecs');
    expect(priceDecimals(0.0001)).toBe(4);
    expect(priceDecimals(0.01)).toBe(2);
    expect(priceDecimals(1)).toBe(0);
    expect(priceDecimals(Number.NaN)).toBeNull();
    expect(formatInstrumentPrice(1.083456, 'EURUSD', BUILTIN_SPECS)).toBe('1.0835');
    expect(formatInstrumentPrice(2350.3, 'XAUUSD', BUILTIN_SPECS)).toBe('2350.30');
    expect(formatInstrumentPrice(1.2, 'NOTLISTED', BUILTIN_SPECS)).toBe('1.2');
    expect(formatInstrumentPrice(undefined, 'XAUUSD', BUILTIN_SPECS)).toBe('—');
  });
});

describe('PositionCard', () => {
  beforeEach(() => { vi.resetModules(); });

  async function mount(api: Record<string, unknown>) {
    vi.doMock('../hooks/useApi', async () => {
      const actual = await vi.importActual<Record<string, unknown>>('../hooks/useApi');
      return { ...actual, tradingApi: { ...(actual.tradingApi as object), symbols: vi.fn().mockRejectedValue(new Error('offline')), ...api } };
    });
    const { PositionCard } = await import('../components/PositionCard');
    const { ConfirmDialogProvider } = await import('../components/ConfirmDialog');
    const { _resetOrderKeys } = await import('../lib/orderIdempotency');
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
    _resetOrderKeys();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><ConfirmDialogProvider><PositionCard position={long as never} /></ConfirmDialogProvider></QueryClientProvider>);
    await userEvent.click(screen.getByTitle('Details'));
  }

  it('sends the hedge with a key only after the confirm, and shows the fill', async () => {
    const hedgePosition = vi.fn().mockResolvedValue({ status: 200, data: { status: 'ok' } });
    await mount({ hedgePosition });
    await userEvent.click(screen.getByRole('button', { name: /hedge position/i }));
    expect(hedgePosition).not.toHaveBeenCalled();
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Sell 0.5 XAUUSD' }));
    await waitFor(() => expect(hedgePosition).toHaveBeenCalledTimes(1));
    expect(hedgePosition.mock.calls[0]![0]).toBe('p1');
    expect(String(hedgePosition.mock.calls[0]![1])).not.toBe('');
    expect(await screen.findByTestId('position-notice')).toHaveTextContent(/filled/i);
  });

  it('on a netting account replaces the button with "close instead"', async () => {
    const hedgePosition = vi.fn().mockRejectedValue({
      response: { status: 409, data: { detail: 'Hedging is not available on a netting venue: close it instead.' } },
    });
    await mount({ hedgePosition });
    await userEvent.click(screen.getByRole('button', { name: /hedge position/i }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Sell 0.5 XAUUSD' }));
    expect(await screen.findByTestId('hedge-unavailable')).toHaveTextContent(/close the position instead/i);
    expect(screen.queryByRole('button', { name: /hedge position/i })).toBeNull();
  });

  it('does not close until the close is confirmed', async () => {
    const closePosition = vi.fn().mockResolvedValue({ data: {} });
    await mount({ closePosition });
    await userEvent.click(screen.getByTitle('Close position'));
    expect(closePosition).not.toHaveBeenCalled();
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Sell 0.5 XAUUSD to close' }));
    await waitFor(() => expect(closePosition).toHaveBeenCalledWith('p1'));
  });
});
