/**
 * The landing page's track-record bar names its units and stops advertising "Live data".
 *
 * `/api/performance/public` used to publish the equity curve's interval count as
 * `total_trades`, so a 139-point curve with no closed trades read "138 trades /
 * 100% win rate", and a fresh account's flat baseline read "1 trade / 0%". The
 * payload now separates the two (`total_trades` from the closed-trade store,
 * `equity_samples` from the curve) and can answer `null` when the store could
 * not be read — which is not zero.
 *
 * These tests pin the reader side: the bar must show the two numbers under
 * their own names, render an em dash rather than a zero for a value it was not
 * given, and only claim live data when a measurement is behind it.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';

vi.mock('framer-motion', async () => {
  const ReactRuntime = await import('react');
  const motion: Record<string, React.FC<Record<string, unknown>>> = new Proxy({}, {
    get: (_t, tag: string) => {
      const Component = ReactRuntime.forwardRef(
        ({ children, ...props }: { children?: React.ReactNode } & Record<string, unknown>, ref: unknown) => {
          const { initial, animate, exit, variants, transition, whileHover, whileTap,
                  onHoverStart, onHoverEnd, custom, layout, layoutId, ...rest } = props;
          void initial; void animate; void exit; void variants; void transition;
          void whileHover; void whileTap; void onHoverStart; void onHoverEnd;
          void custom; void layout; void layoutId;
          return ReactRuntime.createElement(tag, { ...rest, ref }, children);
        },
      );
      Component.displayName = `motion.${tag}`;
      return Component;
    },
  });
  return {
    motion,
    AnimatePresence: ({ children }: { children: React.ReactNode }) => React.createElement(React.Fragment, null, children),
    useInView: () => true,
    useMotionValue: (v: number) => ({ set: vi.fn(), on: vi.fn(() => vi.fn()), get: () => v }),
    useSpring: (mv: unknown) => mv,
  };
});

const mockFetch = vi.fn();

/** Set by each test before render; the fetch stub reads it at call time. */
let statsBody: Record<string, unknown> = {};

function payload(body: Record<string, unknown>) {
  return { ok: true, json: () => Promise.resolve(body) };
}

beforeEach(() => {
  vi.stubGlobal('fetch', mockFetch);
  mockFetch.mockReset();
  mockFetch.mockImplementation((url: string | URL) => {
    const u = typeof url === 'string' ? url : url.toString();
    if (u.includes('/performance/public')) return Promise.resolve(payload(statsBody));
    if (u.includes('/pricing/plans')) return Promise.resolve(payload({ plans: [] }));
    return Promise.resolve(payload({}));
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  statsBody = {};
});

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

async function renderLanding() {
  const LandingPage = (await import('../pages/LandingPage')).default;
  await act(async () => {
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="*" element={<LandingPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

/** The label span and its value span share a parent. */
function statRow(label: string): string {
  const el = screen.getByText(label);
  return el.parentElement?.textContent ?? '';
}

describe('the public track-record bar', () => {
  it('distinguishes closed trades from equity samples', async () => {
    statsBody = {
      total_trades: 3, equity_samples: 39, win_rate: 66.7,
      avg_return_pct: 1.25, max_drawdown_pct: 2.5, sharpe: null,
      start_date: '2026-09-01', note: '3 closed trades on record.',
    };
    await renderLanding();

    await waitFor(() => expect(screen.getByText('Closed trades')).toBeInTheDocument());
    expect(statRow('Closed trades')).toContain('3');
    expect(statRow('Equity samples')).toContain('39');
  });

  it('renders an em dash for a count the store could not provide', async () => {
    statsBody = {
      total_trades: null, equity_samples: 138, win_rate: null,
      avg_return_pct: null, max_drawdown_pct: null, sharpe: null,
      start_date: '—', note: 'The closed-trade store could not be read, so the record is not measured.',
    };
    await renderLanding();

    await waitFor(() => expect(screen.getByText('Closed trades')).toBeInTheDocument());
    const row = statRow('Closed trades');
    expect(row).toContain('—');
    expect(row).not.toContain('0');
    // The sample count is still published — it is just no longer called a trade count.
    expect(statRow('Equity samples')).toContain('138');
  });

  it('does not claim live data without a measured sample', async () => {
    statsBody = {
      total_trades: 0, equity_samples: 0, win_rate: null,
      avg_return_pct: null, max_drawdown_pct: null, sharpe: null,
      start_date: '—', note: 'Engine not running.',
    };
    await renderLanding();

    await waitFor(() => expect(screen.getByText('Closed trades')).toBeInTheDocument());
    expect(screen.queryByText('Live data')).toBeNull();
    expect(screen.getByText('Awaiting first sample')).toBeInTheDocument();
  });

  it('claims live data only when the curve contributed samples', async () => {
    statsBody = {
      total_trades: 0, equity_samples: 1, win_rate: null,
      avg_return_pct: 0, max_drawdown_pct: 0, sharpe: null,
      start_date: '2026-10-12', note: 'No closed trades on record.',
    };
    await renderLanding();

    await waitFor(() => expect(screen.getByText('Closed trades')).toBeInTheDocument());
    expect(screen.getByText('Live data')).toBeInTheDocument();
    expect(screen.queryByText('Awaiting first sample')).toBeNull();
  });

  it('a payload with no equity_samples field is not live data', async () => {
    // Older/partial payload: fail closed rather than assume freshness.
    statsBody = { total_trades: 5, win_rate: 50, note: 'x' };
    await renderLanding();

    await waitFor(() => expect(screen.getByText('Closed trades')).toBeInTheDocument());
    expect(statRow('Equity samples')).toContain('—');
    expect(screen.queryByText('Live data')).toBeNull();
  });
});
