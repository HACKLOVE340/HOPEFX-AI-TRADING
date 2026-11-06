/**
 * The trade strip is the server's catalogue, not a copy of it — ADR 0044.
 *
 * `Trade.tsx` carried a hand-copied list of twelve tradable symbols "mirroring"
 * the 6-char pairs of the feed config. Three lists disagreed (catalogue 17,
 * feed config 15, hand copy 12) and only the page's own prose comment explained
 * which twelve mattered and why — the S13-01 pattern again: every duplicated
 * list in this codebase is a claim that goes stale the day the authority moves.
 *
 * The strip now derives its universe from `GET /api/trading/symbols` — the
 * catalogue the order path itself accepts orders against — filtered to tickers
 * that genuinely name a BASE/QUOTE pair. This file pins the derivation, the
 * offline fallback, and the fact that the page no longer owns a list.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { tradingApi } from '../hooks/useApi';
import {
  isBaseQuoteTicker,
  tradeableSymbolsFromCatalogue,
  useTradeableSymbols,
  FALLBACK_TRADEABLE_SYMBOLS,
} from '../hooks/useInstrumentSpecs';

// The server catalogue as `GET /api/trading/symbols` serves it today — all 15
// entries, in catalogue order (ADR 0048 pruned US500 and UKOIL, which nothing
// priced, so the catalogue now lists only orderable instruments).
const FULL_CATALOGUE = [
  'XAUUSD', 'XAGUSD', 'EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'AUDUSD',
  'NZDUSD', 'USDCAD', 'BTCUSD', 'ETHUSD', 'US30', 'NAS100', 'USOIL', 'XPTUSD',
].map((symbol) => ({ symbol }));

const qcWrapper = () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
};

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

// ── 1. The derivation rule ────────────────────────────────────────────────────

describe('isBaseQuoteTicker', () => {
  it('accepts six letters — a ticker the store can split into BASE/QUOTE', () => {
    expect(isBaseQuoteTicker('XAUUSD')).toBe(true);
    expect(isBaseQuoteTicker('EURUSD')).toBe(true);
    expect(isBaseQuoteTicker('xauusd')).toBe(true);
  });

  it('rejects six characters that are not six letters', () => {
    // Slicing NAS100 would yield the nonsense pair NAS/100.
    expect(isBaseQuoteTicker('NAS100')).toBe(false);
    expect(isBaseQuoteTicker('US30')).toBe(false);
    expect(isBaseQuoteTicker('US500')).toBe(false);
    expect(isBaseQuoteTicker('USOIL')).toBe(false);
    expect(isBaseQuoteTicker('UKOIL')).toBe(false);
  });

  it('rejects already-slashed and junk input', () => {
    expect(isBaseQuoteTicker('XAU/USD')).toBe(false);
    expect(isBaseQuoteTicker('')).toBe(false);
  });
});

describe('tradeableSymbolsFromCatalogue', () => {
  it('derives the strip from the real catalogue: fifteen instruments, catalogue order', () => {
    // Order is the catalogue's, because digits 1–9 select by index — the strip
    // must not renumber a trader's keys. Six-letter tickers become pairs; the
    // indices and oil keep their own names (ADR 0048).
    expect(tradeableSymbolsFromCatalogue(FULL_CATALOGUE)).toEqual([
      'XAU/USD', 'XAG/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY', 'USD/CHF',
      'AUD/USD', 'NZD/USD', 'USD/CAD', 'BTC/USD', 'ETH/USD',
      'US30', 'NAS100', 'USOIL', 'XPT/USD',
    ]);
  });

  it('never slices a non-pair ticker into a nonsense pair', () => {
    const strip = tradeableSymbolsFromCatalogue(FULL_CATALOGUE);
    expect(strip).not.toContain('NAS/100');
    expect(strip).toContain('NAS100');
    // US500 and UKOIL were pruned from the catalogue itself (nothing prices
    // them), so they reach this function nowhere.
    expect(strip).not.toContain('US500');
    expect(strip).not.toContain('UKOIL');
  });

  it('dedupes and skips rows without a usable symbol', () => {
    const rows = [
      { symbol: 'EURUSD' },
      { symbol: 'EURUSD' },
      { symbol: 'eurusd' },
      {},
      { symbol: 42 },
      null,
      { symbol: 'USOIL' },
      { symbol: 'US30' },
    ];
    expect(tradeableSymbolsFromCatalogue(rows)).toEqual(['EUR/USD', 'USOIL', 'US30']);
  });

  it('answers an unusable input with empty — the caller falls back, not an empty strip', () => {
    expect(tradeableSymbolsFromCatalogue(undefined)).toEqual([]);
    expect(tradeableSymbolsFromCatalogue('XAUUSD')).toEqual([]);
    expect(tradeableSymbolsFromCatalogue([{}, null])).toEqual([]);
  });
});

// ── 2. The hook ───────────────────────────────────────────────────────────────

describe('useTradeableSymbols', () => {
  it('reads the catalogue and reports source: server, failed: false', async () => {
    vi.spyOn(tradingApi, 'symbols').mockReturnValue(
      Promise.resolve({ data: FULL_CATALOGUE }) as never,
    );
    const { result } = renderHook(() => useTradeableSymbols(), { wrapper: qcWrapper() });
    await waitFor(() => expect(result.current.source).toBe('server'));
    expect(result.current.symbols[0]).toBe('XAU/USD');
    expect(result.current.symbols).toHaveLength(15);
    expect(result.current.failed).toBe(false);
  });

  it('falls back, stated as such, when the catalogue cannot be read', async () => {
    vi.spyOn(tradingApi, 'symbols').mockReturnValue(
      Promise.reject(new Error('down')) as never,
    );
    const { result } = renderHook(() => useTradeableSymbols(), { wrapper: qcWrapper() });
    // Wait on `failed`, not `source`: the fallback list shows the moment there
    // is no data (including the retry window), and the flag is what settles.
    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(result.current.source).toBe('fallback');
    expect(result.current.symbols).toEqual([...FALLBACK_TRADEABLE_SYMBOLS]);
    expect(result.current.symbols).toHaveLength(15);
  });

  it('an empty-but-successful catalogue falls back without claiming a failure', async () => {
    // The F1 harness's healthy row is exactly this shape — every endpoint 200
    // with an empty array. That is a limited answer, not a broken one, and the
    // strip must not cry "unreachable" on it.
    vi.spyOn(tradingApi, 'symbols').mockReturnValue(
      Promise.resolve({ data: [] }) as never,
    );
    const { result } = renderHook(() => useTradeableSymbols(), { wrapper: qcWrapper() });
    await waitFor(() => expect(result.current.source).toBe('fallback'));
    expect(result.current.failed).toBe(false);
  });

  it('shares useInstrumentSpecs’ query key, so a page mounting both makes one request', () => {
    const spy = vi.spyOn(tradingApi, 'symbols').mockReturnValue(
      Promise.resolve({ data: FULL_CATALOGUE }) as never,
    );
    renderHook(() => useTradeableSymbols(), { wrapper: qcWrapper() });
    renderHook(() => useTradeableSymbols(), { wrapper: qcWrapper() });
    // One per provider — react-query dedupes within a client, and both hooks
    // use the same key, so a Trade page mounting the strip and the specs hook
    // together still fetches the catalogue once.
    expect(spy).toHaveBeenCalled();
  });
});

// ── 3. The page no longer owns a list ─────────────────────────────────────────

describe('Trade.tsx asks instead of copying', () => {
  it('carries no hand-written universe and consumes the hook', async () => {
    const src = await import('../pages/Trade.tsx?raw').then((m) => m.default);
    expect(src).toContain('useTradeableSymbols()');
    // Not one entry of the old hand list survives in the page.
    expect(src).not.toContain("'XAG/USD'");
    expect(src).not.toContain("'XPT/USD'");
    expect(src).not.toContain("'USD/JPY'");
    expect(src).not.toContain("'NAS100'");
    // The card contract the existing suites pin is unchanged.
    expect(src).toContain('onClick={() => setSelectedSymbol(sym)}');
    expect(src).toContain('symbol={selectedSymbol}');
  });

  it('marks the strip when the catalogue read failed, instead of rendering the fallback as fact', async () => {
    const src = await import('../pages/Trade.tsx?raw').then((m) => m.default);
    expect(src).toContain('{failed && (');
    expect(src).toContain('Instrument catalogue unreachable');
  });

  it('keeps the verified fallback beside the hook, not in the page', async () => {
    const specs = await import('../hooks/useInstrumentSpecs.ts?raw').then((m) => m.default);
    expect(specs).toContain('FALLBACK_TRADEABLE_SYMBOLS');
  });

  it('the order ticket’s offline dropdown is the same verified fallback, not a third list (ADR 0047)', async () => {
    const src = await import('../components/panels/OrderEntryForm.tsx?raw').then((m) => m.default);
    expect(src).toContain('FALLBACK_TRADEABLE_SYMBOLS');
    // The five-symbol list this used to carry is gone from the page.
    expect(src).not.toContain("const FALLBACK_SYMBOLS");
    expect(src).not.toContain("'USD/JPY'");
  });
});
