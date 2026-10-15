/**
 * The dashboard's command strip: the figures may be wrong-shaped, but they may never be invented.
 *
 * Measured before this work: `/dashboard` scored **2 of 4** on `audit-2026-10/depth/per-page.tsv`
 * with **0 buttons, 0 inputs, 0 forms** — the landing page had no operation of its own (F-41) and
 * answered every question by sending the reader somewhere else (F-35). It also carried a class of
 * defect this repository keeps meeting: a total or a period figure that looks measured and is not.
 *
 * These tests hold the three states apart — measured, partially measured, and not measured — and
 * assert that the range buttons are an operation rather than a link.
 */
import { describe, expect, it } from 'vitest';
import {
  STRIP_DESTINATIONS,
  filterCurve,
  grossExposure,
  measuredTotal,
  netExposure,
  periodStats,
  sortPositions,
} from '../components/dashboard/commandStripModel';
import type { EquityPoint, Position } from '../types';

const at = (iso: string, equity: number): EquityPoint => ({
  timestamp: iso,
  equity,
  drawdown: 0,
});

const N = '2026-10-15T12:00:00Z';                       // newest sample
const H = (h: number) => new Date(Date.parse(N) - h * 3600_000).toISOString();

const SERIES: EquityPoint[] = [
  at(H(72), 10000),
  at(H(48), 10200),
  at(H(30), 9800),
  at(H(6),  10100),
  at(H(0),  10300),
];

const pos = (over: Partial<Position>): Position => ({
  id: 'p1', symbol: 'XAUUSD', side: 'long', size: 1, entry_price: 3300,
  current_price: 3310, unrealized_pnl: 10, realized_pnl: 0,
  opened_at: '2026-10-15T09:00:00Z', ...over,
} as Position);

const DAY = 86_400_000;

describe('the performance window', () => {
  it('scopes the series to the window, anchored on the newest sample', () => {
    expect(filterCurve(SERIES, null)).toHaveLength(5);          // everything held
    // 1 day back from the newest sample: the last two points (6 h and 0 h old)
    expect(filterCurve(SERIES, DAY).map((p) => p.equity)).toEqual([10100, 10300]);
    expect(filterCurve(SERIES, 7 * DAY)).toHaveLength(5);
  });

  it('keeps a point whose timestamp is unreadable rather than silently changing the series', () => {
    const broken = [...SERIES, { timestamp: 'not-a-time', equity: 9999, drawdown: 0 }];
    expect(filterCurve(broken, DAY)).toHaveLength(3);
  });

  it('measures the window: change, deepest peak-to-trough, and its sample count', () => {
    const stats = periodStats(filterCurve(SERIES, DAY))!;
    expect(stats.open).toBe(10100);
    expect(stats.close).toBe(10300);
    expect(stats.pct).toBeCloseTo(1.98, 2);
    expect(stats.points).toBe(2);
    // Over the week there is one real drawdown: 10200 → 9800 = 3.92 %
    expect(periodStats(filterCurve(SERIES, 7 * DAY))!.maxDrawdownPct).toBeCloseTo(3.92, 2);
  });

  it('returns null rather than zeros when a window holds nothing', () => {
    expect(periodStats([])).toBeNull();
    const empty = filterCurve([], DAY);
    expect(empty).toEqual([]);
    expect(periodStats(empty)).toBeNull();
  });

  it('treats one sample as a position, not as a performance figure', () => {
    const one = periodStats(filterCurve([at(H(0), 10000)], null))!;
    expect(one.pct).toBe(0);
    expect(one.maxDrawdownPct).toBe(0);
    expect(one.points).toBe(1);
  });
});

