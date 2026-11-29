/**
 * Gate B item e: listening reactions come only from measured signals.
 *
 * While the microphone is open the head was one static `listening` face. The
 * presence now acknowledges (`reaction` mode) only when the recogniser has
 * actually heard words and the user has then paused for a measured interval
 * inside the backchannel window (R-96: badly timed or frequent backchannels
 * read worse than none). No words heard means no acknowledgement: nothing is
 * invented. The window is a starting value, calibrated by the reply-timing
 * evaluation (item g).
 */
import { describe, it, expect } from 'vitest';

import { BACKCHANNEL_WINDOW_MS, chooseHeadMode, pauseAfterSpeech } from '../hub/headModes';

const base = {
  state: 'listening' as const,
  tone: 'info' as const,
  intensity: 0.6,
  riskHeadroom: 0.9,
  alertSeverity: null,
  feedStale: false,
  providersReachable: 1,
  micOpen: true,
  speaking: false,
  visionLive: false,
  refused: false,
  reactedWithinMs: null,
};

describe('listening backchannels are measured', () => {
  it('no words heard yet: listening, never an acknowledgement', () => {
    expect(chooseHeadMode({ ...base, userPausedMs: null }).mode).toBe('listening');
    expect(pauseAfterSpeech(null, 5_000)).toBeNull();
  });

  it('the user is still talking: listening', () => {
    expect(chooseHeadMode({ ...base, userPausedMs: 50 }).mode).toBe('listening');
  });

  it('a measured pause inside the window: an acknowledgement, with the measurement in the reason', () => {
    const pause = BACKCHANNEL_WINDOW_MS[0] + 100;
    const chosen = chooseHeadMode({ ...base, userPausedMs: pause });
    expect(chosen.mode).toBe('reaction');
    expect(chosen.reason).toContain(`${pause} ms`);
  });

  it('a long silence is not an acknowledgement', () => {
    expect(chooseHeadMode({ ...base, userPausedMs: BACKCHANNEL_WINDOW_MS[1] + 1 }).mode).toBe('listening');
  });

  it('the pause is measured from the last heard words', () => {
    expect(pauseAfterSpeech(1_000, 1_800)).toBe(800);
  });

  it('the presence panel feeds the head the time words were last heard', async () => {
    const fs = await import('node:fs');
    const path = await import('node:path');
    const src = fs.readFileSync(path.resolve(__dirname, '../components/ai/PresencePanel.tsx'), 'utf8');
    expect(src).toMatch(/lastHeardAt=\{/);
  });
});
