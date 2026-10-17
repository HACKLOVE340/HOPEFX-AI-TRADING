/** F-41 / F-143: operate the actual position list without changing what a close means. */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { Position } from '../types';

const api = vi.hoisted(() => ({
  closePosition: vi.fn(), closeAllPositions: vi.fn(), partialClosePosition: vi.fn(), positions: vi.fn(),
}));
vi.mock('../hooks/useApi', () => ({ tradingApi: api }));

import { PositionsTable } from '../components/panels/PositionsTable';
import { useStore } from '../store';

const position = (id: string, symbol: string, pnl: number | undefined, over: Partial<Position> = {}): Position => ({
  id, symbol, side: 'long', size: 0.5, entry_price: 2000, current_price: 2001,
  unrealized_pnl: pnl, realized_pnl: 0, opened_at: '2026-10-15T00:00:00Z', ...over,
} as Position);
const book = () => [
  position('gold', 'XAUUSD', 10, { stop_loss: 1990 }),
  position('euro', 'EURUSD', -50, { side: 'sell' as never }),
  position('unknown', 'GBPUSD', undefined),
];
const mount = (props: React.ComponentProps<typeof PositionsTable> = {}) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
    <MemoryRouter><PositionsTable {...props} /></MemoryRouter>
  </QueryClientProvider>,
);
const ids = () => screen.getAllByRole('link', { name: /^inspect position/i }).map((a) => a.getAttribute('href')?.split('/').pop());
const choose = (label: string, value: string) => fireEvent.change(screen.getByRole('combobox', { name: label }), { target: { value } });
const reviewClose = () => fireEvent.click(screen.getByRole('button', { name: /^close (?:displayed|all)/i }));
const confirm = () => fireEvent.click(screen.getByRole('button', { name: /^confirm$/i }));

beforeEach(() => {
  vi.resetAllMocks();
  api.closePosition.mockResolvedValue({ data: { status: 'success' } });
  api.closeAllPositions.mockResolvedValue({ data: {} });
  // `selectFeedLive` also requires a live quote: missing price data is unknown, not healthy
  // (S10-01). The fixture must satisfy the same contract the product documents, or the table
  // correctly renders "can't confirm positions" and every flow below is untestable.
  useStore.setState({
    positions: book(),
    account: { balance: 100_000, equity: 100_000 },
    wsStatus: 'connected',
    feedStale: false,
    lastDataAt: Date.now(),
    prices: { 'XAU/USD': { symbol: 'XAU/USD', bid: 2000, ask: 2000.5, mid: 2000.25, spread: 0.5, timestamp: Date.now(), change_pct: 0 } },
  } as never);
});

