/**
 * `GET /api/ai/presence/signals` reaches the presence's face.
 *
 * Before this, three of `chooseHeadMode`'s eleven modes could never fire in
 * the running app: no production caller passed `refused` or `reactedWithinMs`
 * (and `PresenceCore` had no prop for the latter), and nothing read the
 * signals route — it had no frontend consumer at all. `refusing` and
 * `reaction` were states drawn in tests only.
 */

import { describe, it, expect } from 'vitest';
import { chooseHeadMode, signalsFromPresence } from '../hub/headModes';
import { headSignalsFromWire, REFUSAL_HOLD_MS } from '../hub/presenceSignals';

const CALM = { state: 'idle', tone: 'ok', intensity: 0.2, riskHeadroom: 0.9 } as const;

function wire(latest: unknown) {
  return { latest_event: latest, refusals: { status: 'measured', value: [] }, vision: { status: 'measured', value: { available: false } } };
}

describe('presence signals → head signals', () => {
  it('a recent ledger refusal makes the face refuse', () => {
    const s = headSignalsFromWire(wire({ status: 'measured', value: { kind: 'refusal', actor: 'risk' }, age_ms: 1200 }), 0);
    expect(s.refused).toBe(true);
    const chosen = chooseHeadMode(signalsFromPresence(CALM as never, { refused: s.refused, reactedWithinMs: s.reactedWithinMs }));
    expect(chosen.mode).toBe('refusing');
  });

  it('a refusal older than the hold is history, not a mood', () => {
    const s = headSignalsFromWire(wire({ status: 'measured', value: { kind: 'refusal' }, age_ms: REFUSAL_HOLD_MS + 1 }), 0);
    expect(s.refused).toBe(false);
  });

  it('a decision that just landed produces a reaction, and its age grows with time', () => {
    const s = headSignalsFromWire(wire({ status: 'measured', value: { kind: 'decision' }, age_ms: 300 }), 0);
    expect(s.refused).toBe(false);
    expect(s.reactedWithinMs).toBe(300);
    expect(chooseHeadMode(signalsFromPresence(CALM as never, { reactedWithinMs: s.reactedWithinMs })).mode).toBe('reaction');
    const later = headSignalsFromWire(wire({ status: 'measured', value: { kind: 'decision' }, age_ms: 300 }), 5000);
    expect(later.reactedWithinMs).toBe(5300);
  });

  it('an absent or malformed reading claims nothing', () => {
    for (const body of [null, {}, wire({ status: 'absent', value: null, age_ms: null }), wire({ status: 'measured', value: { kind: 'refusal' }, age_ms: 'x' })]) {
      const s = headSignalsFromWire(body, 0);
      expect(s.refused).toBe(false);
      expect(s.reactedWithinMs).toBeNull();
    }
  });

  it('PresenceCore accepts a reaction age, so the mode is reachable from a mount', async () => {
    const src = (await import('../hub/PresenceCore.tsx?raw')).default as string;
    expect(src).toMatch(/reactedWithinMs\??:/);
    const mount = (await import('../hub/PresenceAnywhereMount.tsx?raw')).default as string;
    expect(mount).toMatch(/usePresenceSignals\(/);
  });
});
