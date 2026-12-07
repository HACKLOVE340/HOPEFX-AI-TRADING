/**
 * Owner decision 2026-11-24 (page audit): maintenance mode, lockdown and engine
 * pause ask for confirmation (naming the effect and the undo) before the
 * request is sent; so does resuming trading (lifting the kill switch or
 * resuming from a pause). ACTIVATING the kill switch stays one click; cache
 * flush is unchanged.
 *
 * Each handler is read from its source: the confirm must come before the call
 * that changes the platform, and the kill-switch handlers must have none.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { CONTROL_CONFIRMS } from '../lib/controlConfirms';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel: string) => readFileSync(join(SRC, rel), 'utf8');

/** The body of `const <name> = ...` up to the next top-level `const` handler. */
function handler(src: string, name: string): string {
  const start = src.indexOf(`const ${name} =`);
  expect(start, name).toBeGreaterThanOrEqual(0);
  const next = src.indexOf('\n  const ', start + 10);
  return src.slice(start, next < 0 ? undefined : next);
}

function confirmsBefore(body: string, key: string, call: RegExp) {
  const c = body.indexOf(`confirm(CONTROL_CONFIRMS.${key}`) >= 0
    ? body.indexOf(`CONTROL_CONFIRMS.${key}`)
    : body.search(new RegExp(`CONTROL_CONFIRMS\\.${key}`));
  const a = body.search(call);
  expect(c, `confirm ${key}`).toBeGreaterThanOrEqual(0);
  expect(a, 'the platform call').toBeGreaterThan(c);
}

describe('platform controls confirm before acting', () => {
  it('every confirm names its effect and its undo', () => {
    for (const [key, opts] of Object.entries(CONTROL_CONFIRMS)) {
      expect(opts.description, key).toMatch(/Effect: .+\nUndo: .+/);
    }
  });

  it('/master-control Overview: maintenance confirms; kill switch and cache flush do not', () => {
    const src = read('pages/superadmin/OverviewSection.tsx');
    confirmsBefore(handler(src, 'toggleMaintenance'), 'maintenance', /superadminApi\.maintenanceMode\(/);
    // Only the lifting branch confirms: the guard is `!enabling && !(await confirm(...liftKillSwitch))`.
    expect(handler(src, 'toggleKillSwitch')).toMatch(/if \(!enabling && !\(await confirm\(CONTROL_CONFIRMS\.liftKillSwitch\)\)\) return;/);
    expect(handler(src, 'flushCache')).not.toMatch(/confirm\(/);
  });

  it('/admin: maintenance confirms', () => {
    confirmsBefore(handler(read('pages/AdminPanel.tsx'), 'toggleMaintenance'), 'maintenance', /api\.post\('\/admin\/settings\/system'/);
  });

  it('/security: lockdown confirms', () => {
    confirmsBefore(handler(read('pages/SecurityDashboard.tsx'), 'handleToggleLockdown'), 'lockdown', /adminApi\.lockdown\(/);
  });

  it('/bot: pause and resume confirm; activating the kill switch does not', () => {
    const src = read('pages/BotOperations.tsx');
    const pause = src.slice(src.indexOf("'Pause trading'") - 400, src.indexOf("'Pause trading'") + 400);
    expect(pause).toMatch(/CONTROL_CONFIRMS\.enginePause/);
    const resume = src.slice(src.indexOf("'Resume trading'") - 300, src.indexOf("'Resume trading'") + 100);
    expect(resume).toMatch(/CONTROL_CONFIRMS\.resumeFromPause/);
    const kill = src.slice(src.indexOf("'Activate kill switch'") - 400, src.indexOf("'Activate kill switch'") + 100);
    expect(kill).toMatch(/if \(kill\?\.active && !\(await confirm\(CONTROL_CONFIRMS\.liftKillSwitch\)\)\) return;/);
  });
});
