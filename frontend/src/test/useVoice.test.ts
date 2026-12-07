/**
 * useVoice / voicePrefs — tests for browser-native and optional cloud voice
 * input plus the spoken-alerts preference. The key guarantee is graceful
 * degradation when neither speech transport is available.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';

// Cloud probe must resolve to "unavailable" so speak() falls back to Web Speech
// (which is itself absent in jsdom → ultimate no-op). No network in tests.
vi.mock('../hooks/useApi', () => ({
  voiceApi: {
    status: vi.fn().mockResolvedValue({ data: { tts_available: false, stt_available: false } }),
    tts: vi.fn(),
    stt: vi.fn(),
  },
}));

import { voiceApi } from '../hooks/useApi';
import { useVoice } from '../hooks/useVoice';
import { getVoiceAlerts, setVoiceAlerts, useVoiceAlerts } from '../lib/voicePrefs';
import { currentSpeech, resetSpeechBus } from '../hub/speechBus';
import { resetVoicePlayback } from '../hub/voicePlayback';

describe('useVoice — unsupported environment', () => {
  it('reports no STT/TTS support under jsdom', () => {
    const { result } = renderHook(() => useVoice());
    expect(result.current.sttSupported).toBe(false);
    expect(result.current.ttsSupported).toBe(false);
    expect(result.current.supported).toBe(false);
  });

  it('startListening / stopListening are safe no-ops', () => {
    const { result } = renderHook(() => useVoice());
    const onFinal = vi.fn();
    expect(() => act(() => result.current.startListening(onFinal))).not.toThrow();
    expect(result.current.listening).toBe(false);
    expect(onFinal).not.toHaveBeenCalled();
    expect(() => act(() => result.current.stopListening())).not.toThrow();
  });

  it('speak / cancelSpeak do not throw and ignore empty text', async () => {
    const { result } = renderHook(() => useVoice());
    await act(async () => {
      result.current.speak('');        // empty → ignored immediately
      result.current.speak('hello');   // cloud probe false → Web Speech (absent) → no-op
      await Promise.resolve();
    });
    expect(() => act(() => result.current.cancelSpeak())).not.toThrow();
    expect(result.current.speaking).toBe(false);
  });

  it('normalizes financial terms before handing text to Web Speech', async () => {
    const original = Object.getOwnPropertyDescriptor(window, 'speechSynthesis');
    const spoken: Array<{ text: string }> = [];
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: {
        cancel: vi.fn(),
        speak: (utterance: { text: string }) => spoken.push(utterance),
      },
    });
    class FakeUtterance {
      lang = '';
      onboundary: ((event: SpeechSynthesisEvent) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public text: string) {}
    }
    vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);

    try {
      const { result } = renderHook(() => useVoice());
      await act(async () => {
        result.current.speak('XAUUSD reached SL');
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(spoken).toHaveLength(1);
      expect(spoken[0]?.text).toBe('gold reached stop loss');
    } finally {
      if (original) Object.defineProperty(window, 'speechSynthesis', original);
      else Reflect.deleteProperty(window, 'speechSynthesis');
      vi.unstubAllGlobals();
    }
  });
});

describe('useVoice — recognition finalization', () => {
  class FakeRecognition {
    static latest: FakeRecognition | null = null;
    lang = '';
    continuous = false;
    interimResults = false;
    onresult: ((event: any) => void) | null = null;
    onerror: ((event: { error?: string }) => void) | null = null;
    onend: (() => void) | null = null;
    start = vi.fn();
    stop = vi.fn();
    abort = vi.fn();

    constructor() {
      FakeRecognition.latest = this;
    }

    interim(text: string) {
      this.onresult?.({
        resultIndex: 0,
        results: { 0: { 0: { transcript: text }, isFinal: false }, length: 1 },
      });
    }

    final(text: string) {
      this.onresult?.({
        resultIndex: 0,
        results: { 0: { 0: { transcript: text }, isFinal: true }, length: 1 },
      });
    }
  }

  beforeEach(() => {
    FakeRecognition.latest = null;
    vi.stubGlobal('SpeechRecognition', FakeRecognition);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('delivers the last heard phrase when recognition ends normally without a final flag', () => {
    const onFinal = vi.fn();
    const { result } = renderHook(() => useVoice());

    act(() => result.current.startListening(onFinal));
    const rec = FakeRecognition.latest;
    expect(rec).not.toBeNull();

    act(() => {
      rec!.interim('tell me about ancient Rome');
      rec!.onend?.();
    });

    expect(onFinal).toHaveBeenCalledTimes(1);
    expect(onFinal).toHaveBeenCalledWith('tell me about ancient Rome');
  });

  it('does not deliver an interim phrase after a recognition error', () => {
    const onFinal = vi.fn();
    const { result } = renderHook(() => useVoice());

    act(() => result.current.startListening(onFinal));
    const rec = FakeRecognition.latest;

    act(() => {
      rec!.interim('possibly misheard');
      rec!.onerror?.({ error: 'network' });
      rec!.onend?.();
    });

    expect(onFinal).not.toHaveBeenCalled();
  });

  it('delivers a real final result only once even when onend follows', () => {
    const onFinal = vi.fn();
    const { result } = renderHook(() => useVoice());

    act(() => result.current.startListening(onFinal));
    const rec = FakeRecognition.latest;

    act(() => {
      rec!.final('hello core');
      rec!.onend?.();
    });

    expect(onFinal).toHaveBeenCalledTimes(1);
    expect(onFinal).toHaveBeenCalledWith('hello core');
  });
});

describe('useVoice — mobile cloud recording fallback', () => {
  class FakeMediaRecorder {
    static latest: FakeMediaRecorder | null = null;
    static latestStream: MediaStream | null = null;
    static isTypeSupported = vi.fn(() => true);
    state: RecordingState = 'inactive';
    mimeType = 'audio/webm;codecs=opus';
    ondataavailable: ((event: BlobEvent) => void) | null = null;
    onerror: ((event: Event) => void) | null = null;
    onstop: (() => void) | null = null;
    start = vi.fn(() => { this.state = 'recording'; });
    stop = vi.fn(() => {
      this.state = 'inactive';
      this.ondataavailable?.({ data: new Blob(['audio'], { type: 'audio/webm' }) } as BlobEvent);
      this.onstop?.();
    });

    constructor(mediaStream: MediaStream, _options?: MediaRecorderOptions) {
      FakeMediaRecorder.latest = this;
      FakeMediaRecorder.latestStream = mediaStream;
    }
  }

  const originalMediaDevices = Object.getOwnPropertyDescriptor(navigator, 'mediaDevices');
  const track = { stop: vi.fn() };
  const stream = { getTracks: () => [track] } as unknown as MediaStream;
  const getUserMedia = vi.fn();

  beforeEach(() => {
    FakeMediaRecorder.latest = null;
    FakeMediaRecorder.latestStream = null;
    FakeMediaRecorder.isTypeSupported.mockClear();
    track.stop.mockClear();
    getUserMedia.mockReset().mockResolvedValue(stream);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    });
    vi.stubGlobal('MediaRecorder', FakeMediaRecorder);
    vi.mocked(voiceApi.status).mockResolvedValue({
      data: { tts_available: false, stt_available: true },
    } as never);
    vi.mocked(voiceApi.stt).mockResolvedValue({ data: { text: 'Check the market summary' } } as never);
    vi.mocked(voiceApi.stt).mockClear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalMediaDevices) Object.defineProperty(navigator, 'mediaDevices', originalMediaDevices);
    else Reflect.deleteProperty(navigator, 'mediaDevices');
    vi.mocked(voiceApi.status).mockResolvedValue({
      data: { tts_available: false, stt_available: false },
    } as never);
  });

  it('records only after activation, transcribes the clip, and returns text for review', async () => {
    const onFinal = vi.fn();
    const { result } = renderHook(() => useVoice());
    await waitFor(() => expect(result.current.sttMode).toBe('cloud'));

    await act(async () => {
      result.current.startListening(onFinal);
      await Promise.resolve();
    });
    expect(getUserMedia).toHaveBeenCalledTimes(1);
    expect(result.current.listening).toBe(true);
    expect(onFinal).not.toHaveBeenCalled();

    await act(async () => {
      result.current.stopListening();
      await Promise.resolve();
    });
    await waitFor(() => expect(onFinal).toHaveBeenCalledWith('Check the market summary'));

    expect(voiceApi.stt).toHaveBeenCalledWith(expect.any(Blob), 'voice-message.webm', 'chat');
    expect(result.current.transcript).toBe('Check the market summary');
    expect(result.current.transcribing).toBe(false);
    expect(track.stop).toHaveBeenCalledTimes(1);
  });

  it('releases the microphone and does not upload a partial clip on unmount', async () => {
    const { result, unmount } = renderHook(() => useVoice());
    await waitFor(() => expect(result.current.sttMode).toBe('cloud'));
    await act(async () => {
      result.current.startListening();
      await Promise.resolve();
    });

    unmount();

    expect(track.stop).toHaveBeenCalledTimes(1);
    expect(voiceApi.stt).not.toHaveBeenCalled();
  });

  it('ignores a delayed permission grant from a canceled capture after restart', async () => {
    const firstTrack = { stop: vi.fn() };
    const secondTrack = { stop: vi.fn() };
    const firstStream = { getTracks: () => [firstTrack] } as unknown as MediaStream;
    const secondStream = { getTracks: () => [secondTrack] } as unknown as MediaStream;
    let resolveFirst!: (stream: MediaStream) => void;
    const firstPermission = new Promise<MediaStream>((resolve) => { resolveFirst = resolve; });
    getUserMedia.mockReset()
      .mockReturnValueOnce(firstPermission)
      .mockResolvedValueOnce(secondStream);

    const { result, unmount } = renderHook(() => useVoice());
    await waitFor(() => expect(result.current.sttMode).toBe('cloud'));

    act(() => result.current.startListening());
    expect(getUserMedia).toHaveBeenCalledTimes(1);
    act(() => result.current.stopListening());
    act(() => result.current.startListening());
    await waitFor(() => expect(FakeMediaRecorder.latestStream).toBe(secondStream));

    await act(async () => {
      resolveFirst(firstStream);
      await Promise.resolve();
    });
    expect(firstTrack.stop).toHaveBeenCalledTimes(1);
    expect(secondTrack.stop).not.toHaveBeenCalled();
    unmount();
  });

  it('releases microphone tracks and skips upload when recording cannot be stopped', async () => {
    const { result } = renderHook(() => useVoice());
    await waitFor(() => expect(result.current.sttMode).toBe('cloud'));
    act(() => result.current.startListening());
    await waitFor(() => expect(FakeMediaRecorder.latest).not.toBeNull());
    FakeMediaRecorder.latest!.stop.mockImplementationOnce(() => { throw new Error('stop failed'); });

    act(() => result.current.stopListening());

    expect(track.stop).toHaveBeenCalledTimes(1);
    expect(result.current.listening).toBe(false);
    expect(result.current.error).toContain('could not stop cleanly');
    expect(voiceApi.stt).not.toHaveBeenCalled();
  });
});

describe('voicePrefs', () => {
  beforeEach(() => { localStorage.clear(); });
  afterEach(() => { localStorage.clear(); });

  it('defaults to off', () => {
    expect(getVoiceAlerts()).toBe(false);
  });

  it('persists and reads back the preference', () => {
    setVoiceAlerts(true);
    expect(getVoiceAlerts()).toBe(true);
    setVoiceAlerts(false);
    expect(getVoiceAlerts()).toBe(false);
  });

  it('useVoiceAlerts hook reflects updates', () => {
    const { result } = renderHook(() => useVoiceAlerts());
    expect(result.current[0]).toBe(false);
    act(() => result.current[1](true));
    expect(result.current[0]).toBe(true);
  });
});

describe('one audible playback owner across useVoice instances', () => {
  it('interrupts the previous hook, ignores stale stops, and clears the shared speech frame', async () => {
    const original = Object.getOwnPropertyDescriptor(window, 'speechSynthesis');
    class FakeUtterance {
      lang = '';
      rate = 1;
      pitch = 1;
      voice: SpeechSynthesisVoice | null = null;
      onboundary: ((event: SpeechSynthesisEvent) => void) | null = null;
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public text: string) {}
    }
    const utterances: FakeUtterance[] = [];
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: {
        cancel: vi.fn(),
        getVoices: vi.fn(() => []),
        // A real engine fires `start`; speaking is measured from it (2026-12-01).
        speak: (utterance: FakeUtterance) => { utterances.push(utterance); utterance.onstart?.(); },
      },
    });
    vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);
    resetVoicePlayback();
    resetSpeechBus();

    try {
      const first = renderHook(() => useVoice());
      const second = renderHook(() => useVoice());
      await act(async () => {
        first.result.current.speak('first speaker');
        await Promise.resolve();
        await Promise.resolve();
      });
      await waitFor(() => expect(utterances).toHaveLength(1));
      expect(first.result.current.speaking).toBe(true);
      expect(currentSpeech().utterance).toBe('first speaker');

      await act(async () => {
        second.result.current.speak('second speaker');
        await Promise.resolve();
        await Promise.resolve();
      });
      await waitFor(() => expect(utterances).toHaveLength(2));
      expect(first.result.current.speaking).toBe(false);
      expect(second.result.current.speaking).toBe(true);
      expect(currentSpeech().utterance).toBe('second speaker');

      const cancel = window.speechSynthesis.cancel as ReturnType<typeof vi.fn>;
      const cancelsBeforeStaleStop = cancel.mock.calls.length;
      act(() => first.result.current.cancelSpeak());
      first.unmount();
      expect(cancel).toHaveBeenCalledTimes(cancelsBeforeStaleStop);
      expect(second.result.current.speaking).toBe(true);
      expect(currentSpeech().utterance).toBe('second speaker');

      act(() => utterances[1]?.onend?.());
      expect(second.result.current.speaking).toBe(false);
      expect(currentSpeech().speaking).toBe(false);
      second.unmount();
    } finally {
      resetVoicePlayback();
      resetSpeechBus();
      if (original) Object.defineProperty(window, 'speechSynthesis', original);
      else Reflect.deleteProperty(window, 'speechSynthesis');
      vi.unstubAllGlobals();
    }
  });
});
