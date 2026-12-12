/**
 * iPad defect (owner, 2026-12-01): "Speaking. Interrupt me any time." showed
 * while nothing was spoken. useVoice set `speaking` the moment it handed text
 * to Web Speech, before the browser's own `onstart`; when speech never starts
 * (no voice, or Safari refusing speech without a gesture) the presence said it
 * was speaking forever. Speaking is a measured event (R-45): it begins at
 * `onstart`.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';

vi.mock('../hooks/useApi', () => ({
  voiceApi: {
    status: vi.fn().mockResolvedValue({ data: { tts_available: false, stt_available: false } }),
    tts: vi.fn(),
    stt: vi.fn(),
  },
}));

import { useVoice } from '../hooks/useVoice';

class FakeUtterance {
  lang = '';
  onboundary: ((event: SpeechSynthesisEvent) => void) | null = null;
  onstart: (() => void) | null = null;
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public text: string) {}
}
let last: FakeUtterance | null = null;

const original = Object.getOwnPropertyDescriptor(window, 'speechSynthesis');
function install() {
  Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: { cancel: vi.fn(), speak: vi.fn((utterance: FakeUtterance) => { last = utterance; }), getVoices: () => [] } });
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);
}
afterEach(() => {
  if (original) Object.defineProperty(window, 'speechSynthesis', original);
  else Reflect.deleteProperty(window, 'speechSynthesis');
  vi.unstubAllGlobals();
  last = null;
});

async function speak(result: { current: ReturnType<typeof useVoice> }) {
  await act(async () => {
    result.current.speak('Gold is quiet.');
    for (let i = 0; i < 6; i += 1) await Promise.resolve();
  });
}

describe('speaking is measured, not assumed', () => {
  it('is not speaking while the browser has not started the utterance', async () => {
    install();
    const { result } = renderHook(() => useVoice());
    await speak(result);
    expect(last).not.toBeNull();
    expect(result.current.speaking).toBe(false);
  });

  it('is speaking from onstart until onend', async () => {
    install();
    const { result } = renderHook(() => useVoice());
    await speak(result);
    await act(async () => { last!.onstart?.(); });
    expect(result.current.speaking).toBe(true);
    await act(async () => { last!.onend?.(); });
    expect(result.current.speaking).toBe(false);
  });
});

describe('speech that never starts', () => {
  it('is reported as not started, and never shows as speaking', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    try {
      install();
      const { result } = renderHook(() => useVoice());
      await speak(result);
      const { BROWSER_SPEECH_START_TIMEOUT_MS } = await import('../hooks/useVoice');
      await act(async () => { vi.advanceTimersByTime(BROWSER_SPEECH_START_TIMEOUT_MS + 10); });
      expect(result.current.speaking).toBe(false);
      expect(result.current.error).toMatch(/did not start/);
    } finally {
      vi.useRealTimers();
    }
  });
});
