/**
 * Every page that renders symbols renders ALL of them — owner directive 2026-10-16.
 *
 * Sixteen pages and panels each held their own array of five to eight of the
 * seventeen instruments the platform trades. Nothing caught it: a hardcoded list
 * looks exactly like a deliberate one, and each page's list was a *different*
 * subset. The universe has one declaration now — `useTradeableSymbols()`, whose
 * offline fallback `BUILTIN_SYMBOLS` is pinned to
 * `api/trading.py::_SYMBOL_CATALOGUE` by
 * `tests/unit/test_instrument_specs_match_the_frontend.py` — and
 * `scripts/frontend_symbol_source_ratchet.py` refuses a new literal.
 *
 * What this file pins:
 *   * the spelling rule (six ALPHABETIC characters is a pair; `NAS100` is not),
 *     against the same table as `api/ws_live.py::_to_slash`
 *   * the fallback table is the catalogue, and every row's display form is what
 *     the price store keys on
 *   * a page renders every symbol the server returns, and a **partial** response
 *     renders exactly that partial list — never a silently topped-up one
 *   * the fallback table is what renders when the call fails
 */
import React from 'react';
import { render, renderHook, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { symbols } = vi.hoisted(() => ({ symbols: vi.fn() }));

vi.mock('../hooks/useApi', async (importOriginal) => {
  const mod = await importOriginal<typeof import('../hooks/useApi')>();
  return { ...mod, tradingApi: { ...mod.tradingApi, symbols } };
});

import { BUILTIN_SYMBOLS, useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { toSlashSymbol } from '../lib/utils';
import { toSlashPair } from '../hooks/useInstrumentSpecs';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';

/** The compact spellings `api/trading.py::_SYMBOL_CATALOGUE` trades. */
const COMPACT = [
  'XAUUSD', 'XAGUSD', 'XPTUSD',
  'EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'AUDUSD', 'USDCAD', 'NZDUSD',
  'BTCUSD', 'ETHUSD',
  'US30', 'US500', 'NAS100',
  'USOIL', 'UKOIL',
];

/** Codes with no pair structure: an index or an oil. */
const NO_PAIR = new Set(['US30', 'US500', 'NAS100', 'USOIL', 'UKOIL']);

function serverCatalogue(codes: string[] = COMPACT) {
  return codes.map((symbol, i) => ({
    symbol,
    description: `${symbol} instrument`,
    category: i < 3 ? 'metals' : i < 10 ? 'forex' : i < 12 ? 'crypto' : i < 15 ? 'indices' : 'commodities',
    pip_size: 0.01,
    lot_size: 100,
  }));
}

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  symbols.mockResolvedValue({ data: serverCatalogue() });
});

describe('the symbol spelling rule', () => {
  it('splits a six-character pair and leaves an index code alone', () => {
    // The same table api/ws_live.py::_to_slash is pinned to by
    // tests/unit/test_every_page_symbol_is_broadcastable.py. The length-only
    // version of this rule turned `NAS100` into `NAS/100`: a symbol nothing
    // publishes, so the Nasdaq pane showed "No feed" on a healthy feed.
    const table: Record<string, string> = {
      XAUUSD: 'XAU/USD',
      'XAU/USD': 'XAU/USD',
      XAU_USD: 'XAU/USD',
      US30: 'US30',
      NAS100: 'NAS100',
      US500: 'US500',
      UKOIL: 'UKOIL',
      USOIL: 'USOIL',
    };

    const wrong: Record<string, [string, string]> = {};
    for (const [input, expected] of Object.entries(table)) {
      const got = toSlashSymbol(input);
      if (got !== expected) wrong[input] = [got, expected];
      const gotPair = toSlashPair(input);
      if (gotPair !== expected) wrong[`toSlashPair(${input})`] = [gotPair, expected];
    }

    expect(wrong).toEqual({});
  });

  it('gives every catalogue row a form the price store can key on', () => {
    expect(BUILTIN_SYMBOLS).toHaveLength(COMPACT.length);

    for (const row of BUILTIN_SYMBOLS) {
      expect(row.pair).toBe(toSlashSymbol(row.symbol));
      if (NO_PAIR.has(row.symbol)) {
        expect(row.pair).toBe(row.symbol);
        expect(row.pair).not.toContain('/');
      } else {
        expect(row.pair).toBe(`${row.symbol.slice(0, 3)}/${row.symbol.slice(3)}`);
      }
    }

    expect(BUILTIN_SYMBOLS.map((r) => r.symbol).sort()).toEqual([...COMPACT].sort());
  });
});

describe('the symbol universe hook', () => {
  it('offers every symbol the server returns, and says the server said so', async () => {
    const { result } = renderHook(() => useTradeableSymbols(), { wrapper });

    await waitFor(() => expect(result.current.source).toBe('server'));

    expect(result.current.symbols).toHaveLength(COMPACT.length);
    expect(result.current.total).toBe(COMPACT.length);
    expect([...result.current.pairs].sort()).toEqual(
      [...COMPACT].map(toSlashSymbol).sort(),
    );
  });

  it('shows a partial catalogue exactly as it arrived, never topped up', async () => {
    // A server that knows about three instruments is telling the truth about
    // three instruments. Filling the rest in from the fallback table would show
    // symbols the server has not agreed to price — the failure mode the six
    // hardcoded lists had, in reverse.
    symbols.mockResolvedValue({ data: serverCatalogue(['XAUUSD', 'NAS100', 'UKOIL']) });

    const { result } = renderHook(() => useTradeableSymbols(), { wrapper });

    await waitFor(() => expect(result.current.source).toBe('server'));

    expect(result.current.pairs).toEqual(['XAU/USD', 'NAS100', 'UKOIL']);
    expect(result.current.total).toBe(3);
  });

  it('falls back to the pinned catalogue and says the call failed', async () => {
    symbols.mockRejectedValue(new Error('catalogue unavailable'));

    const { result } = renderHook(() => useTradeableSymbols(), { wrapper });

    await waitFor(() => expect(result.current.failed).toBe(true));

    expect(result.current.source).toBe('builtin');
    expect(result.current.symbols).toHaveLength(COMPACT.length);
  });
});

describe('a page that renders symbols renders all of them', () => {
  it('offers every traded instrument in the order form', async () => {
    render(<OrderEntryForm />, { wrapper });

    const select = await screen.findByLabelText(/symbol/i, { selector: 'select' });
    const values = Array.from(select.querySelectorAll('option')).map((o) =>
      o.getAttribute('value'),
    );

    for (const code of COMPACT) {
      expect(values).toContain(toSlashSymbol(code));
    }
    // …and never the mangled form the old rule produced.
    expect(values).not.toContain('NAS/100');
  });
});
