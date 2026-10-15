/**
 * The positions panel must expose the paper broker's partial-close route.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

const partialClosePosition = vi.fn().mockResolvedValue({ data: { status: 'ok' } });
const positions = vi.fn().mockResolvedValue({ data: [{
  id: 'p1', symbol: 'XAUUSD', side: 'BUY', size: 1, quantity: 1,
  entry_price: 2000, current_price: 2100, unrealized_pnl: 100,
  realized_pnl: 0, opened_at: '2026-10-06T00:00:00Z',
}] });

vi.mock('../hooks/useApi', () => ({
  tradingApi: {
    partialClosePosition: (...args: unknown[]) => partialClosePosition(...args),
    positions: (...args: unknown[]) => positions(...args),
    closePosition: vi.fn(),
    closeAllPositions: vi.fn(),
  },
}));

vi.mock('@tanstack/react-query', () => ({
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));

import { useStore } from '../store';
import { PositionsTable } from '../components/panels/PositionsTable';

describe('PositionsTable partial close', () => {
  beforeEach(() => {
    partialClosePosition.mockClear();
    positions.mockClear();
    useStore.setState({
      positions: [{
        // `Position.side` is the normalised vocabulary ('long' | 'short'); the
        // broker spellings ('BUY', 'buy') are what the API sends and are covered,
        // with the casts the store type forces on them, by
        // position_side_signs.test.tsx. This test is about partial close.
        // `Position` has `size` and no `quantity`; the panel derives the half-size
        // it closes from `size` (PositionsTable:254), which is what the 0.5 below is.
        id: 'p1', symbol: 'XAUUSD', side: 'long', size: 1,
        entry_price: 2000, current_price: 2100, unrealized_pnl: 100,
        realized_pnl: 0, opened_at: '2026-10-06T00:00:00Z',
      }],
      account: { balance: 10000 } as never,
      wsStatus: 'connected',
    });
  });

  it('sends half the current size then refreshes the authoritative position', async () => {
    // Inspect is a router <Link> — the panel needs router context.
    render(<MemoryRouter><PositionsTable /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'Close 50%' }));

    await waitFor(() => expect(partialClosePosition).toHaveBeenCalledWith('p1', 0.5));
    await waitFor(() => expect(positions).toHaveBeenCalled());
  });
});
