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
  beforeEach(() => {
    vi.resetModules();
    api.status.mockReset();
    api.tts.mockReset();
    play = vi.fn().mockResolvedValue(undefined);
    spoken = vi.fn();
    vi.stubGlobal('speechSynthesis', { cancel: vi.fn(), speak: spoken });
    vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(public text: string) {} });
    vi.stubGlobal('Audio', class {
      src = ''; duration = 1; currentTime = 0;
      ontimeupdate = null; onended = null; onerror = null;
      play = play; pause = vi.fn();
      constructor(src: string) { this.src = src; }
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
});
