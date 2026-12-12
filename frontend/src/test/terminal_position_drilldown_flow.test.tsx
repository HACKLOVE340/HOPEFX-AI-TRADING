/** Approved first-slice proof: a terminal position row opens its real detail route. */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { useStore } from '../store';

const api = vi.hoisted(() => ({ positions: vi.fn() }));
vi.mock('../hooks/useApi', () => ({ tradingApi: api }));
vi.mock('../hooks/useWebSocket', () => ({ useWebSocket: vi.fn(() => ({ send: vi.fn() })) }));

import { PositionsTable } from '../pages/Dashboard';
import PositionDetail from '../pages/PositionDetail';

const TradeStateProbe = () => {
  const location = useLocation();
  return <output>{JSON.stringify(location.state)}</output>;
};

const openPosition = {
  id: 'P-FLOW-1',
  symbol: 'XAUUSD',
  side: 'long',
  size: 0.1,
  entry_price: 2650,
  current_price: 2655,
  unrealized_pnl: 50,
  realized_pnl: 0,
  opened_at: '2026-12-11T10:00:00Z',
  stop_loss: 2645,
  take_profit: 2665,
};

beforeEach(() => {
  api.positions.mockResolvedValue({ data: [] });
  useStore.setState({ positions: [openPosition] } as never);
});

describe('approved terminal position drill-down flow', () => {
  it('opens the selected account position detail from the terminal row', () => {
    render(
      <MemoryRouter initialEntries={['/terminal']}>
        <Routes>
          <Route path="/terminal" element={<PositionsTable />} />
          <Route path="/positions/:id" element={<PositionDetail />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('link', { name: 'Inspect position XAUUSD' }));

    expect(screen.getByRole('heading', { name: 'XAUUSD' })).toBeTruthy();
    expect(screen.getByText('P-FLOW-1 · size 0.10 · entry 2,650.00')).toBeTruthy();
    expect(screen.getAllByText('+$50.00').length).toBeGreaterThan(0);
    expect(api.positions).not.toHaveBeenCalled();
  });

  it('returns to the same terminal workspace after inspecting a position', () => {
    render(
      <MemoryRouter initialEntries={['/terminal']}>
        <Routes>
          <Route path="/terminal" element={<PositionsTable />} />
          <Route path="/positions/:id" element={<PositionDetail />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('link', { name: 'Inspect position XAUUSD' }));
    fireEvent.click(screen.getByRole('link', { name: /back to terminal/i }));

    expect(screen.getByRole('table')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Inspect position XAUUSD' })).toBeTruthy();
  });

  it.each([
    ['long', 'BUY'],
    ['short', 'SELL'],
  ])('prefills the ticket with the correct direction from a %s position', (side, direction) => {
    useStore.setState({ positions: [{ ...openPosition, side }] } as never);
    render(
      <MemoryRouter initialEntries={[`/positions/${openPosition.id}`]}>
        <Routes>
          <Route path="/positions/:id" element={<PositionDetail />} />
          <Route path="/trade" element={<TradeStateProbe />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /open ticket/i }));

    expect(screen.getByText(JSON.stringify({ signal: { symbol: 'XAUUSD', direction } }))).toBeTruthy();
  });

  it('opens the same detail route from the keyboard-operable row', () => {
    render(
      <MemoryRouter initialEntries={['/terminal']}>
        <Routes>
          <Route path="/terminal" element={<PositionsTable />} />
          <Route path="/positions/:id" element={<PositionDetail />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.keyDown(screen.getByRole('link', { name: /open the position/i }), { key: 'Enter' });

    expect(screen.getByRole('heading', { name: 'XAUUSD' })).toBeTruthy();
    expect(screen.getByText('P-FLOW-1 · size 0.10 · entry 2,650.00')).toBeTruthy();
  });
});
