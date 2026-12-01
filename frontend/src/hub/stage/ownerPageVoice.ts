/**
 * hub/stage/ownerPageVoice.ts — speaks the owner page's captions with the local
 * Kokoro-82M (owner decision 2026-12-01; optional, off by default).
 *
 * The page writes what the character says into its `#caption` element. With the
 * Voice toggle on, the loader watches that element and, for each new caption,
 * asks `GET /api/presence/voice/speak` (superadmin only; local synthesis, no
 * network) for WAV audio and plays it through Web Audio. Web Audio is used
 * because the app's policy sends `media-src 'none'`.
 *
 * Playback claims the one page-wide voice lease (`voicePlayback.ts`, R-91), so
 * a barge-in, another speaker or another tab stops it, and a caption whose
 * audio arrives after another speaker has claimed the voice is dropped. The
 * speech bus says "speaking" only from the moment the audio source starts, and
 * goes silent when it ends or is stopped (R-45: state from real media events).
 */

import { publishSpeech, SILENT } from '../speechBus';
import { claimVoicePlayback } from '../voicePlayback';

export const OWNER_PAGE_VOICE_URL = '/api/presence/voice/speak?text=';
export const OWNER_PAGE_VOICE_STATUS_URL = '/api/presence/voice/status';
const OWNER = 'owner-page-voice';
const MAX_CHARS = 400;

interface SourceLike { buffer: unknown; onended: null | (() => void); connect(dest: unknown): void; start(): void; stop(): void }
export interface AudioLike {
  state: string;
  destination: unknown;
  resume(): Promise<void>;
  decodeAudioData(data: ArrayBuffer): Promise<unknown>;
  createBufferSource(): SourceLike;
}
interface ResponseLike { ok: boolean; status: number; arrayBuffer(): Promise<ArrayBuffer>; json?(): Promise<{ detail?: string }> }
type Fetcher = (url: string, init: { credentials: 'same-origin'; headers: Record<string, string> }) => Promise<ResponseLike>;

/**
 * Speak one caption. Resolves to null when it played (or was legitimately
 * superseded), or to the reason it could not.
 */
export async function speakCaption(text: string, deps: { ctx: AudioLike; fetcher?: Fetcher }): Promise<string | null> {
  const line = text.replace(/\s+/g, ' ').trim().slice(0, MAX_CHARS);
  if (!line) return null;
  let source: SourceLike | null = null;
  const lease = claimVoicePlayback(OWNER, () => { try { source?.stop(); } catch { /* already stopped */ } });
  const fetcher: Fetcher = deps.fetcher ?? ((u, i) => fetch(u, i) as unknown as Promise<ResponseLike>);
  try {
    const r = await fetcher(OWNER_PAGE_VOICE_URL + encodeURIComponent(line), { credentials: 'same-origin', headers: { Accept: 'audio/wav' } });
    if (!r.ok) {
      let detail = `voice unavailable (HTTP ${r.status})`;
      try { const b = r.json ? await r.json() : null; if (b && b.detail) detail = b.detail; } catch { /* no body */ }
      lease.release();
      return detail;
    }
    const data = await r.arrayBuffer();
    if (!lease.isCurrent()) return null; // someone else spoke or the user barged in
    if (deps.ctx.state !== 'running') await deps.ctx.resume();
    const buffer = await deps.ctx.decodeAudioData(data);
    if (!lease.isCurrent()) return null;
    const src = deps.ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(deps.ctx.destination);
    src.onended = () => { publishSpeech(SILENT, lease); lease.release(); };
    source = src;
    src.start();
    publishSpeech({ utterance: line, progress: null, speaking: true }, lease);
    return null;
  } catch {
    if (lease.isCurrent()) { publishSpeech(SILENT, lease); lease.release(); }
    return 'voice playback failed';
  }
}

/** Call `say` for each new, non-empty caption the page writes. Returns a stop function. */
export function watchCaption(doc: Document, say: (text: string) => void): () => void {
  const el = doc.getElementById('caption');
  if (!el) return () => undefined;
  let last = (el.textContent || '').trim();
  const view = doc.defaultView as (Window & typeof globalThis) | null;
  const Observer = view?.MutationObserver ?? MutationObserver;
  const obs = new Observer(() => {
    const now = (el.textContent || '').trim();
    if (now && now !== last) { last = now; say(now); }
    if (!now) last = '';
  });
  obs.observe(el, { childList: true, characterData: true, subtree: true });
  return () => obs.disconnect();
}
