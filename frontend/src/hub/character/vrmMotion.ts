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
