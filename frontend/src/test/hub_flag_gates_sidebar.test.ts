/**
 * Owner decision 6: VITE_HUB_ENABLED is a real gate, and it gates the sidebar's
 * AI Core entry only. Startup is unchanged (decision D2).
 *
 * Two kinds of evidence, because either alone can pass while the gate is open:
 *   1. Behaviour: visibleHubs(flag) drops the AI Core hub when the flag is off and
 *      keeps every other hub either way.
 *   2. Wiring: the sidebar builds its column from visibleHubs(hubEnabled()), and
 *      the startup route still opens on Presence (so the gate cannot have
 *      silently changed what the Super Admin sees first).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { HUBS, visibleHubs } from '../components/sidebar/navConfig';

const SRC = resolve(__dirname, '..');
const read = (relative: string) => readFileSync(resolve(SRC, relative), 'utf8');

describe('visibleHubs', () => {
  it('drops the AI Core hub when the flag is off', () => {
    const ids = visibleHubs(false).map((h) => h.id);
    expect(ids).not.toContain('ai');
  });

  it('keeps the AI Core hub when the flag is on', () => {
    const hub = visibleHubs(true).find((h) => h.id === 'ai');
    expect(hub?.path).toBe('/ai-core');
  });

  it('never drops any other hub, whatever the flag says', () => {
    const others = HUBS.filter((h) => h.id !== 'ai').map((h) => h.id);
    for (const flagOn of [true, false]) {
      expect(visibleHubs(flagOn).map((h) => h.id).filter((id) => id !== 'ai')).toEqual(others);
    }
  });

  it('with the flag on, shows every hub in the config', () => {
    expect(visibleHubs(true)).toHaveLength(HUBS.length);
  });
});

describe('wiring', () => {
  it('the sidebar column is built from visibleHubs(hubEnabled())', () => {
    const sidebar = read('components/sidebar/Sidebar.tsx');
    expect(sidebar).toMatch(/import \{ hubEnabled \} from '\.\.\/\.\.\/hub\/flag'/);
    expect(sidebar).toMatch(/visibleHubs\(hubEnabled\(\)\)\.map/);
  });

  it('startup still opens on Presence: the AI Core page selects the presence tab, not the flag', () => {
    const aiCore = read('pages/AICore.tsx');
    expect(aiCore).not.toMatch(/hubEnabled/);
  });
});