describe('totals that must carry their denominator', () => {
  it('reports what it covers, and null when it covers nothing', () => {
    expect(measuredTotal([1, 2, 3])).toEqual({ sum: 6, measured: 3, total: 3, complete: true });
    expect(measuredTotal([])).toEqual({ sum: null, measured: 0, total: 0, complete: false });
  });

  it('counts a missing mark as unmeasured, never as zero', () => {
    const partial = measuredTotal([10, undefined, null, Number.NaN, -3]);
    expect(partial.sum).toBe(7);
    expect(partial.measured).toBe(2);
    expect(partial.total).toBe(5);
    expect(partial.complete).toBe(false);
  });

  it('does not guess long exposure when direction was not reported', () => {
    const total = netExposure([pos({ size: 1, current_price: 100, side: undefined, direction: undefined })]);
    expect(total.sum).toBeNull();
    expect(total.measured).toBe(0);
    expect(total.complete).toBe(false);
  });

  it('sizes exposure from the marks it has, and says how many positions that is', () => {
    const positions = [
      pos({ id: 'a', size: 2, current_price: 100, unrealized_pnl: 5 }),
      pos({ id: 'b', size: 1, current_price: 50, side: 'short', unrealized_pnl: -2 }),
      pos({ id: 'c', size: 1, current_price: Number.NaN, unrealized_pnl: undefined as unknown as number }),
    ];
    const gross = grossExposure(positions);
    expect(gross.sum).toBe(250);          // 200 + 50, the unmeasured one contributes nothing
    expect(gross.measured).toBe(2);
    expect(gross.total).toBe(3);
    expect(gross.complete).toBe(false);

    const net = netExposure(positions);
    expect(net.sum).toBe(150);            // long 200 − short 50
    expect(net.measured).toBe(2);
  });
});

describe('the blotter sorts in the page', () => {
  const rows = [
    pos({ id: 'a', symbol: 'XAUUSD', size: 0.5, unrealized_pnl: -12 }),
    pos({ id: 'b', symbol: 'EURUSD', size: 2, unrealized_pnl: 40 }),
    pos({ id: 'c', symbol: 'BTCUSD', size: 1, unrealized_pnl: undefined as unknown as number }),
  ];

  it('orders by the requested column and direction', () => {
    expect(sortPositions(rows, 'pnl', -1).map((p) => p.id)).toEqual(['b', 'a', 'c']);
    expect(sortPositions(rows, 'size', 1).map((p) => p.id)).toEqual(['a', 'c', 'b']);
    expect(sortPositions(rows, 'symbol', 1).map((p) => p.symbol)).toEqual(['BTCUSD', 'EURUSD', 'XAUUSD']);
  });

  it('sinks unmeasured rows instead of sorting them as zero', () => {
    // Descending: an unmeasured P&L must not outrank a real −12.
    const desc = sortPositions(rows, 'pnl', -1);
    expect(desc[desc.length - 1]!.id).toBe('c');
    // Ascending: it must not be presented as the smallest, either.
    const asc = sortPositions(rows, 'pnl', 1);
    expect(asc[asc.length - 1]!.id).toBe('c');
  });

  it('does not mutate the list it was given', () => {
    const before = rows.map((p) => p.id);
    sortPositions(rows, 'symbol', 1);
    expect(rows.map((p) => p.id)).toEqual(before);
  });
});

describe('every figure is a door — F187', () => {
  /**
   * The cells CommandStrip renders, named here so a figure cannot be added to the strip
   * without a destination. Deleting a `figure=` prop on the component leaves this list
   * intact and the probe in `scripts/correction_register.py` counts links in both files,
   * so the defect surfaces as a missing link rather than as a stale allowance.
   */
  const RENDERED_FIGURES = [
    'equity',
    'dayPnl',
    'maxDrawdown',
    'openPositions',
    'netExposure',
    'unrealised',
  ] as const;

  it('has a destination for every figure the strip renders', () => {
    for (const figure of RENDERED_FIGURES) {
      const destination = STRIP_DESTINATIONS[figure];
      expect(destination, `no destination for ${figure}`).toBeDefined();
      expect(destination!.href.startsWith('/')).toBe(true);
      // The second half of the accessible name. A URL alone is not an explanation.
      expect(destination!.answers.length).toBeGreaterThan(8);
    }
  });

  it('sends different questions to different pages', () => {
    const routes = new Set(RENDERED_FIGURES.map((f) => STRIP_DESTINATIONS[f]!.href));
    // Exposure and unrealised belong together on /portfolio; the rest are distinct.
    expect(routes.size).toBeGreaterThanOrEqual(4);
  });

  it('does not invent a destination for a figure nothing explains', () => {
    expect(STRIP_DESTINATIONS['someFutureFigure']).toBeUndefined();
  });
});
