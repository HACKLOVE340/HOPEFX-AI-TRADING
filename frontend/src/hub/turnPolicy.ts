/**
 * When the presence may start its reply, and when a burst of user speech
 * during a reply is a backchannel, from smart-turn's verdict (owner,
 * 2026-11-30). smart-turn beat the silence rule on 3,153 labelled clips
 * (92.4% vs 50.4%); the silence rule stays as the fallback.
 *
 * - Reply start: on "complete" at once; on "incomplete" only after
 *   MAX_SILENCE_MS of silence; on an unknown verdict (no model, no server)
 *   after the existing SILENCE_RULE_MS.
 * - Floor hold: only an explicit "incomplete" makes a burst a backchannel.
 */
import type { TurnVerdict } from './smartTurn';

/** The silence a recogniser waits before it finalises today (the incumbent rule). */
export const SILENCE_RULE_MS = 800;
/** The longest the presence waits on an "incomplete" before it replies anyway. */
export const MAX_SILENCE_MS = 2000;

export function shouldStartReply(verdict: TurnVerdict, silenceMs: number): boolean {
  if (verdict.complete === true) return true;
  if (verdict.complete === false) return silenceMs >= MAX_SILENCE_MS;
  return silenceMs >= SILENCE_RULE_MS;
}

export function burstIsBackchannel(verdict: TurnVerdict): boolean {
  return verdict.complete === false;
}
