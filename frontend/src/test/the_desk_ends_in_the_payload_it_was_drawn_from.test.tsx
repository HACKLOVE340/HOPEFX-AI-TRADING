/**
 * The desk, as records.
 *
 * Two rules this file exists to hold:
 *
 * 1. A height means a measured share of a stated cap. A limit with no exact live reading is drawn
 *    flat and dashed, and its usage node says there was no reading — never zero.
 * 2. Every record can be walked to the payload. That is what makes the labels checkable, and it is
 *    what stops the drill from ending at a summary somebody wrote by hand.
 */
import { describe, expect, it } from 'vitest';
import {
  drillFromDesk,
  headroom,
  payloadTree,
  sceneFromDesk,
  usageFor,
  type ApiAccount,
  type ApiDecision,
  type ApiLimits,
} from '../hub/spatial/deskScene';
import { measure } from '../hub/spatial/drill';

const account: ApiAccount = {
  balance: 100_000,
  equity: 100_000,
  margin_used: 0,
  margin_free: 100_000,
  daily_pnl: -1_250,
  daily_pnl_pct: -1.25,
  unrealized_pnl: 0,
  open_trades: 0,
  max_drawdown: null,
  currency: 'USD',
  isolated: true,
};

const limits: ApiLimits = {
  limits: [
    { key: 'max_position_size_pct', label: 'Max position size', value: 2, unit: '% of balance', source: 'RiskConfig', measured: true, note: 'Per-position notional ceiling.' },
    { key: 'max_open_positions', label: 'Max open positions', value: 3, unit: 'positions', source: 'RiskConfig', measured: true, note: 'Refuses a new entry at or above it.' },
    { key: 'max_daily_loss_pct', label: 'Max daily loss', value: 5, unit: '% of balance', source: 'RiskConfig', measured: true, note: 'Refuses new entries at the cap.' },
    { key: 'max_drawdown_pct', label: 'Max drawdown', value: 10, unit: '% from peak', source: 'RiskConfig', measured: true, note: 'Refuses at or beyond it.' },
    { key: 'risk_per_trade_cap', label: 'Hard risk per trade', value: 1, unit: '% of equity', source: 'RiskConfig', measured: true, note: '' },
  ],
  used: {
    halted: false,
    open_positions: 1,
    largest_position_pct: 1.4,
    gross_notional: 1_400,
    margin_used: 28,
    margin_rate: 0.02,
    margin_basis: '2% of open notional',
    positions_known: true,
  },
  checks: ['kill_switch', 'daily_loss_limit', 'position_size', 'max_open_positions'],
  measured_at: '2026-10-17T07:22:17.194092+00:00',
  account: { isolated: true, source: 'per-user paper account' },
};

const decision: ApiDecision = {
  decision_id: 'rd_1',
  order_id: null,
  symbol: 'XAUUSD',
  side: 'buy',
  quantity: 0.01,
  outcome: 'refused',
  refused_by: 'kill_switch',
  inputs_hash: 'c'.repeat(64),
  gates: [{ gate: 'kill_switch', decision: 'refuse', reason: 'Trading halted' }],
};

describe('the desk is a record tree that ends in its payload', () => {
  it('pairs a limit with its exact live reading, and says the basis', () => {
    const reading = usageFor(limits.limits![0]!, account, limits.used)!;
    expect(reading.used).toBe(1.4);
    expect(reading.cap).toBe(2);
    expect(reading.measured).toBe(true);
    expect(reading.basis).toMatch(/largest single position/);
  });

  it('reads a profitable day as zero usage of a loss cap, never negative', () => {
    const reading = usageFor(limits.limits![2]!, { ...account, daily_pnl_pct: 3 }, limits.used)!;
    expect(reading.used).toBe(0);
    expect(reading.reason).toBeNull();
  });

  it('does not invent a reading for a limit it cannot pair', () => {
    expect(usageFor(limits.limits![4]!, account, limits.used)).toBeNull();
    const tree = drillFromDesk(account, limits, [decision]);
    const riskPerTrade = tree.children!.find((c) => c.id === 'desk:limit:risk_per_trade_cap')!;
    expect(riskPerTrade.children).toHaveLength(1);
    expect(riskPerTrade.children![0]!.title).toBe('as recorded');
  });

  it('an unmeasured usage node says so instead of showing zero', () => {
    const tree = drillFromDesk(account, limits, []);
    const drawdown = tree.children!.find((c) => c.id === 'desk:limit:max_drawdown_pct')!;
    const usage = drawdown.children!.find((c) => c.title === 'Usage')!;
    expect(usage.measured).toBe(false);
    expect(usage.fields!.find((f) => f.key === 'share')!.value).toBeNull();
    expect(usage.leafReason).toMatch(/No usage reading/);
  });

  it('walks to the payload: five levels below the root, and each leaf is a value', () => {
    const tree = drillFromDesk(account, limits, [decision]);
    // root → decision → gate → request → as recorded → a field of that record
    expect(measure(tree).depth).toBeGreaterThanOrEqual(6);
    const figure = tree.children!.find((c) => c.id === 'desk:equity')!;
    const raw = figure.children![0]!;
    expect(raw.title).toBe('as recorded');
    const balance = raw.children!.find((c) => c.title === 'balance')!;
    expect(balance.children).toBeUndefined();
    expect(balance.leafReason).toMatch(/this is a value, not a collection/);
  });

  it('payloadTree keeps a null visible as a null rather than dropping it', () => {
    const node = payloadTree('drawdown', null, 'x');
    expect(node.subtitle).toMatch(/null/);
    expect(node.fields![0]!.value).toBeNull();
  });

  it('draws a flat, dashed node where there is no usage reading', () => {
    const scene = sceneFromDesk(account, limits, [decision]);
    const unpaired = scene.nodes.find((n) => n.id === 'desk:limit:risk_per_trade_cap')!;
    expect(unpaired.measured).toBe(false);
    expect(unpaired.position.z).toBe(0);
    // A measured one carries its share as height.
    const paired = scene.nodes.find((n) => n.id === 'desk:limit:max_position_size_pct')!;
    expect(paired.measured).toBe(true);
    expect(paired.position.z).toBeGreaterThan(0);
    // No edges: none of these payloads states one.
    expect(scene.edges).toEqual([]);
  });
});

describe('the headroom check is arithmetic, stated as arithmetic', () => {
  it('computes capacity from equity and the size cap on the same basis', () => {
    const check = headroom(account, limits, 1_500);
    expect(check.capacity).toBe(2_000);
    expect(check.slotsLeft).toBe(2);
    expect(check.fits).toBe(true);
    expect(check.arithmetic).toMatch(/100,000 equity × 2% = 2,000/);
  });

  it('refuses to call a number that breaches a limit a fit', () => {
    expect(headroom(account, limits, 2_500).fits).toBe(false);
    const noSlots = headroom(account, { ...limits, used: { ...limits.used!, open_positions: 3 } }, 10);
    expect(noSlots.fits).toBe(false);
    expect(noSlots.slotsLeft).toBe(0);
  });

  it('returns no verdict when the inputs are missing', () => {
    const blind = headroom(undefined, { ...limits, limits: undefined }, 100);
    expect(blind.capacity).toBeNull();
    expect(blind.fits).toBeNull();
  });
});
