/**
 * ordersScene.ts — the order book and the decisions behind it, as one place.
 *
 * The blotter shows what is working. It cannot show *why* anything was turned away: a refused
 * attempt never becomes an order, so it has no row, and the only handle on its record is the id that
 * travelled on the response the caller already closed. `GET /api/trading/risk-decisions` closes
 * that gap, and this adapter puts both collections in one tree:
 *
 *   order book → order → decision → gate → the request it was decided against
 *
 * A refusal has no order above it, so it hangs directly from the book at the same depth as an
 * order — four levels — rather than being dressed up to look like five.
 *
 * Nothing here computes a verdict. Every gate, its decision and its words are the ledger's own.
 */
import { payloadTree, type DrillField, type DrillNode } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiOrder {
  readonly id?: string;
  readonly order_id?: string;
  readonly symbol: string;
  readonly side?: string;
  readonly type?: string;
  readonly order_type?: string;
  readonly quantity?: number;
  readonly qty?: number;
  readonly filled_quantity?: number;
  readonly price?: number | null;
  readonly limit_price?: number | null;
  readonly status?: string;
  readonly created_at?: string;
  readonly timestamp?: string;
}

export interface ApiGate {
  readonly gate: string;
  readonly decision: 'permit' | 'warn' | 'refuse' | string;
  readonly reason?: string;
}

export interface ApiDecision {
  readonly decision_id: string;
  readonly user_ref?: string;
  readonly order_id?: string | null;
  readonly symbol?: string;
  readonly side?: string;
  readonly quantity?: number | null;
  readonly order_type?: string | null;
  readonly outcome?: string;
  readonly refused_by?: string | null;
  readonly gates?: readonly ApiGate[];
  readonly inputs_hash?: string;
  readonly inputs_cover?: string;
  readonly decided_at?: string;
}

export interface OrdersPayload {
  readonly orders?: readonly ApiOrder[];
  readonly count?: number;
  readonly total?: number;
  readonly total_unfiltered?: number;
}

export interface DecisionsPayload {
  readonly decisions?: readonly ApiDecision[];
  readonly count?: number;
  readonly refused?: number;
  readonly permitted?: number;
  readonly measured?: boolean;
}

const orderIdOf = (o: ApiOrder, index: number): string => String(o.order_id || o.id || `${o.symbol}-${index}`);

const qtyOf = (o: ApiOrder): number | null => {
  const q = o.quantity ?? o.qty;
  return typeof q === 'number' && Number.isFinite(q) ? q : null;
};

const whenOf = (o: ApiOrder): string | undefined => o.created_at || o.timestamp;

const decisionFor = (order: ApiOrder, index: number, decisions: readonly ApiDecision[]): ApiDecision | undefined => {
  const id = orderIdOf(order, index);
  return decisions.find((d) => String(d.order_id ?? '') === id);
};

export function orderKey(order: ApiOrder, index: number): string {
  return `order:${orderIdOf(order, index)}`;
}

const gateTone = (gate: ApiGate): DrillField['tone'] =>
  gate.decision === 'refuse' ? 'bad' : gate.decision === 'warn' ? 'warn' : gate.decision === 'permit' ? 'ok' : 'muted';

/** The deepest record: the request a gate decided against, and exactly what the hash covers. */
function requestRecord(order: ApiOrder | null, decision: ApiDecision, gate: ApiGate): DrillNode {
  const refused = gate.decision === 'refuse';
  return {
    id: `${decision.decision_id}:${gate.gate}:request`,
    title: 'Against this request',
    subtitle: 'the inputs this run was hashed over',
    kind: 'field',
    measured: Boolean(decision.inputs_hash),
    fields: [
      { key: 'symbol', label: 'symbol', value: decision.symbol ?? order?.symbol ?? null, mono: true },
      { key: 'side', label: 'side', value: decision.side ?? order?.side ?? null, tone: String(decision.side).toLowerCase().startsWith('s') ? 'bad' : 'ok' },
      { key: 'quantity', label: 'quantity', value: decision.quantity ?? qtyOf(order ?? ({} as ApiOrder)), mono: true },
      { key: 'order_type', label: 'type', value: decision.order_type ?? order?.order_type ?? order?.type ?? null },
      { key: 'stop_loss', label: 'stop loss', value: null, source: 'not part of the stored decision row — the hash covers it, the ledger does not keep it' },
      { key: 'take_profit', label: 'take profit', value: null, source: 'not part of the stored decision row — the hash covers it, the ledger does not keep it' },
      { key: 'inputs_hash', label: 'inputs hash', value: decision.inputs_hash ?? null, mono: true },
      { key: 'reason', label: 'what the gate said', value: gate.reason?.trim() || null, tone: gateTone(gate), source: gate.reason?.trim() ? undefined : 'the gate recorded no words' },
      { key: 'decided_at', label: 'decided', value: decision.decided_at ?? null, mono: true },
    ],
    // The payload is the last level, and it is not decoration: it is where the labels above can be
    // checked against what the ledger stored. A reader who distrusts "inputs hash" can open the
    // exact row it came from.
    children: [
      payloadTree(
        'as recorded',
        {
          gate: gate.gate,
          decision: gate.decision,
          reason: gate.reason ?? '',
          inputs_hash: decision.inputs_hash ?? null,
          inputs_cover: decision.inputs_cover ?? null,
          outcome: decision.outcome ?? null,
          decided_at: decision.decided_at ?? null,
        },
        `${decision.decision_id}:${gate.gate}:raw`,
      ),
    ],
    leafReason: refused
      ? gate.reason?.trim() ||
        'This gate refused the run without recording words. The decision is real; its reason was empty.'
      : decision.inputs_cover ?? 'The ledger did not record what the hash covers.',
  };
}

