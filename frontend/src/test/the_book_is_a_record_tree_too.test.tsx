/**
 * Positions, as records.
 *
 * The same contract as the registry: a position opens to its prices, its prices open to the
 * protection that would close it, and the reason there is no protection is stated rather than
 * left as a blank panel. Every figure on the way down is the broker's, and an absent mark is a
 * gap — never a zero that divides a P&L into nonsense.
 */
import { describe, expect, it } from 'vitest';
import { drillFromPositions, sceneFromPositions, type ApiPosition } from '../hub/spatial/positionsScene';
import { gapsIn, measure } from '../hub/spatial/drill';

const held: ApiPosition = {
  id: 'p1', symbol: 'XAUUSD', side: 'long', quantity: 0.5,
  entry_price: 2000, current_price: 2010, unrealized_pnl: 5, unrealized_pnl_pct: 0.5,
  opened_at: '2026-10-17T01:00:00Z', stop_loss: null, take_profit: null,
};

describe('a position is a record with levels under it', () => {
  it('reaches four levels: book → position → prices → protection', () => {
    const tree = drillFromPositions([held]);
    expect(measure(tree).depth).toBeGreaterThanOrEqual(4);
    const position = tree.children![0]!;
    const levels = position.children![0]!;
    const protection = levels.children![0]!;
    expect(protection.title).toBe('Protective orders');
  });

  it('says plainly that nothing would close an unprotected position', () => {
    const tree = drillFromPositions([held]);
    const protection = tree.children![0]!.children![0]!.children![0]!;
    expect(protection.measured).toBe(false);
    expect(protection.leafReason).toMatch(/nothing would close it automatically/i);
  });

  it('counts the unprotected in the book record, because that is the number that matters', () => {
    const tree = drillFromPositions([held, { ...held, id: 'p2', stop_loss: 1990 }]);
    const unprotected = tree.fields!.find((f) => f.key === 'unprotected')!;
    expect(unprotected.value).toBe(1);
    expect(unprotected.tone).toBe('warn');
  });

  it('treats a missing broker mark as a gap, not as a zero price', () => {
    const unmarked: ApiPosition = { ...held, current_price: 0 };
    const tree = drillFromPositions([unmarked]);
    const position = tree.children![0]!;
    // The inspector collects gaps along the path the reader has open, which is where they matter.
    const gaps = gapsIn([tree, position]);
    expect(gaps.map((g) => g.key)).toContain('current');
    const current = position.fields!.find((f) => f.key === 'current')!;
    expect(current.value).toBeNull();
    const pct = sceneFromPositions([unmarked]);
    expect(pct.nodes[0]!.measured).toBe(false);
  });

  it('renders an empty book as a measurement and says so', () => {
    const tree = drillFromPositions([]);
    expect(tree.leafReason).toMatch(/empty book, not a failed read/i);
    expect(sceneFromPositions([]).nodes).toHaveLength(0);
  });

  it('draws no edges: positions have no verified relation to one another', () => {
    const scene = sceneFromPositions([held, { ...held, id: 'p2', symbol: 'EURUSD' }]);
    expect(scene.nodes).toHaveLength(2);
    expect(scene.edges).toHaveLength(0);
  });
});
