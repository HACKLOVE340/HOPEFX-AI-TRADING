/**
 * The AI Hub presence flag, read in isolation.
 *
 * The flag no longer gates the sidebar (2026-12-07, hub rows removed). These tests pin how
 * the value is parsed, so a typo cannot switch the gate on. The gate itself is
 * tested in hub_flag_gates_sidebar.test.ts.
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
