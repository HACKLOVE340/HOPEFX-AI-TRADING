/**
 * hub/micBus.ts — whether a microphone is open right now, readable from anywhere.
 *
 * `presence.ts` derives the head's state from real inputs, and one of those inputs is
 * `micOpen`. Two callers passed the literal `false`: `PresenceAnywhereMount` (the head on every
 * page) and the overlay's own `signalsFromPresence` call. So the head could not show that it was
 * listening, however clearly the operator was talking to it — the state existed, was tested, and
 * was never fed. That is the dead-control shape this repository keeps finding.
 *
 * Speech has `speechBus` for the same reason and with the same design: a module singleton with an
 * explicit subscribe, written from the hook that owns the microphone and read by canvases in
 * unrelated subtrees. React context would have to sit above both and re-render its whole subtree
 * on every listen/unlisten transition.
 *
 * What it does NOT do: open a microphone, ask permission, or imply that one is available. It only
 * carries the answer the hook already computed.
 */
import { useSyncExternalStore } from 'react';

let open = false;
const listeners = new Set<() => void>();

/** Record the microphone's actual state. Idempotent: a repeated value notifies nobody. */
export function publishMic(next: boolean): void {
  if (next === open) return;
  open = next;
  listeners.forEach((fn) => fn());
}

export function micIsOpen(): boolean {
  return open;
}

export function subscribeMic(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

/** True while any mounted voice hook is capturing. */
export function useMicOpen(): boolean {
  return useSyncExternalStore(subscribeMic, micIsOpen, micIsOpen);
}

/** Tests only. */
export function resetMicBus(): void {
  open = false;
  listeners.clear();
}