function gateNode(decision: ApiDecision, gate: ApiGate, index: number, total: number, order: ApiOrder | null): DrillNode {
  const isRefuser = gate.decision === 'refuse';
  return {
    id: `${decision.decision_id}:gate:${index}:${gate.gate}`,
    title: gate.gate,
    subtitle: `${gate.decision}${isRefuser ? ' · stopped the run' : ''} · ${index + 1} of ${total}`,
    kind: isRefuser ? 'risk' : 'gate',
    measured: true,
    fields: [
      { key: 'gate', label: 'gate', value: gate.gate, mono: true },
      { key: 'decision', label: 'decision', value: gate.decision, tone: gateTone(gate) },
      { key: 'position', label: 'in the sequence', value: `${index + 1} of ${total}`, mono: true },
      {
        key: 'reason',
        label: 'what it said',
        value: gate.reason?.trim() || null,
        tone: gateTone(gate),
        source: gate.reason?.trim() ? undefined : 'the gate recorded no words',
      },
    ],
    children: [requestRecord(order, decision, gate)],
  };
}

export function decisionNode(decision: ApiDecision, order: ApiOrder | null): DrillNode {
  const gates = decision.gates ?? [];
  const refused = String(decision.outcome ?? '') === 'refused';
  return {
    id: `decision:${decision.decision_id}`,
    title: refused
      ? `Refused by ${decision.refused_by || 'a gate'}`
      : decision.order_id
        ? 'Permitted'
        : 'Permitted — no order',
    subtitle: `${decision.symbol ?? '—'} ${decision.side ?? ''} · ${gates.length} gate${gates.length === 1 ? '' : 's'} · ${decision.decision_id}`,
    kind: refused ? 'risk' : 'action',
    measured: true,
    fields: [
      { key: 'decision_id', label: 'decision', value: decision.decision_id, mono: true },
      { key: 'outcome', label: 'outcome', value: decision.outcome ?? null, tone: refused ? 'bad' : 'ok' },
      { key: 'refused_by', label: 'refused by', value: decision.refused_by ?? null, tone: refused ? 'bad' : 'muted' },
      { key: 'gates', label: 'gates run', value: gates.length },
      { key: 'order_id', label: 'order', value: decision.order_id ?? null, mono: true, source: decision.order_id ? undefined : 'nothing reached the broker, so there is no order to point at' },
      { key: 'decided_at', label: 'decided', value: decision.decided_at ?? null, mono: true },
      { key: 'inputs_hash', label: 'inputs hash', value: decision.inputs_hash ? `${decision.inputs_hash.slice(0, 16)}…` : null, mono: true, source: decision.inputs_cover },
    ],
    children: gates.map((g, i) => gateNode(decision, g, i, gates.length, order)),
    leafReason: gates.length ? undefined : 'The ledger recorded a decision with no gates in it. That is a defect in the writer, not a clean run.',
  };
}

