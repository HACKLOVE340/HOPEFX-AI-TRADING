/**
 * `/correlation` when the matrix is empty.
 *
 * The endpoint is honest: it names the window, the five symbols it was asked about, the one it
 * found history for, and the remedies. The page must be equally honest — no symbol-to-symbol edge
 * that was never measured, no COT zeros presented as positions, and a walk that reaches the
 * server's own sentence.
 */
import { describe, expect, it, vi } from 'vitest';
import {
  describeCorrelation,
  drillFromCorrelation,
  measuredPairs,
  sceneFromCorrelation,
  type CorrelationInput,
} from '../hub/spatial/correlationScene';
import type { DrillNode } from '../hub/spatial/drill';

const MISSING = ['XAU_USD', 'EUR_USD', 'GBP_USD', 'USD_JPY', 'BTC_USD'];

const base = (over: Partial<CorrelationInput> = {}): CorrelationInput => ({
  state: 'ready',
  error: null,
  window: 30,
  symbols: [],
  matrix: {},
  missing: MISSING,
  insights: [],
  note:
    "Correlation matrix requires OHLCV history for at least 2 symbols. Found data for: ['XAU_USD'].",
  updatedAt: '2026-10-17T11:16:51.780050+00:00',
  raw: { symbols: [], symbols_missing_data: MISSING, window: 30, matrix: {}, insights: [], note: "requires OHLCV history for at least 2 symbols. Found data for: ['XAU_USD']." },
  cot: {
    available: false, unavailable: true, stale: true,
    reportDate: null, sentiment: 'NEUTRAL', strength: 'UNKNOWN',
    netLong: 0, longs: 0, shorts: 0, weeklyChange: 0, source: 'CFTC',
    note: 'CFTC API temporarily unavailable. Data is published weekly.',
  },
  cotError: null,
  cotRaw: { net_speculator_long: 0, long_positions: 0, short_positions: 0, unavailable: true, stale: true },
  onWindow: vi.fn(),
  onReload: vi.fn(),
  ...over,
});

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};

const depthOf = (node: DrillNode, id: string, depth = 1): number => {
  if (node.id === id) return depth;
  for (const child of node.children ?? []) {
    const d = depthOf(child, id, depth + 1);
    if (d > 0) return d;
  }
  return 0;
};

describe('the board draws the request and the missing universe, and invents no relation', () => {
  it('places the five symbols the payload names, each unmeasured', () => {
    const { nodes } = sceneFromCorrelation(base());
    for (const symbol of MISSING) {
      const node = nodes.find((n) => n.id === `correlation:symbol:${symbol}`);
      expect(node, symbol).toBeDefined();
      expect(node?.measured).toBe(false);
      expect(node?.metric).toMatch(/no OHLCV history/);
    }
    expect(measuredPairs(base().matrix)).toBe(0);
  });

  it('draws only provenance edges — request to universe, universe to the named symbols', () => {
    const { edges } = sceneFromCorrelation(base());
    expect(edges.filter((e) => e.from === 'correlation:request' && e.to === 'correlation:universe')).toHaveLength(1);
    expect(edges.filter((e) => e.from.startsWith('correlation:symbol:') || e.to.startsWith('correlation:symbol:'))).toHaveLength(MISSING.length);
    // Nothing joins two symbols, and nothing joins the COT report to the matrix.
    expect(edges.filter((e) => e.to === 'correlation:cot')).toHaveLength(0);
    expect(edges.filter((e) => e.from === 'correlation:cot')).toHaveLength(0);
  });

  it('says so in the sentence a screen reader hears', () => {
    const sentence = describeCorrelation(base());
    expect(sentence).toMatch(/window 30 days/);
    expect(sentence).toMatch(/0 symbols measured/);
    expect(sentence).toMatch(/5 without OHLCV/);
    expect(sentence).toMatch(/No pair was measured, so no relation is drawn/);
  });
});

