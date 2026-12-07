/**
 * Volume 01, V1-06 (owner decision 2026-11-23): every lock goes to the one
 * in-app upgrade page, /upgrade.
 *
 * Locked sidebar rows went to /upgrade, but the hub's "plans" link, the
 * SubscriptionGate's "Upgrade now" and the trial banner went to the public
 * /pricing page (outside the shell), and a locked hub card opened the page
 * itself only to land on the gate wall. The hub pages are gone (2026-12-07);
 * locked sidebar rows going to /upgrade is pinned in
 * sidebar_lists_every_page.test.tsx.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';


const src = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

describe('one upgrade destination', () => {
  it.each([
    'components/SubscriptionGate.tsx',
    'components/TrialBanner.tsx',
  ])('%s sends no one to the public /pricing page', (rel) => {
    expect(src(rel)).not.toMatch(/['"]\/pricing['"]/);
  });
});
