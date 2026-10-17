/**
 * deskScene.ts — the desk as records: what the account is, what guards it, and what it decided.
 *
 * Three payloads the platform already serves, in one tree:
 *
 *   GET /api/trading/account      the figures
 *   GET /api/trading/risk-limits  the limits, their enforcement notes, and live usage
 *   GET /api/trading/risk-decisions  the gate runs this account caused
 *
 * The rule that shapes the scene: a height means a measured share of a stated threshold. Where the
 * endpoint gives no usage reading for a limit, the node is drawn flat and dashed and says so — a
 * pillar lifted to look busy would be a number nobody measured, which is the defect this audit
 * keeps finding.
 *
 * Every record ends in "as recorded": the payload, walked field by field. That is not padding — it
 * is the only level at which a reader can check the label against the thing itself.
 */
import { payloadTree, type DrillField, type DrillNode } from './drill';

export { payloadTree };
import type { SpatialEdge, SpatialNode } from './SpatialScene';
import { decisionNode, type ApiDecision } from './ordersScene';

export type { ApiDecision };

export interface ApiAccount {
  readonly account_id?: string;
  readonly balance?: number;
  readonly equity?: number;
  readonly margin_used?: number;
  readonly margin_free?: number;
  readonly daily_pnl?: number;
  readonly daily_pnl_pct?: number;
  readonly unrealized_pnl?: number;
  readonly open_trades?: number;
  readonly open_risk_pct?: number;
  readonly max_drawdown?: number | null;
  readonly cvar_95?: number | null;
  readonly kill_switch?: boolean;
  readonly isolated?: boolean;
  readonly currency?: string;
}

export interface ApiLimit {
  readonly key: string;
  readonly label: string;
  readonly value: number;
  readonly unit: string;
  readonly source?: string;
  readonly measured?: boolean;
  readonly note?: string;
}

export interface ApiRiskUsed {
  readonly halted?: boolean;
  readonly halt_reason?: string | null;
  readonly equity?: number;
  readonly positions_known?: boolean;
  readonly open_positions?: number;
  readonly gross_notional?: number;
  readonly measured_gross_notional?: number;
  readonly positions_measured?: number;
  readonly positions_unmeasured?: number;
  readonly largest_position_pct?: number;
  readonly margin_used?: number;
  readonly margin_rate?: number;
  readonly margin_basis?: string;
  readonly open_risk_pct?: number;
  readonly open_risk_basis?: string;
}

export interface ApiLimits {
  readonly limits?: readonly ApiLimit[];
  readonly used?: ApiRiskUsed;
  readonly checks?: readonly string[];
  readonly measured_at?: string;
  readonly account?: { readonly isolated?: boolean; readonly source?: string };
  readonly diagnostics?: Record<string, unknown>;
}

/** The two decimal places a money value needs, or `null` when the source did not answer. */
const money = (v: number | null | undefined, digits = 2): number | null =>
  v === null || v === undefined || !Number.isFinite(v) ? null : Number(v.toFixed(digits));

const pct = (v: number | null | undefined): number | null =>
  v === null || v === undefined || !Number.isFinite(v) ? null : Number(v.toFixed(2));

/**
 * Which live reading pairs with which limit, and on what basis. Only exact pairs are listed: a
 * limit with a similar-sounding number is not the same measurement, and pairing two different
 * bases would produce a share that looks precise and means nothing.
 */
export type UsageReading = {
  readonly used: number | null;
  readonly cap: number;
  readonly basis: string;
  readonly measured: boolean;
  readonly reason: string | null;
};

