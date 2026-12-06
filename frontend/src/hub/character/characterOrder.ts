/**
 * Which character draws the presence, in the owner's order (decision
 * 2026-12-01, docs/ai/presence/OWNER_DECISION_2026-12-01_MIXAMO_PRIMARY.md):
 *
 *   1. the Mixamo-derived character (Michelle/Xbot, as in the approved
 *      reference): the owner's OWN local file, for personal superadmin use;
 *   2. Rose, the CC0 VRM (ADR 0066), as the first fallback;
 *   3. the built-in figure, as the last fallback.
 *
 * The Mixamo file is never committed, never fetched from the internet, and never
 * a public static file. The owner installs it with `python
 * scripts/fetch_presence_character.py --private <path>` (or
 * PRESENCE_CHARACTER_PATH), which copies it to the gitignored, docker-ignored
 * `.cache/hopefx-presence/` with a sha256 manifest. Only the superadmin route
 * `GET /api/presence/character/private` serves it.
 * The pin is taken at install time: it detects any later change to the file,
 * not who made the file.
 */

export const CHARACTER_ORDER = ['mixamo', 'rose', 'builtin'] as const;
export type CharacterId = (typeof CHARACTER_ORDER)[number];

/** Superadmin-gated route (api/presence_character.py); never a public static file. */
export const PRIVATE_CHARACTER_ROUTE = '/presence/character/private';

export type Availability = { ok: true } | { ok: false; reason: string } | null;

export interface ResolvedCharacter {
  /** `loading` while an earlier candidate has not answered yet. */
  id: CharacterId | 'loading';
  label: string;
  skipped: Array<{ id: CharacterId; reason: string }>;
}

const LABEL: Record<CharacterId, string> = {
  mixamo: 'Mixamo-derived character (owner\'s private file)',
  rose: 'Rose (CC0 VRM, Polygonal Mind)',
  builtin: 'built-in figure',
};

export function resolveCharacter(input: { mixamo: Availability; rose: Availability }): ResolvedCharacter {
  const skipped: ResolvedCharacter['skipped'] = [];
  for (const id of ['mixamo', 'rose'] as const) {
    const a = input[id];
    if (a === null) return { id: 'loading', label: `checking ${LABEL[id]}…`, skipped };
    if (a.ok) return { id, label: LABEL[id], skipped };
    skipped.push({ id, reason: a.reason });
  }
  return { id: 'builtin', label: LABEL.builtin, skipped };
}

/** Human text naming the character in use and why earlier ones were not used. */
export function describeCharacter(c: ResolvedCharacter): string {
  if (c.id === 'loading') return c.label;
  const why = c.skipped.map((s) => `${LABEL[s.id]}: ${s.reason}`).join('; ');
  return why ? `Showing the ${c.label}. Not used: ${why}.` : `Showing the ${c.label}.`;
}

export type Loaded<T> = { ok: true; value: T; name: string } | { ok: false; reason: string };

const NOT_INSTALLED = 'not installed on this host (run `python scripts/fetch_presence_character.py --private <file.glb>`)';

type Getter = (url: string) => Promise<{ status: number; data: ArrayBuffer; headers: Record<string, string | undefined> }>;

async function defaultGet(url: string) {
  const { api } = await import('../../hooks/useApi');
  const r = await api.get<ArrayBuffer>(url, { responseType: 'arraybuffer' });
  return { status: r.status, data: r.data, headers: r.headers as Record<string, string | undefined> };
}

async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  // A view over the whole buffer: hashes identical bytes, and unlike a bare
  // ArrayBuffer it is accepted across realms (jsdom test env, Node 20 webcrypto).
  const d = await crypto.subtle.digest('SHA-256', new Uint8Array(buf));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function isGlb(buf: ArrayBuffer): boolean {
  return buf.byteLength >= 20 && new DataView(buf).getUint32(0, true) === 0x46546c67;
}

/** Fetch the owner's private character from the gated route and re-check its pin. */
export async function loadPrivateCharacterBytes(get: Getter = defaultGet): Promise<Loaded<ArrayBuffer>> {
  let res: Awaited<ReturnType<Getter>>;
  try {
    res = await get(PRIVATE_CHARACTER_ROUTE);
  } catch (err) {
    const status = (err as { response?: { status?: number } })?.response?.status;
    if (status === 401 || status === 403) return { ok: false, reason: 'only a superadmin may load it' };
    if (status === 409) return { ok: false, reason: 'the server refused it: the file is not the pinned one' };
    return { ok: false, reason: NOT_INSTALLED };
  }
  if (res.status !== 200 || !isGlb(res.data)) return { ok: false, reason: NOT_INSTALLED };
  const pin = res.headers['x-character-sha256'];
  if (typeof pin !== 'string' || !/^[0-9a-f]{64}$/.test(pin)) return { ok: false, reason: 'the server sent no sha256 pin' };
  const digest = await sha256Hex(res.data);
  if (digest !== pin) {
    return { ok: false, reason: `the bytes received are not the pinned file (sha256 ${digest.slice(0, 12)}…, pinned ${pin.slice(0, 12)}…)` };
  }
  return { ok: true, value: res.data, name: res.headers['x-character-name'] || 'private character' };
}

/** The one-line caption: which character is in use. */
export function characterHeadline(c: ResolvedCharacter): string {
  return c.id === 'loading' ? c.label : `Showing the ${c.label}.`;
}

/** Why the earlier characters were not used, one line each; empty when none were skipped. */
export function characterSkipped(c: ResolvedCharacter): string[] {
  return c.skipped.map((s) => `${LABEL[s.id]}: ${s.reason}`);
}
