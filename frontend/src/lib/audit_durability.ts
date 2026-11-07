/**
 * lib/audit_durability.ts — whether the AI call audit trail is actually durable.
 *
 * `/api/ai-core/summary` reports two things about the gateway's audit sink:
 * `audit_durable` (a sink is *installed*) and `audit_health` (what the sink's
 * last write actually returned). The page rendered only the first, so a
 * deployment with a configured writer whose writes were failing — the one
 * state that matters — read the same as one whose writes were acknowledged.
 *
 * This module turns both into one sentence. Configuration never outranks a
 * measurement: once the sink has reported on a write, that is the answer, and
 * "installed" is only consulted when no observation exists at all (an older
 * server, or a process that has not yet made a call).
 */

/** The sink health block, as `ai.gateway.audit.sink_health()` reports it. */
export interface AuditSinkHealth {
  configured: boolean;
  /** 'healthy' | 'unhealthy' | 'unknown' | 'not_configured' */
  state: string;
  last_write_acknowledged: boolean | null;
  write_attempts: number;
  write_acknowledgements: number;
  write_failures: number;
  last_write_at?: string | null;
  last_failure?: string | null;
  retained_records?: number;
  retention_limit?: number;
}

/** What the trail can be said to be, from the evidence available. */
export type AuditDurability = 'durable' | 'unproven' | 'failing' | 'in_memory';

/**
 * Which of the four holds.
 *
 * `unproven` is its own state on purpose: a configured sink that has not written
 * yet is neither evidence of durability nor evidence against it, and calling it
 * either would be a claim the process has not made.
 */
export function auditDurability(
  installed: boolean | undefined,
  health?: AuditSinkHealth | null,
): AuditDurability {
  if (health) {
    if (health.state === 'healthy') return 'durable';
    if (health.state === 'unhealthy') return 'failing';
    if (health.state === 'not_configured') return 'in_memory';
    // 'unknown' — configured, but nothing has been acknowledged yet.
    return health.configured ? 'unproven' : 'in_memory';
  }
  // No observation at all: fall back to the configured flag, and do not call a
  // configured-but-unobserved sink durable, because that was the defect.
  return installed ? 'durable' : 'in_memory';
}

/** The operator-facing sentence, naming the consequence rather than the setting. */
export function auditDurabilitySentence(
  installed: boolean | undefined,
  health?: AuditSinkHealth | null,
): string | null {
  switch (auditDurability(installed, health)) {
    case 'durable':
      return null;
    case 'in_memory':
      return 'the call audit trail is in memory and is lost on restart';
    case 'unproven':
      return 'the call audit sink is installed but has not acknowledged a write yet — that the trail survives a restart is unproven';
    case 'failing': {
      const failures = health?.write_failures ?? 0;
      const reason = health?.last_failure ? `, last error: ${health.last_failure}` : '';
      return `the last call-audit write was not acknowledged (${failures} failed attempt${failures === 1 ? '' : 's'}${reason}) — records are only in memory`;
    }
  }
}