export function usageFor(limit: ApiLimit, account: ApiAccount | undefined, used: ApiRiskUsed | undefined): UsageReading | null {
  const cap = Number(limit.value);
  const reading = (value: number | null | undefined, basis: string): UsageReading => {
    const numeric = value === null || value === undefined || !Number.isFinite(value) ? null : Number(value);
    return {
      used: numeric,
      cap,
      basis,
      measured: numeric !== null,
      reason: numeric === null ? `No usage reading for ${limit.key} was returned with this snapshot.` : null,
    };
  };

  switch (limit.key) {
    case 'max_position_size_pct':
      return reading(used?.largest_position_pct, 'largest single position as a share of equity — the same basis the position_size gate reads');
    case 'max_open_positions':
      return reading(used?.open_positions, 'open positions counted from the same snapshot as the limit');
    case 'max_daily_loss_pct': {
      // The cap is a loss; a profit is zero usage, never a negative one.
      const daily = account?.daily_pnl_pct;
      const value = typeof daily === 'number' && Number.isFinite(daily) ? Math.max(0, -daily) : null;
      return reading(value, "today's loss as a share of balance — a profitable day reads as zero usage, not negative");
    }
    case 'max_drawdown_pct':
      return reading(account?.max_drawdown, 'peak-to-trough drawdown from the account snapshot');
    default:
      return null;
  }
}

const field = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const figureNode = (opts: {
  id: string;
  title: string;
  subtitle: string;
  fields: readonly DrillField[];
  recorded: unknown;
  leafReason?: string;
}): DrillNode => ({
  id: opts.id,
  title: opts.title,
  subtitle: opts.subtitle,
  kind: 'figure',
  measured: true,
  fields: opts.fields,
  children: [{ ...payloadTree('as recorded', opts.recorded, `${opts.id}/raw`), id: `${opts.id}/raw` }],
  leafReason: opts.leafReason,
});

