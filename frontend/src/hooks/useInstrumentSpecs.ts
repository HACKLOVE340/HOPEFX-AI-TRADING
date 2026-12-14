/**
 * hooks/useInstrumentSpecs.ts
 *
 * Pip and contract sizes from the server, with the built-in table as a *stated*
 * fallback (audit F5-01).
 *
 * `RiskCalculator` carried its own hardcoded `SYMBOLS` map and sized positions
 * from it while the server served the same spec at `GET /api/trading/symbols`.
 * They had already drifted — ETH/USD was `0.01` on the client against `0.1` on
 * the server — which is the S13-01 pattern: every duplicated pair in this
 * codebase has produced a defect.
 *
 * Two rules shape this hook, and they pull in opposite directions:
 *
 * **The server is the authority.** Its catalogue is what the backtester, the
 * order path and the symbol search all use. A calculator that disagrees with it
 * is sizing against numbers nothing else in the system agrees with.
 *
 * **But F1-01 forbids a silent fallback on this page.** The finding there was
 * `RiskCalculator` swallowing a failed price fetch and quietly substituting a
 * store price, *while that price is the input to position sizing*. Replacing one
 * silent substitution with another would be the same defect wearing a different
 * hat.
 *
 * So: fall back to the built-in table — it is legitimate, because
 * `tests/unit/test_instrument_specs_match_the_frontend.py` fails CI if it ever
 * disagrees with the server's — and report which one is in use. `source` is the
 * point of this hook, not an afterthought.
 *
 * `quoteIsUsd` is derived rather than fetched: the server catalogue has no such
 * field, and it is a property of the symbol. A pip is worth
 * `pipSize * contractSize` in the **quote** currency, which is dollars only when
 * the pair is quoted in USD. Treating USD/JPY's ¥1,000 pip as $1,000 overstated
 * pip value ~150× and, since lot size divides risk by it, made the suggested
 * position ~150× too small.
 */

