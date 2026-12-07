/**
 * Gate B item f: floor hold.
 *
 * Nuplex's "floor hold" (R-92, GATE_A_REPORT 5b): while the presence holds the
 * floor, a short burst of sound detected by voice-activity detection does not
 * barge in; sustained speech does. A user opening the microphone is a human
 * override and always interrupts. Every decision is recorded so the
 * reply-timing evaluation can count false and missed barge-ins.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';

import {
  FLOOR_HOLD_MIN_SPEECH_MS,
  claimVoicePlayback,
  interruptVoicePlayback,
  ownsVoicePlayback,
  resetVoicePlayback,
  voicePlaybackEvents,
} from '../hub/voicePlayback';

describe('floor hold', () => {
  beforeEach(() => resetVoicePlayback());

  it('a short VAD burst does not interrupt a held floor', () => {
    const cancel = vi.fn();
    const lease = claimVoicePlayback('presence', cancel);
    lease.holdFloor(true);
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: FLOOR_HOLD_MIN_SPEECH_MS - 1 })).toBe(false);
    expect(ownsVoicePlayback('presence')).toBe(true);
    expect(cancel).not.toHaveBeenCalled();
    expect(voicePlaybackEvents().slice(-1)[0]).toMatchObject({ kind: 'barge_in_held', cause: 'vad' });
  });

  it('sustained speech interrupts a held floor', () => {
    const lease = claimVoicePlayback('presence', () => {});
    lease.holdFloor(true);
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: FLOOR_HOLD_MIN_SPEECH_MS })).toBe(true);
    expect(ownsVoicePlayback('presence')).toBe(false);
  });

  it('without a floor hold, any VAD speech interrupts', () => {
    claimVoicePlayback('presence', () => {});
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: 10 })).toBe(true);
  });

  it('the user opening the microphone always interrupts, held floor or not', () => {
    const lease = claimVoicePlayback('presence', () => {});
    lease.holdFloor(true);
    expect(interruptVoicePlayback()).toBe(true);
    expect(voicePlaybackEvents().slice(-1)[0]).toMatchObject({ kind: 'barge_in', cause: 'user' });
  });

  it('a stale lease cannot hold the floor for the next owner', () => {
    const old = claimVoicePlayback('a', () => {});
    claimVoicePlayback('b', () => {});
    old.holdFloor(true);
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: 10 })).toBe(true);
  });
});
