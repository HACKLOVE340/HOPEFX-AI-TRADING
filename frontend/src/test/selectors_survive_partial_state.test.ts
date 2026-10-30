/**
 * Selectors must not throw on a partial store state.
 *
 * `selectFeedLive` read `s.prices['XAU/USD']` with no guard. Any state that had
 * no price map made it throw, which surfaced as three failing tests on main
 * (F1-02 and F3-01) and would have crashed a render the same way. A selector is
 * read on every render, so a throw here is a whole-screen failure. These tests
 * pin the behaviour: a missing map is treated as unknown (not live), never as
 * an exception or as proof that a real feed is connected.
 */
import { describe, it, expect } from 'vitest';
import { selectFeedLive, selectPrice } from '../store';

const partial = (over: Record<string, unknown>) => over as never;

describe('selectors survive a partial store state', () => {
  it('selectFeedLive does not throw when the price map is absent', () => {
    const state = partial({ wsStatus: 'connected', feedStale: false, lastDataAt: Date.now() });
    expect(() => selectFeedLive(state)).not.toThrow();
    expect(selectFeedLive(state)).toBe(false);
  });

  it('selectFeedLive is false for a paper-only XAU/USD feed, even with a price map', () => {
    const state = partial({
      wsStatus: 'connected',
      feedStale: false,
      lastDataAt: Date.now(),
      prices: { 'XAU/USD': { paper_only: true } },
    });
    expect(selectFeedLive(state)).toBe(false);
  });

  it('selectPrice returns undefined, not a throw, when the map is absent', () => {
    expect(() => selectPrice('XAU/USD')(partial({}))).not.toThrow();
    expect(selectPrice('XAU/USD')(partial({}))).toBeUndefined();
  });
});
