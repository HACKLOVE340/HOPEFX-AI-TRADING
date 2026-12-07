/**
 * Turn recording for the reply-timing harness (ai/evals/turn_timing.py).
 *
 * A turn is the end of the user's speech (the recogniser ended or finalised)
 * and the first audible frame of the reply (the voice lease's `playing`). Only
 * those two measured events make a turn; a reply with no user turn before it
 * records nothing. Barge-ins come from the lease's own event log.
 */
import { describe, it, expect, beforeEach } from 'vitest';

import {
  exportTurns,
  markReplyAudioStart,
  markUserSpeechEnd,
  resetTurns,
  markBargeIn,
  markPresenceStopped,
} from '../hub/turnRecorder';

describe('turns are recorded', () => {
  beforeEach(() => resetTurns());

  it('a user end followed by reply audio is one turn, in the harness shape', () => {
    markUserSpeechEnd(1_000);
    markReplyAudioStart(1_640);
    expect(exportTurns()).toEqual([
      { kind: 'turn', user_end_ms: 1_000, reply_start_ms: 1_640, user_barged_in: false, presence_stopped: false },
    ]);
  });

  it('reply audio with no user turn before it records nothing', () => {
    markReplyAudioStart(500);
    expect(exportTurns()).toEqual([]);
  });

  it('a user turn with no reply is recorded as no reply, not as instant', () => {
    markUserSpeechEnd(1_000);
    markUserSpeechEnd(3_000);
    expect(exportTurns()[0]).toMatchObject({ user_end_ms: 1_000, reply_start_ms: null });
  });

  it('a barge-in marks the turn that was being spoken over', () => {
    markUserSpeechEnd(1_000);
    markReplyAudioStart(1_500);
    markBargeIn('user');
    markPresenceStopped();
    expect(exportTurns()[0]).toMatchObject({ user_barged_in: true, presence_stopped: true });
  });

  it('the recorder keeps a bounded history', () => {
    for (let i = 0; i < 600; i += 1) {
      markUserSpeechEnd(i * 10);
      markReplyAudioStart(i * 10 + 5);
    }
    expect(exportTurns().length).toBeLessThanOrEqual(500);
  });
});
