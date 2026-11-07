/**
 * chartCoverage — which symbols and timeframes this deployment can actually
 * chart, and what the bars on screen really are.
 *
 * ## The two complaints this answers
 *
 * "All candles that have been displayed do not have long history" and "some of
 * the symbols did not have enough history to display a candle" were both true of
 * the pickers rather than of the data. Measured against the running stack on
 * 2026-11-05:
 *
 *   - The terminal's symbol list held six instruments. The order allowlist holds
 *     eight — `AUDUSD` and `USDCHF` were missing, so two tradable symbols could
 *     not be charted at all, and nothing said so.
 *   - The timeframe row offered `1m`, `5m` and `15m`. The bundled history holds
 *     no minutes (`/api/data-layer/history-coverage` reports
 *     `minutes_available: false`, because the exports are H1 and coarser), so
 *     those three answered 503 on every install without a live intraday feed —
 *     three dead buttons out of six.
 *   - The row omitted `1w` and `1M`, which the exports *do* serve going back
 *     years. The two timeframes that would have shown long history were the two
 *     not on offer.
 *   - `Trading.tsx` asked `/trading/ohlcv` for 300 bars regardless of timeframe.
 *     At `1h` that is roughly a fortnight of a series holding ~5,000 bars; the
 *     chart-bot's `ohlcvLimitFor()` had already been widened for exactly this
 *     reason and the terminal never used it.
 *
 * ## What this module does NOT do
 *
 * It does not hide a timeframe that a live feed could serve. Intraday stays
 * selectable and is marked `needsFeed`, because hiding it would take the chart
 * away from the operator who *does* have an intraday provider. The picker says
 * which is which; the server still refuses honestly if one is chosen without a
 * feed.
 *
 * It also does not claim the bars are live. The bundled exports are history,
 * served with `historical_only: true` and `as_of`; a week-old close must never
 * read as the current price, so `describeProvenance()` returns the label the
 * chart shows beside them.
 */

/** Chart spells a timeframe `1M`; the exports spell it `MN1`. */
const EXPORT_TO_CHART: Readonly<Record<string, string>> = {
  M1: '1m',
  M5: '5m',
  M15: '15m',
  M30: '30m',
  H1: '1h',
  H4: '4h',
  D1: '1d',
  W1: '1w',
  MN1: '1M',
};

/** Finest to coarsest — the order every picker renders in. */
export const CHART_TIMEFRAME_ORDER: readonly string[] = [
  '1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M',
];

/**
 * Timeframes the bundled exports serve. Coarser than an hour only: the exports
 * contain no minutes, and resampling daily bars up into "intraday" would be a
 * fabrication.
 */
export const EXPORT_TIMEFRAMES: readonly string[] = ['1h', '4h', '1d', '1w', '1M'];

/** Timeframes that exist only while a live intraday feed is up. */
export const FEED_TIMEFRAMES: readonly string[] = ['1m', '5m', '15m', '30m'];

/**
 * The deployment's symbol universe in chart spelling.
 *
 * This is the fallback, used before `/history-coverage` answers and if it never
 * does. It matches `api/auth.py::DEFAULT_ALLOWED_SYMBOLS` minus nothing: a
 * symbol that can be traded but not charted is the disagreement that produced
 * "some of the symbols did not have history" in the first place.
 */
export const CHART_SYMBOLS: readonly string[] = [
  'XAU/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY',
  'AUD/USD', 'USD/CHF', 'BTC/USD', 'ETH/USD',
];

export interface HistoryCoverage {
  symbol_count: number;
  /** Canonical symbol (`EURUSD`) → export granularities (`["H1","D1",…]`). */
  symbols: Record<string, string[]>;
  /** Chart spellings the server says it serves at all. */
  chart_timeframes: string[];
  minutes_available: boolean;
}

/** `XAU/USD`, `xau_usd`, `XAUUSD` all mean the same instrument. */
export function canonicalSymbol(symbol: string): string {
  return symbol.replace(/[/_\-\s]/g, '').toUpperCase();
}

/** What the deployment holds when no export directory has been read yet. */
export const FALLBACK_COVERAGE: HistoryCoverage = {
  symbol_count: CHART_SYMBOLS.length,
  symbols: Object.fromEntries(
    CHART_SYMBOLS.map((symbol) => [canonicalSymbol(symbol), ['H1', 'H4', 'D1', 'W1', 'MN1']]),
  ),
  chart_timeframes: [...EXPORT_TIMEFRAMES],
  minutes_available: false,
};

/**
 * Normalise whatever the server returned into `HistoryCoverage`, or `null`.
 *
 * The endpoint is new, so a stale deployment can answer 404, an HTML error page,
 * or a body with the fields renamed. `null` means "use the fallback" — the
 * pickers must never render empty because a metadata call failed.
 */
export function normalizeCoverage(raw: unknown): HistoryCoverage | null {
  if (!raw || typeof raw !== 'object') return null;
  const body = raw as Record<string, unknown>;
  const symbols = body.symbols;
  if (!symbols || typeof symbols !== 'object' || Array.isArray(symbols)) return null;
  const normalised: Record<string, string[]> = {};
  for (const [symbol, granularities] of Object.entries(symbols as Record<string, unknown>)) {
    if (!Array.isArray(granularities)) continue;
    normalised[canonicalSymbol(symbol)] = granularities.map(String);
  }
  if (Object.keys(normalised).length === 0) return null;
  return {
    symbol_count: typeof body.symbol_count === 'number' ? body.symbol_count : Object.keys(normalised).length,
    symbols: normalised,
    chart_timeframes: Array.isArray(body.chart_timeframes) ? body.chart_timeframes.map(String) : [],
    minutes_available: body.minutes_available === true,
  };
}

