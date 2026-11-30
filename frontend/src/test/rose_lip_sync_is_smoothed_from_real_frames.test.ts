import { describe, expect, it } from 'vitest';

import { VRM_VISEMES, type VrmWeights } from '../hub/character/vrmFace';
import { LIP_ATTACK_MS, LIP_RELEASE_MS, smoothVisemes } from '../hub/character/vrmMotion';

const zero = (): Pick<VrmWeights, (typeof VRM_VISEMES)[number]> => ({ aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 });

describe('Rose lip-sync smoothing', () => {
  it('never opens the mouth without a target from the speech bus', () => {
    let w = zero();
    for (let i = 0; i < 600; i += 1) w = smoothVisemes(w, zero(), 16);
    expect(Object.values(w).every((v) => v === 0)).toBe(true);
  });

  it('approaches a viseme without jumping to it or overshooting', () => {
    const target = { ...zero(), oh: 0.8 };
    const one = smoothVisemes(zero(), target, 16);
    expect(one.oh).toBeGreaterThan(0);
    expect(one.oh).toBeLessThan(0.8);
    let w = zero();
    for (let t = 0; t < LIP_ATTACK_MS * 6; t += 16) {
      w = smoothVisemes(w, target, 16);
      expect(w.oh).toBeLessThanOrEqual(0.8);
    }
    expect(w.oh).toBeGreaterThan(0.79);
  });

  it('releases slower than it attacks, and reaches zero when speech stops', () => {
    expect(LIP_RELEASE_MS).toBeGreaterThan(LIP_ATTACK_MS);
    let w = { ...zero(), aa: 1 };
    w = smoothVisemes(w, zero(), 16);
    expect(w.aa).toBeGreaterThan(0.5);
    for (let t = 0; t < LIP_RELEASE_MS * 10; t += 16) w = smoothVisemes(w, zero(), 16);
    expect(w.aa).toBe(0);
  });

  it('is frame-rate independent', () => {
    const target = { ...zero(), ee: 1 };
    let fast = zero();
    for (let i = 0; i < 6; i += 1) fast = smoothVisemes(fast, target, 16);
    const slow = smoothVisemes(smoothVisemes(zero(), target, 48), target, 48);
    expect(Math.abs(fast.ee - slow.ee)).toBeLessThan(1e-9);
  });

  it('treats a bad clock tick as no time passing', () => {
    const w = { ...zero(), aa: 0.5 };
    for (const dt of [Number.NaN, -10, Number.POSITIVE_INFINITY]) {
      expect(smoothVisemes(w, zero(), dt)).toEqual(w);
    }
  });

  it('returns visemes only, even when handed the full expression weights', () => {
    const full = { aa: 0.5, ih: 0, ou: 0, ee: 0, oh: 0, happy: 0, angry: 0.25, sad: 0, relaxed: 0, surprised: 0, blink: 1 };
    const out = smoothVisemes(zero(), full, 16);
    expect(Object.keys(out).sort()).toEqual([...VRM_VISEMES].sort());
  });
});
