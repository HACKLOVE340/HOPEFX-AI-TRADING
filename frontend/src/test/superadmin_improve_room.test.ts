/**
 * The self-improvement room's model. What these prove:
 * - an unrun cycle is `null`, never drawn as zero (zero would claim "looked, found nothing");
 * - a halt wins over everything and says so;
 * - a schedule that is off is a warning, not a clean state;
 * - the headline reports a cycle that did not run as not run.
 */
import { describe, expect, it } from 'vitest';
import { roomHeadline, roomSections, type ImproveCycleSummary, type ImproveStatus } from '../pages/superadmin/improveRoom';

const on: ImproveStatus = {
  scheduled: true, interval_hours: 6, schedule_env: 'AI_IMPROVE_CYCLE_HOURS', halted: false,
  reason: '', redis_available: true, patcher_configured: true, max_proposals_per_cycle: 3,
};
const off: ImproveStatus = { ...on, scheduled: false, interval_hours: null };
const halted: ImproveStatus = { ...on, halted: true, reason: 'halted: hopefx:ai:improve:halted is set; clear it to resume' };

const ran: ImproveCycleSummary = {
  ran: true, reason: '', files_walked: 120, findings: 4, considered: 2, proposed: 1,
  refused: [{ evidence: 'a.py:1', why: 'no test' }], queued: ['prop-1'], checks_run: [], checks_skipped: [], cap: 3,
};

const byId = (rows: ReturnType<typeof roomSections>, id: string) => rows.find((r) => r.id === id)!;

describe('roomSections', () => {
  it('draws an unrun cycle as null, not zero', () => {
    const rows = roomSections(on, null);
    for (const id of ['walk', 'findings', 'proposals', 'refusals']) {
      expect(byId(rows, id).value).toBeNull();
      expect(byId(rows, id).tone).toBe('idle');
    }
  });

  it('reports counts from a run', () => {
    const rows = roomSections(on, ran);
    expect(byId(rows, 'walk').value).toBe(120);
    expect(byId(rows, 'findings').value).toBe(4);
    expect(byId(rows, 'proposals').value).toBe(1);
    expect(byId(rows, 'refusals').value).toBe(1);
  });

  it('a halt is the gate, in stop tone, whatever else is true', () => {
    const gate = byId(roomSections(halted, ran), 'gate');
    expect(gate.tone).toBe('stop');
    expect(gate.detail).toMatch(/halt/i);
  });

  it('a switched-off schedule is a warning, not a clean gate', () => {
    const gate = byId(roomSections(off, null), 'gate');
    expect(gate.tone).toBe('warn');
    expect(gate.detail).toMatch(/AI_IMPROVE_CYCLE_HOURS/);
  });

  it('a cycle that did not run shows its reason and is not a finding', () => {
    const skipped: ImproveCycleSummary = { ...ran, ran: false, reason: 'budget exhausted' };
    const walk = byId(roomSections(on, skipped), 'walk');
    expect(walk.tone).toBe('warn');
    expect(walk.detail).toBe('budget exhausted');
  });
});

describe('roomHeadline', () => {
  it('says a skipped cycle did not run', () => {
    expect(roomHeadline(on, { ...ran, ran: false, reason: 'halted' })).toMatch(/did not run/);
  });
  it('says no cycle has run from this page', () => {
    expect(roomHeadline(on, null)).toMatch(/No cycle has run/);
  });
});
