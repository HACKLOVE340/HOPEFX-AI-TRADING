/**
 * The control plane's two halts are never one light.
 *
 * Ported from arena/340fc2bc, where it pinned a retired AI Hub scene
 * (hub/spatial/operationsScene, directive 1). The behaviour is pinned here on
 * the page that shows the engine today: superadmin > Trading Engine.
 *
 * An administrator pause (trading_paused gate: no new orders, nothing closed,
 * reversible) and the kill switch (emergency stop) are different controls.
 * GET /api/superadmin/engine/status reports `running` from the engine loop
 * (api/superadmin/platform.py: `eng._running`), which stays true through a
 * pause and through the kill switch, and reports the LIVE kill switch as
 * `kill_switch_active`. The banner used to read `running` alone, so a
 * paused or killed engine showed a green "Engine RUNNING".
 */
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { engineBannerState } from '../lib/engineHalts';

const { status } = vi.hoisted(() => ({ status: { current: {} as Record<string, unknown> } }));
vi.mock('../hooks/useApi', () => ({
  superadminApi: {
    engineConfig: vi.fn(async () => ({ data: {
      paper_trading_mode: true, live_trading_enabled: false, max_open_positions: 5, max_risk_per_trade: 1,
      max_daily_loss_pct: 5, max_drawdown_pct: 10, default_lot_size: 0.01, slippage_tolerance: 3,
      default_leverage: 50, auto_trade_enabled: false, signal_confidence_threshold: 0.6,
      kill_switch_active: false, engine_status: 'running', broker_type: 'paper', execution_mode: 'market',
    } })),
    engineMetrics: vi.fn(async () => ({ data: null })),
    engineStatus: vi.fn(async () => ({ data: status.current })),
  },
}));
vi.mock('../hooks/usePolling', () => ({ usePolling: () => {} }));
vi.mock('../pages/superadmin/EngineFillHistory', () => ({ EngineFillHistory: () => null }));
vi.mock('../pages/superadmin/LiveOrderApprovalQueue', () => ({ LiveOrderApprovalQueue: () => null }));
vi.mock('../pages/superadmin/UnknownFillReconciliation', () => ({ UnknownFillReconciliation: () => null }));
afterEach(cleanup);

const base = { running: true, status: 'running', uptime_seconds: 60, last_signal_at: null, positions_open: 0, heartbeat_ok: true, mode: 'paper', kill_switch_active: false };

describe('the engine banner reads four states, not one light', () => {
  it('derives halted, paused, running, standby and unknown separately', () => {
    expect(engineBannerState({ ...base, kill_switch_active: true }).state).toBe('halted');
    expect(engineBannerState({ ...base, kill_switch_active: true, status: 'paused' }).state).toBe('halted');
    expect(engineBannerState({ ...base, status: 'paused' }).state).toBe('paused');
    expect(engineBannerState(base).state).toBe('running');
    expect(engineBannerState({ ...base, running: false, status: 'standby' }).state).toBe('standby');
    expect(engineBannerState({ ...base, running: false, status: 'stopped' }).state).toBe('stopped');
    expect(engineBannerState(null).state).toBe('unknown');
  });

  it('says what a pause stops, and that it closes nothing; the kill switch is named as the emergency stop', () => {
    expect(engineBannerState({ ...base, status: 'paused' }).reason).toMatch(/no new orders.*nothing is closed/i);
    expect(engineBannerState({ ...base, kill_switch_active: true }).reason).toMatch(/kill switch/i);
    expect(engineBannerState({ ...base, status: 'paused' }).tone).not.toBe('gain');
    expect(engineBannerState({ ...base, kill_switch_active: true }).tone).toBe('loss');
  });

  it('an unreadable kill switch (null) is never a green RUNNING', () => {
    const s = engineBannerState({ ...base, kill_switch_active: null as unknown as boolean });
    expect(s.state).toBe('unknown');
    expect(s.tone).not.toBe('gain');
    expect(s.reason).toMatch(/kill switch.*could not be read/i);
  });

  it('the kill-switch strip follows the live switch, not only the saved config', async () => {
    status.current = { ...base, kill_switch_active: true };
    const Section = (await import('../pages/superadmin/TradingEngineSection')).default;
    render(<Section />);
    expect(await screen.findByText('KILL SWITCH ACTIVE')).toBeInTheDocument();
  });

  it.each([
    ['paused', { ...base, status: 'paused' }, /Engine PAUSED/],
    ['killed', { ...base, kill_switch_active: true }, /Engine HALTED/],
  ])('the Trading Engine page does not call a %s engine RUNNING', async (_n, payload, want) => {
    status.current = payload;
    const Section = (await import('../pages/superadmin/TradingEngineSection')).default;
    render(<Section />);
    expect(await screen.findByText(want)).toBeInTheDocument();
    expect(screen.queryByText(/Engine RUNNING/)).toBeNull();
  });
});
