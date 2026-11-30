/** The voice hook feeds the turn recorder from its real events (recogniser final, audio playing). */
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
import { exportTurns, resetTurns } from '../hub/turnRecorder';

class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = '';
  continuous = false;
  interimResults = false;
  onresult: ((e: unknown) => void) | null = null;
  onerror: ((e: unknown) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();
  constructor() {
    FakeRecognition.last = this;
  }
}
class FakeAudio {
  static last: FakeAudio | null = null;
  onplaying: (() => void) | null = null;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeupdate: (() => void) | null = null;
  constructor() {
    FakeAudio.last = this;
  }
  play() {
    return new Promise<void>(() => {});
  }
  pause() {}
  removeAttribute() {}
  load() {}
}

describe('turns are recorded from the voice', () => {
  beforeEach(() => {
    resetTurns();
    resetVoicePlayback();
    vi.stubGlobal('SpeechRecognition', FakeRecognition);
    vi.stubGlobal('Audio', FakeAudio);
    URL.createObjectURL = (() => 'blob:x') as typeof URL.createObjectURL;
    URL.revokeObjectURL = (() => {}) as typeof URL.revokeObjectURL;
    vi.mocked(voiceApi.tts).mockResolvedValue({ data: new Blob(['x']) } as never);
  });

  it('a final recognition result then reply audio playing is one recorded turn', async () => {
    const { result } = renderHook(() => useVoice());
    act(() => result.current.startListening(() => {}));
    act(() =>
      FakeRecognition.last!.onresult?.({ resultIndex: 0, results: { 0: { 0: { transcript: 'hi' }, isFinal: true }, length: 1 } }),
    );
    await act(async () => {
      result.current.speak('hello');
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    act(() => FakeAudio.last!.onplaying?.());
    const turns = exportTurns();
    expect(turns).toHaveLength(1);
    const turn = turns[0]!;
    expect(turn.reply_start_ms).not.toBeNull();
    expect(turn.reply_start_ms! >= turn.user_end_ms).toBe(true);
  });
});