describe('the trade blotter is operable in place', () => {
  it('sorts P&L both ways, with unmeasured rows last in either direction', () => {
    mount();
    expect(ids()).toEqual(['euro', 'gold', 'unknown']);
    expect(screen.getByRole('columnheader', { name: 'P&L' })).toHaveAttribute('aria-sort', 'ascending');
    fireEvent.click(screen.getByRole('button', { name: 'P&L' }));
    expect(ids()).toEqual(['gold', 'euro', 'unknown']);
    expect(screen.getByRole('columnheader', { name: 'P&L' })).toHaveAttribute('aria-sort', 'descending');
    expect(useStore.getState().positions.map((p) => p.id)).toEqual(['gold', 'euro', 'unknown']);
  });

  it('provides a named sort button on every data column, never on Actions', () => {
    mount();
    for (const label of ['Symbol', 'Side', 'Size', 'Entry', 'Current', 'SL', 'TP', 'P&L', 'Opened']) {
      expect(screen.getByRole('button', { name: label })).toBeEnabled();
    }
    expect(screen.queryByRole('button', { name: 'Actions' })).toBeNull();
  });

  it('filters losing positions and reports the denominator', () => {
    mount(); choose('Position state', 'losing');
    expect(ids()).toEqual(['euro']);
    expect(screen.getByRole('status')).toHaveTextContent('1 of 3');
  });

  it('normalises the broker side vocabulary rather than hiding sell positions', () => {
    mount(); choose('Position side', 'short');
    expect(ids()).toEqual(['euro']);
  });

  it('searches instrument spelling and preserves the symbol prop scope', () => {
    mount({ symbol: 'XAU/USD' });
    fireEvent.change(screen.getByRole('searchbox', { name: /filter instrument/i }), { target: { value: 'XAU/USD' } });
    expect(ids()).toEqual(['gold']);
    fireEvent.change(screen.getByRole('searchbox', { name: /filter instrument/i }), { target: { value: 'EUR/USD' } });
    expect(screen.queryByRole('link', { name: /inspect position/i })).toBeNull();
    expect(screen.getByText(/no matching positions/i)).toBeInTheDocument();
  });

  it('treats zero filter results as a view, not as a flat account, and clears in place', () => {
    mount(); choose('Position state', 'flat');
    expect(screen.getByText(/no matching positions/i)).toBeInTheDocument();
    expect(screen.queryByText(/^no open positions$/i)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /clear filters/i }));
    expect(ids()).toHaveLength(3);
  });

  it('lets a trader find the positions with no reported stop', () => {
    mount(); choose('Position state', 'no-stop');
    expect(ids()).toEqual(['euro', 'unknown']);
  });

  it('labels a partial P&L sum instead of silently contributing zero for the missing mark', () => {
    mount();
    expect(screen.getByText(/partial.*2 of 3|2 of 3.*partial/i)).toBeInTheDocument();
    choose('Position state', 'unmeasured');
    expect(ids()).toEqual(['unknown']);
    expect(screen.getByTestId('visible-positions-pnl')).toHaveTextContent('—');
    expect(screen.getByTestId('visible-positions-pnl')).not.toHaveTextContent('$0.00');
  });

  it('offers working exits from a confirmed empty book', () => {
    useStore.setState({ positions: [] }); mount();
    expect(screen.getByText(/^no open positions$/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /trade journal/i })).toHaveAttribute('href', '/journal');
  });

  it('preserves the distinction between unknown and empty and offers a status route', () => {
    useStore.setState({ positions: [], feedStale: true }); mount();
    expect(screen.getByText(/can't confirm positions/i)).toBeInTheDocument();
    expect(screen.queryByText(/^no open positions$/i)).toBeNull();
    expect(screen.getByRole('link', { name: /system status/i })).toHaveAttribute('href', '/system-status');
  });

  it('keeps last-received rows visible when the feed becomes stale', () => {
    useStore.setState({ feedStale: true }); mount();
    expect(ids()).toHaveLength(3);
    expect(screen.getByRole('alert')).toHaveTextContent(/last received|not up to date/i);
  });
});