describe('the walk reaches the payload’s own sentence and the named symbol', () => {
  it('reaches symbols_missing_data through universe → symbol → as recorded', () => {
    const tree = drillFromCorrelation(base());
    const symbol = find(tree, 'correlation:symbol:EUR_USD');
    expect(symbol?.measured).toBe(false);
    expect(symbol?.fields?.find((f) => f.key === 'in_missing')?.value).toBe('yes');
    const raw = find(symbol as DrillNode, 'correlation:symbol:EUR_USD/raw');
    const leaf = find(raw as DrillNode, 'correlation:symbol:EUR_USD/raw/in_symbols_missing_data');
    expect(leaf?.subtitle).toMatch(/boolean/);
    expect(depthOf(tree, 'correlation:symbol:EUR_USD/raw/in_symbols_missing_data')).toBe(5);
  });

  it('carries the server’s note at depth four, not a paraphrase', () => {
    const tree = drillFromCorrelation(base());
    const note = find(tree, 'correlation:request/raw/note');
    expect(note?.subtitle).toMatch(/at least 2 symbols/);
    expect(depthOf(tree, 'correlation:request/raw/note')).toBe(4);
  });
});

describe('controls act on the page they are drawn on', () => {
  it('offers each window from the record and calls the page’s own setter', () => {
    const input = base();
    const windowNode = find(drillFromCorrelation(input), 'correlation:window');
    const action = windowNode?.actions?.find((a) => a.id === 'correlation:window:90');
    expect(action?.label).toBe('Read 90d here');
    void action?.run();
    expect(input.onWindow).toHaveBeenCalledWith(90);
  });

  it('marks the window already answered as disabled rather than pretending it re-reads', () => {
    const windowNode = find(drillFromCorrelation(base()), 'correlation:window');
    const current = windowNode?.actions?.find((a) => a.id === 'correlation:window:30');
    expect(current?.disabledReason).toMatch(/currently answered/);
  });

  it('re-issues the read from the request record', () => {
    const input = base();
    const request = find(drillFromCorrelation(input), 'correlation:request');
    const reload = find(request as DrillNode, 'correlation:request:reload');
    void reload?.actions?.[0]?.run();
    expect(input.onReload).toHaveBeenCalled();
  });
});

describe('an unavailable COT report is not a flat market', () => {
  it('refuses to measure the record and quotes the server’s reason', () => {
    const cot = find(drillFromCorrelation(base()), 'correlation:cot');
    expect(cot?.measured).toBe(false);
    expect(cot?.leafReason).toMatch(/CFTC API temporarily unavailable/);
    expect(cot?.fields?.find((f) => f.key === 'unavailable')?.value).toBe('yes');
    const zeros = cot?.fields?.find((f) => f.key === 'zeros');
    expect(zeros?.value).toBe(0);
    expect(zeros?.source).toMatch(/placeholder, not a flat market/);
  });

  it('does not print a COT figure in the board’s sentence', () => {
    expect(describeCorrelation(base())).toMatch(/marked unavailable — zeros are placeholders/);
    expect(describeCorrelation(base())).not.toMatch(/COT NEUTRAL net 0/);
  });

  it('measures and shows a report that is actually available', () => {
    const available = base({
      cot: {
        available: true, unavailable: false, stale: false,
        reportDate: '2026-10-13', sentiment: 'BULLISH', strength: 'STRONG',
        netLong: 184_321, longs: 301_002, shorts: 116_681, weeklyChange: 4_200,
        source: 'CFTC', note: 'Weekly COT report.',
      },
      cotRaw: { net_speculator_long: 184_321, long_positions: 301_002, short_positions: 116_681 },
    });
    const cot = find(drillFromCorrelation(available), 'correlation:cot');
    expect(cot?.measured).toBe(true);
    expect(cot?.fields?.find((f) => f.key === 'net_long')?.value).toBe(184_321);
    expect(describeCorrelation(available)).toMatch(/COT BULLISH net 184321/);
    const figures = find(cot as DrillNode, 'correlation:cot:figures');
    const rawLeaf = find(figures as DrillNode, 'correlation:cot/raw/net_speculator_long');
    expect(rawLeaf?.subtitle).toMatch(/number · 184321/);
  });
});

describe('states that are not answers never become zeros', () => {
  it('an empty insight list states why it is empty', () => {
    const insights = find(drillFromCorrelation(base()), 'correlation:insights');
    expect(insights?.leafReason).toMatch(/does not invent one/);
  });

  it('a failed read says so, and draws no figure', () => {
    const failed = base({ state: 'error', error: 'Correlation data could not be loaded', raw: null });
    expect(describeCorrelation(failed)).toMatch(/the read failed — Correlation data could not be loaded/);
    expect(describeCorrelation(failed)).not.toMatch(/0 symbols measured/);
  });

  it('a loading read is not a zero either', () => {
    expect(describeCorrelation(base({ state: 'loading' }))).toMatch(/No figure is a zero until the endpoint answers/);
  });
});
