/**
 * controlRoomScene.ts — the platform's control room, stated rather than operated.
 *
 * `/master-control` is the superadmin's landing page and is now also served at `/superadmin`. Its
 * sections can halt the engine and move money; this board does neither. It answers the one question
 * an operator needs before touching anything: **is this platform armed, and if not, which check
 * refuses it?**
 *
 *   /api/superadmin/engine/status   standby|running, mode, heartbeat, open positions
 *   /api/kill-switch/status         the latch and the files it would write
 *   /api/status/live-trading/gate   allowed + nine named checks, each with its own message
 *   /api/superadmin/users           who exists
 *   /api/superadmin/alerting/fired  whether alerting has fired, and whether that is measured
 *   /api/superadmin/brokers/health  the connections the router believes in
 *   /api/superadmin/feature-flags   the flags in force
 *
 * The gate is the centre of the scene because it is the only object that answers "may this trade
 * live?", and it answers **no** with the paper clock, model eligibility, OOS accuracy, model
 * evidence and the feature flag named individually. No edge is drawn: the payload records no
 * delegation between these endpoints, and the gate's own `checks` object is containment rather than
 * a relationship the server asserted between two services.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiEngineStatus {
  readonly status?: string | null;
  readonly mode?: string | null;
  readonly running?: boolean | null;
  readonly kill_switch_active?: boolean | null;
  readonly uptime_seconds?: number | null;
  readonly heartbeat_ok?: boolean | null;
  readonly positions_open?: number | null;
  readonly last_signal_at?: string | null;
  readonly decision_engine_cycles?: number | null;
  readonly decision_engine_executed?: number | null;
  readonly decision_engine_blocked?: number | null;
}

export interface ApiKillSwitch {
  readonly active?: boolean | null;
  readonly reason?: string | null;
  readonly activated_at?: string | null;
  readonly flag_file?: string | null;
  readonly flag_file_exists?: boolean | null;
  readonly state_file?: string | null;
  readonly state_file_exists?: boolean | null;
  readonly deactivation_token_configured?: boolean | null;
  readonly latch_broadcast_ok?: boolean | null;
}

export interface ApiGateCheck {
  readonly passed?: boolean | null;
  readonly message?: string | null;
}

export interface ApiLiveTradingGate {
  readonly allowed?: boolean | null;
  readonly reason?: string | null;
  readonly checked_at?: string | null;
  readonly checks?: Record<string, ApiGateCheck> | null;
}

export interface ApiAdminUser {
  readonly user_id?: string | null;
  readonly username?: string | null;
  readonly email?: string | null;
  readonly role?: string | null;
  readonly plan?: string | null;
  readonly status?: string | null;
  readonly total_trades?: number | null;
  readonly created_at?: string | null;
}

export interface ApiUsersPage {
  readonly users?: readonly ApiAdminUser[] | null;
  readonly total?: number | null;
}

export interface ApiAlertingFired {
  readonly fired?: readonly unknown[] | null;
  readonly history?: readonly unknown[] | null;
  readonly total?: number | null;
  readonly availability?: string | null;
  readonly measurement_status?: string | null;
  readonly unavailable_reason?: string | null;
}

export interface ApiBrokerHealth {
  readonly brokers?: readonly {
    readonly broker_id?: string | null;
    readonly name?: string | null;
    readonly type?: string | null;
    readonly status?: string | null;
    readonly latency_ms?: number | null;
    readonly fill_rate_pct?: number | null;
    readonly orders_today?: number | null;
    readonly uptime_pct?: number | null;
  }[] | null;
  readonly total?: number | null;
}

export interface ApiFeatureFlags {
  readonly flags?: readonly { readonly id?: string | null; readonly name?: string | null; readonly enabled?: boolean | null }[] | null;
}

export interface ControlRoomActions {
  readonly refresh: () => Promise<void>;
  /** Open a master-control section **on this page** — sets `?section=`, never a route change. */
  readonly openSection: (section: string) => void;
}

export interface ControlRoomSources {
  readonly engine?: ApiEngineStatus | null;
  readonly killSwitch?: ApiKillSwitch | null;
  readonly gate?: ApiLiveTradingGate | null;
  readonly users?: ApiUsersPage | null;
  readonly alerts?: ApiAlertingFired | null;
  readonly brokers?: ApiBrokerHealth | null;
  readonly flags?: ApiFeatureFlags | null;
}

const asValue = (v: unknown): string | number | boolean | null =>
  typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' ? v : null;

const fmtUptime = (seconds: number | null | undefined): string => {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return '—';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
};

const checks = (gate: ApiLiveTradingGate | null | undefined): [string, ApiGateCheck][] =>
  gate?.checks && typeof gate.checks === 'object' ? Object.entries(gate.checks) : [];

