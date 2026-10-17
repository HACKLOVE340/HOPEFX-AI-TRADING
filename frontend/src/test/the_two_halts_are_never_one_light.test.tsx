/**
 * The control plane's two halts.
 *
 * An administrator pause and the kill switch both stop new orders, and they are not the same
 * control: one is a reversible soft halt the superadmin sets, the other is the emergency stop. A page
 * that merges them into one "running" light tells an operator the wrong thing about which control is
 * holding.
 *
 * Also held here: a module the server reports `false` is drawn dashed and says "not ready", never
 * silently omitted; and everyone without the admin role sees the controls disabled **with a reason**.
 */
import { describe, expect, it, vi } from 'vitest';
import {
  drillFromOperations,
  engineState,
  sceneFromOperations,
  type ApiDashboardData,
  type ApiEngineStatus,
  type OpsControls,
} from '../hub/spatial/operationsScene';
import { measure } from '../hub/spatial/drill';

const data: ApiDashboardData = {
  system_health: { status: 'running', uptime: '0h 30m', uptime_seconds: 1800, pid: 42 },
  trading_stats: { total_trades: 3, open_positions: 1, daily_pnl: 12.5 },
  risk_status: {
    within_limits: true,
    trading_halted: false,
    kill_switch: false,
    risk_utilization: 23.5,
    max_positions: 5,
    open_positions: 1,
  },
  module_status: { database: true, cache: true, ml: false, notifications: false, backtesting: true },
  market_data: { data_feed: 'Yahoo Finance', status: 'operational' },
  recent_activity: [{ message: 'API server ready', timestamp: '07:13:42' }],
};

const engine = (overrides: Partial<ApiEngineStatus> = {}): ApiEngineStatus => ({
  status: 'standby',
  kill_switch_active: false,
  running: false,
  heartbeat_ok: true,
  mode: 'paper',
  uptime_seconds: 1800,
  decision_engine_cycles: 4,
  decision_engine_executed: 1,
  decision_engine_blocked: 3,
  decision_engine_errors: 0,
  ...overrides,
});

const controls = (overrides: Partial<OpsControls> = {}): OpsControls => ({
  canControl: true,
  whyNot: null,
  paused: false,
  pause: vi.fn(async () => {}),
  resume: vi.fn(async () => {}),
  ...overrides,
});

describe('an admin pause and the kill switch are different records', () => {
  it('reads paused, halted, running and standby as four different states', () => {
    expect(engineState(engine({ status: 'paused' }))).toBe('paused');
    expect(engineState(engine({ kill_switch_active: true, status: 'paused' }))).toBe('halted');
    expect(engineState(engine({ running: true, status: 'running' }))).toBe('running');
    expect(engineState(engine())).toBe('standby');
    expect(engineState(undefined)).toBe('unknown');
  });

  it('says what a pause stops, and that it closes nothing', () => {
    const tree = drillFromOperations(data, engine({ status: 'paused' }), undefined, controls({ paused: true }));
    const node = tree.children!.find((c) => c.id === 'ops:engine')!;
    expect(node.leafReason).toMatch(/trading_paused gate/);
    expect(node.leafReason).toMatch(/does not close anything/i);
  });

  it('keeps trading_halted and the engine pause on separate records', () => {
    const tree = drillFromOperations(data, engine({ status: 'paused' }), undefined, controls({ paused: true }));
    const risk = tree.children!.find((c) => c.id === 'ops:risk')!;
    expect(risk.fields!.find((f) => f.key === 'trading_halted')!.value).toBe(false);
    expect(risk.leafReason).toMatch(/different flag and is shown on the Engine record/i);
    expect(tree.fields!.find((f) => f.key === 'paused')!.value).toBe(true);
  });

  it('draws the engine red when paused, and the kill switch enlarged only when fired', () => {
    const paused = sceneFromOperations(data, engine({ status: 'paused' }));
    expect(paused.nodes.find((n) => n.id === 'ops:engine')!.kind).toBe('risk');
    const kill = paused.nodes.find((n) => n.id === 'ops:kill')!;
    expect(kill.size).toBe(6);
    expect(kill.metric).toMatch(/armed, not fired/);

    const halted = sceneFromOperations(data, engine({ kill_switch_active: true }));
    expect(halted.nodes.find((n) => n.id === 'ops:kill')!.metric).toBe('ACTIVE');
  });

  it('draws a module the server reports false as dashed, not as absent', () => {
    const scene = sceneFromOperations(data, engine());
    const ml = scene.nodes.find((n) => n.id === 'ops:module:ml')!;
    expect(ml.measured).toBe(false);
    expect(ml.metric).toBe('not ready');
    const tree = drillFromOperations(data, engine(), undefined, controls());
    expect(tree.fields!.find((f) => f.key === 'not_ready')!.value).toBe('ml, notifications');
  });

  it('offers pause and resume as real actions, with the disabled reason stated', () => {
    const allowed = drillFromOperations(data, engine(), undefined, controls());
    const engineNode = allowed.children!.find((c) => c.id === 'ops:engine')!;
    expect(engineNode.actions!.map((a) => a.id)).toEqual(['pause', 'resume']);
    expect(engineNode.actions![0]!.destructive).toBe(true);
    expect(engineNode.actions![1]!.disabledReason).toMatch(/Not paused/);

    const readOnly = drillFromOperations(
      data,
      engine(),
      undefined,
      controls({ canControl: false, whyNot: 'Pausing and resuming are admin actions.' }),
    );
    const actions = readOnly.children!.find((c) => c.id === 'ops:engine')!.actions!;
    expect(actions.every((a) => a.disabledReason?.includes('admin actions'))).toBe(true);
  });

  it('walks to the payload from the engine record', () => {
    const tree = drillFromOperations(data, engine(), { trades_today: 3 }, controls());
    const root = tree.children!.find((c) => c.id === 'ops:engine')!;
    expect(measure(root).depth).toBeGreaterThanOrEqual(4);
    expect(root.children!.some((c) => c.title === 'as recorded')).toBe(true);
  });
});
