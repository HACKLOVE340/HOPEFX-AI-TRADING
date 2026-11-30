/**
 * A VAD caller for barge-in, behind a flag; push-to-talk stays the default.
 *
 * `EnergyVad` measures speech from microphone RMS frames: sustained energy
 * above the threshold for longer than the floor-hold window interrupts the
 * voice through `interruptVoicePlayback({ cause: 'vad', speechMs })`, so floor
 * hold (item f) decides. With the flag off (the default) no microphone is
 * opened by the presence on its own.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook } from '@testing-library/react';

import { EnergyVad, presenceVadEnabled, useVadBargeIn } from '../hub/vad';

describe('VAD barge-in behind a flag', () => {
  beforeEach(() => {
    try { localStorage.removeItem('hopefx.presence.vad'); } catch { /* ignore */ }
  });

  it('is off by default', () => {
    expect(presenceVadEnabled()).toBe(false);
  });

  it('turns on only by an explicit setting', () => {
    localStorage.setItem('hopefx.presence.vad', 'on');
    expect(presenceVadEnabled()).toBe(true);
  });

  it('measures speech duration from energy frames and resets on silence', () => {
    const vad = new EnergyVad({ threshold: 0.05 });
    expect(vad.pushRms(0.01, 0)).toBe(0);
    expect(vad.pushRms(0.2, 100)).toBe(0); // speech starts
    expect(vad.pushRms(0.2, 400)).toBe(300);
    expect(vad.pushRms(0.2, 800)).toBe(700);
    expect(vad.pushRms(0.0, 900)).toBe(0); // silence ends it
  });

  it('with the flag off, the hook opens no microphone', () => {
    const getUserMedia = vi.fn();
    vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia } });
    renderHook(() => useVadBargeIn(true));
    expect(getUserMedia).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('with the flag on but the presence silent, the hook opens no microphone', () => {
    localStorage.setItem('hopefx.presence.vad', 'on');
    const getUserMedia = vi.fn();
    vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia } });
    renderHook(() => useVadBargeIn(false));
    expect(getUserMedia).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});
