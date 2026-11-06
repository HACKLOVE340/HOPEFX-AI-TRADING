/** Shared, read-only position-view arithmetic. Sorting/filtering never mutates the book. */
import type { Position } from '../types';
import { canonicalSymbol, positionSide, sameSymbol } from './utils';

export const finiteNumber = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null;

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

export type SortKey = 'symbol' | 'side' | 'size' | 'entry' | 'mark' | 'sl' | 'tp' | 'pnl' | 'opened';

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
      case 'side':
        return positionSide(p);
      case 'sl':
        return finiteNumber(p.stop_loss);
      case 'tp':
        return finiteNumber(p.take_profit);
      case 'size':
        return Number.isFinite(p.size) ? p.size : null;
      case 'entry':
        return Number.isFinite(p.entry_price) ? p.entry_price : null;
      case 'mark':
        return Number.isFinite(p.current_price) ? p.current_price : null;
      case 'pnl':
        return Number.isFinite(p.unrealized_pnl) ? p.unrealized_pnl : null;
      case 'opened':
        return finiteNumber(Date.parse(p.opened_at));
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

export type PositionStateFilter = 'all' | 'gaining' | 'losing' | 'flat' | 'no-stop' | 'unmeasured';
export type PositionSideFilter = 'all' | 'long' | 'short' | 'unknown';

export function filterPositions(
  positions: readonly Position[],
  view: { symbol?: string; search?: string; state?: PositionStateFilter; side?: PositionSideFilter },
): Position[] {
  const search = canonicalSymbol(view.search);
  return positions.filter((p) => {
    if (view.symbol && !sameSymbol(p.symbol, view.symbol)) return false;
    if (search && !canonicalSymbol(p.symbol).includes(search)) return false;
    const side = positionSide(p);
    if (view.side === 'unknown' && side !== null) return false;
    if (view.side && view.side !== 'all' && view.side !== 'unknown' && side !== view.side) return false;
    const pnl = finiteNumber(p.unrealized_pnl);
    switch (view.state) {
      case 'gaining': return pnl !== null && pnl > 0;
      case 'losing': return pnl !== null && pnl < 0;
      case 'flat': return pnl === 0;
      case 'unmeasured': return pnl === null;
      case 'no-stop': return finiteNumber(p.stop_loss) === null || Number(p.stop_loss) <= 0;
      default: return true;
    }
  });
}

/**
 * A close review binds IDs and quantities, not the current filter result. Marks may move;
 * identity/size/entry/direction may not. A new position cannot join an existing review.
 */
export function positionBatchUnchanged(reviewed: readonly Position[], current: readonly Position[]): boolean {
  if (reviewed.length === 0 || new Set(reviewed.map((p) => p.id)).size !== reviewed.length) return false;
  return reviewed.every((p) => {
    const matches = current.filter((now) => now.id === p.id);
    const now = matches[0];
    return !!p.id && matches.length === 1 && now !== undefined &&
      finiteNumber(p.size) !== null && p.size > 0 &&
      now.size === p.size && sameSymbol(now.symbol, p.symbol) &&
      now.entry_price === p.entry_price && now.opened_at === p.opened_at &&
      positionSide(now) === positionSide(p);
  });
}
