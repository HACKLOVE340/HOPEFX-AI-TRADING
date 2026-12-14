import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api, tradingApi } from '../hooks/useApi';
import { placeOrder } from '../features/chart-bot/services/chart-api';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import VoiceTradingPanel from '../components/voice/VoiceTradingPanel';
import { ConfirmDialogProvider } from '../components/ConfirmDialog';
import { ToastProvider } from '../components/Toast';
import { useStore } from '../store';

const voice = vi.hoisted(() => ({
  sttSupported: true, listening: false, transcript: '',
  startListening: (onFinal: (text: string) => void) => onFinal('buy 2 gold'),
  stopListening: vi.fn(), cancelSpeak: vi.fn(), speak: vi.fn(),
}));
vi.mock('../hooks/useVoice', () => ({ useVoice: () => voice }));

beforeEach(() => {
  vi.restoreAllMocks();
  voice.speak.mockClear();
  useStore.setState({
    user: { id: 'alice', role: 'superadmin', email: 'alice@example.test' },
    wsStatus: 'connected', feedStale: false, lastDataAt: Date.now(), account: null, macro: null,
    prices: {
      // selectFeedLive reads the 'XAU/USD' key; without it the feed reads as not live.
      'XAU/USD': { symbol: 'XAU/USD', bid: 2000, ask: 2000, mid: 2000, spread: 0, timestamp: Date.now(), change_pct: 0 },
      XAUUSD: { symbol: 'XAUUSD', bid: 2000, ask: 2000, mid: 2000,
      spread: 0, timestamp: Date.now(), change_pct: 0 } },
  } as never);
});

describe('chart caller uses canonical order and acknowledgement fields', () => {
  it('sends size as quantity and maps the measured price without inventing a fill time', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {
      order_id: 'real-1', status: 'success', filled_price: 2000, filled_quantity: 0.5,
    } } as never);
    const result = await placeOrder({ symbol: 'XAUUSD', side: 'buy', size: 0.5, order_type: 'market' });
    expect(post.mock.calls[0]?.[1]).toEqual({ symbol: 'XAUUSD', side: 'buy', quantity: 0.5, order_type: 'market' });
    expect(result.status).toBe('filled');
    expect(result.fill_price).toBe(2000);
    expect(result.fill_time).toBeNull();
  });
});

const scenarios = [
  { status: 'accepted', filled_quantity: 0, filled_price: null, want: /awaiting.*fill/i },
  { status: 'partial', filled_quantity: 0.5, filled_price: 2000, want: /0\.5 of 2.*filled/i },
  { status: 'uncertain', filled_quantity: null, filled_price: null, want: /unverified.*check/i },
  { status: 'success', filled_quantity: 0.5, filled_price: 2000, stop_loss_placed: false, want: /0\.5 of 2.*UNPROTECTED/i },
];

describe('real order form reports the acknowledgement rather than the requested fill', () => {
  it.each(scenarios)('$status is visible after confirmation', async (scenario) => {
    vi.spyOn(tradingApi, 'placeOrder').mockResolvedValue({ data: { order_id: 'order-1', ...scenario } } as never);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><ConfirmDialogProvider>
      <OrderEntryForm symbol="XAUUSD" defaultQty="2" />
    </ConfirmDialogProvider></QueryClientProvider>);
    await userEvent.click(screen.getByRole('button', { name: /buy 2 XAUUSD/i }));
    await screen.findByText('Place this order?');
    await userEvent.click(screen.getByRole('button', { name: /^buy [\d.]+ \S+$/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(scenario.want));
    expect(screen.getByRole('alert')).not.toHaveTextContent(/undefined|NaN/);
  });
});

describe('voice confirmation speaks the actual acknowledgement', () => {
  it.each(scenarios)('$status is spoken accurately', async (scenario) => {
    vi.spyOn(tradingApi, 'placeOrder').mockResolvedValue({ data: { order_id: 'order-1', ...scenario } } as never);
    render(<ToastProvider><VoiceTradingPanel /></ToastProvider>);
    await userEvent.click(screen.getByRole('button', { name: /speak command/i }));
    await screen.findByText('Confirm trade');
    await userEvent.click(screen.getByRole('button', { name: /^place order$/i }));
    await waitFor(() => expect(voice.speak.mock.calls.some(([message]) => scenario.want.test(message))).toBe(true));
  });
});
