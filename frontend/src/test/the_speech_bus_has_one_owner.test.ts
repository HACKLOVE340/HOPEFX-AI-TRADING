/**
 * R-91, single voice owner, carried onto the speech bus (Gate B item a).
 *
 * `publishSpeech` took no owner argument, so any module could paint the
 * presence's mouth open, and a stale callback from an interrupted utterance
 * could publish over the voice that replaced it. The bus now accepts a frame
 * only from the CURRENT playback lease, and it goes silent by itself the
 * moment that lease ends or is preempted.
 */
import { describe, it, expect, beforeEach } from 'vitest';

import { claimVoicePlayback, resetVoicePlayback, stopVoicePlayback } from '../hub/voicePlayback';
import { SILENT, currentSpeech, publishSpeech, resetSpeechBus } from '../hub/speechBus';

const SAYING = { utterance: 'hello', progress: null, speaking: true } as const;

describe('the speech bus has one owner', () => {
  beforeEach(() => {
    resetVoicePlayback();
    resetSpeechBus();
  });

  it('refuses a speaking frame from no lease', () => {
    // @ts-expect-error -- the lease is required; the call is refused at runtime too.
    expect(publishSpeech(SAYING)).toBe(false);
    expect(currentSpeech()).toEqual(SILENT);
  });

  it('accepts a frame from the current lease', () => {
    const lease = claimVoicePlayback('a', () => {});
    expect(publishSpeech(SAYING, lease)).toBe(true);
    expect(currentSpeech().speaking).toBe(true);
  });

  it('refuses a stale lease after another owner claims playback', () => {
    const old = claimVoicePlayback('a', () => {});
    const next = claimVoicePlayback('b', () => {});
    expect(publishSpeech(SAYING, old)).toBe(false);
    expect(publishSpeech({ utterance: 'b talks', progress: null, speaking: true }, next)).toBe(true);
    expect(publishSpeech(SILENT, old)).toBe(false);
    expect(currentSpeech().utterance).toBe('b talks');
  });

  it('goes silent when the owning lease is stopped', () => {
    const lease = claimVoicePlayback('a', () => {});
    publishSpeech(SAYING, lease);
    stopVoicePlayback('a');
    expect(currentSpeech()).toEqual(SILENT);
  });

  it('goes silent when the owning lease is preempted', () => {
    const lease = claimVoicePlayback('a', () => {});
    publishSpeech(SAYING, lease);
    claimVoicePlayback('b', () => {});
    expect(currentSpeech()).toEqual(SILENT);
  });

  it('goes silent when the owning lease is released', () => {
    const lease = claimVoicePlayback('a', () => {});
    publishSpeech(SAYING, lease);
    lease.release();
    expect(currentSpeech()).toEqual(SILENT);
  });
});
