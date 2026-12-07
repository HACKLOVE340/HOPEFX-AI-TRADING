/**
 * A-01 — /admin "Recent audit events" showed "Invalid Date" and raw JSON, and
 * "ML ACCURACY 0.0%" read as a measurement.
 *
 * `api/admin.py::_normalise_audit_row` sends `{id, timestamp, event_type,
 * user_id, detail, ip_address}` where `detail` is a JSON string. The page read
 * `created_at` (absent: `new Date(undefined)` does not throw, it prints
 * "Invalid Date") and `event_id` (absent: every row keyed `undefined`), and
 * printed `detail` verbatim.
 *
 * `/admin/overview` defaults `ml_model_accuracy` to 0.0 and keeps it when no
 * evaluation exists, and lists `flagged_accounts` in `unmeasured` while the
 * tile said "No flagged accounts".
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

const overview = {
  total_users: 3, active_users_24h: 1, total_trades_today: 0, open_positions: 0,
  revenue_today_usd: 0, revenue_mtd_usd: 0, platform_uptime_pct: null, active_subscriptions: 0,
  pending_withdrawals: 0, flagged_accounts: 0, ml_model_accuracy: 0, ws_connections: 0,
  unmeasured: ['pending_withdrawals', 'flagged_accounts', 'ws_connections'],
};
const events = [{
  id: 'e1', timestamp: '2026-12-07T09:15:00+00:00', event_type: 'superadmin.trading.engine.fills.read',
  user_id: 'u1', detail: '{"count": 0, "limit": 100}', ip_address: '127.0.0.1',
}];

beforeEach(() => {
  get.mockReset();
  get.mockImplementation(async (url: string) => {
    if (url.startsWith('/admin/overview')) return { data: overview };
    if (url.startsWith('/admin/audit-log')) return { data: { events } };
    if (url.startsWith('/admin/alerts')) return { data: { alerts: [] } };
    return { data: {} };
  });
});
afterEach(cleanup);

const renderPage = () => render(<MemoryRouter><AdminPanel /></MemoryRouter>);

describe('A-01: the admin panel reads what the server sends', () => {
  it('formats the audit timestamp instead of printing Invalid Date', async () => {
    renderPage();
    await screen.findByText('superadmin.trading.engine.fills.read');
    expect(document.body.textContent).not.toMatch(/Invalid Date/);
    expect(screen.getByText(/Dec 7/)).toBeTruthy();
  });

  it('summarises the JSON detail instead of printing it raw', async () => {
    renderPage();
    await screen.findByText('superadmin.trading.engine.fills.read');
    expect(document.body.textContent).not.toContain('{"count"');
    expect(screen.getByText('count: 0 · limit: 100')).toBeTruthy();
  });

  it('does not show an unmeasured ML accuracy or flag count as a measurement', async () => {
    renderPage();
    await screen.findByText('superadmin.trading.engine.fills.read');
    expect(screen.queryByText('0.0%')).toBeNull();
    expect(screen.queryByText('No flagged accounts')).toBeNull();
    expect(screen.getByText(/no evaluation recorded/i)).toBeTruthy();
  });
});
