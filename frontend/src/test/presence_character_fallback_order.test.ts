/**
 * Owner decision 2026-12-01: the Mixamo-derived character (the owner's own
 * local file, Michelle/Xbot as in the approved reference) is the PRIMARY
 * presence character; Rose (CC0 VRM) is the first fallback; the built-in figure
 * is the last. Whichever is used is named, with why the earlier ones were not.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CHARACTER_ORDER, PRIVATE_CHARACTER_ROUTE, loadPrivateCharacterBytes, resolveCharacter } from '../hub/character/characterOrder';

async function sha(buf: ArrayBuffer): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new Uint8Array(buf));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function glb(): ArrayBuffer {
  const enc = new TextEncoder().encode('{"asset":{"version":"2.0"}}  ');
  const buf = new ArrayBuffer(20 + enc.length);
  const v = new DataView(buf);
  v.setUint32(0, 0x46546c67, true); v.setUint32(4, 2, true); v.setUint32(8, buf.byteLength, true);
  v.setUint32(12, enc.length, true); v.setUint32(16, 0x4e4f534a, true);
  new Uint8Array(buf).set(enc, 20);
  return buf;
}

afterEach(() => vi.unstubAllGlobals());

describe('presence character fallback order', () => {
  it('is mixamo, then Rose, then the built-in figure', () => {
    expect(CHARACTER_ORDER).toEqual(['mixamo', 'rose', 'builtin']);
  });

  it('uses the Mixamo character when it is available', () => {
    const c = resolveCharacter({ mixamo: { ok: true }, rose: { ok: true } });
    expect(c.id).toBe('mixamo');
    expect(c.skipped).toEqual([]);
  });

  it('falls back to Rose when the Mixamo file is absent, and says why', () => {
    const c = resolveCharacter({ mixamo: { ok: false, reason: 'not installed' }, rose: { ok: true } });
    expect(c.id).toBe('rose');
    expect(c.skipped).toEqual([{ id: 'mixamo', reason: 'not installed' }]);
    expect(c.label).toMatch(/Rose/);
  });

  it('falls back to the built-in figure when neither loads', () => {
    const c = resolveCharacter({ mixamo: { ok: false, reason: 'a' }, rose: { ok: false, reason: 'b' } });
    expect(c.id).toBe('builtin');
    expect(c.skipped.map((s) => s.id)).toEqual(['mixamo', 'rose']);
  });

  it('treats a still-loading candidate as not yet decided, never skipping past it', () => {
    expect(resolveCharacter({ mixamo: null, rose: { ok: true } }).id).toBe('loading');
  });
});

describe('the private Mixamo file', () => {
  // Served only by GET /api/presence/character/private (superadmin), never a
  // static path any visitor could download.
  type Got = { status: number; data: ArrayBuffer; headers: Record<string, string> };
  const answer = (g: Got | Error) => vi.fn(async () => { if (g instanceof Error) throw g; return g; });

  it('reads the superadmin-gated route, not a public file', async () => {
    const get = answer({ status: 404, data: new ArrayBuffer(0), headers: {} });
    await loadPrivateCharacterBytes(get);
    expect(get).toHaveBeenCalledWith(PRIVATE_CHARACTER_ROUTE);
    expect(PRIVATE_CHARACTER_ROUTE).toBe('/presence/character/private');
  });

  it('is refused when it is not installed', async () => {
    const r = await loadPrivateCharacterBytes(answer(Object.assign(new Error('x'), { response: { status: 404 } })));
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/not installed/);
  });

  it('is refused when the bytes do not match the pinned sha256 header', async () => {
    const r = await loadPrivateCharacterBytes(answer({ status: 200, data: glb(), headers: { 'x-character-sha256': '0'.repeat(64) } }));
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/sha256/);
  });

  it('loads when the bytes match the pinned sha256', async () => {
    const body = glb();
    const r = await loadPrivateCharacterBytes(answer({ status: 200, data: body, headers: { 'x-character-sha256': await sha(body), 'x-character-name': 'Michelle' } }));
    expect(r.ok).toBe(true);
    if (r.ok) expect(r.name).toBe('Michelle');
  });

  it('says when the viewer is not allowed', async () => {
    const r = await loadPrivateCharacterBytes(answer(Object.assign(new Error('x'), { response: { status: 403 } })));
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/superadmin/);
  });
});

describe('PresenceCharacter shows which character is in use', () => {
  it('with neither file on the host, draws the built-in figure and names both reasons', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html></html>', { status: 404 })));
    vi.doMock('../hooks/useApi', () => ({ api: { get: vi.fn(async () => { throw Object.assign(new Error('nf'), { response: { status: 404 } }); }) } }));
    const { render, screen, waitFor } = await import('@testing-library/react');
    const { createElement } = await import('react');
    const { PresenceCharacter } = await import('../hub/character/PresenceCharacter');
    const presence = { state: 'idle', tone: 'ok', headline: 'Standing by', detail: '', reason: 'idle', micOpen: false, visionLive: false } as never;
    render(createElement(PresenceCharacter, { presence, reducedMotion: true, size: 200, webgl: true, fallback: createElement('div', null, 'builtin-figure') }));
    expect(screen.getByText('builtin-figure')).toBeTruthy();
    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/built-in figure.*Mixamo-derived.*not installed.*Rose/s));
  });
});