export function sceneFromDesk(
  account: ApiAccount | undefined,
  limits: ApiLimits | undefined,
  decisions: readonly ApiDecision[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const nodes: SpatialNode[] = [];
  const used = limits?.used;
  const equity = account?.equity ?? used?.equity ?? null;

  if (equity !== null) {
    nodes.push({
      id: 'desk:equity',
      label: 'equity',
      kind: 'agent',
      position: { x: 0, y: 0, z: 0.1 },
      size: 17,
      metric: `$${Math.round(equity).toLocaleString()}`,
      measured: true,
    });
  }
  if (account && typeof account.margin_used === 'number' && equity) {
    nodes.push({
      id: 'desk:margin',
      label: 'margin used',
      kind: 'action',
      position: { x: 1.6, y: 0.9, z: (account.margin_used / equity) * 0.6 },
      size: 7 + Math.min(6, (account.margin_used / equity) * 60),
      metric: `$${account.margin_used.toFixed(2)}`,
      measured: true,
    });
  }
  if (account && typeof account.daily_pnl === 'number') {
    const daily = account.daily_pnl;
    nodes.push({
      id: 'desk:daily',
      label: 'daily P&L',
      kind: daily < 0 ? 'risk' : 'action',
      position: { x: -1.7, y: 0.8, z: 0.15 },
      size: 8,
      metric: `${daily >= 0 ? '+' : '−'}$${Math.abs(daily).toFixed(2)}`,
      measured: true,
    });
  }

  // The limits on a ring. Height is the used share of the cap where an exact reading exists;
  // unpaired limits sit flat and dashed.
  const ring = limits?.limits ?? [];
  ring.forEach((limit, index) => {
    const angle = (index / Math.max(ring.length, 1)) * Math.PI * 2 - Math.PI / 2;
    const usage = usageFor(limit, account, used);
    const share = usage && usage.used !== null && usage.cap > 0 ? Math.min(2, usage.used / usage.cap) : 0;
    nodes.push({
      id: `desk:limit:${limit.key}`,
      label: limit.label,
      kind: usage && usage.measured && share >= 1 ? 'risk' : 'dept',
      position: { x: Math.cos(angle) * 2.7, y: Math.sin(angle) * 2.7, z: share * 0.55 },
      size: 8 + Math.min(6, (share || 0) * 5),
      metric: usage && usage.used !== null ? `${pct(usage.used)} / ${limit.value}${limit.unit.startsWith('%') ? '%' : ''}` : `${limit.value}${limit.unit.startsWith('%') ? '%' : ''} · no usage`,
      measured: Boolean(usage?.measured),
    });
  });

  decisions.slice(0, 4).forEach((decision, index) => {
    const refused = String(decision.outcome) === 'refused';
    const angle = (index / Math.max(Math.min(decisions.length, 4), 1)) * Math.PI * 2;
    nodes.push({
      id: `decision:${decision.decision_id}`,
      label: refused ? 'refused' : 'permit',
      kind: refused ? 'risk' : 'action',
      position: { x: Math.cos(angle) * 4.1, y: Math.sin(angle) * 4.1, z: 0.05 },
      size: 5.5,
      metric: `${decision.gates?.length ?? 0} gates`,
      measured: true,
    });
  });

  // No edges. Nothing in these three payloads states a relation between a figure and a limit
  // beyond the pairing table — and that pairing is shown in the tree with its basis, not drawn
  // as a line that would imply the platform asserted it.
  return { nodes, edges: [] };
}

export function drillFromDesk(
  account: ApiAccount | undefined,
  limits: ApiLimits | undefined,
  decisions: readonly ApiDecision[],
  measuredAt?: string,
): DrillNode {
  const used = limits?.used;
  const equity = account?.equity ?? used?.equity ?? null;
  const currency = account?.currency ?? 'USD';

  const limitNodes: DrillNode[] = (limits?.limits ?? []).map((limit) => {
    const usage = usageFor(limit, account, used);
    const share = usage && usage.used !== null && usage.cap > 0 ? (usage.used / usage.cap) * 100 : null;
    const verdict: DrillField['tone'] = share === null ? 'muted' : share >= 100 ? 'bad' : share >= 80 ? 'warn' : 'ok';

    const usageNode: DrillNode | null = usage
      ? {
          id: `desk:limit:${limit.key}/usage`,
          title: 'Usage',
          subtitle: usage.measured ? `${pct(usage.used)} of ${limit.value} ${limit.unit}` : 'no reading returned',
          kind: 'usage',
          measured: usage.measured,
          fields: [
            field('used', 'used', usage.used, { mono: true, tone: verdict }),
            field('cap', 'cap', limit.value, { mono: true }),
            field('share', 'share of cap', share === null ? null : `${share.toFixed(1)}%`, { tone: verdict }),
            field('basis', 'basis', usage.basis, { tone: 'muted' }),
          ],
          leafReason:
            usage.reason ??
            (share !== null && share >= 100
              ? 'The cap is reached. The gate named below refuses new entries here; this page only reports it.'
              : 'The gate named below refuses only when the cap is reached; the share above is this snapshot’s reading.'),
        }
      : null;

    return {
      id: `desk:limit:${limit.key}`,
      title: limit.label,
      subtitle: `${limit.value} ${limit.unit} · ${limit.measured === false ? 'declared, not measured' : 'measured'}`,
      kind: 'limit',
      measured: limit.measured !== false,
      fields: [
        field('value', 'value', limit.value, { mono: true }),
        field('unit', 'unit', limit.unit),
        field('source', 'read from', limit.source ?? null, { tone: 'muted' }),
        field('note', 'what enforces it', limit.note?.trim() || null, { mono: false }),
      ],
      children: [usageNode, { ...payloadTree('as recorded', limit, `desk:limit:${limit.key}/raw`) }].filter(Boolean) as DrillNode[],
    };
  });

  const figures: DrillNode[] = [
    figureNode({
      id: 'desk:equity',
      title: 'Equity',
      subtitle: equity === null ? 'not reported' : `${currency} ${money(equity)?.toLocaleString()}`,
      fields: [
        field('balance', 'balance', money(account?.balance), { mono: true }),
        field('unrealised', 'unrealised', money(account?.unrealized_pnl), { mono: true, tone: (account?.unrealized_pnl ?? 0) < 0 ? 'bad' : 'ok' }),
        field('equity', 'equity', money(equity), { mono: true }),
        field('derivation', 'derivation', 'balance + unrealised — as the account endpoint reports it; this page does not recompute it', { tone: 'muted' }),
      ],
      recorded: account ?? {},
    }),
    figureNode({
      id: 'desk:margin',
      title: 'Margin',
      subtitle: `${money(account?.margin_used ?? used?.margin_used) ?? '—'} used · ${money(account?.margin_free) ?? '—'} free`,
      fields: [
        field('used', 'used', money(account?.margin_used ?? used?.margin_used), { mono: true }),
        field('free', 'free', money(account?.margin_free), { mono: true }),
        field('rate', 'rate', used?.margin_rate ?? null, { mono: true }),
        field('basis', 'basis', used?.margin_basis ?? null, { tone: 'muted' }),
      ],
      recorded: { margin_used: account?.margin_used, margin_free: account?.margin_free, ...(used ?? {}) },
    }),
    figureNode({
      id: 'desk:daily',
      title: 'Daily P&L',
      subtitle: `${money(account?.daily_pnl) ?? '—'} · ${pct(account?.daily_pnl_pct) ?? '—'}%`,
      fields: [
        field('pnl', 'today', money(account?.daily_pnl), { mono: true, tone: (account?.daily_pnl ?? 0) < 0 ? 'bad' : 'ok' }),
        field('pct', 'today %', pct(account?.daily_pnl_pct), { mono: true }),
        field('limit', 'daily loss cap', (limits?.limits ?? []).find((l) => l.key === 'max_daily_loss_pct')?.value ?? null, { mono: true }),
        field('drawdown', 'peak drawdown', pct(account?.max_drawdown), { mono: true, tone: 'muted', source: account?.max_drawdown === null ? 'the account has no drawdown reading yet' : undefined }),
      ],
      recorded: account ?? {},
    }),
  ];

  const decisionNodes = decisions.slice(0, 6).map((decision) => decisionNode(decision, null));

  return {
    id: 'desk',
    title: 'The desk',
    subtitle: `${limits?.limits?.length ?? 0} limits · ${decisions.length} decisions · ${measuredAt ? `read ${measuredAt.slice(11, 19)}Z` : 'read time not reported'}`,
    kind: 'desk',
    measured: true,
    fields: [
      field('equity', 'equity', money(equity), { mono: true }),
      field('halted', 'halted', used?.halted ?? null, { tone: used?.halted ? 'bad' : 'ok' }),
      field('open_positions', 'open positions', used?.open_positions ?? account?.open_trades ?? null, { mono: true }),
      field('gross', 'gross notional', money(used?.gross_notional), { mono: true }),
      field('positions_known', 'position state known', used?.positions_known ?? null, { tone: used?.positions_known === false ? 'warn' : 'ok' }),
      field('checks', 'gates enforcing these limits', limits?.checks?.length ?? null, { mono: true }),
      field('account', 'account basis', limits?.account?.source ?? (account?.isolated ? 'isolated paper account' : null), { tone: 'muted' }),
    ],
    children: [...figures, ...limitNodes, ...decisionNodes],
    leafReason: limits ? undefined : 'The risk-limit read returned nothing, so the limits are absent rather than passing.',
  };
}

/**
 * The largest position the *stated* limits would allow at this equity, and whether a given
 * notional fits. A calculation from the server's own numbers — not a gate decision, and it says so:
 * the gates also read market state that this page does not.
 */
export function headroom(
  account: ApiAccount | undefined,
  limits: ApiLimits | undefined,
  notional: number,
): { capacity: number | null; slotsLeft: number | null; fits: boolean | null; arithmetic: string } {
  const equity = account?.equity ?? limits?.used?.equity ?? null;
  const sizeLimit = (limits?.limits ?? []).find((l) => l.key === 'max_position_size_pct')?.value ?? null;
  const openLimit = (limits?.limits ?? []).find((l) => l.key === 'max_open_positions')?.value ?? null;
  const open = limits?.used?.open_positions ?? account?.open_trades ?? null;

  const capacity = equity !== null && sizeLimit !== null ? (equity * sizeLimit) / 100 : null;
  const slotsLeft = openLimit !== null && open !== null ? Math.max(0, openLimit - open) : null;
  const fits = capacity === null || slotsLeft === null ? null : notional <= capacity && slotsLeft > 0;

  const arithmetic =
    capacity === null
      ? 'equity or the size cap is not being reported, so no capacity can be computed'
      : `${money(equity)?.toLocaleString()} equity × ${sizeLimit}% = ${money(capacity)?.toLocaleString()} maximum notional · ${slotsLeft ?? '—'} of ${
          openLimit ?? '—'
        } position slots free`;

  return { capacity: money(capacity), slotsLeft, fits, arithmetic };
}