const failing = (gate: ApiLiveTradingGate | null | undefined): [string, ApiGateCheck][] =>
  checks(gate).filter(([, c]) => c?.passed === false);

/** The scene: the gate at the centre, six records around it, the flags as the outer ring. */
export function sceneFromControlRoom(src: ControlRoomSources): { nodes: SpatialNode[]; edges: SpatialEdge[] } {
  const gateFails = failing(src.gate).length;
  const nodes: SpatialNode[] = [
    {
      id: 'control:gate',
      label: 'Live gate',
      kind: src.gate?.allowed ? 'agent' : 'risk',
      position: { x: 0, y: 0, z: 0 },
      size: 26,
      metric: src.gate ? (src.gate.allowed ? 'allowed' : `refused · ${gateFails} of ${checks(src.gate).length} fail`) : 'no answer',
      measured: Boolean(src.gate),
    },
  ];

  const ring = (id: string, angle: number, label: string, metric: string, size: number, measured: boolean, risk = false) => {
    nodes.push({
      id,
      label,
      kind: risk ? 'risk' : measured ? 'agent' : 'dept',
      position: { x: Math.cos(angle) * 1.85, y: Math.sin(angle) * 1.25, z: 0.18 * Math.sin(angle * 2) },
      size,
      metric,
      measured,
    });
  };

  const users = src.users?.total ?? src.users?.users?.length ?? 0;
  const brokerRows = src.brokers?.brokers ?? [];
  const brokerUp = brokerRows.filter((b) => b?.status === 'connected').length;

  ring('control:engine', Math.PI * 0.86, 'Engine', `${src.engine?.status ?? '—'} · ${src.engine?.mode ?? '—'}`, 14, Boolean(src.engine), src.engine?.status === 'degraded');
  ring('control:kill', Math.PI * 0.5, 'Kill switch', src.killSwitch?.active ? 'ACTIVE' : 'clear', 13, Boolean(src.killSwitch), src.killSwitch?.active === true);
  ring('control:users', Math.PI * 0.14, 'Accounts', `${users}`, 13, Boolean(src.users));
  ring('control:alerts', Math.PI * -0.22, 'Alerts', `${src.alerts?.total ?? 0} fired`, 12, Boolean(src.alerts), (src.alerts?.total ?? 0) > 0);
  ring('control:brokers', Math.PI * -0.58, 'Brokers', `${brokerUp}/${brokerRows.length} connected`, 12, Boolean(src.brokers));
  ring('control:flags', Math.PI * -0.94, 'Flags', `${src.flags?.flags?.length ?? 0}`, 11, Boolean(src.flags));

  return { nodes, edges: [] };
}

function record(args: {
  id: string;
  title: string;
  subtitle: string;
  kind?: string;
  fields: DrillField[];
  payload: unknown;
  section: string;
  sectionLabel: string;
  actions: ControlRoomActions;
  why?: string;
  measured: boolean;
}): DrillNode {
  return {
    id: args.id,
    title: args.title,
    subtitle: args.subtitle,
    kind: args.kind === 'risk' ? 'risk' : 'record',
    measured: args.measured,
    fields: args.why
      ? [...args.fields, { key: 'note', label: 'note', value: args.why, tone: 'muted' as const }]
      : args.fields,
    actions: [
      {
        id: `${args.id}/open`,
        label: `Open ${args.sectionLabel} — on this page`,
        run: () => args.actions.openSection(args.section),
      },
    ],
    children: [payloadTree('as recorded', args.payload ?? { value: null }, `${args.id}/raw`)],
    leafReason: args.why,
  };
}

