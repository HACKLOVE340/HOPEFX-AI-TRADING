/**
 * `/trading/regime` now answers `regime: null, confidence: null, …,
 * data_source: "unavailable", reason: "…"` when it has no current spot bars
 * (it used to fetch COMEX futures, or fall back to made-up defaults).
 *
 * Two consumers assumed every field was present. With nulls the Trading
 * page's regime panel printed "0%" confidence and a full-width bar, and the AI
 * chart dashboard's strip printed "0%" — an unmeasured confidence shown as a
 * measured zero. Both must say Unavailable and show the server's reason.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const UNAVAILABLE = {
  regime: null,
  current_regime: null,
  confidence: null,
  volatility: null,
  trend: null,
  data_source: 'unavailable',
  bars_analyzed: 0,
  as_of: null,
  reason: 'No spot bars for XAUUSD: no feed configured',
};

vi.mock('../store', async () => {
  const actual = await vi.importActual<Record<string, unknown>>('../store');
  const state = { isAuthenticated: true, wsStatus: 'connected', feedLive: true };
  return {
    ...actual,
    useStore: (sel: (s: typeof state) => unknown) => sel(state),
    useHasHydrated: () => true,
    selectIsAuth: (s: typeof state) => s.isAuthenticated,
    selectWsStatus: (s: typeof state) => s.wsStatus,
    selectFeedLive: (s: typeof state) => s.feedLive,
  };
});

vi.mock('../hooks/useApi', async () => {
  const actual = await vi.importActual<Record<string, unknown>>('../hooks/useApi');
  return {
    ...actual,
    tradingApi: {
      ...(actual.tradingApi as object),
      regime: vi.fn(async () => ({ data: UNAVAILABLE })),
      brainState: vi.fn(async () => ({ data: null })),
    },
  };
});

const wrap = (ui: React.ReactElement) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
};

describe('an unmeasured regime is shown as Unavailable, never 0%', () => {
  it('Trading regime panel', async () => {
    const { MarketRegimePanel } = await import('../pages/Trading');
    const { container } = wrap(<MarketRegimePanel symbol="XAUUSD" />);
    await waitFor(() => expect(screen.getByText(/unavailable/i)).toBeTruthy());
    expect(container.textContent ?? '').toContain('no feed configured');
    expect(container.textContent ?? '').not.toMatch(/\b0%/);
  });

  it('AI chart dashboard regime strip', async () => {
    const { RegimeStrip } = await import('../pages/AIChartDashboard');
    const { container } = wrap(<RegimeStrip />);
    await waitFor(() => expect(screen.getByText(/unavailable/i)).toBeTruthy());
    expect(container.textContent ?? '').toContain('no feed configured');
    expect(container.textContent ?? '').not.toMatch(/\b0%/);
  });
});
