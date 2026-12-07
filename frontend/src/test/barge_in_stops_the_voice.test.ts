/**
 * Gate B item b: barge-in.
 *
 * Opening the microphone while the presence is speaking did not stop the
 * speech, and an issued cloud TTS request could not be cancelled
 * (`voiceApi.tts` took no AbortSignal), so a superseded reply was still
 * synthesised and billed. Now:
 *   - starting to listen stops whatever voice is playing and silences the bus;
 *   - losing the lease aborts the in-flight TTS request through its signal.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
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
import { claimVoicePlayback, ownsVoicePlayback, resetVoicePlayback } from '../hub/voicePlayback';
import { currentSpeech, publishSpeech, resetSpeechBus } from '../hub/speechBus';

class FakeRecognition {
  lang = '';
  continuous = false;
  interimResults = false;
  onresult: ((event: unknown) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();
}

describe('barge-in', () => {
  beforeEach(() => {
    resetVoicePlayback();
    resetSpeechBus();
    vi.mocked(voiceApi.tts).mockReset();
    vi.stubGlobal('SpeechRecognition', FakeRecognition);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('opening the microphone stops the voice that is playing and silences the bus', () => {
    const cancel = vi.fn();
    const lease = claimVoicePlayback('another-surface', cancel);
    publishSpeech({ utterance: 'reply', progress: null, speaking: true }, lease);
    const { result } = renderHook(() => useVoice());

    act(() => result.current.startListening(() => {}));

    expect(cancel).toHaveBeenCalledTimes(1);
    expect(ownsVoicePlayback('another-surface')).toBe(false);
    expect(currentSpeech().speaking).toBe(false);
  });

  it('losing the lease aborts the in-flight cloud TTS request', async () => {
    let seen: AbortSignal | undefined;
    vi.mocked(voiceApi.tts).mockImplementation(((_text: string, _voice?: string, opts?: { signal?: AbortSignal }) => {
      seen = opts?.signal;
      return new Promise(() => {}); // the provider never answers
    }) as never);
    vi.stubGlobal('Audio', class {});
    const { result } = renderHook(() => useVoice());

    await act(async () => {
      result.current.speak('a long reply');
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(seen).toBeDefined();
    expect(seen!.aborted).toBe(false);

    act(() => {
      claimVoicePlayback('someone-else', () => {});
    });
    expect(seen!.aborted).toBe(true);
  });
});
