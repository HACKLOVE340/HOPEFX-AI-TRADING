/**
 * Gate B item d: "speaking" ends when the audio ends, and starts when it starts.
 *
 * Nuplex's `output_audio.done` rule (R-92, GATE_A_REPORT §5b): the presence is
 * speaking while sound is coming out, not while a response is being produced.
 * The cloud path marked the presence speaking as soon as an Audio element was
 * created, before the browser had played a single sample (and before an
 * autoplay refusal could fail it). Now the speaking frame starts on the
 * element's `playing` event and ends on `ended`.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';

vi.mock('../hooks/useApi', () => ({
  voiceApi: {
    status: vi.fn().mockResolvedValue({ data: { tts_available: true, stt_available: false } }),
    tts: vi.fn(),
    stt: vi.fn(),
  },
}));

import { voiceApi } from '../hooks/useApi';
import { useVoice } from '../hooks/useVoice';
import { resetVoicePlayback } from '../hub/voicePlayback';
import { currentSpeech, resetSpeechBus } from '../hub/speechBus';

class FakeAudio {
  static last: FakeAudio | null = null;
  onplaying: (() => void) | null = null;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeupdate: (() => void) | null = null;
  duration = NaN;
  currentTime = 0;
  constructor(public src: string) {
    FakeAudio.last = this;
  }
  play() {
    return new Promise<void>(() => {}); // the browser has not started playing yet
  }
  pause() {}
  removeAttribute() {}
  load() {}
}

describe('speaking follows the audio', () => {
  beforeEach(() => {
    resetVoicePlayback();
    resetSpeechBus();
    FakeAudio.last = null;
    vi.stubGlobal('Audio', FakeAudio);
    URL.createObjectURL = (() => 'blob:x') as typeof URL.createObjectURL;
    URL.revokeObjectURL = (() => {}) as typeof URL.revokeObjectURL;
    vi.mocked(voiceApi.tts).mockResolvedValue({ data: new Blob(['x']) } as never);
  });

  it('is not speaking until the audio is actually playing, and stops when it ends', async () => {
    const { result } = renderHook(() => useVoice());
    await act(async () => {
      result.current.speak('a reply');
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    expect(FakeAudio.last).not.toBeNull();
    expect(currentSpeech().speaking).toBe(false);
    expect(result.current.speaking).toBe(false);

    act(() => FakeAudio.last!.onplaying?.());
    expect(currentSpeech().speaking).toBe(true);
    expect(result.current.speaking).toBe(true);

    act(() => FakeAudio.last!.onended?.());
    expect(currentSpeech().speaking).toBe(false);
    expect(result.current.speaking).toBe(false);
  });
});
