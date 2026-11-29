/**
 * The ADR 0066 character path: which renderer draws the presence, and the
 * licence gate a VRM model must pass first.
 *
 * ADR 0066 (accepted 2026-11-27): a rigged 3D character replaces the presence
 * artwork; the asset route is CC0 VRM first, custom later (directive 55); the
 * built-in 3D figure (`hub/LivePresence3D.tsx`) is the fallback. A VRM file
 * carries its own licence metadata, so this module reads it and admits only
 * CC0. Nothing here loads or renders a model: the VRM loader dependency and
 * the specific CC0 asset both wait for the owner's approval of that asset.
 */

export type VrmLicence = { ok: true; licence: 'CC0-1.0' } | { ok: false; reason: string };

const CC0_URLS = [
  'creativecommons.org/publicdomain/zero/1.0',
];

function isCc0(value: unknown): boolean {
  if (typeof value !== 'string') return false;
  const v = value.trim().toLowerCase();
  if (v === 'cc0' || v === 'cc0-1.0' || v === 'cc0_1.0') return true;
  return CC0_URLS.some((u) => v.includes(u));
}

/** Read the licence from a parsed VRM glTF JSON. Only CC0 passes. */
export function vrmLicence(gltf: unknown): VrmLicence {
  const ext = (gltf as { extensions?: Record<string, unknown> } | null)?.extensions ?? {};
  const v1 = (ext.VRMC_vrm as { meta?: Record<string, unknown> } | undefined)?.meta;
  const v0 = (ext.VRM as { meta?: Record<string, unknown> } | undefined)?.meta;
  if (!v1 && !v0) return { ok: false, reason: 'not a VRM file (no VRMC_vrm or VRM extension)' };
  const value = v1 ? v1.licenseUrl : v0?.licenseName;
  if (value === undefined || value === null || value === '') {
    return { ok: false, reason: 'the model declares no licence' };
  }
  if (!isCc0(value)) return { ok: false, reason: `licence ${String(value)} is not CC0` };
  return { ok: true, licence: 'CC0-1.0' };
}

export interface CharacterChoice {
  renderer: 'vrm' | 'builtin-3d' | 'picture';
  reason: string;
}

/** Choose the presence renderer. Every choice names its reason. */
export function chooseCharacter(input: { asset: VrmLicence | null; webgl: boolean }): CharacterChoice {
  if (!input.webgl) return { renderer: 'picture', reason: 'WebGL is unavailable, so the presence draws in 2D.' };
  if (!input.asset) {
    return { renderer: 'builtin-3d', reason: 'There is no approved CC0 VRM character yet; showing the built-in 3D figure.' };
  }
  if (!input.asset.ok) {
    return { renderer: 'builtin-3d', reason: `The VRM character was refused (${input.asset.reason}); showing the built-in 3D figure.` };
  }
  return { renderer: 'vrm', reason: 'A CC0-licensed VRM character is loaded.' };
}
