import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  claimVoicePlayback,
  ownsVoicePlayback,
  resetVoicePlayback,
  stopVoicePlayback,
} from '../hub/voicePlayback';

afterEach(() => resetVoicePlayback());

describe('page-wide voice playback ownership', () => {
  it('transfers the audible slot and makes stale leases harmless', () => {
    const cancelFirst = vi.fn();
    const cancelSecond = vi.fn();
    const first = claimVoicePlayback('assistant-chat', cancelFirst);
    expect(first.isCurrent()).toBe(true);

    const second = claimVoicePlayback('governed-panel', cancelSecond);

    expect(cancelFirst).toHaveBeenCalledOnce();
    expect(first.isCurrent()).toBe(false);
    expect(second.isCurrent()).toBe(true);
    expect(ownsVoicePlayback('governed-panel')).toBe(true);

    first.release();
    expect(second.isCurrent()).toBe(true);
    expect(stopVoicePlayback('assistant-chat')).toBe(false);
    expect(cancelSecond).not.toHaveBeenCalled();
    expect(stopVoicePlayback('governed-panel')).toBe(true);
    expect(second.isCurrent()).toBe(false);
    expect(cancelSecond).toHaveBeenCalledOnce();
  });

  it('replaces a prior utterance from the same owner', () => {
    const cancelOld = vi.fn();
    const cancelNew = vi.fn();
    const oldLease = claimVoicePlayback('assistant-chat', cancelOld);
    const newLease = claimVoicePlayback('assistant-chat', cancelNew);

    expect(cancelOld).toHaveBeenCalledOnce();
    expect(oldLease.isCurrent()).toBe(false);
    expect(newLease.isCurrent()).toBe(true);
    expect(ownsVoicePlayback('assistant-chat')).toBe(true);
  });

  it('still grants the new lease if an interrupted owner throws during cancellation', () => {
    const next = claimVoicePlayback('next-owner', vi.fn());
    const throwing = claimVoicePlayback('broken-owner', () => { throw new Error('already unmounted'); });
    const last = claimVoicePlayback('last-owner', vi.fn());

    expect(next.isCurrent()).toBe(false);
    expect(throwing.isCurrent()).toBe(false);
    expect(last.isCurrent()).toBe(true);
    expect(ownsVoicePlayback('last-owner')).toBe(true);
  });
});
