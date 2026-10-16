/**
 * hooks/useTradeableSymbols.ts
 *
 * Every symbol the platform trades, from the server catalogue — never a subset.
 *
 * Owner directive (2026-10-16): *"every page that shows symbols should show ALL
 * symbols"*. Twelve pages and panels carried their own literal array — five to
 * eight of the seventeen `api/trading.py::_SYMBOL_CATALOGUE` trades — so the
 * Trade page could not select nine of the instruments the API would have
 * accepted, and Research, Replay, Strategy Builder, Pattern Detector, the AI
 * chart, the order form and the dashboard ticker each offered a *different*,
 * smaller universe again. A user could not tell which of the omissions were
 * "this platform does not trade it" and which were "this page forgot".
 *
 * `Backtest.tsx` already had the pattern this hook generalises: read
 * `GET /api/trading/symbols`, and when it cannot be read fall back to a table a
 * **backend test pins** against `_SYMBOL_CATALOGUE` — then *say* which one is in
 * use. `source` is the point of this hook, exactly as it is of
 * `useInstrumentSpecs`; a page that silently rendered five symbols because the
 * catalogue was unreachable would be the same defect wearing a different hat.
 *
 * The rows carry the long-history columns the same directive added server-side
 * (`history_years`, `history_is_measured`, `history_note`), so a page can say
 * *"58 years, committed"* beside gold and *"modelled"* beside an instrument with
 * no committed file — instead of leaving the operator to guess whether a
 * backtest of that symbol would be about a market.
 *
 * Query key `['trading','symbols']` is deliberately the same as
 * `useInstrumentSpecs`': one request serves both, and the two can never
 * disagree about what the catalogue holds.
 */

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';

import { tradingApi } from './useApi';
import { toSlashPair } from './useInstrumentSpecs';

export interface TradeableSymbolRow {
  /** Product vocabulary — `XAUUSD`. The value a selector submits. */
  symbol: string;
  /** Display vocabulary — `XAU/USD`. What the pages have always shown. */
  pair: string;
  /** `Gold vs US Dollar (XAU/USD)` — for a `<select>` option or a tooltip. */
  label: string;
  description: string;
  category: string;
  /** Long history, or `null` when this build does not know it (never a guess). */
  historyYears: number | null;
  historyStartYear: number | null;
  historySource: string | null;
  /** True only for a measured record: committed bars or a provider. */
  historyMeasured: boolean;
  historyNote: string | null;
}

export interface TradeableSymbols {
  symbols: TradeableSymbolRow[];
  /** Slash pairs, in catalogue order — for the components that work in pairs. */
  pairs: string[];
  /** Which table is in use. Rendered, not swallowed — see the module note. */
  source: 'server' | 'builtin';
  loading: boolean;
  /** True when the server catalogue could not be read. */
  failed: boolean;
  total: number;
}

/**
 * Offline default: the platform's traded symbols with the descriptions and
 * categories `_SYMBOL_CATALOGUE` carries. Pinned to that catalogue by
 * `tests/unit/test_instrument_specs_match_the_frontend.py`, so it is a
 * legitimate fallback rather than a second opinion — a symbol added server-side
 * fails that test until this table learns it.
 */
const BUILTIN_CATALOGUE: readonly (readonly [string, string, string])[] = [
  ['XAUUSD', 'Gold vs US Dollar', 'metals'],
  ['XAGUSD', 'Silver vs US Dollar', 'metals'],
  ['EURUSD', 'Euro vs US Dollar', 'forex'],
  ['GBPUSD', 'British Pound vs US Dollar', 'forex'],
  ['USDJPY', 'US Dollar vs Japanese Yen', 'forex'],
  ['USDCHF', 'US Dollar vs Swiss Franc', 'forex'],
  ['AUDUSD', 'Australian Dollar vs USD', 'forex'],
  ['NZDUSD', 'New Zealand Dollar vs USD', 'forex'],
  ['USDCAD', 'US Dollar vs Canadian Dollar', 'forex'],
  ['BTCUSD', 'Bitcoin vs US Dollar', 'crypto'],
  ['ETHUSD', 'Ethereum vs US Dollar', 'crypto'],
  ['US30', 'Dow Jones Industrial Average', 'indices'],
  ['US500', 'S&P 500 Index', 'indices'],
  ['NAS100', 'NASDAQ 100 Index', 'indices'],
  ['USOIL', 'WTI Crude Oil', 'commodities'],
  ['UKOIL', 'Brent Crude Oil', 'commodities'],
  ['XPTUSD', 'Platinum vs US Dollar', 'metals'],
];

