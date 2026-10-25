/**
 * The AI Hub presence flag, read in isolation.
 *
 * NOTE: no page reads this flag. AI Core opens on Presence for the Super Admin
 * whatever it is set to (see ai_core_opens_on_presence.test.tsx and the comment
 * in hub/flag.ts). These tests pin how the value is parsed, so that if a gate is
 * added later, a typo cannot switch it on.
 */

import { describe, it, expect, afterEach } from 'vitest';
import { hubEnabled } from '../hub/flag';

afterEach(() => {
  delete (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED;
});

describe('the presence flag', () => {
  it('is off unless it is switched on', () => {
    delete (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED;
    expect(hubEnabled()).toBe(false);
  });

  it('is on for the literal string true', () => {
    (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED = 'true';
    expect(hubEnabled()).toBe(true);
  });

  it.each(['false', '0', '', 'yes-please', 'TRUE ', '1'])('treats %o as off', (value) => {
    // A typo must fail toward the status board, which works today.
    (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED = value;
    expect(hubEnabled()).toBe(false);
  });
});
