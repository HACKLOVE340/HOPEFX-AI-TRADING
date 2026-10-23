/**
 * The presence figure's identity. Source-level, because the figure draws in WebGL
 * which jsdom cannot run.
 *
 * - The body takes the presence hue from a token, not the state tone. Presence is
 *   blue-indigo (owner, 2026-10-23). A state change must not recolour the presence.
 * - The state tone is a separate status light, not the body.
 * - There is no visor. The luminous chest core replaces it.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const source = readFileSync(resolve(__dirname, '../hub/LivePresence3D.tsx'), 'utf8');

describe('the presence figure', () => {
  it('takes its body colour from the presence hue token, not the state tone', () => {
    expect(source).toContain("readToken('--presence-hue'");
    expect(source).toMatch(/const colour = readToken\('--presence-hue'/);
    expect(source).toMatch(/const statusLight = toneColour\(presence\.tone\)/);
  });

  it('has no visor, and a chest core instead', () => {
    expect(source).not.toContain('visor');
    expect(source).toContain('rig.current.core');
    expect(source).toContain("readToken('--presence-hue-hi'");
  });
});
