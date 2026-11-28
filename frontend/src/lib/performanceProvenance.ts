/**
 * Provenance of a performance figure (T0-05, owner decision 2026-11-27, directive 33).
 *
 * Every marketplace, leaderboard and copy-trading performance figure carries a label
 * saying where it comes from: a backtest, paper trading, or live-verified trading.
 * The label is read from the API's own `source` field and is never inferred or
 * defaulted here. A figure whose source the API does not state is not rendered;
 * the caller shows NOT_AVAILABLE with the reason instead.
 */

export type PerformanceSource = 'backtest' | 'paper' | 'live_verified';

export const PROVENANCE_LABEL: Record<PerformanceSource, string> = {
  backtest: 'Backtest',
  paper: 'Paper trading',
  live_verified: 'Live-verified',
};

export const NOT_AVAILABLE = 'Not available';
export const NOT_AVAILABLE_REASON = 'The source of this figure (backtest, paper or live-verified) is not recorded.';

/** The stated source, or null when the API did not state a known one. */
export function provenanceOf(value: unknown): PerformanceSource | null {
  return value === 'backtest' || value === 'paper' || value === 'live_verified' ? value : null;
}
