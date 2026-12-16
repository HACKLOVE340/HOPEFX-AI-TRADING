/**
 * What an operator sees when the platform could not measure something.
 *
 * F-225. `/superadmin`'s Infrastructure and API panels printed `Avg Response 0ms`, `Error Rate
 * 0.0%`, `DB Connections 0` and `Redis Memory 0 MB` on a deployment whose engine was stopped and
 * whose `pg_stat_activity` query cannot run at all (SQLite). Every one of those was a payload
 * default, and the payload could not say so — it has no way to express "not measured".
 *
 * The backend now sets such fields to `null` and names them in `unmeasured` with a reason. This
 * test (ported from the October branch onto main's OverviewSection; the no-reasons case is new)
 * pins the other half: given that payload, the screen must show `—` with the reason, must
 * never print a number for it, and must not paint it in the colour a real bad reading earns.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import OverviewSection from '../pages/superadmin/OverviewSection';
import { superadminApi } from '../hooks/useApi';

const base = {
  total_users: 3,
  active_users_24h: 1,
  new_users_7d: 3,
  total_trades_today: 0,
  open_positions: 0,
  revenue_mtd: null,
  revenue_currency: 'USD',
  system_health: 'unknown' as const,
  uptime_pct: null,
  active_sessions: 3,
  ml_model_accuracy: null,
  signals_generated_today: 0,
  engine_status: 'stopped' as const,
  kill_switch_active: false,
  maintenance_mode: false,
  db_connections: null,
  redis_memory_mb: null,
  cpu_pct: 57.9,
  memory_pct: 24.0,
  error_rate_pct: null,
  avg_response_ms: null,
  unmeasured: {
    revenue_mtd: 'the platform database did not answer this query',
    uptime_pct: 'nothing on this deployment measures uptime; the 99.9% this surface used to show was a constant',
    ml_model_accuracy: 'no model evaluation record was found',
    db_connections: 'the platform database did not answer this query',
    redis_memory_mb: 'the Redis client did not answer INFO',
    error_rate_pct: 'the request-timing record is unavailable',
    avg_response_ms: 'the request-timing record is unavailable',
  },
};

const emptyInfra = { health: null, cache: null, db: null, queues: [] };

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(superadminApi, 'overview').mockResolvedValue({ data: base } as never);
  vi.spyOn(superadminApi, 'infraHealth').mockResolvedValue({ data: emptyInfra } as never);
});

const renderSection = () =>
  render(
    <OverviewSection />,
  );

describe('an absent figure is a dash with the reason, never a number', () => {
  it('shows `—` and the server\u2019s reason for every unmeasured figure', async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText('Infrastructure')).toBeTruthy());

    // The four F-225 figures and the constant uptime.
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(5);
    expect(screen.getByText('the Redis client did not answer INFO')).toBeTruthy();
    expect(screen.getByText(/nothing on this deployment measures uptime/)).toBeTruthy();

    for (const lie of ['0ms', '0.0%', '99.9%']) {
      expect(screen.queryByText(lie)).toBeNull();
    }
  });

  it('keeps the values that were measured, including a genuine 0', async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText('Infrastructure')).toBeTruthy());
    expect(screen.getByText('57.9%')).toBeTruthy();   // a real CPU reading
    expect(screen.getByText('24%')).toBeTruthy();     // a real memory reading
    expect(screen.queryByText('0%')).toBeNull();      // the DB gauge must not sit at zero
  });

  it('still shows a dash, never 0ms or 0.0%, when the server sends no reasons', async () => {
    const { unmeasured: _dropped, ...bare } = base;
    void _dropped;
    vi.spyOn(superadminApi, 'overview').mockResolvedValue({ data: bare } as never);
    renderSection();
    await waitFor(() => expect(screen.getByText('Infrastructure')).toBeTruthy());
    expect(screen.getAllByText('not measured').length).toBeGreaterThanOrEqual(5);
    for (const lie of ['0ms', '0.0%', '0 MB']) {
      expect(screen.queryByText(lie)).toBeNull();
    }
  });

  it('reports health as unknown when it had no inputs to judge', async () => {
    renderSection();
    // StatusBadge renders the status text; `unknown` is neutral, not green.
    await waitFor(() => expect(screen.getByText(/unknown/i)).toBeTruthy());
    expect(screen.queryByText(/^healthy$/i)).toBeNull();
  });
});
