/**
 * The symbol universe (ported from the October branch, rewritten for main).
 *
 * Main already has the October hook's behaviour under another shape:
 * `hooks/useInstrumentSpecs.ts::useTradeableSymbols` reads the server
 * catalogue and falls back to `FALLBACK_TRADEABLE_SYMBOLS` (pinned by
 * tests/unit/test_instrument_specs_match_the_frontend.py, ADR 0047/0048), and
 * the_trade_strip_is_the_catalogue.test.tsx covers server/fallback/failed. This
 * file adds only what nothing else pinned:
 *
 *   * the spelling rule against the same table as api/ws_live.py::_to_slash,
 *     including the underscore form (`XAU_USD`) that api/ws_live.py folds and
 *     that the settings, data-layer and ML layers use;
 *   * a partial server catalogue renders exactly as it arrived, never topped up
 *     from the fallback.
 *
 * Not ported, by decision: October's 17-row BUILTIN table (main pins a
 * 15-instrument fallback, ADR 0048) and its order-form assertion (the order
 * ticket's symbol list is order-placement behaviour, out of scope here).
 */
import React from 'react';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { symbols } = vi.hoisted(() => ({ symbols: vi.fn() }));

vi.mock('../hooks/useApi', async (importOriginal) => {
  const mod = await importOriginal<typeof import('../hooks/useApi')>();
  return { ...mod, tradingApi: { ...mod.tradingApi, symbols } };
});

import { toSlashSymbol } from '../lib/utils';
import { toSlashPair, useTradeableSymbols } from '../hooks/useInstrumentSpecs';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {children}
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('the symbol spelling rule', () => {
  it('splits a pair, folds the underscore form and leaves an index code alone', () => {
    const table: Record<string, string> = {
      XAUUSD: 'XAU/USD',
      'XAU/USD': 'XAU/USD',
      XAU_USD: 'XAU/USD',
      EUR_USD: 'EUR/USD',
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
});

describe('the symbol universe hook', () => {
  it('shows a partial catalogue exactly as it arrived, never topped up', async () => {
    symbols.mockResolvedValue({
      data: ['XAUUSD', 'NAS100', 'UKOIL'].map((symbol) => ({ symbol, pip_size: 0.01 })),
    });
    const { result } = renderHook(() => useTradeableSymbols(), { wrapper });
    await waitFor(() => expect(result.current.source).toBe('server'));
    expect(result.current.symbols).toEqual(['XAU/USD', 'NAS100', 'UKOIL']);
    expect(result.current.failed).toBe(false);
  });
});
