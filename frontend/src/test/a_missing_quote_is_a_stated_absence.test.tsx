/**
 * The watchlist says what it does not know.
 *
 * The `/watchlist/prices` endpoint publishes nothing on a deployment without a feed. A page that
 * painted `0.00` beside XAUUSD would be inventing a market. These tests hold the adapter to four
 * rules:
 *
 * 1. A symbol without a quote is flat, dashed, and says "no quote" — never a zero price.
 * 2. An alert naming a symbol that is not on the board is still shown, and said to be off-board.
 *    Hiding it would make an orphaned rule invisible.
 * 3. The rule record's fields are the payload's fields, and depth ends in a value node, not a wall.
 * 4. Pause/resume/delete are actions on the record, and pause is the opposite of resume.
 */
import { describe, expect, it, vi } from 'vitest';
import {
  ALERT_TYPES,
  drillFromWatch,
  sceneFromWatch,
  type ApiAlert,
  type ApiWatchlist,
  type WatchActions,
} from '../hub/spatial/watchScene';
import { measure } from '../hub/spatial/drill';

const watchlist: ApiWatchlist = { symbols: ['XAUUSD', 'EURUSD', 'GBPUSD', 'BTCUSD'], items: [] };

const alert = (over: Partial<ApiAlert> = {}): ApiAlert => ({
  id: 'ALERT-1',
  name: 'XAUUSD price rises above 3400',
  symbol: 'XAUUSD',
  status: 'active',
  priority: 'high',
  conditions: [{ type: 'price_above', threshold: 3400 }],
  trigger_count: 0,
  last_triggered_at: null,
  notification_channels: ['web'],
  cooldown_minutes: 5,
  ...over,
});

const actions = (): WatchActions => ({
  add: vi.fn(async () => {}),
  remove: vi.fn(async () => {}),
  createAlert: vi.fn(async () => {}),
  pauseAlert: vi.fn(async () => {}),
  resumeAlert: vi.fn(async () => {}),
  deleteAlert: vi.fn(async () => {}),
  canEdit: true,
  whyNot: null,
});

const find = (root: ReturnType<typeof drillFromWatch>, id: string) => {
  const walk = (node: typeof root): typeof root | undefined => {
    if (node.id === id) return node;
    for (const child of node.children ?? []) {
      const hit = walk(child);
      if (hit) return hit;
    }
    return undefined;
  };
  return walk(root);
};

describe('a missing quote is an absence, not a zero', () => {
  it('draws every symbol flat and dashed when no price was published', () => {
    const scene = sceneFromWatch(watchlist, [], []);
    expect(scene.nodes).toHaveLength(4);
    for (const node of scene.nodes) {
      expect(node.metric).toBe('no quote');
      expect(node.measured).toBe(false);
      expect(node.position.z).toBe(0);
    }
    expect(scene.edges).toHaveLength(0);
  });

  it('gives height only to a measured change, and caps it', () => {
    const scene = sceneFromWatch(watchlist, [
      { symbol: 'XAUUSD', price: 3400, change_pct: -1.5 },
      { symbol: 'EURUSD', price: 1.08, change_pct: 12 },
    ], []);
    const gold = scene.nodes.find((n) => n.id === 'watch:XAUUSD');
    const euro = scene.nodes.find((n) => n.id === 'watch:EURUSD');
    expect(gold?.position.z).toBeCloseTo(0.35, 5); // 1.5 / 3 × 0.7
    expect(euro?.position.z).toBeCloseTo(0.7, 5); // 12 % capped at 3
    expect(gold?.metric).toBe('3400.00');
  });

  it('names the missing price in the record without inventing one', () => {
    const root = drillFromWatch(watchlist, [], [], actions());
    const quote = find(root, 'watch:XAUUSD:quote');
    expect(quote?.subtitle).toBe('no quote published');
    expect(quote?.fields?.find((f) => f.key === 'price')?.value).toBeNull();
    expect(quote?.leafReason).toContain('invented market');
    expect(root.fields?.find((f) => f.key === 'quoted')?.value).toBe(0);
  });
});

