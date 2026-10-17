/**
 * Analytics says what it does not know.
 *
 * The oldest defect this audit keeps finding, in its analytics form: `win_rate: null` printed as
 * "0.0%". An account with no closed trades has no win rate — it is unmeasured, and the page must say
 * so. These tests hold three rules:
 *
 * 1. `null` stays `null`, and the missing value carries the reason it is missing.
 * 2. The scene's only edge is the curve's own consecutiveness; a trade is not linked to a sample
 *    because nothing asserts that relation.
 * 3. Depth: a trade opens to its row, and the row opens to a field, which is where it stops.
 */
import { describe, expect, it } from 'vitest';
import {
  drillFromAnalytics,
  missingReason,
  pnlOf,
  ratio,
  sceneFromAnalytics,
  type EquitySample,
  type PerformanceSummary,
  type TradeRow,
} from '../hub/spatial/analyticsScene';
import { measure } from '../hub/spatial/drill';

const curve: EquitySample[] = [
  { timestamp: '2026-10-17T06:42:29.042542+00:00', equity: 100_000, drawdown: 0, balance: 100_000 },
  { timestamp: '2026-10-17T07:42:29.042542+00:00', equity: 100_250, drawdown: 0, balance: 100_000 },
  { timestamp: '2026-10-17T08:42:29.042542+00:00', equity: 99_900, drawdown: 0.35, balance: 100_000 },
];

const emptySummary: PerformanceSummary = {
  total_trades: 0,
  equity_samples: 0,
  win_rate: null,
  avg_return_pct: null,
  sharpe: null,
  max_drawdown_pct: 0,
  note: 'Personal paper account: 0 closed trades.',
};

const trade: TradeRow = {
  trade_id: 't-1',
  symbol: 'XAUUSD',
  side: 'buy',
  quantity: 0.01,
  entry_price: 3300,
  exit_price: 3305,
  pnl: 5,
  status: 'closed',
};

describe('a null ratio is unmeasured, never zero', () => {
  it('keeps null as null through the ratio helper', () => {
    expect(ratio(null)).toBeNull();
    expect(ratio(undefined)).toBeNull();
    expect(ratio(Number.NaN)).toBeNull();
    expect(ratio(0.1234)).toBe(0.12);
    expect(ratio(0)).toBe(0);
  });

  it('names the three different reasons a summary field can be empty', () => {
    expect(missingReason('win_rate', emptySummary)).toMatch(/no denominator/i);
    expect(missingReason('sharpe', emptySummary)).toMatch(/enough samples/i);
    expect(missingReason('whatever', emptySummary)).toMatch(/did not answer/i);
    expect(missingReason('win_rate', undefined)).toMatch(/returned nothing/i);
  });

  it('puts the reason on the field itself, so a dash is never bare', () => {
    const tree = drillFromAnalytics(curve, emptySummary, [], 'ALL');
    const winRate = tree.fields!.find((f) => f.key === 'win_rate')!;
    expect(winRate.value).toBeNull();
    expect(winRate.source).toMatch(/no denominator/i);
    // A measured figure in the same record is a number, not a null.
    expect(tree.fields!.find((f) => f.key === 'samples')!.value).toBe(3);
  });

  it('counts an unpriced trade separately instead of scoring it as a loss', () => {
    const unpriced: TradeRow = { trade_id: 't-2', symbol: 'EURUSD', status: 'closed' };
    const tree = drillFromAnalytics(curve, emptySummary, [trade, unpriced], 'ALL');
    const rows = tree.children!.find((c) => c.id === 'analytics:trades')!;
    expect(rows.fields!.find((f) => f.key === 'unpriced')!.value).toBe(1);
    expect(rows.fields!.find((f) => f.key === 'wins')!.value).toBe(1);
    expect(pnlOf(unpriced)).toBeNull();
  });
});

describe('the analytics scene draws only what the payload asserts', () => {
  it('links consecutive samples and nothing else', () => {
    const scene = sceneFromAnalytics(curve, emptySummary, [trade]);
    expect(scene.edges).toHaveLength(curve.length - 1);
    expect(scene.edges.every((e) => e.kind === 'next sample')).toBe(true);
    // No edge touches the trade node: nothing states that relation.
    expect(scene.edges.some((e) => e.from.startsWith('trade:') || e.to.startsWith('trade:'))).toBe(false);
  });

  it('gives a sample its place in the observed range, not a decorative lift', () => {
    const scene = sceneFromAnalytics(curve, emptySummary, []);
    const heights = scene.nodes.map((n) => n.position.z);
    expect(Math.min(...heights)).toBe(0);
    expect(Math.max(...heights)).toBeCloseTo(0.8, 5);
  });

  it('an empty account draws nothing rather than an empty box', () => {
    expect(sceneFromAnalytics([], undefined, [])).toEqual({ nodes: [], edges: [] });
  });
});

describe('the walk ends at the row the source sent', () => {
  it('a trade opens to its payload and stops at a value', () => {
    const tree = drillFromAnalytics(curve, emptySummary, [trade], 'ALL');
    const tradeNode = tree.children!.find((c) => c.id === 'analytics:trades')!.children![0]!;
    expect(measure(tradeNode).depth).toBeGreaterThanOrEqual(2);
    const raw = tradeNode.children!.find((c) => c.title === 'as recorded')!;
    const pnlField = raw.children!.find((c) => c.title === 'pnl')!;
    expect(pnlField.leafReason).toMatch(/this is a value, not a collection/);
  });

  it('a curve of two samples says the interval is publication, not a tick rate', () => {
    const tree = drillFromAnalytics(curve.slice(0, 2), emptySummary, [], 'ALL');
    const node = tree.children!.find((c) => c.id === 'analytics:curve')!;
    expect(node.leafReason).toMatch(/publication interval/);
  });

  it('an empty curve says empty, not flat', () => {
    const tree = drillFromAnalytics([], emptySummary, [], 'ALL');
    const node = tree.children!.find((c) => c.id === 'analytics:curve')!;
    expect(node.leafReason).toMatch(/empty curve is not a flat one/i);
  });
});
