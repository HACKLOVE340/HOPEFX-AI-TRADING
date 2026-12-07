import { describe, expect, it } from 'vitest';

import { easeTurn, SPEAKER_STALE_MS, speakerTurn, TURN_MAX_YAW_RAD } from '../hub/character/vrmMotion';

const at = (x: number, y = 0, measuredAtMs = 1000, source = 'face_landmarks') => ({ x, y, measuredAtMs, source });

describe('Rose turns her head toward the speaker only from a measured signal', () => {
  it('does not turn when nobody is speaking to her, even with a position', () => {
    const t = speakerTurn({ listening: false, speaker: at(1), nowMs: 1000, reducedMotion: false });
    expect([t.yaw, t.pitch]).toEqual([0, 0]);
    expect(t.reason).toMatch(/not listening/);
  });

  it('does not invent a direction when the position was not measured', () => {
    const t = speakerTurn({ listening: true, speaker: null, nowMs: 1000, reducedMotion: false });
    expect([t.yaw, t.pitch]).toEqual([0, 0]);
    expect(t.reason).toMatch(/not measured/);
  });

  it('turns toward a fresh measured position, bounded', () => {
    const right = speakerTurn({ listening: true, speaker: at(0.5, 0.2), nowMs: 1100, reducedMotion: false });
    expect(right.yaw).toBeCloseTo(0.5 * TURN_MAX_YAW_RAD, 9);
    expect(right.pitch).toBeLessThan(0);
    expect(right.source).toBe('face_landmarks');
    const far = speakerTurn({ listening: true, speaker: at(9), nowMs: 1100, reducedMotion: false });
    expect(far.yaw).toBe(TURN_MAX_YAW_RAD);
  });

  it('refuses a stale, future-dated or non-finite measurement', () => {
    for (const speaker of [at(0.5, 0, 1000 - SPEAKER_STALE_MS - 1), at(0.5, 0, 5000), at(Number.NaN), at(0.5, Number.POSITIVE_INFINITY)]) {
      const t = speakerTurn({ listening: true, speaker, nowMs: 1000, reducedMotion: false });
      expect([t.yaw, t.pitch]).toEqual([0, 0]);
    }
  });

  it('holds still under reduced motion', () => {
    const t = speakerTurn({ listening: true, speaker: at(0.8), nowMs: 1000, reducedMotion: true });
    expect([t.yaw, t.pitch]).toEqual([0, 0]);
    expect(t.reason).toMatch(/reduced motion/);
  });

  it('eases toward the target without overshoot', () => {
    let yaw = 0;
    for (let i = 0; i < 200; i += 1) {
      yaw = easeTurn(yaw, 0.4, 16);
      expect(yaw).toBeLessThanOrEqual(0.4);
    }
    expect(yaw).toBeCloseTo(0.4, 3);
    expect(easeTurn(0.2, 0.4, Number.NaN)).toBe(0.2);
  });
});
