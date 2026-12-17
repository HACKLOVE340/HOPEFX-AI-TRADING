import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../hooks/useApi';
import { UnknownFillReconciliation } from '../pages/superadmin/UnknownFillReconciliation';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn() } }));
vi.mock('../hooks/usePolling', () => ({ usePolling: vi.fn() }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const fill = {
  position_id: 'fill-unknown-1', symbol: 'XAUUSD', side: 'BUY', quantity: '0.1',
  commission: null, opened_at: '2026-12-11T00:00:00Z',
};

describe('superadmin unknown-fill reconciliation', () => {
  it('shows a failed read as an error, never as an empty list', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('recovery store unavailable'));
    render(<UnknownFillReconciliation />);
    await screen.findByText(/recovery store unavailable/i);
    expect(screen.queryByText('No unresolved unknown-price fills.')).not.toBeInTheDocument();
  });

  it('lists the blocked fill and submits only the server-audited fields', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: {
      measured: true, positions: [fill], blocked_symbols: ['XAUUSD'], band_pct: '5',
    } } as never);
    vi.mocked(api.post).mockResolvedValue({ data: { symbol_blocked: false } } as never);
    render(<UnknownFillReconciliation />);
    await screen.findByText('fill-unknown-1');
    fireEvent.click(screen.getByRole('button', { name: 'Reconcile fill fill-unknown-1' }));
    fireEvent.change(screen.getByLabelText('Confirmed broker fill price'), { target: { value: '2301.25' } });
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Confirmed against venue fill report.' } });
    fireEvent.change(screen.getByLabelText('Evidence source'), { target: { value: 'venue_fill_report' } });
    fireEvent.click(screen.getByRole('button', { name: 'Submit reconciliation' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledOnce());
    const submitted = vi.mocked(api.post).mock.calls[0]?.[1];
    expect(submitted).toEqual({
      position_id: 'fill-unknown-1',
      confirmed_price: '2301.25',
      source: 'venue_fill_report',
      reason: 'Confirmed against venue fill report.',
    });
    expect(submitted).not.toHaveProperty('actor');
    expect(await screen.findByText(/no longer blocked/i)).toBeInTheDocument();
  });
});
