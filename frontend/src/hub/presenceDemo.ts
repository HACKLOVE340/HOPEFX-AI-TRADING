/**
 * hub/presenceDemo.ts — a labelled harness for watching the body react
 * without a backend. `?presenceDemo=1` seeds the presence picture with
 * deterministic, bounded scene values and badges them on the picture's face:
 * **demo evidence — not live**. Nothing here feeds task authority, trading,
 * or the transcript; it exists so the owner can see the anatomy respond in
 * a sandbox where no broker feed exists. Without the parameter this module
 * is inert — the presence runs on its real measured inputs only.
 */

import { useEffect, useRef, useState } from 'react';
import type { Presence, PresenceChannels, PresenceState } from './presence';

const DEMO_STATES: PresenceState[] = ['idle', 'listening', 'thinking', 'speaking'];
const PHASE_MS = 4_000;

const clamp01 = (v: number) => Math.max(0.05, Math.min(1, v));

/** The deterministic demo scene at `ms`. Pure: same input, same scene —
 *  bounded channels, an honest reason string, never offline. */
export function demoSceneAt(ms: number): {
  presence: Presence;
  channels: PresenceChannels;
  speaking: boolean;
} {
  const phase = Math.floor(ms / PHASE_MS) % DEMO_STATES.length;
  const state = DEMO_STATES[phase];
  if (state === undefined) throw new Error('demo state table drifted');
  const t = ms / 1000;
  const presence: Presence = {
    state,
    reason: 'demo evidence — not live: no broker feed exists in this sandbox',
    tone: 'ok',
    intensity: 0.35 + 0.3 * Math.abs(Math.sin(t * 0.4)),
    riskHeadroom: 0.62,
    headroomKnown: true,
  };
  const channels: PresenceChannels = {
    presence: 1,
    modelRoute: clamp01(0.5 + 0.4 * Math.sin(t * 0.7)),
    agents: clamp01(0.4 + 0.4 * Math.sin(t * 0.9 + 1)),
    risk: clamp01(0.3 + 0.5 * Math.abs(Math.sin(t * 0.5 + 2))),
    market: clamp01(0.5 + 0.5 * Math.sin(t * 1.1 + 3)),
  };
  return { presence, channels, speaking: state === 'speaking' };
}

export interface PresenceDemo {
  demo: true;
  presence: Presence;
  channels: PresenceChannels;
  speaking: boolean;
}

/**
 * Returns the demo scene when `?presenceDemo=1` is set, otherwise `null`
 * and the caller runs on its real measured inputs. `readParam` is
 * injectable so tests can pin the query without touching `location`.
 *
 * Defect 8 (AI_PRESENCE_ACTUAL.md): the harness worked in production
 * builds. It is a sandbox artifact for watching the anatomy respond where
 * no broker feed exists, so it now activates only when `import.meta.env.DEV`
 * is true — dev server and tests, never a production bundle.
 */
export function usePresenceDemo(readParam: () => string | null = () =>
  typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get('presenceDemo'),
): PresenceDemo | null {
  // Dev-only: `import.meta.env.DEV` is true in the dev server and in vitest,
  // false in a production build, where the parameter is then ignored.
  const [enabled] = useState(() => import.meta.env.DEV && readParam() !== null);
  const [ms, setMs] = useState(0);
  const raf = useRef(0);
  useEffect(() => {
    if (!enabled) return;
    let last = performance.now();
    const frame = (now: number) => {
      raf.current = window.requestAnimationFrame(frame);
      if (now - last >= 200) {
        last = now;
        setMs(now);
      }
    };
    raf.current = window.requestAnimationFrame(frame);
    return () => window.cancelAnimationFrame(raf.current);
  }, [enabled]);
  if (!enabled) return null;
  return { demo: true, ...demoSceneAt(ms) };
}
