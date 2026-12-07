/**
 * Load Rose: fetch, check the pinned sha256, check the file's OWN licence via
 * `vrmLicence`, then parse with three-vrm. Every refusal says why, and the
 * caller shows that reason beside the built-in figure.
 */

import type { VRM } from '@pixiv/three-vrm';

import { ROSE, type CharacterAsset } from './roseAsset';
import { vrmLicence } from './vrmCharacter';

export type Loaded<T> = { ok: true; value: T } | { ok: false; reason: string };

const NOT_HERE = 'Rose is not on this host; run `python scripts/fetch_presence_character.py` to fetch the pinned file';

async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  // A view over the whole buffer: hashes identical bytes, and unlike a bare
  // ArrayBuffer it is accepted across realms (jsdom test env, Node 20 webcrypto).
  const d = await crypto.subtle.digest('SHA-256', new Uint8Array(buf));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** The glTF JSON chunk of a GLB file, or null when it is not one. */
export function glbJson(buf: ArrayBuffer): unknown {
  if (buf.byteLength < 20) return null;
  const v = new DataView(buf);
  if (v.getUint32(0, true) !== 0x46546c67) return null;
  const len = v.getUint32(12, true);
  if (v.getUint32(16, true) !== 0x4e4f534a || 20 + len > buf.byteLength) return null;
  try {
    return JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 20, len)));
  } catch {
    return null;
  }
}

/** Fetch and verify only — no WebGL, no parsing of meshes. */
export async function loadRoseBytes(asset: CharacterAsset = ROSE): Promise<Loaded<ArrayBuffer>> {
  let res: Response;
  try {
    res = await fetch(asset.url, { cache: 'force-cache' });
  } catch {
    return { ok: false, reason: NOT_HERE };
  }
  if (!res.ok) return { ok: false, reason: `${NOT_HERE} (HTTP ${res.status})` };
  const buf = await res.arrayBuffer();
  // An SPA catch-all answers a missing file with index.html and 200. Not a GLB
  // at all means "not fetched to this host", not "someone swapped the file".
  if (glbJson(buf) === null) return { ok: false, reason: NOT_HERE };
  const digest = await sha256Hex(buf);
  if (digest !== asset.sha256) {
    return { ok: false, reason: `the file at ${asset.url} is not the pinned ${asset.name} (sha256 ${digest.slice(0, 12)}…, pinned ${asset.sha256.slice(0, 12)}…)` };
  }
  const licence = vrmLicence(glbJson(buf));
  if (!licence.ok) return { ok: false, reason: `${asset.name} refused: ${licence.reason}` };
  return { ok: true, value: buf };
}

/** Verified bytes → a parsed VRM. */
export async function loadRose(asset: CharacterAsset = ROSE): Promise<Loaded<VRM>> {
  const bytes = await loadRoseBytes(asset);
  if (!bytes.ok) return bytes;
  try {
    const [{ GLTFLoader }, { VRMLoaderPlugin, VRMUtils }] = await Promise.all([
      import('three/examples/jsm/loaders/GLTFLoader.js'),
      import('@pixiv/three-vrm'),
    ]);
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));
    const gltf = await loader.parseAsync(bytes.value, '');
    const vrm = gltf.userData.vrm as VRM | undefined;
    if (!vrm) return { ok: false, reason: `${asset.name} parsed but carries no VRM data` };
    VRMUtils.rotateVRM0(vrm);
    return { ok: true, value: vrm };
  } catch (err) {
    return { ok: false, reason: `${asset.name} could not be parsed (${err instanceof Error ? err.message : String(err)})` };
  }
}
