/**
 * Rose's motion between measurements: lip-sync smoothing, idle micro-motion
 * and the head turn toward a speaker.
 *
 * Every function here is pure and takes its inputs. None of them makes up a
 * cause for moving: the mouth's target comes only from the speech-bus frame
 * (`vrmFace.ts`), the idle motion is scaled by `attention.ts::idleMotion` (0
 * under reduced motion), and the head turns only toward a measured position.
 */

import { VRM_VISEMES, type VrmWeights } from './vrmFace';

type Viseme = (typeof VRM_VISEMES)[number];
export type VisemeWeights = Pick<VrmWeights, Viseme>;

/** Time constant for a mouth shape opening. Fast: speech onsets are sharp. */
export const LIP_ATTACK_MS = 45;
/** Time constant for closing. Slower, so the mouth does not snap shut between characters. */
export const LIP_RELEASE_MS = 90;
/** Below this the weight is set exactly to the target, so a silent mouth is exactly shut. */
const SNAP = 1e-3;

/**
 * Move each viseme weight toward its target with a first-order filter.
 *
 * `target` is `vrmExpressionWeights(...)`'s visemes for the current speech
 * frame — zero when nothing is playing — so smoothing cannot open a mouth the
 * speech bus did not. `dtMs` that is not a finite positive number is treated
 * as no time passing rather than as a jump.
 */
export function smoothVisemes(prev: VisemeWeights, target: VisemeWeights, dtMs: number): VisemeWeights {
  if (!Number.isFinite(dtMs) || dtMs <= 0) {
    return { aa: prev.aa, ih: prev.ih, ou: prev.ou, ee: prev.ee, oh: prev.oh };
  }
  const out = {} as VisemeWeights;
  // Visemes only: a caller may pass the full expression weights as the target.
  for (const k of VRM_VISEMES) {
    const from = Number.isFinite(prev[k]) ? prev[k] : 0;
    const to = target[k];
    const tau = to > from ? LIP_ATTACK_MS : LIP_RELEASE_MS;
    const next = from + (to - from) * (1 - Math.exp(-dtMs / tau));
    out[k] = Math.abs(next - to) < SNAP ? to : next;
  }
  return out;
}

export interface MicroMotion {
  /** Chest bone pitch, radians: the breath. */
  chestPitch: number;
  /** Eye bone yaw and pitch, radians: fixations and the saccades between them. */
  eyeYaw: number;
  eyePitch: number;
}

/** A resting breath: about 15 a minute. */
export const BREATH_PERIOD_MS = 4000;
const BREATH_RAD = 0.02;
/** Saccade amplitude bound. Small: this is a glance, not a look-around. */
export const SACCADE_MAX_RAD = 0.06;
const FIXATION_WINDOW_MS = 1800;

/** A deterministic 0..1 from an integer (no clock, no Math.random: testable and repeatable). */
function hash01(n: number): number {
  let x = (n | 0) ^ 0x9e3779b9;
  x = Math.imul(x ^ (x >>> 16), 0x85ebca6b);
  x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
  x ^= x >>> 16;
  return (x >>> 0) / 0xffffffff;
}

/**
 * Breathing and saccades at time `timeMs`, scaled by `amplitude` from
 * `attention.ts::idleMotion` — which is 0 under reduced motion and when the
 * operator is away, so this returns exact zeros then.
 */
export function idleMicroMotion(timeMs: number, amplitude: number): MicroMotion {
  if (!Number.isFinite(timeMs) || !Number.isFinite(amplitude) || amplitude <= 0) {
    return { chestPitch: 0, eyeYaw: 0, eyePitch: 0 };
  }
  const amp = Math.min(1, amplitude);
  const chestPitch = BREATH_RAD * amp * Math.sin((2 * Math.PI * timeMs) / BREATH_PERIOD_MS);

  // One saccade in each 1.8 s window, at a hashed point in its middle half, so
  // fixations last 0.9–2.7 s. O(1) in time, and a pure function of it.
  const t = Math.max(0, timeMs);
  const bucket = Math.floor(t / FIXATION_WINDOW_MS);
  const jumpAt = (0.25 + 0.5 * hash01(bucket)) * FIXATION_WINDOW_MS;
  const index = bucket + (t - bucket * FIXATION_WINDOW_MS >= jumpAt ? 1 : 0);
  const eyeYaw = SACCADE_MAX_RAD * amp * (hash01(index * 2 + 1) * 2 - 1);
  const eyePitch = SACCADE_MAX_RAD * 0.5 * amp * (hash01(index * 2 + 2) * 2 - 1);
  return { chestPitch, eyeYaw, eyePitch };
}

/**
 * Where the person speaking is, as measured — never estimated.
 *
 * `x` and `y` are in -1..1 of the operator's camera frame (x right, y up, as
 * the operator sees it), from a landmark or other sensor named in `source`.
 * Nothing in the app produces this yet: until a consented sensor does, the
 * caller passes null and Rose faces front.
 */
export interface SpeakerPosition {
  x: number;
  y: number;
  measuredAtMs: number;
  source: string;
}

export interface TurnInput {
  /** The microphone is open (presence state `listening`): someone is speaking to her. */
  listening: boolean;
  speaker: SpeakerPosition | null;
  /** Same clock as `measuredAtMs` (performance.now()). */
  nowMs: number;
  reducedMotion: boolean;
}

export interface Turn {
  yaw: number;
  pitch: number;
  reason: string;
  /** The sensor the direction came from; empty when she did not turn. */
  source: string;
}

export const TURN_MAX_YAW_RAD = 0.35;
const TURN_MAX_PITCH_RAD = 0.15;
/** A position older than this is not where the speaker is now. */
export const SPEAKER_STALE_MS = 500;
const TURN_TAU_MS = 180;

const front = (reason: string): Turn => ({ yaw: 0, pitch: 0, reason, source: '' });
const clampUnit = (v: number) => Math.min(1, Math.max(-1, v));

/** The head turn toward the speaker, or facing front with the reason she did not turn. */
export function speakerTurn({ listening, speaker, nowMs, reducedMotion }: TurnInput): Turn {
  if (reducedMotion) return front('reduced motion is set; the head holds still');
  if (!listening) return front('not listening; nobody is speaking to her');
  if (!speaker) return front('listening, but where the speaker is was not measured; facing front');
  const { x, y, measuredAtMs } = speaker;
  if (![x, y, measuredAtMs, nowMs].every(Number.isFinite)) return front('the speaker position is not a finite measurement');
  const age = nowMs - measuredAtMs;
  if (age < 0) return front('the speaker position is dated in the future; refused');
  if (age > SPEAKER_STALE_MS) return front(`the speaker position is ${Math.round(age)} ms old; stale`);
  return {
    yaw: clampUnit(x) * TURN_MAX_YAW_RAD,
    // Up in the camera frame is a negative pitch on the head bone (chin up).
    pitch: -clampUnit(y) * TURN_MAX_PITCH_RAD,
    reason: `turning toward the speaker, measured by ${speaker.source}`,
    source: speaker.source,
  };
}

/** Ease an angle toward its target (first order). A bad tick is no time passing. */
export function easeTurn(current: number, target: number, dtMs: number): number {
  if (!Number.isFinite(dtMs) || dtMs <= 0 || !Number.isFinite(current)) return Number.isFinite(current) ? current : 0;
  return current + (target - current) * (1 - Math.exp(-dtMs / TURN_TAU_MS));
}
