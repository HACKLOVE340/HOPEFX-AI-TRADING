/**
 * pages/superadmin/improveRoom.ts — the self-improvement loop, as data.
 *
 * The room is a picture of what the loop did, so it is built from the server's
 * own report and nothing else. This file turns a status and an optional cycle
 * report into five sections: walk, findings, proposals, refusals, and the gate.
 *
 * Unknowns stay unknown. Before a cycle has been run from this page, a section
 * has `value: null` and says "not run yet". It is never drawn as zero, because
 * zero would read as "the loop looked and found nothing", which is a claim.
 *
 * Pure: no React, no WebGL. The 3D view and the list both read this model, so
 * they cannot disagree.
 */

export interface ImproveStatus {
  scheduled: boolean;
  interval_hours: number | null;
  schedule_env: string;
  halted: boolean;
  reason: string;
  redis_available: boolean;
  patcher_configured: boolean;
  max_proposals_per_cycle: number;
}

export interface ImproveCycleSummary {
  ran: boolean;
  reason: string;
  files_walked: number;
  findings: number;
  considered: number;
  proposed: number;
  refused: { evidence: string; why: string }[];
  queued: string[];
  checks_run: string[];
  checks_skipped: { check: string; reason: string }[];
  cap: number;
}

export type RoomTone = 'ok' | 'warn' | 'stop' | 'idle';

export type RoomSectionId = 'walk' | 'findings' | 'proposals' | 'refusals' | 'gate';

export interface RoomSection {
  id: RoomSectionId;
  label: string;
  /** Null means "no cycle has been run from this page yet". Never coerced to 0. */
  value: number | null;
  tone: RoomTone;
  detail: string;
}

export function roomSections(status: ImproveStatus, report: ImproveCycleSummary | null): RoomSection[] {
  const ran = report !== null && report.ran;
  const notRun = 'No cycle has run from this page yet';
  const skipped = report?.reason ?? '';

  const gate: RoomSection = status.halted
    ? { id: 'gate', label: 'Gate', value: null, tone: 'stop', detail: status.reason || 'Halted' }
    : status.scheduled
      ? {
          id: 'gate',
          label: 'Gate',
          value: null,
          tone: 'ok',
          detail: `Scheduled every ${status.interval_hours?.toFixed(1) ?? '?'} h`,
        }
      : {
          id: 'gate',
          label: 'Gate',
          value: null,
          tone: 'warn',
          detail: `Schedule off (${status.schedule_env} not set). Run-once still works.`,
        };

  const walk: RoomSection = {
    id: 'walk',
    label: 'Walk',
    value: report ? report.files_walked : null,
    tone: report === null ? 'idle' : ran ? 'ok' : 'warn',
    detail: report === null ? notRun : ran ? `${report.files_walked} files read` : skipped,
  };

  const findings: RoomSection = {
    id: 'findings',
    label: 'Findings',
    value: report ? report.findings : null,
    tone: report === null ? 'idle' : report.findings > 0 ? 'warn' : 'ok',
    detail: report === null ? notRun : `${report.considered} considered`,
  };

  const proposals: RoomSection = {
    id: 'proposals',
    label: 'Proposals',
    value: report ? report.queued.length : null,
    tone: report === null ? 'idle' : report.queued.length > 0 ? 'ok' : 'idle',
    detail:
      report === null
        ? notRun
        : `${report.queued.length} queued for two-approver review (cap ${report.cap})`,
  };

  const refusals: RoomSection = {
    id: 'refusals',
    label: 'Refusals',
    value: report ? report.refused.length : null,
    tone: report === null ? 'idle' : report.refused.length > 0 ? 'warn' : 'idle',
    detail: report === null ? notRun : `${report.refused.length} considered and not filed`,
  };

  return [walk, findings, proposals, refusals, gate];
}

/** Plain-language summary for the list beside the picture. */
export function roomHeadline(status: ImproveStatus, report: ImproveCycleSummary | null): string {
  if (status.halted) return `Halted. ${status.reason}`.trim();
  if (report === null) return status.scheduled ? 'Scheduled. No cycle has run from this page yet.' : 'Schedule off.';
  if (!report.ran) return `The last cycle did not run: ${report.reason}`;
  return `Last cycle: read ${report.files_walked} files, ${report.findings} findings, ${report.queued.length} queued.`;
}
