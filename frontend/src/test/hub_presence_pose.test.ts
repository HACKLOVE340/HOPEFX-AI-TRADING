import { describe, expect, it } from 'vitest';

import { PRESENCE_STATES } from '../hub/presence';
import { poseFor } from '../hub/presencePose';

const still = { reducedMotion: true };
const live = { reducedMotion: false };

describe('poseFor — the body follows the state', () => {
  it('gives every state a finite, bounded pose at every time', () => {
    for (const state of PRESENCE_STATES) {
      for (const t of [0, 0.5, 13.7, 1e6]) {
        const p = poseFor(state, 1, t, { ...live, gazeX: 1, gazeY: -1 });
        for (const v of [p.headYaw, p.headPitch, p.torsoLean, p.breath, p.glow,
          p.left.shoulder, p.left.elbow, p.right.shoulder, p.right.elbow]) {
          expect(Number.isFinite(v)).toBe(true);
        }
        expect(Math.abs(p.headYaw)).toBeLessThanOrEqual(0.6);
        expect(Math.abs(p.headPitch)).toBeLessThanOrEqual(0.35);
        expect(Math.abs(p.torsoLean)).toBeLessThanOrEqual(0.25);
        expect(p.glow).toBeGreaterThanOrEqual(0);
        expect(p.glow).toBeLessThanOrEqual(1);
      }
    }
  });

  it('never moves when offline: the figure is still and dark', () => {
    const a = poseFor('offline', 1, 0, live);
    const b = poseFor('offline', 1, 42, live);
    expect(b).toEqual(a);
    expect(a.glow).toBe(0);
  });

  it('holds the same pose with reduced motion, whatever the time', () => {
    for (const state of PRESENCE_STATES) {
      expect(poseFor(state, 1, 0, still)).toEqual(poseFor(state, 1, 99, still));
    }
  });

  it('moves while live, for a state that is active', () => {
    const a = poseFor('speaking', 1, 0, live);
    const b = poseFor('speaking', 1, 0.8, live);
    expect(b.left.shoulder !== a.left.shoulder || b.headPitch !== a.headPitch).toBe(true);
  });

  it('scales motion with intensity: no intensity, no sway', () => {
    const calm = poseFor('speaking', 0, 0.8, live);
    const rest = poseFor('speaking', 0, 0, live);
    expect(calm.left.shoulder).toBeCloseTo(rest.left.shoulder, 9);
  });

  it('raises both arms when alerting, and leans in', () => {
    const alert = poseFor('alerting', 1, 0, still);
    const idle = poseFor('idle', 1, 0, still);
    expect(alert.left.shoulder).toBeGreaterThan(idle.left.shoulder + 1);
    expect(alert.right.shoulder).toBeGreaterThan(idle.right.shoulder + 1);
    expect(alert.torsoLean).toBeGreaterThan(idle.torsoLean);
  });

  it('points with the right arm only when explaining', () => {
    const p = poseFor('explaining', 1, 0, still);
    expect(p.gesture).toBe('point');
    expect(p.right.shoulder).toBeGreaterThan(p.left.shoulder + 0.5);
  });

  it('follows the pointer only while idle or listening', () => {
    const gaze = { reducedMotion: true, gazeX: 1, gazeY: 0 };
    expect(poseFor('idle', 1, 0, gaze).headYaw).toBeGreaterThan(0);
    expect(poseFor('alerting', 1, 0, gaze).headYaw).toBe(poseFor('alerting', 1, 0, still).headYaw);
  });

  it('treats non-finite input as neutral, not as NaN', () => {
    const p = poseFor('idle', Number.NaN, Number.POSITIVE_INFINITY, {
      reducedMotion: false, gazeX: Number.NaN, gazeY: Number.NaN,
    });
    expect(Number.isFinite(p.headYaw)).toBe(true);
    expect(Number.isFinite(p.left.shoulder)).toBe(true);
  });
});
