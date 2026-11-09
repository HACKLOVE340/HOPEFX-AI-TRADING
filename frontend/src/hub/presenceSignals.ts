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

/** Reads the signals route while `enabled`; re-derives ages every second. */
export function usePresenceSignals(enabled: boolean, fetcher: typeof fetch = fetch): FaceSignals {
  const [reading, setReading] = useState<{ body: unknown; at: number } | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!enabled) return;
    let live = true;
    const load = async () => {
      try {
        const res = await fetcher(SIGNALS_URL, { credentials: 'include' });
        const body = res.ok ? await res.json() : null;
        if (live) setReading({ body, at: Date.now() });
      } catch {
        if (live) setReading(null);
      }
    };
    void load();
    const poll = window.setInterval(load, SIGNALS_POLL_MS);
    const onPush = () => { void load(); };
    window.addEventListener(PRESENCE_SIGNALS_EVENT, onPush);
    return () => {
      live = false;
      window.clearInterval(poll);
      window.removeEventListener(PRESENCE_SIGNALS_EVENT, onPush);
    };
  }, [enabled, fetcher]);

  useEffect(() => {
    if (!enabled || !reading) return;
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [enabled, reading]);

  return reading ? headSignalsFromWire(reading.body, now - reading.at) : NOTHING;
}
