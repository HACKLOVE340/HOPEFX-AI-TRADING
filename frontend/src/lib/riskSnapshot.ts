/**
 * The risk strip's snapshot, read from the two places that send it.
 *
 * Audit R-01 (2026-12-07): the strip on /trade and /dashboard showed "—" for
 * daily loss, max drawdown and open risk while `GET /api/trading/risk` answered
 * a measured 0.0 for each. Two causes, both here:
 *
 *  1. The `risk_update` WebSocket frame (api/ws_live.py) carries only the
 *     RiskManager attributes that exist, often just `kill_switch_active`, and
 *     the client REPLACED the snapshot with it, erasing the REST figures.
 *     A frame now updates only the fields it carries.
 *  2. "Daily loss %" was read from `daily_pnl`, which is DOLLARS, through
 *     Math.abs, so a gain showed as a loss. It now reads `daily_pnl_pct`
 *     (percent of balance) and a gain is a 0 % loss.
 *
 * A field the backend did not send stays undefined and the strip says "—";
 * a measured zero is shown as 0.00 %.
 */
import type { RiskSnapshot } from '../store';

const num = (v: unknown): number | undefined =>
  typeof v === 'number' && Number.isFinite(v) ? v : undefined;

/** The snapshot from `GET /api/trading/risk`. */
export function riskSnapshotFromRest(d: Record<string, unknown>): RiskSnapshot {
  const dailyPct = num(d.daily_pnl_pct);
  return {
    daily_loss_pct:     dailyPct === undefined ? undefined : Math.max(0, -dailyPct),
    max_drawdown_pct:   num(d.max_drawdown),
    open_risk_pct:      num(d.open_risk_pct),
    kill_switch_active: typeof d.kill_switch === 'boolean' ? d.kill_switch : false,
  };
}

/** A `risk_update` frame applied to what is already known. */
export function mergeRiskFrame(prev: RiskSnapshot | null, frame: Partial<RiskSnapshot> | null | undefined): RiskSnapshot {
  const next: RiskSnapshot = { ...(prev ?? {}) };
  if (!frame) return next;
  for (const key of ['daily_loss_pct', 'max_drawdown_pct', 'open_risk_pct'] as const) {
    const v = num(frame[key]);
    if (v !== undefined) next[key] = v;
  }
  if (typeof frame.kill_switch_active === 'boolean') next.kill_switch_active = frame.kill_switch_active;
  return next;
}
