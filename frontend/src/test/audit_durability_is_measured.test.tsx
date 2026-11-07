/**
 * The AI Core header says whether the audit trail is durable, from the sink's
 * own acknowledgements rather than from the fact that a writer was configured.
 *
 * `/api/ai-core/summary` has reported `audit_health` since the fail-closed
 * audit work — configured / state / last acknowledgement / failures / last error
 * — and the page rendered only `audit_durable`, which is "a sink is installed".
 * A deployment whose writer was installed and whose writes were all failing
 * therefore read exactly like one whose writes were acknowledged: the state this
 * line exists to expose was the one state it could not show.
 */

import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

import {
  auditDurability,
  auditDurabilitySentence,
  type AuditSinkHealth,
} from '../lib/audit_durability';

const HEALTHY: AuditSinkHealth = {
  configured: true, state: 'healthy', last_write_acknowledged: true,
  write_attempts: 12, write_acknowledgements: 12, write_failures: 0,
};
const UNKNOWN: AuditSinkHealth = {
  configured: true, state: 'unknown', last_write_acknowledged: null,
  write_attempts: 0, write_acknowledgements: 0, write_failures: 0,
};
const FAILING: AuditSinkHealth = {
  configured: true, state: 'unhealthy', last_write_acknowledged: false,
  write_attempts: 8, write_acknowledgements: 5, write_failures: 3,
  last_failure: 'OperationalError: database is locked',
};
const NOT_CONFIGURED: AuditSinkHealth = {
  configured: false, state: 'not_configured', last_write_acknowledged: null,
  write_attempts: 0, write_acknowledgements: 0, write_failures: 0,
};

describe('auditDurability — a measurement outranks a configuration', () => {
  it('reads the four sink states as four different things', () => {
    expect(auditDurability(true, HEALTHY)).toBe('durable');
    expect(auditDurability(true, UNKNOWN)).toBe('unproven');
    expect(auditDurability(true, FAILING)).toBe('failing');
    expect(auditDurability(true, NOT_CONFIGURED)).toBe('in_memory');
  });

  it('does not call an installed sink durable when its writes failed', () => {
    // The whole point: `installed === true`, and the trail is not durable.
    expect(auditDurability(true, FAILING)).not.toBe('durable');
    expect(auditDurability(true, UNKNOWN)).not.toBe('durable');
  });

  it('falls back to the configured flag only when nothing was observed', () => {
    // An older server, or a process that has not written yet.
    expect(auditDurability(true, undefined)).toBe('durable');
    expect(auditDurability(false, undefined)).toBe('in_memory');
    expect(auditDurability(undefined, null)).toBe('in_memory');
  });

  it('names the consequence and the failure, not the setting', () => {
    expect(auditDurabilitySentence(true, HEALTHY)).toBeNull();
    expect(auditDurabilitySentence(true, NOT_CONFIGURED)).toMatch(/in memory and is lost on restart/);
    expect(auditDurabilitySentence(true, UNKNOWN)).toMatch(/has not acknowledged a write yet/);
    const failing = auditDurabilitySentence(true, FAILING) ?? '';
    expect(failing).toMatch(/3 failed attempts/);
    expect(failing).toMatch(/database is locked/);
  });

  it('counts a single failure in the singular', () => {
    const one = { ...FAILING, write_failures: 1, last_failure: null };
    expect(auditDurabilitySentence(true, one)).toMatch(/1 failed attempt[^-]/);
  });
});

const BASE = {
  role: 'superadmin', is_superadmin: true,
  reasoning_primary: 'claude-opus-5', reasoning_primary_reachable: true,
  fallback_available: true,
  providers_reachable: ['anthropic'], providers_unreachable: [],
  local_inference_enabled: false,
  calls_recorded: 3, calls_unserved: 0, spent_usd: 0.12, cache_enabled: true,
};

async function renderDurability(durability: unknown) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(['ai-core', 'summary'], { ...BASE, durability });
  const { AICore } = await import('../pages/AICore');
  return render(
    <MemoryRouter initialEntries={['/ai-core']}>
      <QueryClientProvider client={qc}>
        <AICore />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

const ALL_SHARED = { budget_shared: true, audit_durable: true, eval_report_shared: true, eval_schedule_hours: 12 };

describe('the header shows the audit sink failing', () => {
  it('warns when the writer is installed and its writes are not acknowledged', async () => {
    const { container } = await renderDurability({ ...ALL_SHARED, audit_health: FAILING });
    await screen.findByText(/claude-opus-5/);
    const text = container.textContent ?? '';
    expect(text).toMatch(/last call-audit write was not acknowledged/);
    expect(text).toMatch(/database is locked/);
    // And it must not claim everything survives — that is the old reading.
    expect(text).not.toMatch(/spend, audit trail and eval report all survive a restart/);
  });

  it('says durability is unproven before the first write rather than assuming it', async () => {
    const { container } = await renderDurability({ ...ALL_SHARED, audit_health: UNKNOWN });
    await screen.findByText(/claude-opus-5/);
    expect(container.textContent ?? '').toMatch(/has not acknowledged a write yet/);
  });

  it('says nothing about the audit trail once a write is acknowledged', async () => {
    const { container } = await renderDurability({ ...ALL_SHARED, audit_health: HEALTHY });
    await screen.findByText(/claude-opus-5/);
    const text = container.textContent ?? '';
    expect(text).toMatch(/spend, audit trail and eval report all survive a restart/);
    expect(text).not.toMatch(/not acknowledged|has not acknowledged a write yet|trail is in memory/);
  });
});
