/**
 * positionsScene.ts — open positions as a scene and as a drill tree.
 *
 * The same two projections as the registry adapter, over the trading payload the platform already
 * serves (`GET /api/trading/positions`). Every figure is the broker's own: size and height are the
 * position's unrealised P&L as a share of its own entry notional, radius is the notional, and a
 * position whose protective order was never attached is marked rather than coloured pretty.
 *
 * Depth: positions → position → its levels → risk detail. The last level answers "what would stop
 * this" with the stop and target the broker holds, or says plainly that neither is set — which is
 * the question a trader actually asks when they open a position in a workspace.
 */
import type { DrillField, DrillNode } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiPosition {
  readonly id?: string;
  readonly symbol: string;
  readonly side: string;
  readonly quantity?: number;
  readonly size?: number;
  readonly entry_price: number;
  readonly current_price: number;
  readonly unrealized_pnl?: number;
  readonly unrealized_pnl_pct?: number;
  readonly opened_at?: string;
  readonly stop_loss?: number | null;
  readonly take_profit?: number | null;
}

const money = (v: number | null | undefined, digits = 2): number | null =>
  v === null || v === undefined || !Number.isFinite(v) ? null : Number(v.toFixed(digits));

const signed = (v: number | null): string | null => (v === null ? null : `${v >= 0 ? '+' : ''}${v.toFixed(2)}`);

export function positionsKey(p: ApiPosition, index: number): string {
  return `position:${p.id || `${p.symbol}-${index}`}`;
}

export function sceneFromPositions(positions: readonly ApiPosition[]): {
  nodes: readonly SpatialNode[];
  edges: readonly SpatialEdge[];
} {
  if (!positions.length) return { nodes: [], edges: [] };

  const notionals = positions.map((p) => Math.abs((p.quantity ?? p.size ?? 0) * p.entry_price));
  const maxNotional = Math.max(...notionals, 1);
  const pcts = positions.map((p) => p.unrealized_pnl_pct ?? 0);
  const maxPct = Math.max(...pcts.map(Math.abs), 0.01);

  const nodes: SpatialNode[] = positions.map((p, i) => {
    const notional = Math.abs((p.quantity ?? p.size ?? 0) * p.entry_price);
    const pct = p.unrealized_pnl_pct ?? 0;
    const golden = Math.PI * (3 - Math.sqrt(5));
    const angle = i * golden;
    const r = positions.length === 1 ? 0 : 0.34;
    return {
      id: positionsKey(p, i),
      label: p.symbol,
      kind: pct >= 0 ? 'action' : 'risk',
      position: {
        x: Math.cos(angle) * r,
        y: Math.sin(angle) * r,
        // Height is the P&L as a share of its own peak swing across the book — a measurement,
        // not a decorative lift. Flat P&L sits on the floor.
        z: (pct / maxPct) * 0.42,
      },
      size: 8 + Math.sqrt(notional / maxNotional) * 12,
      // An unknown P&L is no annotation at all — never the string "null" and never +0.00.
      metric: signed(money(p.unrealized_pnl ?? null)) ?? undefined,
      measured: p.current_price > 0,
    };
  });

  // No edges: positions do not relate to one another in any verified way. A link drawn to fill the
  // space would be a relationship the platform never asserted.
  return { nodes, edges: [] };
}