import { useCallback, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { toSlashSymbol } from '../lib/utils';
import { tradingApi } from './useApi';

export interface InstrumentSpec {
  pipSize: number;
  contractSize: number;
  quoteIsUsd: boolean;
  label: string;
}

/**
 * Offline default. Verified against `api/trading.py::_SYMBOL_CATALOGUE` by a
 * backend test, so it is a legitimate fallback rather than a second opinion.
 */
export const BUILTIN_SPECS: Record<string, InstrumentSpec> = {
  'XAU/USD': { pipSize: 0.01,   contractSize: 100,    quoteIsUsd: true,  label: 'Gold (XAU/USD)' },
  'EUR/USD': { pipSize: 0.0001, contractSize: 100000, quoteIsUsd: true,  label: 'EUR/USD' },
  'GBP/USD': { pipSize: 0.0001, contractSize: 100000, quoteIsUsd: true,  label: 'GBP/USD' },
  'USD/JPY': { pipSize: 0.01,   contractSize: 100000, quoteIsUsd: false, label: 'USD/JPY' },
  'BTC/USD': { pipSize: 1,      contractSize: 1,      quoteIsUsd: true,  label: 'Bitcoin (BTC/USD)' },
  'ETH/USD': { pipSize: 0.1,    contractSize: 1,      quoteIsUsd: true,  label: 'Ethereum (ETH/USD)' },
};

/** `XAUUSD` → `XAU/USD`; already-slashed input is returned unchanged.
 *  Delegates to `toSlashSymbol` — one slash rule for the whole client. */
export function toSlashPair(symbol: string): string {
  return toSlashSymbol(symbol);
}

/**
 * Does this ticker *genuinely* name a BASE/QUOTE pair — six letters, not merely
 * six characters? `NAS100` is six characters and slicing it yields the nonsense
 * pair `NAS/100`; `USOIL`, `US30` and `US500` are not even six. This is the
 * rule the trade strip's old comment stated in prose ("mirrors the 6-char
 * pairs … until their slash-mapping is handled") as code, so the store's
 * `normaliseSymbol` can never be handed a ticker it cannot split.
 */
export function isBaseQuoteTicker(symbol: string): boolean {
  return /^[a-z]{6}$/i.test(symbol);
}

/**
 * The trade strip's universe, derived from the catalogue rather than
 * hand-maintained (ADR 0044; extended by ADR 0048): every symbol the server
 * will accept an order for, in the catalogue's own order. Six-letter tickers
 * become slash pairs (the store's key format); the rest — US30, NAS100, USOIL
 * — pass through unchanged, because the catalogue now lists only instruments
 * the deployment prices and the gate permits. An empty result means the input
 * was unusable, never "nothing is tradeable" — callers fall back rather than
 * render an empty strip.
 */
export function tradeableSymbolsFromCatalogue(rows: unknown): string[] {
  if (!Array.isArray(rows)) return [];
  const out: string[] = [];
  for (const row of rows) {
    const sym = (row as { symbol?: unknown } | null)?.symbol;
    if (typeof sym !== 'string' || !sym) continue;
    const upper = sym.toUpperCase();
    const display = isBaseQuoteTicker(upper) ? toSlashPair(upper) : upper;
    if (!out.includes(display)) out.push(display);
  }
  return out;
}

/**
 * Offline default for the trade strip when `GET /api/trading/symbols` cannot be
 * read. The same pattern as `BUILTIN_SPECS` above: a fallback nobody verifies
 * is just a second opinion, so
 * `tests/unit/test_instrument_specs_match_the_frontend.py` fails if this list
 * ever disagrees with the catalogue's slash-mappable members — including their
 * order, because digits 1–9 select by index and the strip must not renumber a
 * trader's keys depending on whether one fetch succeeded.
 */
export const FALLBACK_TRADEABLE_SYMBOLS: readonly string[] = [
  'XAU/USD', 'XAG/USD',
  'EUR/USD', 'GBP/USD', 'USD/JPY', 'USD/CHF', 'AUD/USD', 'NZD/USD', 'USD/CAD',
  'BTC/USD', 'ETH/USD', 'US30', 'NAS100', 'USOIL', 'XPT/USD',
];

export interface TradeableSymbols {
  symbols: string[];
  /** Which list is in use — `fallback` is the verified offline default. */
  source: 'server' | 'fallback';
  /**
   * True when the catalogue could not be read at all. A successful-but-empty
   * answer falls back too (an empty catalogue is unusable), but it is not a
   * failure: the strip is marked only when the server never answered, because
   * "we could not reach the backend" must not render like an ordinary page
   * (F1-01, and the F1 matrix asserts exactly this for Trade).
   */
  failed: boolean;
}

/**
 * The strip's universe from the server's point of view. Shares
 * `useInstrumentSpecs`' query key, so a page mounting both makes one request.
 */
export function useTradeableSymbols(): TradeableSymbols {
  const query = useQuery({
    queryKey: ['trading', 'symbols'],
    queryFn: async () => (await tradingApi.symbols()).data,
    // Same reasoning as `useInstrumentSpecs`: the catalogue is a constant in
    // practice; an hour is long enough to be free and short enough that a real
    // change lands the same session. The options are identical on purpose —
    // same query key, so whichever hook mounts first sets them.
    staleTime: 60 * 60_000,
    retry: 1,
    retryDelay: 0,
  });

  return useMemo(() => {
    const derived = tradeableSymbolsFromCatalogue(query.data);
    if (derived.length > 0) {
      return { symbols: derived, source: 'server' as const, failed: false };
    }
    return {
      symbols: [...FALLBACK_TRADEABLE_SYMBOLS],
      source: 'fallback' as const,
      failed: Boolean(query.isError),
    };
  }, [query.data, query.isError]);
}

/** True when the pair's quote currency is USD, so a pip is already dollars. */
export function quoteIsUsd(slashPair: string): boolean {
  return slashPair.split('/')[1] === 'USD';
}

export interface InstrumentSpecs {
  specs: Record<string, InstrumentSpec>;
  /** Which table is in use. Rendered, not swallowed — see the module note. */
  source: 'server' | 'builtin';
  loading: boolean;
  /** True when the server catalogue could not be read. */
  failed: boolean;
}

export function useInstrumentSpecs(): InstrumentSpecs {
  const query = useQuery({
    queryKey: ['trading', 'symbols'],
    queryFn: async () => (await tradingApi.symbols()).data,
    // The instrument catalogue is a constant in practice; refetching it every
    // few seconds would be noise. An hour is long enough to be free and short
    // enough that a real change lands the same session.
    staleTime: 60 * 60_000,
    // One retry, immediately: a failed catalogue read must become an error in
    // single-digit milliseconds, not after the default 1 s backoff. Surfaces
    // that fall back on failure have to *know* they fell back by the time they
    // render — the F1 matrix gives a page 60 ms to say so.
    retry: 1,
    retryDelay: 0,
  });

  return useMemo(() => {
    const rows = query.data;
    if (!Array.isArray(rows) || rows.length === 0) {
      return {
        specs: BUILTIN_SPECS,
        source: 'builtin' as const,
        loading: query.isLoading,
        failed: query.isError,
      };
    }

    const specs: Record<string, InstrumentSpec> = {};
    for (const r of rows) {
      if (!r?.symbol) continue;
      const pip = Number(r.pip_size);
      const lot = Number(r.lot_size);
      // A spec missing its numbers is worse than absent: it would size against
      // NaN. Skip it and let the symbol simply not be offered.
      if (!Number.isFinite(pip) || pip <= 0 || !Number.isFinite(lot) || lot <= 0) continue;
      const pair = toSlashPair(r.symbol);
      specs[pair] = {
        pipSize: pip,
        contractSize: lot,
        quoteIsUsd: quoteIsUsd(pair),
        label: r.description ? `${r.description} (${pair})` : pair,
      };
    }

    if (Object.keys(specs).length === 0) {
      return { specs: BUILTIN_SPECS, source: 'builtin' as const, loading: false, failed: true };
    }
    return { specs, source: 'server' as const, loading: false, failed: false };
  }, [query.data, query.isLoading, query.isError]);
}

export default useInstrumentSpecs;

// ── Price precision (standard §D8) ───────────────────────────────────────────

/**
 * Decimals a price of this instrument is shown to: the decimals of its pip size
 * from `GET /api/trading/symbols` (XAU/USD 0.01 → 2, EUR/USD 0.0001 → 4,
 * BTC/USD 1 → 0). Null when the pip size is not a usable number.
 */
export function priceDecimals(pipSize: number | undefined): number | null {
  if (typeof pipSize !== 'number' || !Number.isFinite(pipSize) || pipSize <= 0) return null;
  for (let d = 0; d <= 10; d++) {
    if (Math.abs(Math.round(pipSize * 10 ** d) - pipSize * 10 ** d) < 1e-9) return d;
  }
  return 10;
}

/**
 * Price at the instrument's precision. An instrument the catalogue does not
 * list keeps the figure as the server sent it rather than inventing a rounding.
 */
export function formatInstrumentPrice(
  value: number | null | undefined,
  symbol: string,
  specs: Record<string, InstrumentSpec>,
): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  const d = priceDecimals(specs[toSlashPair(symbol)]?.pipSize);
  return d === null ? String(value) : value.toFixed(d);
}

/** `fmt(symbol, price)` bound to the current catalogue. */
export function usePriceFormatter(): (symbol: string, value: number | null | undefined) => string {
  const { specs } = useInstrumentSpecs();
  return useCallback((symbol: string, value: number | null | undefined) =>
    formatInstrumentPrice(value, symbol, specs), [specs]);
}
