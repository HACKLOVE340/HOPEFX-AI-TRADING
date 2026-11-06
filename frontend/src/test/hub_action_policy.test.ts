import { describe, expect, it } from 'vitest';

import { ACTION_TIERS, gateFor, runsAtOnce } from '../hub/actionPolicy';

describe('gateFor — reading runs, changing asks', () => {
  it('runs view at once and nothing else', () => {
    expect(gateFor('view')).toEqual({ kind: 'run' });
    expect(runsAtOnce('view')).toBe(true);
    for (const tier of ACTION_TIERS.filter((t) => t !== 'view')) {
      expect(runsAtOnce(tier)).toBe(false);
    }
  });

  it('asks before propose and approve', () => {
    expect(gateFor('propose').kind).toBe('confirm');
    expect(gateFor('approve').kind).toBe('confirm');
  });

  it('requires a quorum, a Super Admin and 2FA for execute', () => {
    expect(gateFor('execute')).toMatchObject({
      kind: 'quorum', needsSuperadmin: true, needs2fa: true,
    });
  });

  it('refuses an unknown tier rather than guessing', () => {
    expect(gateFor('pay')).toMatchObject({ kind: 'denied' });
    expect(gateFor('')).toMatchObject({ kind: 'denied' });
    expect(runsAtOnce('pay')).toBe(false);
  });

  it('matches the server tiers exactly', () => {
    expect([...ACTION_TIERS]).toEqual(['view', 'propose', 'approve', 'execute']);
  });
});
