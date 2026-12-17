/**
 * superadmin > Overview > Infrastructure Details: a reading the server did not
 * send is a dash, never 0.
 *
 * Every figure in the panel was `?? 0`: a database that reports only its active
 * connections and size printed "3/0" connections, "0.0ms" average query, and
 * "0" slow queries and deadlocks in the success colour; DbStats declares
 * max_connections, query_time_avg_ms and deadlocks, which (worker a's audit)
 * the backend does not return. Follow-up to an_unmeasured_figure_is_a_dash_and_a_reason.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import OverviewSection from '../pages/superadmin/OverviewSection';
import { superadminApi } from '../hooks/useApi';

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(superadminApi, 'overview').mockResolvedValue({ data: {
    total_users: 1, active_users_24h: 1, new_users_7d: 1, total_trades_today: 0, open_positions: 0,
    revenue_mtd: null, revenue_currency: 'USD', system_health: 'unknown', uptime_pct: null, active_sessions: 1,
    ml_model_accuracy: null, signals_generated_today: 0, engine_status: 'stopped', kill_switch_active: false,
    maintenance_mode: false, db_connections: null, redis_memory_mb: null, cpu_pct: 12, memory_pct: 20,
    error_rate_pct: null, avg_response_ms: null, unmeasured: {},
  } } as never);
  vi.spyOn(superadminApi, 'infraHealth').mockResolvedValue({ data: { cpu_pct: 12 } } as never);
  vi.spyOn(superadminApi, 'cacheStats').mockResolvedValue({ data: { total_keys: 42 } } as never);
  vi.spyOn(superadminApi, 'dbStats').mockResolvedValue({ data: { active_connections: 3, size_mb: 12 } } as never);
  vi.spyOn(superadminApi, 'queueStats').mockResolvedValue({ data: { queues: [{ name: 'default', workers: 1 }] } } as never);
});

const cell = (label: string) => {
  const l = screen.getByText(label);
  return l.nextElementSibling?.textContent ?? '';
};

describe('Infrastructure Details shows only what was read', () => {
  it('prints a dash for every database and cache figure the server did not send', async () => {
    render(<OverviewSection />);
    await screen.findByText('Database');
    expect(cell('Connections')).toBe('3/—');
    expect(cell('Avg Query')).toBe('—');
    expect(cell('Slow Queries')).toBe('—');
    expect(cell('Deadlocks')).toBe('—');
    expect(cell('DB Size')).toBe('12 MB');
    expect(cell('Hit Rate')).toBe('—');
    expect(cell('Total Keys')).toBe('42');
    expect(cell('Evictions')).toBe('—');
    expect(cell('Load 1m')).toBe('—');
  });

  it('prints a dash for queue counts the server did not send', async () => {
    render(<OverviewSection />);
    const row = (await screen.findByText('default')).closest('tr')!;
    const cells = within(row).getAllByRole('cell').map((c) => c.textContent);
    expect(cells.slice(1, 4)).toEqual(['—', '—', '—']);
  });
});
