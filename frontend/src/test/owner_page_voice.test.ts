/**
 * Voice for the owner page (owner decision 2026-12-01): the page's captions are
 * spoken by the local Kokoro-82M, off by default. Playback claims the one
 * page-wide voice lease (R-91), so a barge-in or another speaker stops it, and
 * the speech bus says "speaking" only once audio has actually started.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { speakCaption, watchCaption, OWNER_PAGE_VOICE_URL } from '../hub/stage/ownerPageVoice';
import { currentSpeech, resetSpeechBus } from '../hub/speechBus';
import { claimVoicePlayback, interruptVoicePlayback, resetVoicePlayback } from '../hub/voicePlayback';

afterEach(() => { resetSpeechBus(); resetVoicePlayback(); });

function fakeAudio() {
  const started: number[] = []; const stopped: number[] = [];
  let ended: (() => void) | null = null;
  const ctx = {
    state: 'running',
    currentTime: 0,
    destination: {},
    resume: vi.fn(async () => undefined),
    decodeAudioData: vi.fn(async () => ({ duration: 1.3 })),
    createBufferSource: () => {
      const src = {
        buffer: null as unknown, onended: null as null | (() => void),
        connect: vi.fn(),
        start: () => { started.push(1); ended = () => src.onended?.(); },
        stop: () => { stopped.push(1); src.onended?.(); },
      };
      return src;
    },
  };
  return { ctx, started, stopped, finish: () => ended?.() };
}
const okFetch = vi.fn(async () => ({ ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8) }));

describe('speaking a caption', () => {
  it('asks the local voice route for exactly that caption', async () => {
    const a = fakeAudio();
    await speakCaption('You asked why this route.', { ctx: a.ctx as never, fetcher: okFetch as never });
    expect(okFetch).toHaveBeenCalledWith(OWNER_PAGE_VOICE_URL + encodeURIComponent('You asked why this route.'), expect.objectContaining({ credentials: 'same-origin' }));
  });

  it('says speaking only once audio has started, and silent when it ends', async () => {
    const a = fakeAudio();
    let seenBeforeStart: boolean | null = null;
    const slowFetch = vi.fn(async () => { seenBeforeStart = currentSpeech().speaking; return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8) }; });
    await speakCaption('Headroom is one hundred percent.', { ctx: a.ctx as never, fetcher: slowFetch as never });
    expect(seenBeforeStart).toBe(false);
    expect(a.started).toHaveLength(1);
    expect(currentSpeech()).toMatchObject({ speaking: true, utterance: 'Headroom is one hundred percent.' });
    a.finish();
    expect(currentSpeech().speaking).toBe(false);
  });

  it('a barge-in stops the audio and the bus goes silent (R-91)', async () => {
    const a = fakeAudio();
    await speakCaption('I will not guess a reason.', { ctx: a.ctx as never, fetcher: okFetch as never });
    expect(interruptVoicePlayback({ cause: 'user' })).toBe(true);
    expect(a.stopped).toHaveLength(1);
    expect(currentSpeech().speaking).toBe(false);
  });

  it('another speaker claiming the voice first means nothing plays', async () => {
    const a = fakeAudio();
    const late = vi.fn(async () => { claimVoicePlayback('someone-else', () => undefined); return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8) }; });
    await speakCaption('Too late.', { ctx: a.ctx as never, fetcher: late as never });
    expect(a.started).toHaveLength(0);
    expect(currentSpeech().speaking).toBe(false);
  });

  it('a refused route (503 not installed) plays nothing and says so', async () => {
    const a = fakeAudio();
    const refused = vi.fn(async () => ({ ok: false, status: 503, json: async () => ({ detail: 'the pinned Kokoro files are not installed' }) }));
    const r = await speakCaption('Hello.', { ctx: a.ctx as never, fetcher: refused as never });
    expect(r).toMatch(/not installed/);
    expect(a.started).toHaveLength(0);
    expect(currentSpeech().speaking).toBe(false);
  });
});

describe('watching the page caption', () => {
  it('speaks each new caption once, and nothing after stop', async () => {
    const el = document.createElement('figcaption'); el.id = 'caption'; document.body.appendChild(el);
    const said: string[] = [];
    const stop = watchCaption(document, (t) => { said.push(t); });
    el.textContent = 'You asked why this route.';
    await Promise.resolve(); await new Promise((r) => setTimeout(r, 0));
    el.textContent = 'You asked why this route.';
    await new Promise((r) => setTimeout(r, 0));
    el.textContent = 'Opening the route panel.';
    await new Promise((r) => setTimeout(r, 0));
    stop();
    el.textContent = 'Not spoken.';
    await new Promise((r) => setTimeout(r, 0));
    expect(said).toEqual(['You asked why this route.', 'Opening the route panel.']);
    el.remove();
  });
});
