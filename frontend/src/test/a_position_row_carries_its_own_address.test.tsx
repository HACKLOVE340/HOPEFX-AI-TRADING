/**
 * A row you can click is not a row you can address (WP-07, measured 2026-10-13).
 *
 * With two open positions, the dashboard rendered two rows that opened
 * `/positions/<id>` through a React handler and carried **zero** `a[href]`.
 * The page was operable, so nothing looked broken — but the destination could
 * not be opened in a new tab, copied as a link, reached by the browser's own
 * link navigation, or seen by any link inventory. `/portfolio` rendered the
 * same record with a real anchor, which is how the gap was found: the same
 * position, two surfaces, one of them silent.
 *
 * The second half of this file covers what the same measurement exposed: the
 * API shipped `opened_at: ""` for a live paper position (the broker's open time
 * lives in `timestamp` and the projection dropped it), and because
 * `fmtRelative` guarded only `null`, the detail page printed the string
 * "opened NaNd ago" while the dashboard printed "Invalid Date". A value that
 * was never measured must read as absent, never as a number or a date.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useStore } from '../store';
import { fmtRelative, fmtDateTime } from '../lib/utils';
import type { Position } from '../types/trading';
import Dashboard from '../pages/Dashboard';

// Typed as the app's own `Position`, so a field this fixture invents that the
// real payload never carries is a compile error rather than a passing test.
const position = (over: Partial<Position> = {}): Position => ({
  id: '4e012dc3-49ea-4f1e-9a4f-000000000001',
  symbol: 'XAUUSD',
  side: 'long',
  size: 0.1,
  entry_price: 3300.5684,
  current_price: 3300.5684,
  unrealized_pnl: 0,
  realized_pnl: 0,
  opened_at: '2026-10-13T01:49:32.027758+00:00',
  ...over,
});

const renderDashboard = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.setItem('token', 'test-token');
});
afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe('the dashboard position row', () => {
  it('exposes every position as a real link, not only a click handler', () => {
    useStore.setState({
      token: 't',
      isAuthenticated: true,
      user: { id: 'u', email: 'a@b.c', username: 'x', role: 'trader' } as never,
      positions: [
        position(),
        position({ id: 'fae7c60d-0000-4000-8000-000000000002', symbol: 'EURUSD', side: 'short' }),
      ],
    });

    const { container } = renderDashboard();

    const links = Array.from(container.querySelectorAll('a[href]')).filter((a) =>
      (a.getAttribute('href') || '').startsWith('/positions/'),
    );

    // Not "at least one": both rows carry the same record the page is showing.
    // A row that renders a position and cannot be addressed is the defect.
    expect(links).toHaveLength(2);
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/positions/4e012dc3-49ea-4f1e-9a4f-000000000001',
      '/positions/fae7c60d-0000-4000-8000-000000000002',
    ]);
    // Each link must say which record it leads to, since the row's own text is
    // partly in sibling cells that a screen reader reaches out of order.
    expect(links[0]?.getAttribute('aria-label')).toMatch(/XAUUSD/);
  });

  it('renders no date for a position whose open time was never measured', () => {
    useStore.setState({
      token: 't',
      isAuthenticated: true,
      user: { id: 'u', email: 'a@b.c', username: 'x', role: 'trader' } as never,
      positions: [position({ opened_at: '', symbol: 'EURUSD' })],
    });

    const { container } = renderDashboard();
    const text = container.textContent || '';

    // The two shapes the missing projection produced. Both are worse than a
    // dash because each one states a fact that is not true.
    expect(text).not.toMatch(/Invalid Date/);
    expect(text).not.toMatch(/NaN/);
  });
});

describe('the shared time formatters', () => {
  it('reads an empty timestamp as absent, not as NaNd ago', () => {
    expect(fmtRelative('')).toBe('—');
    expect(fmtRelative(null)).toBe('—');
    expect(fmtRelative(undefined)).toBe('—');
    // A garbage string is the same case: it was never measured.
    expect(fmtRelative('not-a-date')).toBe('—');
    expect(fmtRelative('')).not.toMatch(/NaN/);
  });

  it('still formats a real timestamp', () => {
    const oneHourAgo = new Date(Date.now() - 3600_000).toISOString();
    expect(fmtRelative(oneHourAgo)).toMatch(/1h ago/);
    expect(fmtDateTime(oneHourAgo)).not.toBe('—');
  });

  it('reads an empty timestamp as absent in the absolute formatter too', () => {
    expect(fmtDateTime('')).toBe('—');
    expect(fmtDateTime(null)).toBe('—');
    expect(fmtDateTime('nonsense')).toBe('—');
  });
});
