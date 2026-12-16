/**
 * What a timeframe control may claim, and what the chart it drives may show.
 *
 * The defect this exists for was measured, not guessed. The operating-page census
 * (`audit-2026-10/browser/drilldown.mjs`) clicked every control on `/nuclear` and recorded two of them as
 * **dead** — the `1m` and `5m` buttons: clicking them changed nothing on the page. Reading the source found
 * why. `NuclearCandleChart` offers three timeframes and switches between `bars1m` / `bars5m` / `bars1h` in
 * `nuclear-store`, which are filled only from a websocket `chart_state` message's `bars` map. On this
 * deployment that map carries one timeframe, so two of the three sets are always empty — and the update
 * effect returned early on an empty set:
 *
 *     if (!candleRef.current || !bars.length) return;   // silently keeps the PREVIOUS set's candles
 *
 * So the selector said `5m` while the canvas showed `1m` candles: a control whose state and whose data
 * disagreed, which is worse than a control that does nothing, because it is believed.
 *
 * The rule here is the one every figure on this platform now follows (see
 * `components/figureAnswerRows.ts`): **a control may not claim a state it cannot show.** A timeframe with no
 * bars is *unavailable* — it says so before it is clicked and it cannot become active; a timeframe that is
 * active with no bars shows the reason instead of stale candles from another timeframe.
 *
 * Pure, so the rule is testable without a browser, and so no component can quietly invent a fourth state.
 */

/** The timeframes the nuclear chart offers. Widened with the store's own union. */
export type NuclearTimeframe = '1m' | '5m' | '1h';

export interface TimeframeAvailability {
  readonly timeframe: NuclearTimeframe;
  /** How many bars the deployment has actually delivered for this timeframe. */
  readonly bars: number;
  readonly available: boolean;
  readonly active: boolean;
  /** What the button says for itself — used as `title` and as the disabled reason. */
  readonly reason: string;
}

export interface TimeframeState {
  readonly options: readonly TimeframeAvailability[];
  /**
   * The line the chart shows when the active timeframe has nothing. `null` when there is nothing to say:
   * either bars exist, or no timeframe has any bars at all (in which case the chart's own empty state owns
   * the explanation and this would be a second voice saying the same thing).
   */
  readonly chartNotice: string | null;
  /**
   * Whether candles must be **cleared**. True when the active set is empty while another set has bars —
   * the one case where leaving the canvas alone would show one timeframe's candles under another's label.
   */
  readonly clearCandles: boolean;
}

const ORDER: readonly NuclearTimeframe[] = ['1m', '5m', '1h'];

/**
 * How to read the counts without breaking the store.
 *
 * `useNuclearStore(selectBarCounts)` would return a **new object on every call**, and zustand compares
 * selections with `Object.is` — so every store read looked like a state change and the nuclear page
 * re-rendered until React refused the update. Measured on the running page: the route fell from ten
 * controls to two. Three primitive selections, merged in a memo, keep the selector referentially stable;
 * `countsFromLengths` is that merge, exported so the component and this file cannot drift apart.
 */
export function countsFromLengths(
  oneMinute: number,
  fiveMinute: number,
  oneHour: number,
): Record<NuclearTimeframe, number> {
  return { '1m': oneMinute, '5m': fiveMinute, '1h': oneHour };
}

export function timeframeState(
  counts: Readonly<Record<NuclearTimeframe, number>>,
  active: NuclearTimeframe,
): TimeframeState {
  const total = ORDER.reduce((sum, tf) => sum + (counts[tf] ?? 0), 0);
  const options = ORDER.map<TimeframeAvailability>((timeframe) => {
    const bars = counts[timeframe] ?? 0;
    return {
      timeframe,
      bars,
      available: bars > 0,
      active: timeframe === active,
      reason:
        bars > 0
          ? `${bars} ${timeframe} bar${bars === 1 ? '' : 's'} from this source`
          : `No ${timeframe} bars have arrived from this source`,
    };
  });

  const activeBars = counts[active] ?? 0;
  if (activeBars > 0) return { options, chartNotice: null, clearCandles: false };

  // Nothing at all: the chart's own empty state explains it once. Two explanations for one absence is the
  // "five pages in one page" mistake in miniature.
  if (total === 0) return { options, chartNotice: null, clearCandles: false };

  const withBars = ORDER.filter((tf) => (counts[tf] ?? 0) > 0).join(', ');
  return {
    options,
    chartNotice: `The source has delivered no ${active} bars. Nothing is drawn rather than another timeframe's candles — this feed carries ${withBars}.`,
    clearCandles: true,
  };
}