describe('an orphaned alert stays visible', () => {
  it('shows an alert naming a symbol that is not on the board', () => {
    const orphan = alert({ id: 'ALERT-ORPHAN', symbol: 'DEADX' });
    const root = drillFromWatch(watchlist, [], [orphan], actions());
    expect(find(root, 'watch:DEADX:alert:ALERT-ORPHAN')).toBeDefined();
    const field = root.fields?.find((f) => f.key === 'orphans');
    expect(field?.value).toBe(1);
    expect(field?.source).toContain('DEADX');
  });

  it('does not draw an edge to a symbol the board does not have', () => {
    const scene = sceneFromWatch(watchlist, [], [alert({ id: 'ALERT-ORPHAN', symbol: 'DEADX' })]);
    expect(scene.edges).toHaveLength(0);
    expect(scene.nodes).toHaveLength(4);
  });
});

describe('the rule record is the payload', () => {
  it('carries the threshold, the channel and the status as the source sent them', () => {
    const rule = find(drillFromWatch(watchlist, [], [alert()], actions()), 'watch:XAUUSD:alert:ALERT-1');
    expect(rule?.fields?.find((f) => f.key === 'threshold')?.value).toBe(3400);
    expect(rule?.fields?.find((f) => f.key === 'status')?.value).toBe('active');
    expect(rule?.fields?.find((f) => f.key === 'channels')?.value).toBe('web');
    expect(rule?.leafReason).toContain('never places an order');
  });

  it('says a rule with no channel is a gap, not a cosmetic one', () => {
    const rule = find(
      drillFromWatch(watchlist, [], [alert({ notification_channels: [] })], actions()),
      'watch:XAUUSD:alert:ALERT-1',
    );
    expect(rule?.fields?.find((f) => f.key === 'channels')?.value).toBeNull();
    expect(rule?.leafReason).toContain('not a cosmetic one');
  });

  it('stops at a value node, and a value has no children', () => {
    const root = drillFromWatch(watchlist, [], [alert()], actions());
    const value = find(root, 'watch:XAUUSD:alert:ALERT-1/raw/conditions/0/type');
    expect(value?.kind).toBe('value');
    expect(value?.children).toBeUndefined();
    expect(value?.leafReason).toContain('value, not a collection');
    expect(measure(root).depth).toBeGreaterThanOrEqual(7);
  });
});

describe('the record acts where it is read', () => {
  it('pauses an active rule and resumes a paused one', async () => {
    const a = actions();
    const active = find(drillFromWatch(watchlist, [], [alert()], a), 'watch:XAUUSD:alert:ALERT-1');
    const pause = active?.actions?.find((x) => x.id === 'pause');
    expect(pause?.label).toBe('Pause');
    await pause?.run();
    expect(a.pauseAlert).toHaveBeenCalledWith('ALERT-1');

    const paused = find(
      drillFromWatch(watchlist, [], [alert({ status: 'paused' })], a),
      'watch:XAUUSD:alert:ALERT-1',
    );
    const resume = paused?.actions?.find((x) => x.id === 'resume');
    expect(resume?.label).toBe('Resume');
    await resume?.run();
    expect(a.resumeAlert).toHaveBeenCalledWith('ALERT-1');
  });

  it('offers removal on the symbol and keeps alert types the server accepts', () => {
    const root = drillFromWatch(watchlist, [], [], actions());
    const xau = find(root, 'watch:XAUUSD');
    expect(xau?.actions?.find((x) => x.id === 'remove')).toBeDefined();
    expect(xau?.actions?.find((x) => x.id === 'remove')?.destructive).toBe(true);
    expect(ALERT_TYPES.map((t) => t.id)).toEqual([
      'price_above',
      'price_below',
      'price_cross_above',
      'price_cross_below',
    ]);
  });

  it('says why an action is unavailable instead of hiding it', () => {
    const a = actions();
    const readOnly = { ...a, canEdit: false, whyNot: 'Your plan cannot edit this watchlist.' };
    const rule = find(drillFromWatch(watchlist, [], [alert()], readOnly), 'watch:XAUUSD:alert:ALERT-1');
    expect(rule?.actions?.[0]?.disabledReason).toBe('Your plan cannot edit this watchlist.');
  });
});