/** Root → record → payload → check → message. Six levels at the gate, none of them invented. */
export function drillFromControlRoom(src: ControlRoomSources, actions: ControlRoomActions, readAt?: number | null): DrillNode {
  const gateChecks = checks(src.gate);
  const gateFails = failing(src.gate);
  const users = src.users?.total ?? src.users?.users?.length ?? 0;
  const brokerRows = src.brokers?.brokers ?? [];

  return {
    id: 'control',
    title: 'Master control',
    subtitle: `gate ${src.gate?.allowed ? 'allowed' : 'refused'} · engine ${src.engine?.status ?? '—'} · ${gateFails.length} failing checks`,
    kind: 'root',
    measured: true,
    fields: [
      { key: 'mode', label: 'mode', value: asValue(src.engine?.mode), mono: true },
      { key: 'engine', label: 'engine', value: asValue(src.engine?.status), tone: src.engine?.status === 'running' ? 'ok' : 'warn' },
      { key: 'gate', label: 'live-trading gate', value: asValue(src.gate?.allowed), tone: src.gate?.allowed ? 'ok' : 'bad' },
      { key: 'checks', label: 'checks failing', value: `${gateFails.length} of ${gateChecks.length}` },
      { key: 'kill', label: 'kill switch', value: src.killSwitch?.active === true, tone: src.killSwitch?.active ? 'bad' : 'ok' },
      { key: 'users', label: 'accounts', value: users },
      { key: 'alerts', label: 'alerts fired', value: src.alerts?.total ?? 0 },
      { key: 'brokers', label: 'brokers connected', value: `${brokerRows.filter((b) => b?.status === 'connected').length} of ${brokerRows.length}` },
      { key: 'flags', label: 'feature flags', value: src.flags?.flags?.length ?? 0 },
      { key: 'relations', label: 'relations drawn', value: 0, tone: 'muted' },
      { key: 'read_at', label: 'read at', value: readAt ? new Date(readAt).toISOString() : null, mono: true },
    ],
    actions: [{ id: 'control/refresh', label: 'Re-read the control plane', run: () => actions.refresh() }],
    children: [
      record({
        id: 'control:gate',
        title: 'Live-trading gate',
        subtitle: src.gate ? (src.gate.allowed ? 'allowed' : `refused · ${gateFails.length} of ${gateChecks.length} checks fail`) : 'the gate did not answer',
        kind: src.gate?.allowed ? 'record' : 'risk',
        measured: Boolean(src.gate),
        fields: [
          { key: 'allowed', label: 'allowed', value: asValue(src.gate?.allowed), tone: src.gate?.allowed ? 'ok' : 'bad' },
          { key: 'reason', label: 'reason', value: asValue(src.gate?.reason), tone: 'warn' },
          { key: 'checked_at', label: 'checked at', value: asValue(src.gate?.checked_at), mono: true },
          { key: 'failing', label: 'failing checks', value: gateFails.length },
          { key: 'passing', label: 'passing checks', value: gateChecks.length - gateFails.length },
          { key: 'endpoint', label: 'endpoint', value: '/api/status/live-trading/gate', mono: true, source: '/api/status/live-trading/gate' },
        ],
        payload: src.gate ?? null,
        section: 'trading-engine',
        sectionLabel: 'Trading Engine',
        actions,
        why: src.gate?.allowed
          ? 'The gate allows live trading. This board states it; it does not enable or disable anything.'
          : 'The gate refuses live trading and names each failing check. This board is read-only.',
      }),
      record({
        id: 'control:engine',
        title: 'Engine',
        subtitle: `${src.engine?.status ?? '—'} · ${src.engine?.mode ?? '—'} · up ${fmtUptime(src.engine?.uptime_seconds)}`,
        kind: 'record',
        measured: Boolean(src.engine),
        fields: [
          { key: 'status', label: 'status', value: asValue(src.engine?.status) },
          { key: 'running', label: 'running', value: asValue(src.engine?.running), tone: src.engine?.running ? 'ok' : 'muted' },
          { key: 'mode', label: 'mode', value: asValue(src.engine?.mode), mono: true },
          { key: 'uptime', label: 'uptime', value: fmtUptime(src.engine?.uptime_seconds), mono: true },
          { key: 'heartbeat', label: 'heartbeat', value: asValue(src.engine?.heartbeat_ok), tone: src.engine?.heartbeat_ok ? 'ok' : 'bad' },
          { key: 'positions', label: 'open positions', value: asValue(src.engine?.positions_open) },
          { key: 'cycles', label: 'decision cycles', value: asValue(src.engine?.decision_engine_cycles) },
          { key: 'endpoint', label: 'endpoint', value: '/api/superadmin/engine/status', mono: true, source: '/api/superadmin/engine/status' },
        ],
        payload: src.engine ?? null,
        section: 'trading-engine',
        sectionLabel: 'Trading Engine',
        actions,
      }),
      record({
        id: 'control:kill',
        title: 'Kill switch',
        subtitle: src.killSwitch?.active ? `ACTIVE — ${src.killSwitch?.reason ?? 'no reason recorded'}` : 'clear',
        kind: src.killSwitch?.active ? 'risk' : 'record',
        measured: Boolean(src.killSwitch),
        fields: [
          { key: 'active', label: 'active', value: asValue(src.killSwitch?.active), tone: src.killSwitch?.active ? 'bad' : 'ok' },
          { key: 'reason', label: 'reason', value: src.killSwitch?.reason || null },
          { key: 'activated_at', label: 'activated at', value: asValue(src.killSwitch?.activated_at), mono: true },
          { key: 'flag_file', label: 'flag file', value: asValue(src.killSwitch?.flag_file), mono: true },
          { key: 'flag_exists', label: 'flag exists', value: asValue(src.killSwitch?.flag_file_exists) },
          { key: 'token', label: 'deactivation token', value: asValue(src.killSwitch?.deactivation_token_configured), tone: src.killSwitch?.deactivation_token_configured ? 'ok' : 'warn' },
          { key: 'endpoint', label: 'endpoint', value: '/api/kill-switch/status', mono: true, source: '/api/kill-switch/status' },
        ],
        payload: src.killSwitch ?? null,
        section: 'nuclear-controls',
        sectionLabel: 'Nuclear controls',
        actions,
        why: 'Read-only: arming or releasing the latch is done from Nuclear controls, never from a board click.',
      }),
      record({
        id: 'control:users',
        title: 'Accounts',
        subtitle: `${users} account${users === 1 ? '' : 's'}`,
        kind: 'record',
        measured: Boolean(src.users),
        fields: [
          { key: 'total', label: 'accounts', value: users },
          { key: 'first', label: 'first account', value: src.users?.users?.[0]?.username ?? null, mono: true },
          { key: 'roles', label: 'first role', value: src.users?.users?.[0]?.role ?? null },
          { key: 'endpoint', label: 'endpoint', value: '/api/superadmin/users', mono: true, source: '/api/superadmin/users' },
        ],
        payload: src.users ?? null,
        section: 'users',
        sectionLabel: 'Users',
        actions,
      }),
      record({
        id: 'control:alerts',
        title: 'Alerting',
        subtitle: `${src.alerts?.total ?? 0} fired · ${src.alerts?.availability ?? 'no availability field'}`,
        kind: 'record',
        measured: src.alerts?.measurement_status === 'measured' || src.alerts?.availability === 'measured',
        fields: [
          { key: 'fired', label: 'fired', value: src.alerts?.total ?? 0 },
          { key: 'history', label: 'history rows', value: src.alerts?.history?.length ?? 0 },
          { key: 'availability', label: 'availability', value: asValue(src.alerts?.availability) },
          { key: 'unavailable', label: 'unavailable reason', value: src.alerts?.unavailable_reason || null },
          { key: 'endpoint', label: 'endpoint', value: '/api/superadmin/alerting/fired', mono: true, source: '/api/superadmin/alerting/fired' },
        ],
        payload: src.alerts ?? null,
        section: 'alerting',
        sectionLabel: 'Alerting',
        actions,
        why: src.alerts?.measurement_status === 'measured'
          ? 'Zero fired is a measured zero: the endpoint reports availability "measured".'
          : 'Zero fired here is not a measured zero — the endpoint reports its availability as unknown.',
      }),
      record({
        id: 'control:brokers',
        title: 'Brokers',
        subtitle: `${brokerRows.filter((b) => b?.status === 'connected').length} of ${brokerRows.length} connected`,
        kind: 'record',
        measured: Boolean(src.brokers),
        fields: [
          { key: 'total', label: 'brokers', value: brokerRows.length },
          { key: 'connected', label: 'connected', value: brokerRows.filter((b) => b?.status === 'connected').length },
          { key: 'first', label: 'first broker', value: brokerRows[0]?.name ?? brokerRows[0]?.broker_id ?? null, mono: true },
          { key: 'type', label: 'first type', value: brokerRows[0]?.type ?? null },
          { key: 'fill_rate', label: 'first fill rate %', value: brokerRows[0]?.fill_rate_pct ?? null },
          { key: 'endpoint', label: 'endpoint', value: '/api/superadmin/brokers/health', mono: true, source: '/api/superadmin/brokers/health' },
        ],
        payload: src.brokers ?? null,
        section: 'broker-management',
        sectionLabel: 'Brokers',
        actions,
      }),
      record({
        id: 'control:flags',
        title: 'Feature flags',
        subtitle: `${src.flags?.flags?.length ?? 0} in force`,
        kind: 'record',
        measured: Boolean(src.flags),
        fields: [
          { key: 'count', label: 'flags', value: src.flags?.flags?.length ?? 0 },
          { key: 'names', label: 'names', value: (src.flags?.flags ?? []).map((f) => f?.name ?? f?.id ?? '').filter(Boolean).join(', ') || 'none', mono: true },
          { key: 'endpoint', label: 'endpoint', value: '/api/superadmin/feature-flags', mono: true, source: '/api/superadmin/feature-flags' },
        ],
        payload: src.flags ?? null,
        section: 'feature-flags',
        sectionLabel: 'Feature Flags',
        actions,
        why: (src.flags?.flags?.length ?? 0) > 0
          ? undefined
          : 'No feature flag is in force. FEATURE_LIVE_TRADING is therefore not set, which is one of the gate refusals below.',
      }),
    ],
  };
}
