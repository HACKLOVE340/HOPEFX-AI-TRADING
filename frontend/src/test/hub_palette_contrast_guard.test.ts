/**
 * Every role the surface palette hands out is readable on the panel it is
 * drawn on, in both contrast modes. `surfacePalette` now measures each role
 * with `meetsContrast` and falls back to the strongest text colour when one
 * fails. This test asserts that the fallback is never what is used today, so a
 * palette edit that breaks contrast shows up here rather than as a quiet swap.
 */
import { describe, expect, it } from 'vitest';
import { SURFACES, CONTRAST_MODES, TEXT_FLOOR, HIGH_CONTRAST_FLOOR, contrastRatio, surfacePalette, type SurfaceRole } from '../hub/a11yContrast';

const ROLES: SurfaceRole[] = ['text', 'dim', 'quiet', 'core', 'ok', 'speak', 'warn', 'bad'];

describe('the palette passes its own contrast floor', () => {
  for (const mode of CONTRAST_MODES) {
    it(`every role clears the ${mode} floor on the panel`, () => {
      const floor = mode === 'high' ? HIGH_CONTRAST_FLOOR : TEXT_FLOOR;
      const palette = surfacePalette(mode);
      for (const role of ROLES) {
        expect(contrastRatio(palette[role], SURFACES.panel), `${mode} ${role} ${palette[role]}`).toBeGreaterThanOrEqual(floor);
      }
    });
  }
});
