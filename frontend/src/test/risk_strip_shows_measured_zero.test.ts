/**
 * Audit R-01: the risk strip showed "—" where the backend measured 0.0.
 * See lib/riskSnapshot.ts for the two causes.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { riskSnapshotFromRest, mergeRiskFrame } from '../lib/riskSnapshot';

const REST = { daily_pnl: 0.0, daily_pnl_pct: 0.0, max_drawdown: 0.0, open_risk_pct: 0.0, kill_switch: false, available: true };
const src = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

describe('the risk snapshot keeps a measured zero', () => {
  it('reads the REST answer, zeros included', () => {
    expect(riskSnapshotFromRest(REST)).toEqual({
      daily_loss_pct: 0, max_drawdown_pct: 0, open_risk_pct: 0, kill_switch_active: false,
    });
  });

  it('a live frame carrying only the kill switch does not erase the measured figures', () => {
    const merged = mergeRiskFrame(riskSnapshotFromRest(REST), { kill_switch_active: true });
    expect(merged).toEqual({ daily_loss_pct: 0, max_drawdown_pct: 0, open_risk_pct: 0, kill_switch_active: true });
  });

  it('daily loss is a percent of balance, and a gain is no loss', () => {
    expect(riskSnapshotFromRest({ daily_pnl: 250, daily_pnl_pct: 2.5 }).daily_loss_pct).toBe(0);
    expect(riskSnapshotFromRest({ daily_pnl: -120, daily_pnl_pct: -1.2 }).daily_loss_pct).toBe(1.2);
  });

  it('an unmeasured field stays unmeasured', () => {
    expect(riskSnapshotFromRest({ kill_switch: false }).max_drawdown_pct).toBeUndefined();
  });

  it('the shell and the socket both go through these readers', () => {
    expect(src('hooks/useOrchestratorData.ts')).toMatch(/riskSnapshotFromRest\(/);
    expect(src('hooks/useWebSocket.ts')).toMatch(/mergeRiskFrame\(/);
  });
});