/**
 * Facts about the committed record **in this repository**, which is why they
 * survive a catalogue outage: gold's file is the platform's longest history and
 * it is a measured one. Everything else is left `null` here rather than filled
 * with a plausible number — the server reports per-symbol history, and inventing
 * it offline is what "an unmeasured value is absent" forbids.
 */
const REPO_HISTORY: Record<string, { years: number; startYear: number; source: string }> = {
  XAUUSD: { years: 58, startYear: 1968, source: 'committed:XAUUSD_50Y.csv' },
};

function row(symbol: string, description: string, category: string): TradeableSymbolRow {
  const pair = toSlashPair(symbol);
  const repo = REPO_HISTORY[symbol];
  return {
    symbol,
    pair,
    label: `${description} (${pair})`,
    description,
    category,
    historyYears: repo?.years ?? null,
    historyStartYear: repo?.startYear ?? null,
    historySource: repo?.source ?? null,
    historyMeasured: Boolean(repo),
    historyNote: repo
      ? `committed daily bars from ${repo.startYear} in this repository`
      : null,
  };
}

export const BUILTIN_SYMBOLS: TradeableSymbolRow[] = BUILTIN_CATALOGUE.map(([s, d, c]) => row(s, d, c));

/**
 * `XAU/USD` → `XAU_USD` — the spelling the settings and ML layers use.
 *
 * The same instrument has three spellings in this codebase: `XAUUSD` (broker and
 * catalogue), `XAU/USD` (display) and `XAU_USD` (`ML_SYMBOLS`,
 * `api/ws_public.py`, and the server's own settings default
 * `api/settings_extended.py::default_symbol = "XAU_USD"`). The settings pages need
 * the underscore form, so it is derived here rather than typed again in a literal
 * — which is how the six-symbol list this hook replaced came to exist.
 */
export function toUnderscore(pair: string): string {
  return pair.replace('/', '_');
}

/** A short human label for a symbol or pair, for headings and option text. */
export function symbolLabel(value: string): string {
  const wanted = toSlashPair(value);
  const found = BUILTIN_SYMBOLS.find((r) => r.pair === wanted || r.symbol === value);
  return found ? found.label : wanted;
}

export function useTradeableSymbols(): TradeableSymbols {
  const query = useQuery({
    queryKey: ['trading', 'symbols'],
    queryFn: async () => (await tradingApi.symbols()).data,
    // The instrument catalogue is a constant in practice; an hour is long enough
    // to be free and short enough that a real change lands the same session.
    staleTime: 60 * 60_000,
    retry: 1,
  });

  return useMemo(() => {
    const rows = query.data;
    if (!Array.isArray(rows) || rows.length === 0) {
      return {
        symbols: BUILTIN_SYMBOLS,
        pairs: BUILTIN_SYMBOLS.map((r) => r.pair),
        source: 'builtin' as const,
        loading: query.isLoading,
        failed: query.isError,
        total: BUILTIN_SYMBOLS.length,
      };
    }

    const symbols: TradeableSymbolRow[] = [];
    for (const r of rows) {
      if (!r?.symbol) continue;
      const pair = toSlashPair(String(r.symbol));
      symbols.push({
        symbol: String(r.symbol),
        pair,
        label: r.description ? `${r.description} (${pair})` : pair,
        description: r.description ?? pair,
        category: r.category ?? 'other',
        historyYears: typeof r.history_years === 'number' ? r.history_years : null,
        historyStartYear: typeof r.history_start_year === 'number' ? r.history_start_year : null,
        historySource: r.history_source ?? null,
        historyMeasured: r.history_is_measured === true,
        historyNote: r.history_note ?? null,
      });
    }

    if (symbols.length === 0) {
      // Every row arrived without a symbol: a catalogue that says nothing is not
      // an empty platform, and rendering "no symbols" would be a claim.
      return {
        symbols: BUILTIN_SYMBOLS,
        pairs: BUILTIN_SYMBOLS.map((r) => r.pair),
        source: 'builtin' as const,
        loading: false,
        failed: true,
        total: BUILTIN_SYMBOLS.length,
      };
    }

    return {
      symbols,
      pairs: symbols.map((r) => r.pair),
      source: 'server' as const,
      loading: false,
      failed: false,
      total: symbols.length,
    };
  }, [query.data, query.isLoading, query.isError]);
}

export default useTradeableSymbols;
