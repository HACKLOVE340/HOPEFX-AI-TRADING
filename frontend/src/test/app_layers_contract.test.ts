import { describe, expect, it } from 'vitest';
import { APP_Z_INDEX } from '../lib/layers';

describe('app layer contract', () => {
  it('keeps document-level overlays ordered from backdrop to modal', () => {
    expect(APP_Z_INDEX.mobileBackdrop).toBeLessThan(APP_Z_INDEX.chrome);
    expect(APP_Z_INDEX.chrome).toBeLessThan(APP_Z_INDEX.drawerBackdrop);
    expect(APP_Z_INDEX.drawerBackdrop).toBeLessThan(APP_Z_INDEX.drawer);
    expect(APP_Z_INDEX.drawer).toBeLessThan(APP_Z_INDEX.support);
    expect(APP_Z_INDEX.support).toBeLessThan(APP_Z_INDEX.paletteLauncher);
    expect(APP_Z_INDEX.paletteLauncher).toBeLessThan(APP_Z_INDEX.paletteBackdrop);
    expect(APP_Z_INDEX.paletteBackdrop).toBeLessThan(APP_Z_INDEX.palette);
    expect(APP_Z_INDEX.palette).toBeLessThan(APP_Z_INDEX.toast);
    expect(APP_Z_INDEX.toast).toBeLessThan(APP_Z_INDEX.modal);
  });

  it('preserves the existing major overlay levels while giving them names', () => {
    expect(APP_Z_INDEX.support).toBe(1200);
    expect(APP_Z_INDEX.paletteBackdrop).toBe(9000);
    expect(APP_Z_INDEX.palette).toBe(9001);
    expect(APP_Z_INDEX.toast).toBe(9999);
    expect(APP_Z_INDEX.modal).toBe(10000);
  });
});
