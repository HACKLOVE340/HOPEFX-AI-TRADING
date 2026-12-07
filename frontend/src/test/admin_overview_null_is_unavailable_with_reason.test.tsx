/**
 * `/admin/overview` sends `null` plus `unmeasured_reasons[field]` for every
 * figure it did not measure (pull request 428). Two KPI sub-labels interpolated the
 * value, so the page printed "null active (24h)" and "null open positions";
 * the main values fell back to "—" without saying why.
 *
 * Now: a null sub-label reads "Unavailable — <reason>", and a "—" main value
 * carries the reason as its title.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const get = vi.fn();
vi.mock('../hooks/useApi', async (orig) => {
  const real = await orig<typeof import('../hooks/useApi')>();
  return { ...real, api: { ...real.api, get: (...a: unknown[]) => get(...a), post: vi.fn() } };
});

import AdminPanel from '../pages/AdminPanel';

const reasons = {
  total_users: 'user table not readable (OperationalError)',
  active_users_24h: 'user table not readable (OperationalError)',
  total_trades_today: 'the shared trading engine is not running',
  open_positions: 'the shared trading engine is not running',
  revenue_today_usd: 'revenue analytics not readable (RuntimeError)',
  revenue_mtd_usd: 'revenue analytics not readable (RuntimeError)',
  active_subscriptions: 'subscription manager not readable (RuntimeError)',
  ml_model_accuracy: 'the signal filter reports no evaluated accuracy',
  flagged_accounts: 'no account-flagging source exists',
  pending_withdrawals: 'no withdrawal queue is read',
  ws_connections: 'websocket connections are not counted',
  platform_uptime_pct: 'no availability probe exists',
};
const overview = {
  total_users: null, active_users_24h: null, total_trades_today: null, open_positions: null,
  revenue_today_usd: null, revenue_mtd_usd: null, platform_uptime_pct: null, active_subscriptions: null,
  pending_withdrawals: null, flagged_accounts: null, ml_model_accuracy: null, ws_connections: null,
  unmeasured: Object.keys(reasons).sort(),
  unmeasured_reasons: reasons,
};

beforeEach(() => {
  get.mockReset();
  get.mockImplementation(async (url: string) => {
    if (url.startsWith('/admin/overview')) return { data: overview };
    if (url.startsWith('/admin/audit-log')) return { data: { events: [] } };
    if (url.startsWith('/admin/alerts')) return { data: { alerts: [] } };
    return { data: {} };
  });
});
afterEach(cleanup);

describe('an unmeasured admin KPI says Unavailable and why', () => {
  it('never prints "null" in a KPI', async () => {
    render(<MemoryRouter><AdminPanel /></MemoryRouter>);
    await screen.findByText('Total Users');
    expect(document.body.textContent).not.toMatch(/\bnull\b/);
  });

  it('the sub-labels say Unavailable with the server reason', async () => {
    render(<MemoryRouter><AdminPanel /></MemoryRouter>);
    await screen.findByText('Total Users');
    expect(screen.getByText(/Unavailable — user table not readable/)).toBeTruthy();
    expect(screen.getAllByText(/Unavailable — the shared trading engine is not running/).length).toBeGreaterThan(0);
  });

  it('a "—" main value carries its reason as a title', async () => {
    render(<MemoryRouter><AdminPanel /></MemoryRouter>);
    await screen.findByText('Total Users');
    expect(document.querySelector('[title="the shared trading engine is not running"]')).toBeTruthy();
    expect(document.querySelector('[title="revenue analytics not readable (RuntimeError)"]')).toBeTruthy();
    expect(document.querySelector('[title="no availability probe exists"]')).toBeTruthy();
  });
});
