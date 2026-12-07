/** Audit T-05: a developer command was shown to the end user on /dashboard. */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { userFacingNote } from '../lib/userFacingNote';

const src = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

describe('operator instructions never reach a trader', () => {
  it('replaces the measured note with what it means', () => {
    expect(userFacingNote('No evaluation data found. Run: python ml/train_with_macro.py --years 8', 'No model evaluation yet.'))
      .toBe('No model evaluation yet.');
  });

  it('keeps an ordinary note', () => {
    expect(userFacingNote('Measured on 412 out-of-sample days.', 'x')).toBe('Measured on 412 out-of-sample days.');
  });

  it('the dashboard ML card renders notes only through it', () => {
    const dash = src('pages/Dashboard.tsx');
    expect(dash).not.toMatch(/\{data\.note\s*\|\|/);
    expect(dash).not.toMatch(/>\{data\.note\}</);
  });
});
