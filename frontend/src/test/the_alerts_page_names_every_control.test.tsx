/**
 * Every control on /alerts says what it is and what it does.
 *
 * Two of the three row controls were icon-only buttons whose entire name was a
 * `title` attribute, with the icon itself `aria-hidden`. A screen reader
 * announced "button" twice per alert row, and the drill-down census could not
 * tell a pause from a delete — it recorded "no visible result" and moved on.
 * The launcher defect (F-276) is the same shape in the same programme: a control
 * that exists on screen and cannot be operated or named.
 *
 * This file also pins the two destinations the row offers: `Inspect` opens the
 * alert's own route and `Trade` opens `/trade` — both name their place, so the
 * census reads them as declared rather than as silent departures.
 */
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const getMock = vi.fn();
const postMock = vi.fn();

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: vi.fn(() => ({ send: vi.fn(), lastMessage: null })),
}));

vi.mock('../hooks/useApi', () => ({
  api: {
    defaults: { baseURL: '/api', timeout: 15000, headers: { 'Content-Type': 'application/json' } },
    interceptors: { request: { handlers: [{}], use: vi.fn() }, response: { handlers: [{}], use: vi.fn() } },
    get: (...args: unknown[]) => getMock(...args),
    post: (...args: unknown[]) => postMock(...args),
    put: vi.fn().mockResolvedValue({ data: {} }),
    patch: vi.fn().mockResolvedValue({ data: {} }),
    delete: vi.fn().mockResolvedValue({ data: {} }),
  },
  getCsrfToken: vi.fn().mockResolvedValue('test-csrf-token'),
  prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
  resetCsrfCache: vi.fn(),
}));

const ALERT = {
  id: 'a1',
  name: 'Gold breakout',
  symbol: 'XAUUSD',
  status: 'active',
  trigger_count: 2,
  conditions: [{ type: 'price_above', threshold: 2450 }],
  notification_channels: ['discord'],
};

function wrap(element: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/alerts']}>
        <Routes>
          <Route path="/alerts" element={element} />
          <Route path="/alerts/:id" element={<div>Alert detail</div>} />
          <Route path="/trade" element={<div>Trade page</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  getMock.mockReset();
  postMock.mockReset();
  postMock.mockResolvedValue({ data: {} });
  getMock.mockResolvedValue({ data: [ALERT] });
});

afterEach(cleanup);

describe('every control on the alerts page is named', () => {
  it('names the pause and delete controls with the alert they act on', async () => {
    const PriceAlerts = (await import('../pages/PriceAlerts')).default;
    wrap(<PriceAlerts />);

    const pause = await screen.findByRole('button', { name: /pause gold breakout/i });
    expect(pause).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /delete gold breakout/i })).toBeInTheDocument();
    // No button in the row is unnamed: every one has an accessible name.
    for (const button of screen.getAllByRole('button')) {
      expect((button.getAttribute('aria-label') ?? button.textContent ?? '').trim()).not.toBe('');
    }
  });

  it('pauses through the endpoint and re-reads the list', async () => {
    const PriceAlerts = (await import('../pages/PriceAlerts')).default;
    wrap(<PriceAlerts />);

    fireEvent.click(await screen.findByRole('button', { name: /pause gold breakout/i }));
    await waitFor(() => {
      expect(postMock).toHaveBeenCalledWith('/alerts/a1/pause');
    });
    const reads = getMock.mock.calls.filter(([url]) => String(url).includes('/alerts'));
    expect(reads.length).toBeGreaterThanOrEqual(2);
  });

  it('opens the alert it names, and the trade page it names', async () => {
    const PriceAlerts = (await import('../pages/PriceAlerts')).default;
    wrap(<PriceAlerts />);

    fireEvent.click(await screen.findByRole('link', { name: /inspect alert gold breakout/i }));
    await waitFor(() => expect(screen.getByText('Alert detail')).toBeInTheDocument());

    cleanup();
    getMock.mockResolvedValue({ data: [ALERT] });
    wrap(<PriceAlerts />);
    fireEvent.click(await screen.findByRole('button', { name: /trade gold breakout/i }));
    await waitFor(() => expect(screen.getByText('Trade page')).toBeInTheDocument());
  });
});
