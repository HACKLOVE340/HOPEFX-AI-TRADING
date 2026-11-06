/**
 * hub/presencePose.ts — the body pose for each presence state.
 *
 * The 3D figure (`LivePresence3D`) draws whatever this returns. It holds no
 * business logic: `presence.ts` decides the state, and this file only turns a
 * state into joint angles. Keeping it pure means the mapping can be tested
 * without a WebGL context, and the same inputs always give the same pose.
 *
 * ## Motion is measured, not decorative
 *
 * Amplitude follows `intensity` (0..1 from `derivePresence`). A state that
 * reports nothing happening, `offline`, has zero amplitude and does not move.
 * With `reducedMotion` the figure holds its gesture pose at t = 0, so the
 * meaning survives and the motion does not.
 *
 * ## Bounds
 *
 * Every angle is clamped to a range a body can actually reach. Non-finite
 * inputs fall back to neutral values rather than producing NaN joints.
 */

import type { PresenceState } from './presence';

export type Gesture = 'rest' | 'open' | 'point' | 'raise' | 'fold' | 'slump';

export interface ArmPose {
  /** Shoulder pitch in radians. Positive lifts the arm forward and up. */
  shoulder: number;
  /** Elbow bend in radians, 0 is straight. */
  elbow: number;
}

export interface BodyPose {
  headYaw: number;
  headPitch: number;
  /** Forward lean of the torso in radians. */
  torsoLean: number;
  /** Chest scale around 1, for breathing. */
  breath: number;
  left: ArmPose;
  right: ArmPose;
  gesture: Gesture;
  /** Glow of the visor and body accents, 0..1. */
  glow: number;
}

export interface PoseOptions {
  reducedMotion: boolean;
  /** Pointer position over the stage, -1..1 on each axis. Drives the gaze. */
  gazeX?: number;
  gazeY?: number;
}

const MAX_YAW = 0.6;
const MAX_PITCH = 0.35;
const MAX_LEAN = 0.25;
const BREATH_DEPTH = 0.025;

const clamp = (v: number, lo: number, hi: number): number =>
  Math.min(hi, Math.max(lo, v));

const finite = (v: number | undefined, fallback: number): number =>
  typeof v === 'number' && Number.isFinite(v) ? v : fallback;

const REST_ARM: ArmPose = { shoulder: 0.05, elbow: 0.15 };

/**
 * Base gesture, state and amplitude. `wave` is a 0..1 oscillation the caller
 * supplies, so the pose function never reads a clock itself.
 */
function shape(state: PresenceState): {
  gesture: Gesture;
  glow: number;
  lean: number;
  pitch: number;
  yaw: number;
  left: ArmPose;
  right: ArmPose;
  sway: number;
} {
  switch (state) {
    case 'listening':
      return { gesture: 'open', glow: 0.55, lean: 0.06, pitch: -0.05, yaw: 0.12,
        left: REST_ARM, right: { shoulder: 0.45, elbow: 0.9 }, sway: 0.4 };
    case 'thinking':
      return { gesture: 'fold', glow: 0.5, lean: 0.04, pitch: 0.22, yaw: -0.2,
        left: { shoulder: 0.4, elbow: 1.5 }, right: { shoulder: 0.3, elbow: 1.2 }, sway: 0.25 };
    case 'speaking':
      return { gesture: 'open', glow: 0.8, lean: 0.03, pitch: 0.0, yaw: 0.0,
        left: REST_ARM, right: { shoulder: 0.7, elbow: 0.8 }, sway: 0.8 };
    case 'explaining':
      return { gesture: 'point', glow: 0.75, lean: 0.08, pitch: 0.0, yaw: 0.25,
        left: REST_ARM, right: { shoulder: 1.05, elbow: 0.1 }, sway: 0.5 };
    case 'alerting':
      return { gesture: 'raise', glow: 1, lean: 0.14, pitch: 0.1, yaw: 0,
        left: { shoulder: 1.9, elbow: 0.2 }, right: { shoulder: 1.9, elbow: 0.2 }, sway: 1 };
    case 'degraded':
      return { gesture: 'slump', glow: 0.35, lean: -0.1, pitch: 0.2, yaw: 0,
        left: { shoulder: -0.1, elbow: 0.3 }, right: { shoulder: -0.1, elbow: 0.3 }, sway: 0.15 };
    case 'offline':
      return { gesture: 'slump', glow: 0, lean: -0.12, pitch: 0.3, yaw: 0,
        left: { shoulder: -0.15, elbow: 0.2 }, right: { shoulder: -0.15, elbow: 0.2 }, sway: 0 };
    case 'idle':
    default:
      return { gesture: 'rest', glow: 0.3, lean: 0, pitch: 0, yaw: 0,
        left: REST_ARM, right: REST_ARM, sway: 0.3 };
  }
}

/**
 * The pose at time `t` (seconds). Pure: same inputs, same output.
 */
export function poseFor(
  state: PresenceState,
  intensity: number,
  t: number,
  options: PoseOptions,
): BodyPose {
  const base = shape(state);
  const amp = clamp(finite(intensity, 0), 0, 1);
  const time = options.reducedMotion ? 0 : finite(t, 0);
  // Motion stops entirely for the offline state, and with reduced motion.
  const moving = !options.reducedMotion && state !== 'offline';
  const motion = moving ? amp * base.sway : 0;

  const gazeX = clamp(finite(options.gazeX, 0), -1, 1);
  const gazeY = clamp(finite(options.gazeY, 0), -1, 1);
  // The gaze follows the pointer while the figure is listening or idle.
  const gazes = state === 'idle' || state === 'listening';
  const gazeYaw = gazes ? gazeX * 0.3 : 0;
  const gazePitch = gazes ? gazeY * 0.15 : 0;

  const breathe = Math.sin(time * 1.4) * BREATH_DEPTH * (moving ? 1 : 0);
  const nod = moving ? Math.sin(time * 3.2) * 0.04 * motion : 0;
  const drift = moving ? Math.sin(time * 0.9) * 0.06 * motion : 0;
  const armWave = moving ? Math.sin(time * 2.2) * 0.12 * motion : 0;

  const side = (arm: ArmPose, phase: number): ArmPose => ({
    shoulder: clamp(arm.shoulder + armWave * phase, -0.4, 2.2),
    elbow: clamp(arm.elbow + armWave * 0.5 * phase, 0, 2.2),
  });

  return {
    headYaw: clamp(base.yaw + gazeYaw + drift, -MAX_YAW, MAX_YAW),
    headPitch: clamp(base.pitch + gazePitch + nod, -MAX_PITCH, MAX_PITCH),
    torsoLean: clamp(base.lean, -MAX_LEAN, MAX_LEAN),
    breath: 1 + breathe,
    left: side(base.left, 1),
    right: side(base.right, -1),
    gesture: base.gesture,
    glow: clamp(base.glow * (0.6 + 0.4 * amp), 0, 1),
  };
}
