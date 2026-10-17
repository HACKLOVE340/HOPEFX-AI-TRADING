/**
 * operationsScene.ts — the control plane as a place.
 *
 * `/operations` used to be a hub of link cards. A page named Operations that only links to
 * operations is a redirect with a title. This adapter turns the three payloads the platform already
 * serves into one surface:
 *
 *   /api/admin/dashboard-data        system health, module readiness, risk status, activity
 *   /api/superadmin/engine/status    engine state, heartbeat, decision-engine counters
 *   /api/superadmin/engine/metrics   today's trades, rejections, kill-switch triggers
 *
 * Two states that look alike are kept apart on purpose. `engine.status = "paused"` is the soft halt
 * an administrator sets, and it blocks new orders through the `trading_paused` gate. `kill_switch`
 * is the hard halt. They are different controls with different consequences, so they are different
 * records — never one green light labelled "running".
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiDashboardData {
  readonly system_health?: {
    readonly status?: string;
    readonly version?: string;
    readonly environment?: string;
    readonly uptime?: string;
    readonly uptime_seconds?: number;
    readonly pid?: number;
  };
  readonly trading_stats?: Record<string, number>;
  readonly risk_status?: Record<string, number | boolean | string>;
  readonly module_status?: Record<string, boolean>;
  readonly market_data?: Record<string, string | number>;
  readonly recent_activity?: readonly { message?: string; timestamp?: string }[];
}

export interface ApiEngineStatus {
  readonly status?: string;
  readonly kill_switch_active?: boolean;
  readonly running?: boolean;
  readonly uptime_seconds?: number;
  readonly heartbeat_ok?: boolean;
  readonly mode?: string;
  readonly decision_engine_cycles?: number;
  readonly decision_engine_executed?: number;
  readonly decision_engine_blocked?: number;
  readonly decision_engine_errors?: number;
  readonly decision_engine_execution_rate?: number;
  readonly last_signal_at?: string | null;
  readonly positions_open?: number;
}

export interface ApiEngineMetrics {
  readonly trades_today?: number;
  readonly open_positions?: number;
  readonly pnl_today?: number;
  readonly win_rate_today?: number;
  readonly avg_execution_ms?: number;
  readonly rejected_orders?: number;
  readonly kill_switch_triggers?: number;
  readonly uptime_hours?: number;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

export const engineState = (engine: ApiEngineStatus | undefined): 'paused' | 'halted' | 'running' | 'standby' | 'unknown' => {
  if (!engine) return 'unknown';
  if (engine.kill_switch_active) return 'halted';
  if (String(engine.status) === 'paused') return 'paused';
  if (engine.running) return 'running';
  return 'standby';
};

const STATE_COPY: Record<string, { subtitle: string; consequence: string }> = {
  paused: {
    subtitle: 'paused by an administrator',
    consequence:
      'New orders are refused by the trading_paused gate with 503 "Trading is paused by an administrator." Existing positions are untouched — a pause stops entries, it does not close anything.',
  },
  halted: {
    subtitle: 'kill switch active',
    consequence: 'Every order path is refused before the broker is reached. This is the hard halt.',
  },
  running: {
    subtitle: 'running',
    consequence: 'Orders pass the pause and kill-switch gates and continue to the risk gates.',
  },
  standby: {
    subtitle: 'standby',
    consequence:
      'No engine loop is running, so nothing is generated automatically. The order gates are still live: a manually placed order still passes through every pre-trade check.',
  },
  unknown: { subtitle: 'state not reported', consequence: 'The engine status read returned nothing, so no claim is made about it.' },
};

export function sceneFromOperations(
  data: ApiDashboardData | undefined,
  engine: ApiEngineStatus | undefined,
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  if (!data && !engine) return { nodes: [], edges: [] };
  const state = engineState(engine);
  const nodes: SpatialNode[] = [
    {
      id: 'ops:engine',
      label: `engine · ${state}`,
      kind: state === 'halted' || state === 'paused' ? 'risk' : 'agent',
      position: { x: 0, y: 0, z: 0.25 },
      size: 18,
      metric: engine?.mode ? `${engine.mode} · heartbeat ${engine.heartbeat_ok ? 'ok' : 'stale'}` : undefined,
      measured: Boolean(engine),
    },
  ];

  const modules = Object.entries(data?.module_status ?? {});
  modules.forEach(([name, ready], index) => {
    const angle = (index / Math.max(modules.length, 1)) * Math.PI * 2 - Math.PI / 2;
    nodes.push({
      id: `ops:module:${name}`,
      label: name,
      kind: ready ? 'action' : 'risk',
      position: {
        x: Math.cos(angle) * 2.6,
        y: Math.sin(angle) * 2.6,
        // Ready modules sit on a low shelf; the ones that are not ready stay on the floor and are
        // drawn dashed. Height is never used to imply health it does not have.
        z: ready ? 0.35 : 0,
      },
      size: ready ? 9 : 7,
      metric: ready ? 'ready' : 'not ready',
      measured: ready,
    });
  });

  const risk = data?.risk_status ?? {};
  const utilisation = Number(risk.risk_utilization ?? 0);
  nodes.push({
    id: 'ops:risk',
    label: 'risk utilisation',
    kind: utilisation >= 80 ? 'risk' : 'dept',
    position: { x: 0, y: 2.3, z: Math.min(1, utilisation / 100) * 0.9 },
    size: 9 + Math.min(6, utilisation / 12),
    metric: `${utilisation}%`,
    measured: true,
  });

  const kill = Boolean(risk.kill_switch) || Boolean(engine?.kill_switch_active);
  nodes.push({
    id: 'ops:kill',
    label: 'kill switch',
    kind: kill ? 'risk' : 'dept',
    position: { x: 0, y: -2.4, z: kill ? 0.8 : 0 },
    size: kill ? 12 : 6,
    metric: kill ? 'ACTIVE' : 'armed, not fired',
    measured: true,
  });

  (data?.recent_activity ?? []).slice(0, 3).forEach((event, index) => {
    nodes.push({
      id: `ops:event:${index}`,
      label: event.timestamp ?? 'event',
      kind: 'event',
      position: { x: -3.4, y: 1.6 - index * 0.9, z: 0.05 },
      size: 4.5,
      measured: true,
    });
  });

  return { nodes, edges: [] };
}

export interface OpsControls {
  readonly canControl: boolean;
  readonly whyNot: string | null;
  readonly paused: boolean;
  readonly pause: () => Promise<void>;
  readonly resume: () => Promise<void>;
}

export function drillFromOperations(
  data: ApiDashboardData | undefined,
  engine: ApiEngineStatus | undefined,
  metrics: ApiEngineMetrics | undefined,
  controls: OpsControls,
): DrillNode {
  const state = engineState(engine);
  const copy = STATE_COPY[state]!;
  const modules = Object.entries(data?.module_status ?? {});
  const notReady = modules.filter(([, ready]) => !ready).map(([name]) => name);

  const engineNode: DrillNode = {
    id: 'ops:engine',
    title: 'Engine',
    subtitle: `${state} · ${engine?.mode ?? 'mode not reported'}`,
    kind: 'engine',
    measured: Boolean(engine),
    fields: [
      f('status', 'status', engine?.status ?? null),
      f('running', 'loop running', engine?.running ?? null, { tone: engine?.running ? 'ok' : 'muted' }),
      f('heartbeat', 'heartbeat', engine?.heartbeat_ok ?? null, { tone: engine?.heartbeat_ok === false ? 'bad' : 'ok' }),
      f('mode', 'mode', engine?.mode ?? null),
      f('uptime', 'uptime', engine?.uptime_seconds ? `${(engine.uptime_seconds / 3600).toFixed(2)} h` : null, { mono: true }),
      f('cycles', 'decision cycles', engine?.decision_engine_cycles ?? null, { mono: true }),
      f('executed', 'executed', engine?.decision_engine_executed ?? null, { mono: true }),
      f('blocked', 'blocked', engine?.decision_engine_blocked ?? null, { mono: true }),
      f('errors', 'errors', engine?.decision_engine_errors ?? null, { mono: true, tone: (engine?.decision_engine_errors ?? 0) > 0 ? 'warn' : 'ok' }),
      f('last_signal', 'last signal', engine?.last_signal_at ?? null, { mono: true }),
    ],
    children: [
      {
        id: 'ops:engine:metrics',
        title: 'Today',
        subtitle: 'the counters the engine reports for today',
        kind: 'metrics',
        measured: Boolean(metrics),
        fields: [
          f('trades', 'trades', metrics?.trades_today ?? null, { mono: true }),
          f('open', 'open positions', metrics?.open_positions ?? null, { mono: true }),
          f('pnl', 'P&L', metrics?.pnl_today ?? null, { mono: true }),
          f('win', 'win rate', metrics?.win_rate_today ?? null, { mono: true }),
          f('latency', 'avg execution ms', metrics?.avg_execution_ms ?? null, { mono: true }),
          f('rejected', 'rejected orders', metrics?.rejected_orders ?? null, { mono: true, tone: (metrics?.rejected_orders ?? 0) > 0 ? 'warn' : 'ok' }),
          f('ks', 'kill-switch triggers', metrics?.kill_switch_triggers ?? null, { mono: true }),
        ],
        children: [payloadTree('as recorded', metrics ?? {}, 'ops:engine:metrics/raw')],
      },
      payloadTree('as recorded', engine ?? {}, 'ops:engine/raw'),
    ],
    leafReason: copy.consequence,
    actions: [
      {
        id: 'pause',
        label: 'Pause trading',
        destructive: true,
        disabledReason: controls.canControl ? (controls.paused ? 'Already paused.' : undefined) : (controls.whyNot ?? 'Not permitted for this account.'),
        run: controls.pause,
      },
      {
        id: 'resume',
        label: 'Resume trading',
        disabledReason: controls.canControl ? (controls.paused ? undefined : 'Not paused.') : (controls.whyNot ?? 'Not permitted for this account.'),
        run: controls.resume,
      },
    ],
  };

  const moduleNodes: DrillNode[] = modules.map(([name, ready]) => ({
    id: `ops:module:${name}`,
    title: name,
    subtitle: ready ? 'ready' : 'not ready — reported false by the server',
    kind: 'module',
    measured: ready,
    fields: [
      f('module', 'module', name, { mono: true }),
      f('ready', 'ready', ready, { tone: ready ? 'ok' : 'warn' }),
      f('source', 'source', 'module_status in /api/admin/dashboard-data', { tone: 'muted' }),
    ],
    children: [payloadTree('as recorded', { module: name, ready }, `ops:module:${name}/raw`)],
    leafReason: ready
      ? 'The server reports this module ready. Readiness is a claim about importability and wiring, not about live market connections.'
      : 'The server reports this module NOT ready. Pages that depend on it will say so rather than drawing an empty success.',
  }));

  const risk = data?.risk_status ?? {};
  const riskNode: DrillNode = {
    id: 'ops:risk',
    title: 'Risk',
    subtitle: `${risk.within_limits ? 'within limits' : 'outside limits'} · ${String(risk.risk_utilization ?? 0)}% utilised`,
    kind: 'risk',
    measured: Object.keys(risk).length > 0,
    fields: Object.entries(risk).map(([key, value]) =>
      f(key, key.replace(/_/g, ' '), typeof value === 'boolean' ? value : typeof value === 'number' ? value : value === '' ? null : value, {
        mono: typeof value === 'number',
        tone:
          key === 'trading_halted' || key === 'kill_switch'
            ? value
              ? 'bad'
              : 'ok'
            : key === 'within_limits'
              ? value
                ? 'ok'
                : 'bad'
              : undefined,
      }),
    ),
    children: [payloadTree('as recorded', risk, 'ops:risk/raw')],
    leafReason:
      'trading_halted here is the hard halt. An administrator pause is a different flag and is shown on the Engine record — the two are not merged.',
  };

  const marketNode: DrillNode = {
    id: 'ops:market',
    title: 'Market data',
    subtitle: String(data?.market_data?.data_feed ?? 'feed not reported'),
    kind: 'market',
    measured: Boolean(data?.market_data),
    fields: Object.entries(data?.market_data ?? {}).map(([key, value]) =>
      f(key, key.replace(/_/g, ' '), typeof value === 'number' ? value : String(value), { mono: typeof value === 'number' }),
    ),
    children: [payloadTree('as recorded', data?.market_data ?? {}, 'ops:market/raw')],
  };

  const activityNodes: DrillNode[] = (data?.recent_activity ?? []).slice(0, 12).map((event, index) => ({
    id: `ops:event:${index}`,
    title: event.timestamp ?? `event ${index + 1}`,
    subtitle: (event.message ?? '').slice(0, 90),
    kind: 'event',
    measured: true,
    fields: [
      f('message', 'what happened', event.message ?? null),
      f('timestamp', 'when', event.timestamp ?? null, { mono: true }),
    ],
    children: [payloadTree('as recorded', event, `ops:event:${index}/raw`)],
  }));

  const trading = data?.trading_stats ?? {};

  return {
    id: 'ops',
    title: 'Operations',
    subtitle: `${modules.length} modules · ${notReady.length} not ready · engine ${state}`,
    kind: 'console',
    measured: Boolean(data),
    fields: [
      f('state', 'engine', state, { tone: state === 'running' ? 'ok' : state === 'paused' || state === 'halted' ? 'bad' : 'muted' }),
      f('health', 'system', data?.system_health?.status ?? null),
      f('uptime', 'uptime', data?.system_health?.uptime ?? null, { mono: true }),
      f('modules_ready', 'modules ready', `${modules.length - notReady.length} of ${modules.length}`, { tone: notReady.length ? 'warn' : 'ok' }),
      f('not_ready', 'not ready', notReady.length ? notReady.join(', ') : 'none', { tone: notReady.length ? 'warn' : 'ok' }),
      f('trades', 'trades today', trading.total_trades ?? null, { mono: true }),
      f('open', 'open positions', trading.open_positions ?? null, { mono: true }),
      f('paused', 'paused', controls.paused, { tone: controls.paused ? 'bad' : 'ok' }),
    ],
    children: [engineNode, riskNode, marketNode, ...moduleNodes, ...activityNodes],
    leafReason: data
      ? undefined
      : 'The dashboard read returned nothing. Modules and risk are absent, not healthy.',
  };
}
