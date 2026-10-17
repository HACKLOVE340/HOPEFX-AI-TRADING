/**
 * The console's opening diagram.
 *
 * Nine polled slices become nine records; a slice that answered is sized by its payload, a slice that
 * did not is faint and says "no answer"; and the drill ends on the payload's own value — or on the
 * refusal, never on a zero.
 */
import { describe, expect, it } from 'vitest';
import {
  SOURCE_META,
  drillFromConsole,
  sceneFromConsole,
  shapeOf,
  type SourceMap,
} from '../hub/spatial/consoleScene';
import type { DrillNode } from '../hub/spatial/drill';

const now = 1_760_000_060_000;

const sources: SourceMap = {
  prices: { status: 'ready', source: 'trading.prices', updatedAt: now - 4_000, data: { XAUUSD: { bid: 2400, ask: 2400.4, last: 2400.2, timestamp: now } } },
  brain: { status: 'ready', source: 'trading.brain-state', updatedAt: now - 8_000, data: { equity: 100000, system_state: 'paper' } },
  risk: { status: 'degraded', source: 'trading.risk', updatedAt: now - 12_000, error: 'HTTP 503' },
  mlHealth: { status: 'ready', source: 'ml.health', updatedAt: now - 20_000, data: { model_id: 'm-1', oos_accuracy: 0.5708, feature_count: 18 } },
  dataHealth: { status: 'ready', source: 'data-layer.health', updatedAt: now - 22_000, data: { sources: [] } },
  symbols: { status: 'ready', source: 'trading.symbols', updatedAt: now - 23_000, data: [{ symbol: 'XAUUSD' }, { symbol: 'EURUSD' }] },
  teams: { status: 'ready', source: 'accounts.teams', updatedAt: now - 24_000, data: [] },
  backtests: { status: 'ready', source: 'backtesting.list', updatedAt: now - 25_000, data: [] },
  walkForward: { status: 'ready', source: 'backtesting.walk-forward', updatedAt: now - 26_000, data: [] },
};

const actions = { refresh: () => {} };

describe('the source mesh', () => {
  it('draws every polled source and invents no relation between them', () => {
    const scene = sceneFromConsole(sources, now);
    expect(scene.nodes).toHaveLength(SOURCE_META.length);
    expect(scene.edges).toEqual([]);
    expect(scene.nodes.map((n) => n.label)).toContain('ML health');
  });

  it('marks a degraded source faint and says it did not answer', () => {
    const risk = sceneFromConsole(sources, now).nodes.find((n) => n.id === 'source:risk');
    expect(risk?.measured).toBe(false);
    expect(risk?.metric).toBe('degraded · no answer');
    expect(risk?.kind).toBe('risk');
  });

  it('sizes a source by the payload it actually returned', () => {
    const symbols = sceneFromConsole(sources, now).nodes.find((n) => n.id === 'source:symbols');
    expect(symbols?.size).toBeGreaterThan(8);
    expect(shapeOf(sources.symbols?.data)).toEqual({ kind: 'array', count: 2 });
    expect(shapeOf(undefined)).toEqual({ kind: 'nothing', count: null });
  });
});

describe('a source opens to its payload, or to the reason there is none', () => {
  const tree = () => drillFromConsole(sources, now, actions);

  it('records the counts on the root and states that no edge is drawn', () => {
    const root = tree();
    expect(root.subtitle).toBe('9 sources · 8 ready · 1 degraded');
    const edges = root.fields!.find((f) => f.key === 'edges');
    expect(edges?.value).toBe(0);
    expect(edges?.source).toMatch(/no slice has a verified record/i);
  });

  it('reaches a measured value five levels down', () => {
    let node: DrillNode = tree();
    const path = [node.title];
    for (const id of ['console:group:ready', 'source:mlHealth', 'source:mlHealth/raw', 'source:mlHealth/raw/oos_accuracy']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path).toEqual(['Command center', 'Ready', 'ML health', 'as recorded', 'oos_accuracy']);
    expect(node.subtitle).toMatch(/number · 0\.5708/);
  });

  it('ends a degraded source on the refusal, not a zero', () => {
    const group = tree().children!.find((c) => c.id === 'console:group:degraded')!;
    const source = group.children!.find((c) => c.id === 'source:risk')!;
    expect(source.leafReason).toMatch(/could not read GET \/api\/trading\/risk/i);
    expect(source.children?.[0]?.title).toBe('as recorded');
    expect(source.fields!.find((f) => f.key === 'error')?.value).toBe('HTTP 503');
  });
});
