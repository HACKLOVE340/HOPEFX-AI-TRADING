/**
 * The wallet, as statements.
 *
 * The live payload is the awkward case every wallet UI gets wrong: the broker reports $100,000, the
 * ledger is empty, and `sources_agree` is `null`. This file pins the two things that follow — the
 * board draws no reconciliation edge, and the drill reaches a leaf that says why rather than a zero.
 */
import React from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DrilldownInspector } from '../hub/spatial/DrilldownInspector';
import { drillFromWallet, reconcile, sceneFromWallet, type ApiBalance } from '../hub/spatial/walletScene';
import type { DrillNode } from '../hub/spatial/drill';

afterEach(cleanup);

const balance: ApiBalance = {
  balance: 100000,
  frozen: 0,
  pending: null,
  currency: 'USD',
  balance_known: true,
  source: 'broker',
  ledger_balance: null,
  sources_agree: null,
};

const subscription = { tier: 'free', plan: 'free', status: 'active', features: ['paper_trading'], upgrade_url: '/checkout' };
const actions = { refresh: async () => {} };

describe('the wallet will not reconcile what was never compared', () => {
  it('reads sources_agree: null as "not compared", never as agreement', () => {
    expect(reconcile(balance).agrees).toBeNull();
    expect(reconcile(balance).why).toMatch(/nothing was compared/i);
  });

  it('draws no edge between the broker balance and a silent ledger', () => {
    const scene = sceneFromWallet(balance, subscription, [], []);
    expect(scene.edges).toEqual([]);
    const position = scene.nodes.find((n) => n.id === 'wallet:balance');
    expect(position?.label).toBe('$100,000.00');
    expect(position?.metric).toBe('broker · not compared');
  });

  it('gives an empty ledger and an empty method shelf their own records instead of blank canvas', () => {
    const scene = sceneFromWallet(balance, subscription, [], []);
    expect(scene.nodes.map((n) => n.label)).toEqual(
      expect.arrayContaining(['no entries', 'none on file']),
    );
  });
});

describe('the wallet drills to facts and refusals', () => {
  const tree = () => drillFromWallet(balance, subscription, [], [], actions);

  it('reaches at least five levels to the granted feature', () => {
    let node: DrillNode = tree();
    const path: string[] = [node.title];
    for (const id of ['wallet:subscription', 'wallet:subscription:features', 'wallet:subscription:features:0', 'wallet:subscription:features:0/raw']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path.length).toBeGreaterThanOrEqual(5);
    expect(path[3]).toBe('paper_trading');
  });

  it('renders that walk in the panel and states the ledger’s silence as the floor', () => {
    render(<DrilldownInspector root={tree()} />);
    // Level one is the wallet; its ledger record opens in place.
    fireEvent.click(screen.getByRole('button', { name: /Ledger/ }));
    expect(screen.getByText(/The ledger has no entries/)).toBeTruthy();
    expect(screen.getByText(/L2\/\d+/)).toBeTruthy();
  });

  it('opens the record chosen on the board, not only one chosen in the list', () => {
    const root = tree();
    const plan = root.children!.find((c) => c.id === 'wallet:subscription')!;
    const { rerender } = render(<DrilldownInspector root={root} />);
    expect(screen.getByText(/L1\/\d+/)).toBeTruthy();
    // A scene click resolves to this path and hands it in as a control, not a mount seed.
    rerender(<DrilldownInspector root={root} focusPath={[root, plan]} />);
    expect(screen.getByText(/L2\/\d+/)).toBeTruthy();
    expect(screen.getByText(/free · active/)).toBeTruthy();
  });
});