export function drillFromOrders(orders: readonly ApiOrder[], decisions: readonly ApiDecision[]): DrillNode {
  const refused = decisions.filter((d) => String(d.outcome) === 'refused').length;
  const linkedOrderIds = new Set(orders.map((o, i) => orderIdOf(o, i)));
  const unlinked = decisions.filter((d) => !d.order_id || !linkedOrderIds.has(String(d.order_id)));

  const orderNodes: DrillNode[] = orders.map((order, i) => {
    const decision = decisionFor(order, i, decisions);
    const qty = qtyOf(order);
    const permission: DrillNode = decision
      ? decisionNode(decision, order)
      : {
          id: `${orderKey(order, i)}:permission`,
          title: 'Permission',
          subtitle: 'no decision linked',
          kind: 'gate',
          measured: false,
          fields: [
            { key: 'recorded', label: 'recorded', value: false, tone: 'warn' },
            { key: 'order_id', label: 'order', value: orderIdOf(order, i), mono: true },
          ],
          leafReason:
            'No pre-trade decision is linked to this order — it was placed before the decision ledger existed, or by a path that does not run the pre-trade gates. That is not a claim that nothing was checked.',
        };

    return {
      id: orderKey(order, i),
      title: order.symbol,
      subtitle: `${order.side ?? '—'} ${qty ?? '—'} · ${order.status ?? 'status not reported'}`,
      kind: 'order',
      measured: Boolean(order.status),
      fields: [
        { key: 'order_id', label: 'order', value: orderIdOf(order, i), mono: true },
        { key: 'symbol', label: 'symbol', value: order.symbol, mono: true },
        { key: 'side', label: 'side', value: order.side ?? null, tone: String(order.side).toLowerCase().startsWith('s') ? 'bad' : 'ok' },
        { key: 'qty', label: 'quantity', value: qty, mono: true },
        { key: 'filled', label: 'filled', value: order.filled_quantity ?? null, mono: true },
        { key: 'type', label: 'type', value: order.order_type ?? order.type ?? null },
        { key: 'limit', label: 'limit price', value: order.limit_price ?? null, mono: true },
        { key: 'price', label: 'price', value: order.price ?? null, mono: true },
        { key: 'status', label: 'status', value: order.status ?? null },
        { key: 'placed', label: 'placed', value: whenOf(order) ?? null, mono: true },
      ],
      children: [permission],
    };
  });

  return {
    id: 'orders',
    title: 'Order book',
    subtitle: `${orders.length} order${orders.length === 1 ? '' : 's'} · ${decisions.length} decision${decisions.length === 1 ? '' : 's'} · ${refused} refused`,
    kind: 'portfolio',
    measured: true,
    fields: [
      { key: 'orders', label: 'orders', value: orders.length },
      { key: 'decisions', label: 'decisions', value: decisions.length },
      { key: 'refused', label: 'refused', value: refused, tone: refused > 0 ? 'warn' : 'ok' },
      { key: 'permitted', label: 'permitted', value: decisions.length - refused, tone: 'ok' },
      {
        key: 'unlinked',
        label: 'decisions without an order',
        value: unlinked.length,
        source: 'a refusal, or a permit whose order never reached the broker — the ledger does not claim routing succeeded',
      },
    ],
    children: [...orderNodes, ...unlinked.map((d) => decisionNode(d, null))],
    leafReason: orders.length
      ? undefined
      : decisions.length
        ? 'No order is working. The refusals below are why — each one names the gate that stopped it.'
        : 'No order and no decision: this account has attempted nothing. That is an empty book, not a failed read.',
  };
}

/**
 * One node per order and one per decision, on two lanes that mean something:
 * orders on the ground line, permitted decisions above it, refusals below it.
 * The only edge is the verified one — a decision that names the order it permitted.
 */
export function sceneFromOrders(
  orders: readonly ApiOrder[],
  decisions: readonly ApiDecision[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  if (!orders.length && !decisions.length) return { nodes: [], edges: [] };

  const quantities = orders.map((o) => Math.abs(qtyOf(o) ?? 0));
  const maxQty = Math.max(...quantities, 1);
  const spread = (i: number, n: number) => (n <= 1 ? 0 : (i / (n - 1) - 0.5) * 5);

  const nodes: SpatialNode[] = [];
  const edges: SpatialEdge[] = [];
  const orderNodeIds = new Map<string, string>();

  orders.forEach((order, i) => {
    const id = orderKey(order, i);
    orderNodeIds.set(orderIdOf(order, i), id);
    const qty = Math.abs(qtyOf(order) ?? 0);
    nodes.push({
      id,
      label: order.symbol,
      kind: 'dept',
      position: { x: spread(i, orders.length), y: 0, z: 0 },
      size: 9 + Math.sqrt(qty / maxQty) * 11,
      metric: order.status ?? undefined,
      measured: Boolean(order.status),
    });
  });

  decisions.forEach((decision, i) => {
    const refused = String(decision.outcome) === 'refused';
    const id = `decision:${decision.decision_id}`;
    const linked = decision.order_id ? orderNodeIds.get(String(decision.order_id)) : undefined;
    nodes.push({
      id,
      label: refused ? 'refused' : 'permit',
      kind: refused ? 'risk' : 'action',
      position: { x: spread(i, decisions.length), y: refused ? -2.1 : 2.1, z: refused ? 0 : 0.25 },
      size: 6 + Math.min(decision.gates?.length ?? 0, 8) * 1.6,
      metric: `${decision.gates?.length ?? 0} gates`,
      measured: true,
    });
    if (linked) {
      // Only a verified relation: the ledger says this decision permitted that order.
      edges.push({ from: id, to: linked, kind: `permitted ${decision.order_id}` });
    }
  });

  return { nodes, edges };
}
