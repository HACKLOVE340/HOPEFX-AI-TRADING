/**
 * A day with no uptime measurement is "No data" on the status page — never 100%.
 *
 * The backend now answers `/status/history` with `uptime_pct: null` for days
 * nobody recorded (it used to say 100.0), and `/status/json` can report a
 * component as `unknown`. The page used to reduce the history to a mean with a
 * fallback of 100, and `null.toFixed` would have crashed the bar chart.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const apiGet = vi.fn();

vi.mock('../hooks/useApi', async (orig) => {
  const real = await (orig() as Promise<Record<string, unknown>>);
  return { ...real, api: { ...(real.api as object), get: (...a: unknown[]) => apiGet(...a) } };
});

const day = (i: number, pct: number | null) => ({ date: `2026-10-${String(i + 1).padStart(2, '0')}`, uptime_pct: pct });

function answer(history: Array<{ date: string; uptime_pct: number | null }>, components: Record<string, unknown> = {}) {
  apiGet.mockImplementation((url: string) => {
    if (url === '/status/json') {
      return Promise.resolve({
        data: {
          status: 'degraded',
          uptime_seconds: 5,
          uptime_human: '0m',
          checked_at: '2026-11-22T00:00:00Z',
          components,
        },
      });
    }
    if (url === '/status/history') return Promise.resolve({ data: { history } });
    if (url === '/status/incidents') return Promise.resolve({ data: { incidents: [] } });
    // Anything else (including a stray argument-less call from the shell chrome) is
    // simply not under test; the page's own requests are all `allSettled`.
    return Promise.resolve({ data: {} });
  });
}

async function renderPage() {
  const StatusPage = (await import('../pages/StatusPage')).default;
  return render(
    <MemoryRouter>
      <StatusPage />
    </MemoryRouter>,
  );
}

beforeEach(() => apiGet.mockReset());
afterEach(() => cleanup());

describe('StatusPage uptime', () => {
  it('says "No data" when no day has a measurement, and does not render 100%', async () => {
    answer(Array.from({ length: 30 }, (_, i) => day(i, null)));
    await renderPage();
    await waitFor(() => expect(screen.getByText('No data')).toBeTruthy());
    expect(document.body.textContent).not.toContain('100.00%');
  });

  it('averages only the measured days', async () => {
    answer([day(0, null), day(1, 90), day(2, 80), day(3, null)]);
    await renderPage();
    await waitFor(() => expect(screen.getByText('85.00%')).toBeTruthy());
  });

  it('labels an unmeasured day as no data in the bar chart', async () => {
    answer([day(0, null), day(1, 99.5)]);
    const { container } = await renderPage();
    await waitFor(() => expect(container.querySelector('[title$="no data"]')).toBeTruthy());
    expect(container.querySelector('[title="2026-10-02: 99.5%"]')).toBeTruthy();
  });

  it('renders an unknown component as unknown, with its reason code', async () => {
    answer([], { kill_switch: { status: 'unknown', message: 'Kill switch state could not be read', reason: 'RuntimeError' } });
    await renderPage();
    await waitFor(() => expect(screen.getByText('Kill switch state could not be read')).toBeTruthy());
    expect(document.body.textContent).not.toContain('Kill switch inactive');
  });
});