describe('a filtered view cannot broaden a destructive action — F-143', () => {
  it('never invokes the account-wide close endpoint from a symbol-scoped table', async () => {
    // This reproduces the old handler, not just the absence of a new control:
    // the old Close All button and the replacement Close displayed both match.
    mount({ symbol: 'XAU/USD' }); reviewClose(); confirm();
    await waitFor(() => expect(api.closePosition.mock.calls.length + api.closeAllPositions.mock.calls.length).toBeGreaterThan(0));
    expect(api.closeAllPositions).not.toHaveBeenCalled();
    expect(api.closePosition).toHaveBeenCalledWith('gold');
  });

  it('closes exactly the symbol-scoped positions it described, never the whole account', async () => {
    mount({ symbol: 'XAU/USD' }); reviewClose();
    const review = screen.getByRole('group', { name: /confirm closing displayed positions/i });
    expect(review).toHaveTextContent(/1 open position.*XAUUSD/i);
    expect(review).not.toHaveTextContent('EURUSD');
    confirm();
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledWith('gold'));
    expect(api.closePosition).toHaveBeenCalledTimes(1);
    expect(api.closeAllPositions).not.toHaveBeenCalled();
    await waitFor(() => expect(useStore.getState().positions.map((p) => p.id)).toEqual(['euro', 'unknown']));
  });

  it('honours the state filter in the reviewed close snapshot', async () => {
    mount(); choose('Position state', 'losing'); reviewClose(); confirm();
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledWith('euro'));
    expect(api.closePosition).toHaveBeenCalledTimes(1);
    expect(api.closeAllPositions).not.toHaveBeenCalled();
  });

  it('does nothing on cancellation', () => {
    mount(); reviewClose(); fireEvent.click(screen.getByRole('button', { name: /^cancel$/i }));
    expect(api.closePosition).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: /^confirm$/i })).toBeNull();
  });

  it('cancels a review when the filter changes', () => {
    mount(); reviewClose(); choose('Position state', 'losing');
    expect(screen.queryByRole('button', { name: /^confirm$/i })).toBeNull();
    expect(api.closePosition).not.toHaveBeenCalled();
  });

  it('refuses a reviewed batch if a position changed size before confirmation', async () => {
    mount({ symbol: 'XAU/USD' }); reviewClose();
    act(() => useStore.setState({ positions: book().map((p) => p.id === 'gold' ? { ...p, size: 1 } : p) }));
    confirm();
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/positions changed/i));
    expect(api.closePosition).not.toHaveBeenCalled();
  });

  it('refuses a batch if the feed becomes stale during the review', async () => {
    mount(); reviewClose(); act(() => useStore.setState({ feedStale: true })); confirm();
    await waitFor(() => expect(screen.getAllByRole('alert').some((a) => /cannot confirm|can't confirm|not up to date/i.test(a.textContent ?? ''))).toBe(true));
    expect(api.closePosition).not.toHaveBeenCalled();
  });

  it('does not add a new position to a batch already reviewed', async () => {
    useStore.setState({ positions: [book()[0] as Position] }); mount(); reviewClose();
    act(() => useStore.setState({ positions: [book()[0] as Position, position('new', 'BTCUSD', 5)] }));
    confirm();
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledWith('gold'));
    expect(api.closePosition).toHaveBeenCalledTimes(1);
    expect(useStore.getState().positions.map((p) => p.id)).toEqual(['new']);
  });

  it('stops before the next send if the feed goes stale during a batch', async () => {
    api.closePosition.mockImplementationOnce(async () => {
      useStore.setState({ feedStale: true });
      return { data: { status: 'success' } };
    });
    mount(); reviewClose(); confirm();
    await waitFor(() => expect(screen.getAllByRole('alert').some((a) => /1 of 3/.test(a.textContent ?? ''))).toBe(true));
    expect(api.closePosition).toHaveBeenCalledTimes(1);
    expect(useStore.getState().positions).toHaveLength(2);
  });

  it('stops before a later position whose size changes while the first close is in flight', async () => {
    api.closePosition.mockImplementationOnce(async () => {
      useStore.setState({ positions: book().map((p) => p.id === 'gold' ? { ...p, size: 2 } : p) });
      return { data: { status: 'success' } };
    });
    mount(); reviewClose(); confirm();
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/1 of 3/));
    expect(api.closePosition).toHaveBeenCalledTimes(1);
    expect(useStore.getState().positions).toHaveLength(2);
  });

  it('does not clear the book when a partial-close recovery read has no positions list', async () => {
    api.partialClosePosition.mockResolvedValue({ data: { status: 'success' } });
    api.positions.mockResolvedValue({ data: { error: 'unavailable' } });
    mount();
    const row = screen.getByRole('link', { name: /^inspect position XAUUSD/i }).closest('tr');
    expect(row).not.toBeNull();
    if (!row) throw new Error('missing position row');
    fireEvent.click(within(row).getByRole('button', { name: 'Close 50%' }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
    expect(useStore.getState().positions).toHaveLength(3);
    expect(screen.queryByText(/^no open positions$/i)).toBeNull();
  });

  it('keeps failed and unattempted rows after a partial batch outcome, with no auto-retry', async () => {
    api.closePosition.mockResolvedValueOnce({ data: { status: 'success' } }).mockRejectedValueOnce(new Error('timeout'));
    mount(); reviewClose(); confirm();
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/1 of 3/i));
    expect(api.closePosition).toHaveBeenCalledTimes(2);
    expect(api.closeAllPositions).not.toHaveBeenCalled();
    expect(useStore.getState().positions).toHaveLength(2);
  });
});