export function drillFromPositions(positions: readonly ApiPosition[]): DrillNode {
  const totalPnl = positions.reduce((n, p) => n + (p.unrealized_pnl ?? 0), 0);
  const unprotected = positions.filter((p) => !p.stop_loss).length;

  const positionNodes: DrillNode[] = positions.map((p, i) => {
    const qty = p.quantity ?? p.size ?? 0;
    const notional = Math.abs(qty * p.entry_price);
    const pnl = money(p.unrealized_pnl ?? null);
    const pct = money(p.unrealized_pnl_pct ?? null);

    const protection: DrillNode = {
      id: `${positionsKey(p, i)}:protection`,
      title: 'Protective orders',
      subtitle: p.stop_loss || p.take_profit ? 'held by the broker' : 'neither is set',
      kind: 'risk',
      measured: Boolean(p.stop_loss || p.take_profit),
      fields: [
        { key: 'stop_loss', label: 'stop loss', value: money(p.stop_loss ?? null, 4), mono: true, tone: p.stop_loss ? 'ok' : 'warn' },
        { key: 'take_profit', label: 'take profit', value: money(p.take_profit ?? null, 4), mono: true, tone: p.take_profit ? 'ok' : 'warn' },
        { key: 'distance_stop', label: 'distance to stop', value: p.stop_loss ? `${(((p.current_price - p.stop_loss) / p.current_price) * 100).toFixed(2)}%` : null },
      ],
      leafReason: p.stop_loss || p.take_profit
        ? 'The broker holds these levels; the exit that acts on them is the broker\u2019s, not this page\u2019s.'
        : 'No stop and no target are attached to this position. That is a real exposure, not a missing field \u2014 nothing would close it automatically.',
    };

    const levels: DrillNode = {
      id: `${positionsKey(p, i)}:levels`,
      title: 'Price levels',
      subtitle: 'entry against the current mark',
      kind: 'action',
      measured: p.current_price > 0,
      fields: [
        { key: 'entry', label: 'entry', value: money(p.entry_price, 4), mono: true },
        { key: 'current', label: 'current', value: p.current_price > 0 ? money(p.current_price, 4) : null, mono: true, source: 'broker mark' },
        { key: 'move', label: 'move since entry', value: p.current_price > 0 ? `${(((p.current_price - p.entry_price) / p.entry_price) * 100).toFixed(2)}%` : null },
        { key: 'notional', label: 'notional', value: money(notional), mono: true },
      ],
      children: [protection],
      // Price levels are a leaf of their own *except* for the protection that hangs off them.
      leafReason: p.current_price > 0 ? undefined : 'The broker did not report a current price for this position.',
    };

    return {
      id: positionsKey(p, i),
      title: p.symbol,
      subtitle: `${p.side} ${Math.abs(qty)} @ ${p.entry_price}`,
      kind: 'position',
      measured: p.current_price > 0,
      fields: [
        { key: 'symbol', label: 'symbol', value: p.symbol, mono: true },
        { key: 'side', label: 'side', value: p.side, tone: p.side.toLowerCase().startsWith('s') ? 'bad' : 'ok' },
        { key: 'qty', label: 'quantity', value: Math.abs(qty), mono: true },
        { key: 'entry', label: 'entry', value: money(p.entry_price, 4), mono: true },
        { key: 'current', label: 'current', value: p.current_price > 0 ? money(p.current_price, 4) : null, mono: true },
        { key: 'pnl', label: 'unrealised', value: pnl, mono: true, tone: pnl === null ? undefined : pnl >= 0 ? 'ok' : 'bad' },
        { key: 'pnl_pct', label: 'unrealised %', value: pct === null ? null : `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`, mono: true, tone: pct === null ? undefined : pct >= 0 ? 'ok' : 'bad' },
        { key: 'opened', label: 'opened', value: p.opened_at || null, mono: true },
      ],
      children: [levels],
    };
  });

  return {
    id: 'positions',
    title: 'Open positions',
    subtitle: `${positions.length} held · ${unprotected} without a stop`,
    kind: 'portfolio',
    measured: positions.length > 0,
    fields: [
      { key: 'count', label: 'positions', value: positions.length },
      { key: 'unrealised', label: 'unrealised total', value: money(totalPnl), mono: true, tone: totalPnl >= 0 ? 'ok' : 'bad' },
      { key: 'unprotected', label: 'no stop loss', value: unprotected, tone: unprotected > 0 ? 'warn' : 'ok' },
      { key: 'priced', label: 'with a broker mark', value: positions.filter((p) => p.current_price > 0).length },
    ],
    children: positionNodes,
    leafReason: positions.length
      ? undefined
      : 'The account answered with no open positions. That is an empty book, not a failed read \u2014 a failed read now says so in `unmeasured`.',
  };
}

/** Fields the endpoint reported as unmeasured, for the strip above the tree. */
export function positionGaps(payload: { unmeasured?: Record<string, string> } | undefined): readonly DrillField[] {
  return Object.entries(payload?.unmeasured ?? {}).map(([key, reason]) => ({
    key,
    label: key,
    value: null,
    source: reason,
  }));
}
