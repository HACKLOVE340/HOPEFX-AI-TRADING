import { describe, it, expect, vi } from 'vitest';
import { SMART_TURN_ASSET, createSmartTurn } from '../hub/smartTurn';

const goodBytes = new Uint8Array([1, 2, 3]).buffer;

function deps(overrides: Partial<Parameters<typeof createSmartTurn>[0]> = {}) {
  return {
    fetchModel: vi.fn(async () => goodBytes),
    sha256: vi.fn(async () => SMART_TURN_ASSET.sha256),
    createSession: vi.fn(async () => ({ run: vi.fn(async () => ({ logits: { data: new Float32Array([0.83]) } })) })),
    serverPredict: vi.fn(async () => ({ complete: false, probability: 0.2 })),
    ...overrides,
  };
}

describe('smart-turn in the browser, with our server as the fallback', () => {
  it('pins the model with its licence and serves it from this host', () => {
    expect(SMART_TURN_ASSET.url.startsWith('/presence/')).toBe(true);
    expect(SMART_TURN_ASSET.licence).toBe('BSD-2-Clause');
    expect(SMART_TURN_ASSET.sha256).toMatch(/^2bb02631/);
  });

  it('runs in the browser when the pinned model loads', async () => {
    const d = deps();
    const st = createSmartTurn(d);
    const r = await st.predict(new Float32Array(16000));
    expect(r).toEqual({ complete: true, probability: expect.closeTo(0.83, 5), source: 'browser' });
    expect(d.serverPredict).not.toHaveBeenCalled();
  });

  it('refuses a model whose hash is not the pin and falls back to the server', async () => {
    const d = deps({ sha256: vi.fn(async () => 'deadbeef') });
    const r = await createSmartTurn(d).predict(new Float32Array(16000));
    expect(d.createSession).not.toHaveBeenCalled();
    expect(r.source).toBe('server');
  });

  it('falls back to the server when the browser runtime fails', async () => {
    const d = deps({ createSession: vi.fn(async () => { throw new Error('no wasm'); }) });
    const r = await createSmartTurn(d).predict(new Float32Array(16000));
    expect(r).toEqual({ complete: false, probability: 0.2, source: 'server' });
  });

  it('answers unknown, never complete, when both fail', async () => {
    const d = deps({ createSession: vi.fn(async () => { throw new Error('x'); }), serverPredict: vi.fn(async () => { throw new Error('y'); }) });
    const r = await createSmartTurn(d).predict(new Float32Array(16000));
    expect(r).toEqual({ complete: null, probability: null, source: 'none' });
  });

  it('loads the model once', async () => {
    const d = deps();
    const st = createSmartTurn(d);
    await st.predict(new Float32Array(10));
    await st.predict(new Float32Array(10));
    expect(d.fetchModel).toHaveBeenCalledTimes(1);
  });
});

describe('the browser runtime is served from this host', () => {
  it('points onnxruntime-web at same-origin wasm, never a CDN', async () => {
    const { ORT_WASM_PATH } = await import('../hub/smartTurn');
    expect(ORT_WASM_PATH).toBe('/presence/ort/');
  });
});
