import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { HEAD_MODES, expressionFor } from '../hub/headModes';
import { vrmExpressionWeights, VRM_EMOTIONS } from '../hub/character/vrmFace';
import { ROSE } from '../hub/character/roseAsset';
import { loadRoseBytes } from '../hub/character/loadRose';

const still = (mode: (typeof HEAD_MODES)[number]) => expressionFor(mode, { time: 0, severity: 0.5, reducedMotion: true });

function glb(json: object): ArrayBuffer {
  const enc = new TextEncoder().encode(JSON.stringify(json));
  const pad = (4 - (enc.length % 4)) % 4;
  const len = 12 + 8 + enc.length + pad;
  const buf = new ArrayBuffer(len);
  const v = new DataView(buf);
  v.setUint32(0, 0x46546c67, true);
  v.setUint32(4, 2, true);
  v.setUint32(8, len, true);
  v.setUint32(12, enc.length + pad, true);
  v.setUint32(16, 0x4e4f534a, true);
  const u = new Uint8Array(buf);
  u.set(enc, 20);
  for (let i = 0; i < pad; i++) u[20 + enc.length + i] = 0x20;
  return buf;
}

async function sha(buf: ArrayBuffer): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new Uint8Array(buf));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

describe('Rose asset manifest', () => {
  it('records the source, sha256 and CC0 licence', () => {
    expect(ROSE.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(ROSE.sourceUrl).toMatch(/^https:\/\/arweave\.net\/raw\//);
    expect(ROSE.licence).toBe('CC0-1.0');
    expect(ROSE.author).toBe('Polygonal Mind');
    expect(ROSE.url).toBe('/presence/rose.vrm');
  });
});

describe('VRM face mapping', () => {
  it('opens the mouth on the measured vowel only while speaking', () => {
    const talk = vrmExpressionWeights({ mode: 'speaking', expression: still('speaking'), blink: 0, speech: { utterance: 'ah', progress: 0.1, speaking: true } });
    expect(talk.aa).toBeGreaterThan(0.9);
    const quiet = vrmExpressionWeights({ mode: 'awareness', expression: still('awareness'), blink: 0, speech: { utterance: 'ah', progress: 0.1, speaking: false } });
    for (const v of ['aa', 'ih', 'ou', 'ee', 'oh'] as const) expect(quiet[v]).toBe(0);
  });

  it('maps o and u to their own visemes', () => {
    const o = vrmExpressionWeights({ mode: 'speaking', expression: still('speaking'), blink: 0, speech: { utterance: 'o', progress: 0, speaking: true } });
    const u = vrmExpressionWeights({ mode: 'speaking', expression: still('speaking'), blink: 0, speech: { utterance: 'u', progress: 0, speaking: true } });
    expect(o.oh).toBeGreaterThan(o.aa);
    expect(u.ou).toBeGreaterThan(u.aa);
  });

  it('blinks from the blink clock and closes lids by the mode', () => {
    expect(vrmExpressionWeights({ mode: 'awareness', expression: still('awareness'), blink: 1, speech: null }).blink).toBe(1);
    expect(vrmExpressionWeights({ mode: 'dormant', expression: still('dormant'), blink: 0, speech: null }).blink).toBeCloseTo(0.82);
  });

  it('never wears a smile no measurement supports', () => {
    for (const m of HEAD_MODES) {
      const w = vrmExpressionWeights({ mode: m, expression: still(m), blink: 0, speech: null });
      expect(w.happy).toBe(0);
      for (const e of VRM_EMOTIONS) expect(w[e]).toBeGreaterThanOrEqual(0);
    }
  });

  it('alarm raises the brows, worry lowers them', () => {
    expect(vrmExpressionWeights({ mode: 'panicking', expression: still('panicking'), blink: 0, speech: null }).surprised).toBeGreaterThan(0.3);
    expect(vrmExpressionWeights({ mode: 'worried', expression: still('worried'), blink: 0, speech: null }).sad).toBeGreaterThan(0.3);
  });
});

describe('loading Rose', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('names the fetch script when the file is not on this host', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('nope', { status: 404 })));
    const r = await loadRoseBytes();
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/fetch_presence_character\.py/);
  });

  it('treats an HTML page served in place of the file as not fetched, not as a forgery', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<!doctype html><html></html>', { status: 200, headers: { 'content-type': 'text/html' } })));
    const r = await loadRoseBytes();
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/fetch_presence_character\.py/);
  });

  it('refuses bytes that are not the pinned file', async () => {
    const body = glb({ extensions: { VRM: { meta: { licenseName: 'CC0' } } } });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status: 200 })));
    const r = await loadRoseBytes();
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/sha256/);
  });

  it('refuses a pinned file whose own licence is not CC0', async () => {
    const body = glb({ extensions: { VRM: { meta: { licenseName: 'CC_BY' } } } });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status: 200 })));
    const r = await loadRoseBytes({ ...ROSE, sha256: await sha(body) });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/not CC0/);
  });

  it('accepts a pinned CC0 file', async () => {
    const body = glb({ extensions: { VRM: { meta: { licenseName: 'CC0' } } } });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status: 200 })));
    const r = await loadRoseBytes({ ...ROSE, sha256: await sha(body) });
    expect(r.ok).toBe(true);
  });
});

describe('fallback', () => {
  it('shows the built-in figure and says why when Rose cannot load', async () => {
    vi.doMock('../hub/character/loadRose', () => ({
      loadRose: async () => ({ ok: false, reason: 'Rose is not on this host' }),
      loadRoseBytes: async () => ({ ok: false, reason: 'x' }),
    }));
    // The owner's private Mixamo file is tried first (owner decision
    // 2026-12-01); here it is not installed, so the order reaches Rose.
    vi.doMock('../hooks/useApi', () => ({ api: { get: async () => { throw Object.assign(new Error('nf'), { response: { status: 404 } }); } } }));
    const { PresenceCharacter } = await import('../hub/character/PresenceCharacter');
    render(
      <PresenceCharacter
        presence={{ state: 'idle', tone: 'ok', intensity: 0.2, reason: 'All quiet', riskHeadroom: null } as never}
        reducedMotion
        size={200}
        fallback={<div>BUILTIN</div>}
        webgl
      />,
    );
    await waitFor(() => expect(screen.getByText('BUILTIN')).toBeTruthy());
    await waitFor(() => expect(screen.getByText(/Rose is not on this host/)).toBeTruthy(), { timeout: 3000 });
    vi.doUnmock('../hub/character/loadRose');
    vi.doUnmock('../hooks/useApi');
  });
});
