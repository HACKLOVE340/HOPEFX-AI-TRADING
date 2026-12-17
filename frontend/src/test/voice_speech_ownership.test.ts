/**
 * Voice speech ownership: a cancelled, unmounted or preempted hook never
 * starts, restarts or cancels another hook's speech.
 *
 * Ported from the October branch. Main already enforces this through the
 * playback lease (hub/voicePlayback) and the speech bus. Main also holds that
 * speaking starts when sound starts (R-45: utterance onstart / audio
 * onplaying), so the browser stubs here fire those events, as a real engine
 * would, instead of treating a handed-over utterance as speech.
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({ status: vi.fn(), tts: vi.fn() }));
vi.mock('../hooks/useApi', () => ({ voiceApi: api }));
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
async function flush() { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); }

describe('voice speech ownership', () => {
  let play: ReturnType<typeof vi.fn>;
  let spoken: ReturnType<typeof vi.fn>;
  let speechCancel: ReturnType<typeof vi.fn>;
  let audioInstances: Array<{ pause: ReturnType<typeof vi.fn>; onended: (() => void) | null }>;
  beforeEach(() => {
    vi.resetModules();
    api.status.mockReset();
    api.tts.mockReset();
    play = vi.fn().mockResolvedValue(undefined);
    spoken = vi.fn((u: { onstart?: () => void }) => { u.onstart?.(); });
    speechCancel = vi.fn();
    audioInstances = [];
    vi.stubGlobal('speechSynthesis', { cancel: speechCancel, speak: spoken, getVoices: () => [] });
    vi.stubGlobal('SpeechSynthesisUtterance', class { onstart: (() => void) | null = null; constructor(public text: string) {} });
    vi.stubGlobal('Audio', class {
      src = ''; duration = 1; currentTime = 0;
      ontimeupdate = null; onended: (() => void) | null = null; onerror = null;
      onplaying: (() => void) | null = null;
      play = () => { const p = (play as unknown as () => Promise<void>)(); this.onplaying?.(); return p; };
      pause = vi.fn();
      constructor(src: string) { this.src = src; audioInstances.push(this); }
    });
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:voice-test');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('does not restart cancelled speech after a delayed availability probe', async () => {
    const probe = deferred<{ data: { tts_available: boolean } }>();
    api.status.mockReturnValue(probe.promise);
    api.tts.mockResolvedValue({ data: new Blob(['audio']) });
    const { useVoice } = await import('../hooks/useVoice');
    const { result } = renderHook(() => useVoice());
    act(() => { result.current.speak('old answer'); result.current.cancelSpeak(); });
    await act(async () => { probe.resolve({ data: { tts_available: true } }); await flush(); });
    expect(api.tts).not.toHaveBeenCalled();
    expect(play).not.toHaveBeenCalled();
    expect(spoken).not.toHaveBeenCalled();
  });

  it('does not play a cloud response that arrives after cancellation', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    const audio = deferred<{ data: Blob }>();
    api.tts.mockReturnValue(audio.promise);
    const { useVoice } = await import('../hooks/useVoice');
    const { result } = renderHook(() => useVoice());
    await act(async () => { result.current.speak('old answer'); await flush(); });
    expect(api.tts).toHaveBeenCalledTimes(1);
    act(() => result.current.cancelSpeak());
    await act(async () => { audio.resolve({ data: new Blob(['audio']) }); await flush(); });
    expect(play).not.toHaveBeenCalled();
    expect(result.current.speaking).toBe(false);
  });

  it('does not fall back to browser speech after a cancelled request fails', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    const audio = deferred<{ data: Blob }>();
    api.tts.mockReturnValue(audio.promise);
    const { useVoice } = await import('../hooks/useVoice');
    const { result } = renderHook(() => useVoice());
    await act(async () => { result.current.speak('old answer'); await flush(); });
    act(() => result.current.cancelSpeak());
    await act(async () => { audio.reject(new Error('offline')); await flush(); });
    expect(spoken).not.toHaveBeenCalled();
  });

  it('does not start pending speech after unmount', async () => {
    const probe = deferred<{ data: { tts_available: boolean } }>();
    api.status.mockReturnValue(probe.promise);
    const { useVoice } = await import('../hooks/useVoice');
    const { result, unmount } = renderHook(() => useVoice());
    act(() => result.current.speak('old answer'));
    unmount();
    await act(async () => { probe.resolve({ data: { tts_available: true } }); await flush(); });
    expect(api.tts).not.toHaveBeenCalled();
    expect(play).not.toHaveBeenCalled();
    expect(spoken).not.toHaveBeenCalled();
  });

  it('lets a newer hook preempt browser speech without allowing the old hook to cancel it', async () => {
    api.status.mockResolvedValue({ data: { tts_available: false } });
    const { useVoice } = await import('../hooks/useVoice');
    const { currentSpeech, resetSpeechBus } = await import('../hub/speechBus');
    resetSpeechBus();
    const first = renderHook(() => useVoice());
    const second = renderHook(() => useVoice());

    await act(async () => { first.result.current.speak('first answer'); await flush(); });
    expect(first.result.current.speaking).toBe(true);
    expect(currentSpeech()).toMatchObject({ utterance: 'first answer', speaking: true });
    const cancelsBeforePreemption = speechCancel.mock.calls.length;

    await act(async () => { second.result.current.speak('second answer'); await flush(); });
    expect(speechCancel.mock.calls.length).toBeGreaterThan(cancelsBeforePreemption);
    expect(first.result.current.speaking).toBe(false);
    expect(second.result.current.speaking).toBe(true);
    expect(currentSpeech()).toMatchObject({ utterance: 'second answer', speaking: true });
    const cancelsBeforeOldCleanup = speechCancel.mock.calls.length;

    act(() => first.result.current.cancelSpeak());
    first.unmount();
    expect(speechCancel).toHaveBeenCalledTimes(cancelsBeforeOldCleanup);
    expect(second.result.current.speaking).toBe(true);
    expect(currentSpeech()).toMatchObject({ utterance: 'second answer', speaking: true });

    act(() => second.result.current.cancelSpeak());
    expect(second.result.current.speaking).toBe(false);
    expect(currentSpeech()).toEqual({ utterance: '', progress: null, speaking: false });
    second.unmount();
  });

  it('preempts cloud playback and ignores the old hook response after ownership changes', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    const oldAudio = deferred<{ data: Blob }>();
    const newAudio = deferred<{ data: Blob }>();
    api.tts.mockReturnValueOnce(oldAudio.promise).mockReturnValueOnce(newAudio.promise);
    const { useVoice } = await import('../hooks/useVoice');
    const { currentSpeech, resetSpeechBus } = await import('../hub/speechBus');
    resetSpeechBus();
    const first = renderHook(() => useVoice());
    const second = renderHook(() => useVoice());

    await act(async () => { first.result.current.speak('old cloud answer'); await flush(); });
    await act(async () => { second.result.current.speak('new cloud answer'); await flush(); });
    expect(api.tts).toHaveBeenCalledTimes(2);

    await act(async () => {
      oldAudio.resolve({ data: new Blob(['old']) });
      await flush();
    });
    expect(audioInstances).toHaveLength(0);
    expect(currentSpeech()).toEqual({ utterance: '', progress: null, speaking: false });

    await act(async () => {
      newAudio.resolve({ data: new Blob(['new']) });
      await flush();
    });
    expect(audioInstances).toHaveLength(1);
    expect(second.result.current.speaking).toBe(true);
    expect(currentSpeech()).toMatchObject({ utterance: 'new cloud answer', speaking: true });
    first.unmount();
    expect(second.result.current.speaking).toBe(true);
    expect(audioInstances[0]?.pause).not.toHaveBeenCalled();
    second.unmount();
  });

  it('stops the old cloud element on preemption but not when the old hook later unmounts', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    api.tts.mockResolvedValue({ data: new Blob(['audio']) });
    const { useVoice } = await import('../hooks/useVoice');
    const { currentSpeech, resetSpeechBus } = await import('../hub/speechBus');
    resetSpeechBus();
    const first = renderHook(() => useVoice());
    const second = renderHook(() => useVoice());

    await act(async () => { first.result.current.speak('old cloud playback'); await flush(); });
    const oldAudio = audioInstances[0];
    expect(oldAudio).toBeDefined();

    await act(async () => { second.result.current.speak('new cloud playback'); await flush(); });
    const newAudio = audioInstances[1];
    expect(newAudio).toBeDefined();
    expect(oldAudio?.pause).toHaveBeenCalledTimes(1);
    expect(currentSpeech()).toMatchObject({ utterance: 'new cloud playback', speaking: true });

    act(() => first.result.current.cancelSpeak());
    first.unmount();
    expect(newAudio?.pause).not.toHaveBeenCalled();
    expect(second.result.current.speaking).toBe(true);
    expect(currentSpeech()).toMatchObject({ utterance: 'new cloud playback', speaking: true });
    second.unmount();
  });

  it('releases the ended cloud element and shared playback lease', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    api.tts.mockResolvedValue({ data: new Blob(['audio']) });
    const { useVoice } = await import('../hooks/useVoice');
    const { currentSpeech, resetSpeechBus } = await import('../hub/speechBus');
    resetSpeechBus();
    const first = renderHook(() => useVoice());
    const second = renderHook(() => useVoice());

    await act(async () => { first.result.current.speak('finished cloud playback'); await flush(); });
    const endedAudio = audioInstances[0];
    expect(endedAudio?.onended).toBeTypeOf('function');

    await act(async () => { endedAudio?.onended?.(); await flush(); });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:voice-test');
    expect(currentSpeech()).toEqual({ utterance: '', progress: null, speaking: false });
    // Main stops (pauses) its own element as it ends; what matters is that a
    // later speaker never reaches back into the released element.
    const pausesAtEnd = endedAudio?.pause.mock.calls.length ?? 0;

    await act(async () => { second.result.current.speak('new playback after end'); await flush(); });
    expect(endedAudio?.pause).toHaveBeenCalledTimes(pausesAtEnd);
    expect(second.result.current.speaking).toBe(true);
    first.unmount();
    second.unmount();
  });

  it('revokes a cloud object URL when Audio construction throws before fallback', async () => {
    api.status.mockResolvedValue({ data: { tts_available: true } });
    api.tts.mockResolvedValue({ data: new Blob(['audio']) });
    vi.stubGlobal('Audio', class { constructor() { throw new Error('audio unavailable'); } });
    const { useVoice } = await import('../hooks/useVoice');
    const { result } = renderHook(() => useVoice());

    await act(async () => { result.current.speak('fallback after constructor failure'); await flush(); });

    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:voice-test');
    expect(spoken).toHaveBeenCalled();
    expect(result.current.speaking).toBe(true);
  });
});
