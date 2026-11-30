import { describe, it, expect, beforeEach } from 'vitest';
import { MAX_SILENCE_MS, SILENCE_RULE_MS, shouldStartReply, burstIsBackchannel } from '../hub/turnPolicy';
import { exportTurns, markReplyAudioStart, markUserSpeechEnd, resetTurns } from '../hub/turnRecorder';
import { claimVoicePlayback, interruptVoicePlayback, resetVoicePlayback } from '../hub/voicePlayback';

describe('reply start: on "complete", with the silence rule as fallback', () => {
  it('replies at once when smart-turn says complete', () => {
    expect(shouldStartReply({ complete: true, probability: 0.9, source: 'browser' }, 0)).toBe(true);
  });
  it('waits on "incomplete" until the max-silence fallback', () => {
    const v = { complete: false, probability: 0.1, source: 'server' as const };
    expect(shouldStartReply(v, MAX_SILENCE_MS - 1)).toBe(false);
    expect(shouldStartReply(v, MAX_SILENCE_MS)).toBe(true);
  });
  it('uses the existing silence rule when the verdict is unknown', () => {
    const v = { complete: null, probability: null, source: 'none' as const };
    expect(shouldStartReply(v, SILENCE_RULE_MS - 1)).toBe(false);
    expect(shouldStartReply(v, SILENCE_RULE_MS)).toBe(true);
    expect(SILENCE_RULE_MS).toBeLessThan(MAX_SILENCE_MS);
  });
});

describe('floor hold: a burst smart-turn marks incomplete is a backchannel', () => {
  beforeEach(() => { resetTurns(); resetVoicePlayback(); });
  it('classifies only an explicit incomplete as backchannel', () => {
    expect(burstIsBackchannel({ complete: false, probability: 0.2, source: 'browser' })).toBe(true);
    expect(burstIsBackchannel({ complete: true, probability: 0.8, source: 'browser' })).toBe(false);
    expect(burstIsBackchannel({ complete: null, probability: null, source: 'none' })).toBe(false);
  });

  it('a long VAD burst marked incomplete does not interrupt the reply', () => {
    markUserSpeechEnd(0);
    markReplyAudioStart(100);
    const lease = claimVoicePlayback('presence', () => {});
    lease.holdFloor(true);
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: 5000, turnComplete: false })).toBe(false);
    expect(exportTurns().map((t) => t.kind)).toEqual(['turn', 'backchannel']);
    expect(interruptVoicePlayback({ cause: 'vad', speechMs: 5000, turnComplete: true })).toBe(true);
  });
});
