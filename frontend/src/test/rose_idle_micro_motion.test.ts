import { describe, expect, it } from 'vitest';

import { attentionFrom, idleMotion } from '../hub/attention';
import { BREATH_PERIOD_MS, idleMicroMotion, SACCADE_MAX_RAD } from '../hub/character/vrmMotion';

const still = { chestPitch: 0, eyeYaw: 0, eyePitch: 0 };

describe('Rose idle micro-motion', () => {
  it('is exactly still under reduced motion, at every instant', () => {
    const amp = idleMotion(attentionFrom({ visible: true, focused: true }), true).amplitude;
    for (let t = 0; t < 20_000; t += 137) expect(idleMicroMotion(t, amp)).toEqual(still);
  });

  it('is still when the operator is away', () => {
    const amp = idleMotion(attentionFrom({ visible: false }), false).amplitude;
    expect(idleMicroMotion(1234, amp)).toEqual(still);
  });

  it('breathes on a slow period and scales with amplitude', () => {
    const a = idleMicroMotion(BREATH_PERIOD_MS / 4, 1).chestPitch;
    const half = idleMicroMotion(BREATH_PERIOD_MS / 4, 0.5).chestPitch;
    expect(a).toBeGreaterThan(0);
    expect(half).toBeCloseTo(a / 2, 9);
    expect(idleMicroMotion(BREATH_PERIOD_MS / 4 + BREATH_PERIOD_MS, 1).chestPitch).toBeCloseTo(a, 9);
    expect(BREATH_PERIOD_MS).toBeGreaterThanOrEqual(3000);
  });

  it('saccades: gaze holds, then jumps, and stays within a small bound', () => {
    const samples = Array.from({ length: 400 }, (_, i) => idleMicroMotion(i * 50, 1));
    const distinct = new Set(samples.map((s) => `${s.eyeYaw.toFixed(6)},${s.eyePitch.toFixed(6)}`));
    expect(distinct.size).toBeGreaterThan(3); // it moves
    expect(distinct.size).toBeLessThan(40); // in discrete fixations, not a drift
    for (const s of samples) {
      expect(Math.abs(s.eyeYaw)).toBeLessThanOrEqual(SACCADE_MAX_RAD);
      expect(Math.abs(s.eyePitch)).toBeLessThanOrEqual(SACCADE_MAX_RAD);
    }
  });

  it('is deterministic and refuses a non-finite clock or amplitude', () => {
    expect(idleMicroMotion(5000, 1)).toEqual(idleMicroMotion(5000, 1));
    expect(idleMicroMotion(Number.NaN, 1)).toEqual(still);
    expect(idleMicroMotion(5000, Number.NaN)).toEqual(still);
  });

  it('each fixation lasts between 0.9 s and 2.7 s', () => {
    const key = (t: number) => { const m = idleMicroMotion(t, 1); return `${m.eyeYaw},${m.eyePitch}`; };
    const jumps: number[] = [];
    let prev = key(0);
    for (let t = 10; t < 60_000; t += 10) {
      const k = key(t);
      if (k !== prev) jumps.push(t);
      prev = k;
    }
    const gaps = jumps.slice(1).map((t, i) => t - jumps[i]!);
    expect(gaps.length).toBeGreaterThan(15);
    expect(Math.min(...gaps)).toBeGreaterThanOrEqual(890);
    expect(Math.max(...gaps)).toBeLessThanOrEqual(2710);
  });
});
