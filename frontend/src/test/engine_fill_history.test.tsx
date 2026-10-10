import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../hooks/useApi';
import { EngineFillHistory } from '../pages/superadmin/EngineFillHistory';
vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn() } }));
vi.mock('../hooks/usePolling', () => ({ usePolling: vi.fn() }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe('operator engine fill history', () => {
  it('shows persisted rows with explicit shared-account scope', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: { fills: [{ timestamp: '2026-10-05T00:00:00Z',
      symbol: 'XAUUSD', side: 'BUY', lots: '0.01', fill_price: '2301', pnl: '0',
      broker: 'paper', order_id: 'engine-fill-1' }] } } as never);
    render(<MemoryRouter><EngineFillHistory /></MemoryRouter>);
    await screen.findByText('engine-fill-1');
    expect(screen.getByText(/separate from your personal trading history/)).toBeInTheDocument();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });
  it('shows an empty history without invented trades', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: { fills: [] } } as never);
    render(<MemoryRouter><EngineFillHistory /></MemoryRouter>);
    await screen.findByText('No persisted engine fills.');
  });
  it('reports an unavailable log as an error', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('History unavailable'));
    render(<MemoryRouter><EngineFillHistory /></MemoryRouter>);
    await screen.findByText(/History unavailable|Could not load engine fills/);
    expect(screen.queryByText('No persisted engine fills.')).not.toBeInTheDocument();
  });
});
