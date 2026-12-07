/**
 * pipecat smart-turn v3.2 end-of-turn detection: in the browser first, our
 * own server second (owner, 2026-11-30). BSD-2-Clause; measured 92.4% on
 * 3,153 labelled test clips against the silence rule's 50.4%
 * (docs/audit/evidence/smart-turn-v3.2-test-shard-2026-11-30.json).
 *
 * The model is not committed: `python scripts/fetch_presence_models.py`
 * places it at `frontend/public/presence/` (gitignored), and this module
 * refuses it unless its sha256 is the pin. If the browser cannot run it,
 * the audio goes to our own host's route (never further); if that fails too
 * the answer is unknown, and the caller keeps its silence rule.
 */
import { N_FRAMES, N_MELS, whisperLogMel } from './smartTurnFeatures';

export const SMART_TURN_ASSET = {
  url: '/presence/smart-turn-v3.2-cpu.onnx',
  sourceUrl:
    'https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/smart-turn-v3.2-cpu.onnx',
  sha256: '2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f', // pragma: allowlist secret
  size: 8679182,
  licence: 'BSD-2-Clause' as const,
  attribution: 'Smart Turn v3, Daily (pipecat-ai), BSD-2-Clause',
};

export const THRESHOLD = 0.5;
/** Where `scripts/fetch_presence_models.py` puts onnxruntime-web's wasm (same origin; no CDN). */
export const ORT_WASM_PATH = '/presence/ort/';

export interface TurnVerdict {
  complete: boolean | null;
  probability: number | null;
  source: 'browser' | 'server' | 'none';
}

interface Session {
  run(feeds: Record<string, unknown>): Promise<Record<string, { data: ArrayLike<number> }>>;
}

export interface SmartTurnDeps {
  fetchModel: () => Promise<ArrayBuffer>;
  sha256: (bytes: ArrayBuffer) => Promise<string>;
  createSession: (bytes: ArrayBuffer, features: Float32Array) => Promise<Session>;
  serverPredict: (audio: Float32Array) => Promise<{ complete: boolean; probability: number }>;
  /** Builds the runtime's input from the features; default is a plain object for tests. */
  makeInput?: (features: Float32Array) => unknown;
}

export function createSmartTurn(deps: SmartTurnDeps) {
  let session: Promise<Session | null> | null = null;

  const load = (features: Float32Array) => {
    if (!session) {
      session = (async () => {
        try {
          const bytes = await deps.fetchModel();
          if ((await deps.sha256(bytes)) !== SMART_TURN_ASSET.sha256) return null;
          return await deps.createSession(bytes, features);
        } catch {
          return null;
        }
      })();
    }
    return session;
  };

  async function predict(audio16k: Float32Array): Promise<TurnVerdict> {
    const features = whisperLogMel(audio16k);
    const s = await load(features);
    if (s) {
      try {
        const input = deps.makeInput ? deps.makeInput(features) : { data: features, dims: [1, N_MELS, N_FRAMES] };
        const out = await s.run({ input_features: input });
        const p = Number(out.logits?.data[0]);
        if (Number.isFinite(p)) return { complete: p > THRESHOLD, probability: p, source: 'browser' };
      } catch {
        /* fall through to the server */
      }
    }
    try {
      const r = await deps.serverPredict(audio16k);
      return { complete: r.complete, probability: r.probability, source: 'server' };
    } catch {
      return { complete: null, probability: null, source: 'none' };
    }
  }

  return { predict };
}


async function sha256Hex(bytes: ArrayBuffer): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new Uint8Array(bytes));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, '0')).join('');
}

/** The production wiring: pinned model from this host, onnxruntime-web (wasm, 1 thread), our route as fallback. */
export function defaultSmartTurn(post: (url: string, body: ArrayBuffer) => Promise<{ complete: boolean; probability: number }>) {
  let ortMod: typeof import('onnxruntime-web') | null = null;
  return createSmartTurn({
    fetchModel: async () => {
      const r = await fetch(SMART_TURN_ASSET.url);
      if (!r.ok) throw new Error(`model ${r.status}`);
      return r.arrayBuffer();
    },
    sha256: sha256Hex,
    createSession: async (bytes) => {
      ortMod = await import('onnxruntime-web');
      ortMod.env.wasm.wasmPaths = ORT_WASM_PATH;
      ortMod.env.wasm.numThreads = 1;
      const s = await ortMod.InferenceSession.create(new Uint8Array(bytes), { executionProviders: ['wasm'] });
      return s as unknown as { run(f: Record<string, unknown>): Promise<Record<string, { data: ArrayLike<number> }>> };
    },
    makeInput: (features) => new ortMod!.Tensor('float32', features, [1, N_MELS, N_FRAMES]),
    serverPredict: (audio) => post('/presence/smart-turn', audio.slice(Math.max(0, audio.length - 8 * 16000)).buffer as ArrayBuffer),
  });
}
