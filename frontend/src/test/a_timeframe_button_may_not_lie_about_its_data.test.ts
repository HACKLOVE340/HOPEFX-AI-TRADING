/**
 * A control may not claim a state it cannot show.
 *
 * Measured, then read in the source. The operating-page census clicked every control on `/nuclear` and
 * recorded `1m` and `5m` as **dead**: clicking them changed nothing. The reason was not a missing handler —
 * `NuclearCandleChart` switches between `bars1m`/`bars5m`/`bars1h`, filled only from a websocket `chart_state`
 * message, and nothing else in the frontend ever writes them. On a deployment whose `bars` map carries one
 * timeframe, the other two sets stay empty, and the update effect returned early on an empty set:
 *
 *     if (!candleRef.current || !bars.length) return;   // keeps the PREVIOUS set's candles
 *
 * so the selector read `5m` while the canvas still showed 1m candles. That is worse than a dead button: it is
 * a lie the reader has no way to catch.
 *
 * The rule now lives in one pure function, and this file holds it to the two things it must never do:
 * offer a timeframe the feed has not delivered, and draw one timeframe's candles under another's label.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { timeframeState } from '../features/chart-bot/lib/timeframeState';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

const FULL = { '1m': 120, '5m': 90, '1h': 60 };

describe('the timeframe rule', () => {
  it('marks a timeframe with no bars unavailable, and says which', () => {
    const state = timeframeState({ '1m': 120, '5m': 0, '1h': 0 }, '1m');
    const fiveMinute = state.options.find((o) => o.timeframe === '5m')!;
    expect(fiveMinute.available).toBe(false);
    expect(fiveMinute.reason).toMatch(/No 5m bars/);
    // The one with bars stays available and reports what it holds.
    expect(state.options.find((o) => o.timeframe === '1m')!.reason).toMatch(/120 1m bars/);
    // Nothing to explain: the active set has bars.
    expect(state.chartNotice).toBeNull();
    expect(state.clearCandles).toBe(false);
  });

  it('clears the canvas rather than draw one timeframe under another label', () => {
    const state = timeframeState({ '1m': 120, '5m': 0, '1h': 0 }, '5m');
    expect(state.clearCandles).toBe(true);
    expect(state.chartNotice).toMatch(/no 5m bars/i);
    // …and it names the timeframe the feed does carry, so the reader knows what to pick.
    expect(state.chartNotice).toMatch(/1m/);
  });

  it('stays quiet when nothing has arrived at all', () => {
    // The chart's own empty state owns that case; a second sentence saying the same thing is noise.
    const state = timeframeState({ '1m': 0, '5m': 0, '1h': 0 }, '1m');
    expect(state.chartNotice).toBeNull();
    expect(state.clearCandles).toBe(false);
    expect(state.options.every((o) => !o.available)).toBe(true);
  });

  it('marks the requested timeframe as active even when the feed cannot satisfy it', () => {
    // The selection is the reader's, so it is not moved for them; what changes is that the control cannot be
    // presented as a pressed toggle while it is disabled (the component does that with `&& !unavailable`).
    const state = timeframeState({ '1m': 0, '5m': 90, '1h': 0 }, '1m');
    expect(state.options.find((o) => o.timeframe === '1m')!.active).toBe(true);
    expect(state.options.find((o) => o.timeframe === '1m')!.available).toBe(false);
  });

  it('never leaves the active timeframe unmarked', () => {
    for (const active of ['1m', '5m', '1h'] as const) {
      const state = timeframeState(FULL, active);
      const marked = state.options.filter((o) => o.active);
      expect(marked).toHaveLength(1);
      expect(marked[0]!.timeframe).toBe(active);
    }
  });
});

describe('the chart component obeys the rule', () => {
  const component = () => read('features/chart-bot/components/NuclearCandleChart.tsx');

  it('disables a timeframe the feed has not delivered, with the reason on the control', () => {
    const source = component();
    expect(source).toMatch(/disabled=\{unavailable\}/);
    expect(source).toMatch(/title=\{state\?\.reason\}/);
    // A disabled control that still claims to be pressed is a contradiction to a screen reader.
    expect(source).toMatch(/aria-disabled=\{unavailable\}/);
    // …and it may not announce a pressed state it cannot reach: a disabled toggle that says `aria-pressed`
    // is a contradiction to a screen reader. The browser probe caught exactly this on its first run.
    expect(source).toMatch(/aria-pressed=\{isActive && !unavailable\}/);
  });

  it('no longer returns early with the previous timeframe still on the canvas', () => {
    const source = component();
    // The exact line the defect lived on.
    expect(source).not.toMatch(/if \(!candleRef\.current \|\| !bars\.length\) return;/);
    expect(source).toMatch(/candleRef\.current\.setData\(\[\]\)/);
    expect(source).toMatch(/tfState\.clearCandles/);
    expect(source).toMatch(/tfState\.chartNotice/);
  });

  it('takes availability from the store the bars come from', () => {
    const source = component();
    const store = read('features/chart-bot/store/nuclear-store.ts');
    // The counts must be the length of the same three arrays the chart switches between.
    expect(store).toMatch(/s\.bars1m\.length/);
    expect(store).toMatch(/s\.bars5m\.length/);
    expect(store).toMatch(/s\.bars1h\.length/);
    // …and the component must read those three numbers.
    for (const selector of ['selectBarCount1m', 'selectBarCount5m', 'selectBarCount1h']) {
      expect(store).toMatch(new RegExp(`export const ${selector} =`));
      expect(source).toMatch(new RegExp(`useNuclearStore\\(${selector}\\)`));
    }
  });

  it('hands zustand primitives, never a freshly built object', () => {
    // Measured, on the repaired page, before this rule: a selector returning `{ '1m': …, '5m': …, '1h': … }`
    // is a new object on every read, `Object.is` sees a change every time, and the route re-rendered itself
    // down from ten controls to two before React refused the update. A "nicer" selector is a broken page.
    const source = component();
    expect(source).not.toMatch(/useNuclearStore\(\s*\w*selectBarCounts/);
    expect(source).not.toMatch(/useNuclearStore\(\s*\(s\)\s*=>\s*\(\{/);
    // `countsFromLengths` builds the object once, inside the memo, from the three primitives.
    expect(source).toMatch(/countsFromLengths\(bars1mCount, bars5mCount, bars1hCount\)/);
  });
});
