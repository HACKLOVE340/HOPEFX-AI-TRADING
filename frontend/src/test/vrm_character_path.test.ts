/**
 * Gate B/C item h: the ADR 0066 CC0 VRM character path (licence gate and fallback).
 *
 * ADR 0066: a rigged character replaces the artwork, CC0 VRM first (directive
 * 55), with the built-in 3D figure as the fallback. The licence travels inside
 * the VRM file (VRM 1.0 `VRMC_vrm.meta.licenseUrl`; VRM 0.x `VRM.meta.licenseName`),
 * so the loader reads it and refuses anything that is not CC0. No asset is
 * bundled yet: the owner approves the specific CC0 model first.
 */
import { describe, it, expect } from 'vitest';

import { chooseCharacter, vrmLicence } from '../hub/character/vrmCharacter';

const vrm1 = (licenseUrl: string | undefined) => ({
  extensionsUsed: ['VRMC_vrm'],
  extensions: { VRMC_vrm: { specVersion: '1.0', meta: { name: 'x', licenseUrl, authors: ['a'] } } },
});
const vrm0 = (licenseName: string | undefined) => ({
  extensions: { VRM: { meta: { title: 'x', licenseName } } },
});

describe('the CC0 VRM character path', () => {
  it('accepts a VRM 1.0 model whose licence is CC0', () => {
    expect(vrmLicence(vrm1('https://creativecommons.org/publicdomain/zero/1.0/'))).toEqual({ ok: true, licence: 'CC0-1.0' });
  });

  it('accepts a VRM 0.x model whose licence is CC0', () => {
    expect(vrmLicence(vrm0('CC0')).ok).toBe(true);
  });

  it('refuses a model with no licence field', () => {
    const r = vrmLicence(vrm1(undefined));
    expect(r.ok).toBe(false);
    expect(r.ok ? '' : r.reason).toMatch(/no licence/);
  });

  it('refuses a model under any other licence, VRM Public License included', () => {
    expect(vrmLicence(vrm1('https://vrm.dev/licenses/1.0/')).ok).toBe(false);
    expect(vrmLicence(vrm0('CC_BY')).ok).toBe(false);
    expect(vrmLicence(vrm0('Redistribution_Prohibited')).ok).toBe(false);
  });

  it('refuses a file that is not VRM at all', () => {
    expect(vrmLicence({ asset: { version: '2.0' } }).ok).toBe(false);
  });

  it('falls back to the built-in 3D figure when there is no licensed asset, and to the picture without WebGL', () => {
    expect(chooseCharacter({ asset: null, webgl: true }).renderer).toBe('builtin-3d');
    expect(chooseCharacter({ asset: { ok: false, reason: 'x' }, webgl: true }).renderer).toBe('builtin-3d');
    expect(chooseCharacter({ asset: { ok: true, licence: 'CC0-1.0' }, webgl: true }).renderer).toBe('vrm');
    expect(chooseCharacter({ asset: { ok: true, licence: 'CC0-1.0' }, webgl: false }).renderer).toBe('picture');
  });

  it('every choice names why, so the fallback is never silent', () => {
    expect(chooseCharacter({ asset: null, webgl: true }).reason).toMatch(/no approved CC0 VRM/);
  });
});
