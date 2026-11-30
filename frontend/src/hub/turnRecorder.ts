/**
 * Records presence turns for the reply-timing evaluation
 * (`ai/evals/turn_timing.py`, GATE_A_REPORT §5b).
 *
 * A turn opens when the user's speech ends (the recogniser finalised or ended)
 * and closes on the first audible frame of the reply (the voice lease's media
 * `playing`). Nothing else opens or closes one, so a turn is only ever a pair
 * of measured events. Exported rows use the harness's field names.
 */

/**
 * turn: a reply after the user ended. overlap: the reply's audio started
 * before the user's speech ended. interruption: the user barged in and the
 * presence stopped. backchannel: user speech during the reply that the floor
 * hold kept (it did not take the floor); its own row, never a turn without a
 * reply.
 */
export type TurnKind = 'turn' | 'backchannel' | 'interruption' | 'overlap';

export interface RecordedTurn {
  kind: TurnKind;
  user_end_ms: number;
  reply_start_ms: number | null;
  user_barged_in: boolean;
  presence_stopped: boolean;
  /** Measured speech length, for a backchannel row. */
  speech_ms?: number;
}

const LIMIT = 500;
const turns: RecordedTurn[] = [];
/** The turn waiting for its reply, if any. */
let open: RecordedTurn | null = null;
/** The turn whose reply is playing now (a barge-in lands on it). */
let speaking: RecordedTurn | null = null;

function now(): number {
  return typeof performance !== 'undefined' ? performance.now() : Date.now();
}

function push(turn: RecordedTurn): void {
  turns.push(turn);
  if (turns.length > LIMIT) turns.splice(0, turns.length - LIMIT);
}

/** The user stopped speaking (recogniser final result or end). */
export function markUserSpeechEnd(at: number = now()): void {
  if (!Number.isFinite(at)) return;
  // A turn left without a reply is kept, honestly, as "no reply".
  if (open) push(open);
  open = { kind: 'turn', user_end_ms: at, reply_start_ms: null, user_barged_in: false, presence_stopped: false };
  speaking = null;
}

/** The reply's first audible frame. Ignored when no user turn is open. */
export function markReplyAudioStart(at: number = now()): void {
  if (!open || !Number.isFinite(at)) return;
  open.reply_start_ms = at;
  if (at < open.user_end_ms) open.kind = 'overlap';
  push(open);
  speaking = open;
  open = null;
}

/** Someone barged in on the reply that is playing. */
export function markBargeIn(_cause: 'user' | 'vad'): void {
  if (speaking) speaking.user_barged_in = true;
}

/** The presence stopped its reply before the audio ended. */
export function markPresenceStopped(): void {
  if (!speaking) return;
  speaking.presence_stopped = true;
  if (speaking.user_barged_in) speaking.kind = 'interruption';
}

/** User speech during the reply that the floor hold kept: a backchannel. */
export function markBackchannel(at: number = now(), speechMs: number | null = null): void {
  if (!Number.isFinite(at)) return;
  const row: RecordedTurn = {
    kind: 'backchannel', user_end_ms: at, reply_start_ms: null, user_barged_in: false, presence_stopped: false,
  };
  if (speechMs !== null && Number.isFinite(speechMs)) row.speech_ms = speechMs;
  push(row);
}

/** The reply finished playing on its own. */
export function markReplyAudioEnd(): void {
  speaking = null;
}

/** Recorded turns, oldest first, in the harness's shape. */
export function exportTurns(): RecordedTurn[] {
  const out = turns.map((t) => ({ ...t }));
  if (open) out.push({ ...open });
  return out;
}

export function resetTurns(): void {
  turns.length = 0;
  open = null;
  speaking = null;
}
