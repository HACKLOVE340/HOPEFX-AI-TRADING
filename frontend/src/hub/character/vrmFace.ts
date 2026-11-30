/**
 * The VRM character's face, from the same measurements the drawn head reads.
 *
 * Inputs only: the chosen head mode and its `Expression` (`hub/headModes.ts`),
 * the blink clock (`blinkAt`), and the speech bus frame (`hub/speechBus.ts`).
 * Output: weights for the VRM expression presets. Nothing here invents a mood:
 * brows and lids follow the mode's expression exactly as the drawn head's do,
 * the mouth moves only while speech is actually playing, and `happy` is never
 * set, because no measurement this platform takes means "pleased".
 */

import type { Expression, HeadMode } from '../headModes';
import { mouthFor } from '../head';
import type { SpeechFrame } from '../speechBus';

export const VRM_VISEMES = ['aa', 'ih', 'ou', 'ee', 'oh'] as const;
export const VRM_EMOTIONS = ['happy', 'angry', 'sad', 'relaxed', 'surprised'] as const;
export type VrmPreset = (typeof VRM_VISEMES)[number] | (typeof VRM_EMOTIONS)[number] | 'blink';
export type VrmWeights = Record<VrmPreset, number>;

export interface FaceInput {
  mode: HeadMode;
  expression: Expression;
  /** 0 open … 1 shut, from `blinkAt`. */
  blink: number;
  speech: SpeechFrame | null;
}

const clamp01 = (v: number) => (Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 0);

/** Which viseme the character being spoken is closest to. */
function visemeFor(ch: string): (typeof VRM_VISEMES)[number] {
  if (ch === 'o') return 'oh';
  if (ch === 'u' || ch === 'w') return 'ou';
  if (ch === 'e') return 'ee';
  if (ch === 'i' || ch === 'y') return 'ih';
  return 'aa';
}

export function vrmExpressionWeights({ mode, expression, blink, speech }: FaceInput): VrmWeights {
  const w: VrmWeights = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0, happy: 0, angry: 0, sad: 0, relaxed: 0, surprised: 0, blink: 0 };

  w.blink = clamp01(Math.max(blink, expression.lidClosure));

  if (speech?.speaking) {
    const mouth = mouthFor(speech.utterance, speech.progress, true);
    let viseme: (typeof VRM_VISEMES)[number] = 'aa';
    if (mouth.measured && speech.progress !== null && speech.utterance.length > 0) {
      const i = Math.max(0, Math.min(speech.utterance.length - 1, Math.floor(speech.progress * speech.utterance.length)));
      viseme = visemeFor((speech.utterance[i] ?? ' ').toLowerCase());
    }
    w[viseme] = clamp01(mouth.openness);
  }

  // Brows: raised reads as alarm, drawn down as worry — the drawn head's `brow`.
  if (expression.brow > 0) w.surprised = clamp01(expression.brow * 0.7);
  if (expression.brow < 0) w.sad = clamp01(-expression.brow * 0.7);
  if (mode === 'refusing') w.angry = 0.25;
  if (mode === 'dormant') w.relaxed = 0.4;
  return w;
}
