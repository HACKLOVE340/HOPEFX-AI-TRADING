/**
 * hub/presenceSignals.ts — the presence's reading of `GET /api/ai/presence/signals`.
 *
 * The route (api/ai_presence_signals.py) is design-agnostic: measurements with a
 * source and an age, never a mood. This file turns the two that the face's
 * auto mode needs — "the platform just refused something" and "something just
 * landed" — into `HeadSignals` fields. Until it existed, `refusing` and
 * `reaction` were modes no running mount could reach.
 *
 * Absent or malformed readings claim nothing: refused=false, no reaction age.
 * The route is superadmin-only, like the Hub; callers mount this only there.
 */

import { useEffect, useState } from 'react';

export const SIGNALS_URL = '/api/ai/presence/signals';
/** A refusal colours the face for this long, then it is history. */
export const REFUSAL_HOLD_MS = 30_000;
/** Re-read cadence. A ledger refusal also pushes a frame, which re-reads at once. */
export const SIGNALS_POLL_MS = 15_000;
/** Window event the socket hook raises on a `presence_signals_changed` frame. */
export const PRESENCE_SIGNALS_EVENT = 'hopefx:presence-signals-changed';

export interface FaceSignals {
  refused: boolean;
  /** ms since the newest ledger event, or null when none was measured. */
  reactedWithinMs: number | null;
}

const NOTHING: FaceSignals = { refused: false, reactedWithinMs: null };

/** `elapsedMs`: time since the body was fetched, so the age keeps growing. */
export function headSignalsFromWire(body: unknown, elapsedMs: number): FaceSignals {
  const latest = (body as { latest_event?: unknown } | null)?.latest_event as
    | { status?: unknown; value?: { kind?: unknown } | null; age_ms?: unknown }
    | undefined;
  if (!latest || latest.status !== 'measured' || !latest.value) return NOTHING;
  const age = latest.age_ms;
  if (typeof age !== 'number' || !Number.isFinite(age) || age < 0) return NOTHING;
  const now = age + Math.max(0, elapsedMs);
  return { refused: latest.value.kind === 'refusal' && now <= REFUSAL_HOLD_MS, reactedWithinMs: now };
}

// ── One shared poll (PORT_PLAN step 2, REMAINING B-5) ─────────────────────
//
// The face (PresenceStage, PresenceAnywhere) and the presence world read the
// same superadmin-only, rate-limited route. One poller serves them all; the
// HTTP outcome is kept beside the body so a 429 or a network failure is shown
// as what it is, never as data and never as an empty list.

export interface SignalsSnapshot {
  /** The response body, only for a 2xx; null otherwise. */
  body: unknown;
  /** HTTP status, or null when no response arrived. */
  status: number | null;
  /** True when the request never got a response. */
  network: boolean;
  /** When this snapshot was taken (ms since epoch). */
  at: number;
}

let snapshot: SignalsSnapshot | null = null;
const listeners = new Set<() => void>();
let pollTimer: number | null = null;
let storeFetcher: typeof fetch | null = null;
let generation = 0;

function emit(): void {
  for (const l of [...listeners]) l();
}

async function loadSignals(): Promise<void> {
  const f = storeFetcher;
  if (!f) return;
  const gen = generation;
  let next: SignalsSnapshot;
  try {
    const res = await f(SIGNALS_URL, { credentials: 'include' });
    next = { body: res.ok ? await res.json() : null, status: res.status, network: false, at: Date.now() };
  } catch {
    next = { body: null, status: null, network: true, at: Date.now() };
  }
  if (gen !== generation || listeners.size === 0) return;
  snapshot = next;
  emit();
}

const onSignalsPush = () => { void loadSignals(); };

/** Subscribe to the shared signals poll; returns the unsubscribe. */
export function subscribeSignals(listener: () => void, fetcher: typeof fetch = fetch): () => void {
  listeners.add(listener);
  if (listeners.size === 1) {
    storeFetcher = fetcher;
    void loadSignals();
    pollTimer = window.setInterval(() => { void loadSignals(); }, SIGNALS_POLL_MS);
    window.addEventListener(PRESENCE_SIGNALS_EVENT, onSignalsPush);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      if (pollTimer !== null) window.clearInterval(pollTimer);
      pollTimer = null;
      window.removeEventListener(PRESENCE_SIGNALS_EVENT, onSignalsPush);
      generation += 1;
    }
  };
}

export function readSignalsSnapshot(): SignalsSnapshot | null {
  return snapshot;
}

/** Test seam: forget every subscriber and the last snapshot. */
export function resetSignalsStoreForTests(): void {
  listeners.clear();
  if (pollTimer !== null) window.clearInterval(pollTimer);
  pollTimer = null;
  window.removeEventListener(PRESENCE_SIGNALS_EVENT, onSignalsPush);
  snapshot = null;
  storeFetcher = null;
  generation += 1;
}

/** The shared snapshot while `enabled`. */
export function useSignalsSnapshot(enabled: boolean, fetcher: typeof fetch = fetch): SignalsSnapshot | null {
  const [snap, setSnap] = useState<SignalsSnapshot | null>(() => (enabled ? snapshot : null));
  useEffect(() => {
    if (!enabled) {
      setSnap(null);
      return;
    }
    setSnap(snapshot);
    return subscribeSignals(() => setSnap(snapshot), fetcher);
  }, [enabled, fetcher]);
  return snap;
}

/** Reads the signals route while `enabled`; re-derives ages every second. */
export function usePresenceSignals(enabled: boolean, fetcher: typeof fetch = fetch): FaceSignals {
  const snap = useSignalsSnapshot(enabled, fetcher);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!enabled || !snap) return;
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [enabled, snap]);

  return snap && !snap.network ? headSignalsFromWire(snap.body, Math.max(0, now - snap.at)) : NOTHING;
}