/** Export granularities for *symbol* as chart spellings, finest first. */
export function exportTimeframesFor(symbol: string, coverage: HistoryCoverage): string[] {
  const granularities = coverage.symbols[canonicalSymbol(symbol)];
  if (!granularities) return [];
  const chart = new Set<string>();
  for (const granularity of granularities) {
    const mapped = EXPORT_TO_CHART[granularity.toUpperCase()];
    if (mapped) chart.add(mapped);
  }
  return CHART_TIMEFRAME_ORDER.filter((timeframe) => chart.has(timeframe));
}

export interface TimeframeChoice {
  timeframe: string;
  /** False means this deployment has no minute bars until a live feed is up. */
  needsFeed: boolean;
}

/**
 * Every timeframe the picker should offer for *symbol*, in render order.
 *
 * Intraday first so the live operator keeps it where it was, then the exports
 * that do not depend on a feed at all. A symbol with no export still gets the
 * intraday row: it may be priced live, and the server's 503 names the exports
 * that do exist.
 */
export function timeframeChoices(symbol: string, coverage: HistoryCoverage): TimeframeChoice[] {
  const servable = new Set(exportTimeframesFor(symbol, coverage));
  if (servable.size === 0) {
    for (const timeframe of coverage.chart_timeframes) servable.add(timeframe);
  }
  return CHART_TIMEFRAME_ORDER.map((timeframe) => ({
    timeframe,
    needsFeed: !servable.has(timeframe),
  }));
}

/** Timeframes this deployment can serve for *symbol* with no feed at all. */
export function servableTimeframes(symbol: string, coverage: HistoryCoverage): string[] {
  return timeframeChoices(symbol, coverage)
    .filter((choice) => !choice.needsFeed)
    .map((choice) => choice.timeframe);
}

/**
 * The picker's symbol list: the union of the deployment universe and whatever
 * the coverage endpoint reports, universe order first so the list does not
 * reshuffle between renders.
 */
export function symbolChoices(coverage: HistoryCoverage): string[] {
  const seen = new Set<string>();
  const ordered: string[] = [];
  const push = (symbol: string) => {
    const canonical = canonicalSymbol(symbol);
    if (seen.has(canonical)) return;
    seen.add(canonical);
    ordered.push(symbol);
  };
  for (const symbol of CHART_SYMBOLS) {
    if (Object.prototype.hasOwnProperty.call(coverage.symbols, canonicalSymbol(symbol))) push(symbol);
  }
  for (const symbol of CHART_SYMBOLS) push(symbol);
  for (const canonical of Object.keys(coverage.symbols)) {
    if (!seen.has(canonical)) ordered.push(withChartSpelling(canonical));
  }
  return ordered;
}

/** `EURUSD` → `EUR/USD`, `BTCUSD` → `BTC/USD`, unknown shapes unchanged. */
export function withChartSpelling(canonical: string): string {
  const match = /^([A-Z]{3})([A-Z]{3})$/.exec(canonical);
  return match ? `${match[1]}/${match[2]}` : canonical;
}

// ── Provenance ────────────────────────────────────────────────────────────────

export interface BarProvenance {
  /** True when the bars came from the deployment's own exports, not a feed. */
  historicalOnly: boolean;
  /** ISO timestamp of the newest exported bar, when the server names one. */
  asOf: string | null;
  /** `bundled_history`, `yfinance`, `price_engine`, … */
  source: string | null;
}

interface MaybeAnnotatedBar {
  historical_only?: unknown;
  as_of?: unknown;
  source?: unknown;
}

/**
 * What the bars in this response are.
 *
 * `/trading/ohlcv` annotates each bundled bar with `historical_only` and `as_of`
 * on purpose ("so nothing downstream mistakes the last exported bar for the
 * current one") and, until now, nothing downstream read either field. A chart of
 * history labelled `1h` beside a live-looking bid reads as the current session.
 */
export function provenanceOf(bars: readonly unknown[]): BarProvenance | null {
  if (!bars || bars.length === 0) return null;
  const first = bars[0] as MaybeAnnotatedBar | null;
  const last = bars[bars.length - 1] as MaybeAnnotatedBar | null;
  const historicalOnly = first?.historical_only === true || last?.historical_only === true;
  const asOfRaw = last?.as_of ?? first?.as_of;
  const sourceRaw = last?.source ?? first?.source;
  return {
    historicalOnly,
    asOf: typeof asOfRaw === 'string' && asOfRaw ? asOfRaw : null,
    source: typeof sourceRaw === 'string' && sourceRaw ? sourceRaw : null,
  };
}

/** `2026-10-30` from an ISO timestamp, or the input when it is already a date. */
export function asOfLabel(asOf: string | null): string | null {
  if (!asOf) return null;
  const match = /^(\d{4}-\d{2}-\d{2})/.exec(asOf);
  return match?.[1] ?? asOf;
}

/**
 * The one sentence a chart shows under these bars, or `null` when they are live.
 *
 * Deliberately blunt: "HISTORICAL", the date the export ends, and the word "not
 * live". A softer phrasing ("as of 30 Oct") reads as a stale live price, which
 * is the misreading the annotation exists to prevent.
 */
export function describeProvenance(provenance: BarProvenance | null): string | null {
  if (!provenance || !provenance.historicalOnly) return null;
  const end = asOfLabel(provenance.asOf);
  return end
    ? `HISTORICAL · bundled history ends ${end} — not a live price`
    : 'HISTORICAL · bundled export — not a live price';
}
