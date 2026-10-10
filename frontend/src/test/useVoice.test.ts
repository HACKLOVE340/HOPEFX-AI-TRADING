/**
 * useVoice / voicePrefs — tests for the browser-native voice hook and the
 * spoken-alerts preference. The key guarantee is graceful degradation: in an
 * environment without the Web Speech API (jsdom, here), the hook reports
 * unsupported and every method is a safe no-op rather than throwing.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';

// Cloud probe must resolve to "unavailable" so speak() falls back to Web Speech
// (which is itself absent in jsdom → ultimate no-op). No network in tests.
vi.mock('../hooks/useApi', () => ({
  voiceApi: {
    status: vi.fn().mockResolvedValue({ data: { tts_available: false, stt_available: false } }),
    tts: vi.fn(),
    stt: vi.fn(),
  },
}));

import { useVoice } from '../hooks/useVoice';
import { getVoiceAlerts, setVoiceAlerts, useVoiceAlerts } from '../lib/voicePrefs';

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
