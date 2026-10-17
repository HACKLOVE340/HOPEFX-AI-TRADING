/**
 * The order book, drilled to the gate.
 *
 * A refused attempt never becomes an order, so the blotter cannot explain it. The tree has to:
 * order → decision → gate → the request that run was hashed over. A refusal has no order above it,
 * so it hangs from the book at the depth it actually has — four — and says so instead of being
 * padded to match.
 *
 * The scene has one rule: an edge means a decision names the order it permitted. Nothing else is
 * linked, because nothing else is a verified relation.
 */
import { describe, expect, it } from 'vitest';
import { drillFromOrders, sceneFromOrders, type ApiDecision, type ApiOrder } from '../hub/spatial/ordersScene';
import { measure } from '../hub/spatial/drill';

const order: ApiOrder = {
  order_id: 'o-1',
  symbol: 'EURUSD',
  side: 'buy',
  quantity: 1,
  status: 'filled',
  order_type: 'market',
  created_at: '2026-10-17T06:59:00Z',
};

const permitted: ApiDecision = {
  decision_id: 'rd_permit',
  order_id: 'o-1',
  symbol: 'EURUSD',
  side: 'buy',
  quantity: 1,
  order_type: 'market',
  outcome: 'permitted',
  refused_by: null,
  inputs_hash: 'a'.repeat(64),
  inputs_cover: 'sha256 over the submitted request fields',
  decided_at: '2026-10-17T06:59:01Z',
  gates: [
    { gate: 'subscription_gate', decision: 'permit', reason: '' },
    { gate: 'kill_switch', decision: 'permit', reason: 'the kill switch is not active' },
  ],
};

const refusal: ApiDecision = {
  decision_id: 'rd_refuse',
  order_id: null,
  symbol: 'EURUSD',
  side: 'buy',
  quantity: 1,
  order_type: 'market',
  outcome: 'refused',
  refused_by: 'kill_switch',
  inputs_hash: 'b'.repeat(64),
  inputs_cover: 'sha256 over the submitted request fields',
  decided_at: '2026-10-17T07:00:30Z',
  gates: [
    { gate: 'subscription_gate', decision: 'permit', reason: '' },
    { gate: 'kill_switch', decision: 'refuse', reason: 'Trading halted — kill switch active' },
  ],
};

describe('the order book is a record tree with the decisions in it', () => {
  it('reaches five levels under an order: book → order → decision → gate → request', () => {
    const tree = drillFromOrders([order], [permitted, refusal]);
    expect(measure(tree).depth).toBeGreaterThanOrEqual(5);

    const orderNode = tree.children!.find((c) => c.id === 'order:o-1')!;
    const decision = orderNode.children![0]!;
    const gate = decision.children![1]!;
    const request = gate.children![0]!;

    expect(decision.title).toBe('Permitted');
    expect(gate.title).toBe('kill_switch');
    expect(request.title).toBe('Against this request');
    // The decision under THIS order is the permitted one, so the hash is its own.
    expect(request.fields!.find((f) => f.key === 'inputs_hash')!.value).toBe('a'.repeat(64));
  });

  it('hangs a refusal from the book at the depth it actually has, and names the gate', () => {
    const tree = drillFromOrders([], [refusal]);
    const node = tree.children![0]!;
    expect(node.title).toBe('Refused by kill_switch');
    expect(node.children!.map((g) => g.title)).toEqual(['subscription_gate', 'kill_switch']);
    const refuser = node.children![1]!;
    expect(refuser.subtitle).toMatch(/stopped the run/);
    expect(refuser.fields!.find((f) => f.key === 'reason')!.value).toMatch(/kill switch active/);
    expect(measure(node).depth).toBeGreaterThanOrEqual(3);
  });

  it('says an order with no linked decision was not recorded — not that nothing ran', () => {
    const tree = drillFromOrders([order], []);
    const permission = tree.children![0]!.children![0]!;
    expect(permission.title).toBe('Permission');
    expect(permission.measured).toBe(false);
    expect(permission.leafReason).toMatch(/not a claim that nothing was checked/i);
  });

  it('counts refusals on the book record, because that is the number an operator needs', () => {
    const tree = drillFromOrders([order], [permitted, refusal]);
    expect(tree.fields!.find((f) => f.key === 'refused')!.value).toBe(1);
    expect(tree.fields!.find((f) => f.key === 'refused')!.tone).toBe('warn');
    expect(tree.fields!.find((f) => f.key === 'unlinked')!.value).toBe(1);
  });

  it('does not draw an edge from a refusal — nothing reached the broker', () => {
    const scene = sceneFromOrders([order], [permitted, refusal]);
    expect(scene.edges).toHaveLength(1);
    expect(scene.edges[0]!.from).toBe('decision:rd_permit');
    expect(scene.edges[0]!.to).toBe('order:o-1');
  });

  it('an empty book and a refusal-only book say different things', () => {
    const empty = drillFromOrders([], []);
    expect(empty.leafReason).toMatch(/empty book, not a failed read/i);
    const refusedOnly = drillFromOrders([], [refusal]);
    expect(refusedOnly.leafReason).toMatch(/the refusals below are why/i);
    expect(sceneFromOrders([], [])).toEqual({ nodes: [], edges: [] });
  });
});
