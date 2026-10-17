/**
 * The control room, as a refusal with reasons.
 *
 * The live gate answers `allowed: false` and names five failing checks — paper clock, model
 * eligibility, OOS accuracy, model evidence and the feature flag. A page that showed only a red "not
 * live" badge would be true and useless. This file pins the board's promise: every reason is a
 * payload value, reachable by drilling, and the board never acts on the controls it describes.
 */
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DrilldownInspector } from '../hub/spatial/DrilldownInspector';
import {
  drillFromControlRoom,
  sceneFromControlRoom,
  type ApiLiveTradingGate,
  type ControlRoomActions,
  type ControlRoomSources,
} from '../hub/spatial/controlRoomScene';
import type { DrillNode } from '../hub/spatial/drill';

afterEach(cleanup);

const gate: ApiLiveTradingGate = {
  allowed: false,
  reason: '[paper_clock] Paper clock incomplete: 0.0/30 days elapsed. 30.0 days remaining.',
  checked_at: '2026-10-17T09:50:49.033856+00:00',
  checks: {
    config_consistency: { passed: true, message: 'Configuration is consistent' },
    kill_switch: { passed: true, message: 'Kill-switch inactive' },
    paper_clock: { passed: false, message: 'Paper clock incomplete: 0.0/30 days elapsed. 30.0 days remaining.' },
    model_eligibility: { passed: false, message: 'Live model eligibility BLOCKED: XAUUSD: NO_ACTIVE_MODEL' },
    oos_accuracy: { passed: false, message: 'OOS accuracy 0.573 < threshold 0.600 (n=2016). Retrain: python ml/train_advanced.py --years 50 --oos-years 3' },
    sharpe_gate: { passed: true, message: 'Sharpe gate passed via OOS meta: N=2016, SE=0.033' },
    model_evidence: { passed: false, message: 'Model evidence BLOCKED: trade evidence unavailable' },
    venue_evidence: { passed: true, message: 'OANDA venue evidence not applicable to selected broker' },
    feature_flag: { passed: false, message: "FEATURE_LIVE_TRADING is not set to 'true'" },
  },
};

const live: ControlRoomSources = {
  engine: { status: 'standby', mode: 'paper', running: false, kill_switch_active: false, uptime_seconds: 6287, heartbeat_ok: true, positions_open: 0, decision_engine_cycles: 0 },
  killSwitch: { active: false, reason: '', activated_at: null, flag_file: '/home/user/HOPEFX-AI-TRADING/kill_switch.flag', flag_file_exists: false, deactivation_token_configured: true },
  gate,
  users: { users: [{ user_id: 'u1', username: 'trader', role: 'trader' }], total: 3 },
  alerts: { fired: [], history: [], total: 0, availability: 'measured', measurement_status: 'measured' },
  brokers: { brokers: [{ broker_id: 'paper', name: 'Paper', type: 'paper', status: 'connected', fill_rate_pct: 100 }], total: 1 },
  flags: { flags: [] },
};

const actions = (): ControlRoomActions => ({ refresh: async () => {}, openSection: vi.fn() });

describe('the control room states the gate', () => {
  it('draws the gate as refused and counts its failing checks from the payload', () => {
    const scene = sceneFromControlRoom(live);
    expect(scene.nodes).toHaveLength(7);
    expect(scene.edges).toEqual([]);
    const hub = scene.nodes.find((n) => n.id === 'control:gate');
    expect(hub?.metric).toBe('refused · 5 of 9 fail');
    expect(hub?.kind).toBe('risk');
  });

  it('turns the scene red only for the states that are actually bad', () => {
    const scene = sceneFromControlRoom({ ...live, killSwitch: { ...live.killSwitch, active: true } });
    expect(scene.nodes.find((n) => n.id === 'control:kill')?.kind).toBe('risk');
    expect(scene.nodes.find((n) => n.id === 'control:engine')?.kind).toBe('agent');
  });

  it('does not call an unmeasured zero a measured one', () => {
    const measured = drillFromControlRoom(live, actions());
    const measuredAlerts = measured.children!.find((c) => c.id === 'control:alerts')!;
    expect(measuredAlerts.measured).toBe(true);

    const unknown = drillFromControlRoom(
      { ...live, alerts: { total: 0, availability: 'unavailable', measurement_status: 'unavailable', unavailable_reason: 'collector down' } },
      actions(),
    );
    const unknownAlerts = unknown.children!.find((c) => c.id === 'control:alerts')!;
    expect(unknownAlerts.measured).toBe(false);
    expect(unknownAlerts.leafReason).toMatch(/not a measured zero/i);
  });
});

describe('the control room drills to the exact refusal', () => {
  const tree = () => drillFromControlRoom(live, actions());

  it('reaches six levels from the root to the OOS refusal text', () => {
    let node: DrillNode = tree();
    const path: string[] = [node.title];
    for (const id of [
      'control:gate',
      'control:gate/raw',
      'control:gate/raw/checks',
      'control:gate/raw/checks/oos_accuracy',
      'control:gate/raw/checks/oos_accuracy/message',
    ]) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path).toHaveLength(6);
    expect(node.subtitle).toMatch(/^string · OOS accuracy 0\.573 < threshold 0\.600/);
  });

  it('opens the matching section on this page, and never a route', () => {
    const a = actions();
    render(<DrilldownInspector root={drillFromControlRoom(live, a)} />);
    fireEvent.click(screen.getByRole('button', { name: /Live-trading gate/i }));
    fireEvent.click(screen.getByRole('button', { name: /Open Trading Engine — on this page/i }));
    expect(a.openSection).toHaveBeenCalledWith('trading-engine');
    expect(screen.queryByRole('link')).toBeNull();
  });
});
