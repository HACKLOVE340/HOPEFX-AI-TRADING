/**
 * The dashboard's command-strip arithmetic, kept out of the component so it can be tested
 * without a browser.
 *
 * Every figure here answers "what did this account do over the window the reader selected",
 * which is a different question from "what is on the account now" (that is the account
 * object). The distinction matters because the equity curve is a **lived** series: on a
 * deployment that has been up for an hour, "1D" and "ALL" are the same window, and saying so
 * is better than drawing an empty chart and letting the reader guess.
 *
 * Unmeasured is not zero. A window with no points returns `null` figures, never `0.00`, and a
 * position with no mark contributes nothing to a total that then says how many positions it
 * covers.
 */
import type { EquityPoint, Position } from '../../types';

/**
 * A window is a number of milliseconds, or `null` for everything the store holds.
 *
 * The strip deliberately does **not** define its own range keys. The dashboard already
 * carries one window vocabulary (`DASH_RANGES`: 1D / 7D / 30D / ALL) and a second set of
 * keys would mean two controls that look like one: the reader sets "1M" on the chart and
 * "ALL" on the strip, and the page shows two different windows under one name. The page
 * computes its window once and hands the strip both the samples and the count held.
 */
type WindowMs = number | null;

/** Parse an ISO timestamp; `null` when the value cannot be read as a time at all. */
export const pointTime = (p: EquityPoint): number | null => {
  const t = Date.parse(p.timestamp);
  return Number.isFinite(t) ? t : null;
};

/**
 * The points inside the selected window, oldest first.
 *
 * A point whose timestamp cannot be parsed is **kept**: the series is the account's history and
 * dropping an entry would change the arithmetic silently. `ALL` returns the series unchanged.
 *
 * The window's upper bound is the newest readable point, not "now": a curve that stopped
 * updating ten minutes ago is still a complete 1D window, and re-anchoring it to `now` would
 * empty the chart as the page sat open — the reader would see the curve vanish, which is a
 * worse lie than a slightly older window.
 */
export function filterCurve(points: readonly EquityPoint[], ms: WindowMs): EquityPoint[] {
  if (!ms || points.length === 0) return [...points];
  const times = points.map(pointTime).filter((t): t is number => t !== null);
  if (times.length === 0) return [...points];
  const end = Math.max(...times);
  const start = end - ms;
  return points.filter((p) => {
    const t = pointTime(p);
    return t === null || t >= start;
  });
}

export interface PeriodStats {
  /** Equity at the oldest point in the window. */
  readonly open: number;
  /** Equity at the newest point. */
  readonly close: number;
  /** Percent change across the window. */
  readonly pct: number;
  /** Deepest peak-to-trough fall inside the window, as a positive percentage. */
  readonly maxDrawdownPct: number;
  /** How many points the window covers — the denominator for everything above. */
  readonly points: number;
  /** Timestamps of the window's ends, ISO strings from the series itself. */
  readonly from: string;
  readonly to: string;
}

/**
 * Performance over one window. Returns `null` when the window holds no usable equity value —
 * one point is enough to state where the account is, but not enough to state a change, so a
 * single point returns zero-length P&L rather than `null`.
 */
export function periodStats(window: readonly EquityPoint[]): PeriodStats | null {
  const readable = window.filter((p) => Number.isFinite(p.equity));
  if (readable.length === 0) return null;

  const open = readable[0]!.equity;
  const close = readable[readable.length - 1]!.equity;
  const pct = open !== 0 ? ((close - open) / Math.abs(open)) * 100 : 0;

  let peak = open;
  let maxDrawdownPct = 0;
  for (const p of readable) {
    if (p.equity > peak) peak = p.equity;
    if (peak > 0) {
      const dd = ((peak - p.equity) / peak) * 100;
      if (dd > maxDrawdownPct) maxDrawdownPct = dd;
    }
  }

  return {
    open,
    close,
    pct,
    maxDrawdownPct,
    points: readable.length,
    from: readable[0]!.timestamp,
    to: readable[readable.length - 1]!.timestamp,
  };
}

export interface MeasuredTotal {
  /** Sum of the measured values. `null` when nothing was measured. */
  readonly sum: number | null;
  /** How many entries carried a finite value. */
  readonly measured: number;
  /** How many entries exist. */
  readonly total: number;
  /** True when every entry was measured, so the sum is the whole truth. */
  readonly complete: boolean;
}

/**
 * Sum, plus the count it covers.
 *
 * The owner defect recorded on 2026-10-13 is exactly this shape: an unknown cost became a
 * numeric zero and a mixed total was labelled "estimated". A total built from three of five
 * positions is not the account's unrealised P&L, so it travels with its denominator and the
 * label says "partial".
 */
export function measuredTotal(values: readonly (number | undefined | null)[]): MeasuredTotal {
  const finite = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  return {
    sum: finite.length === 0 ? null : finite.reduce((a, b) => a + b, 0),
    measured: finite.length,
    total: values.length,
    complete: finite.length === values.length && values.length > 0,
  };
}

/** Gross notional across open positions: |size × mark| summed. */
export function grossExposure(positions: readonly Position[]): MeasuredTotal {
  return measuredTotal(
    positions.map((p) => {
      const mark = p.current_price;
      const size = p.size;
      if (!Number.isFinite(mark) || !Number.isFinite(size)) return null;
      return Math.abs(size * mark);
    }),
  );
}

/** Net exposure: long notional minus short notional, signed. */
export function netExposure(positions: readonly Position[]): MeasuredTotal {
  return measuredTotal(
    positions.map((p) => {
      const mark = p.current_price;
      const size = p.size;
      if (!Number.isFinite(mark) || !Number.isFinite(size)) return null;
      const side = (p.side ?? p.direction ?? '').toString().toLowerCase();
      const sign = side.startsWith('s') ? -1 : 1;
      return sign * Math.abs(size * mark);
    }),
  );
}

export type SortKey = 'symbol' | 'size' | 'entry' | 'mark' | 'pnl' | 'opened';

/** Sort a copy of the blotter. `dir` 1 ascending, −1 descending. Nulls always sink. */
export function sortPositions(
  positions: readonly Position[],
  key: SortKey,
  dir: 1 | -1,
): Position[] {
  const value = (p: Position): number | string | null => {
    switch (key) {
      case 'symbol':
        return p.symbol ?? null;
      case 'size':
        return Number.isFinite(p.size) ? p.size : null;
      case 'entry':
        return Number.isFinite(p.entry_price) ? p.entry_price : null;
      case 'mark':
        return Number.isFinite(p.current_price) ? p.current_price : null;
      case 'pnl':
        return Number.isFinite(p.unrealized_pnl) ? p.unrealized_pnl : null;
      case 'opened':
        return pointTime({ timestamp: p.opened_at } as EquityPoint);
      default:
        return null;
    }
  };
  return [...positions].sort((a, b) => {
    const av = value(a);
    const bv = value(b);
    if (av === null && bv === null) return 0;
    if (av === null) return 1;   // unmeasured sinks in both directions
    if (bv === null) return -1;
    if (typeof av === 'string' && typeof bv === 'string') return dir * av.localeCompare(bv);
    return dir * (Number(av) - Number(bv));
  });
}
