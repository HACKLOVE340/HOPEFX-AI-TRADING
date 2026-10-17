/**
 * Replay sessions as records.
 *
 * A session is a real engine object: bars, a cursor, a status, practice trades. These tests pin the
 * two things the board must not lose — the payload's own numbers, and the fact that acting (step,
 * run, play, delete) happens through the same record that shows them.
 */
import { describe, expect, it, vi } from 'vitest';
import { drillFromReplay, sceneFromReplay, type ApiReplaySession } from '../hub/spatial/replayScene';
import type { DrillNode } from '../hub/spatial/drill';

const bars = [
  { time: 1704067200, open: 2062.1, high: 2065, low: 2060, close: 2064, volume: 10 },
  { time: 1704070800, open: 2064, high: 2068, low: 2063, close: 2067, volume: 12 },
];
const session: ApiReplaySession = {
  session_id: 'replay_1',
  symbol: 'XAUUSD',
  timeframe: 'H1',
  start_date: '2024-01-01',
  end_date: '2024-06-30',
  current_bar: 2,
  total_bars: 2,
  status: 'idle',
  current_price: 2067,
  equity: 100000,
  pnl: 0,
  trades: [{ trade_id: 't1', side: 'buy', size: 0.1, entry_price: 2064, exit_price: null, pnl: 0, status: 'open' }],
  bars,
  created_at: '2024-07-01T00:00:00',
};
const actions = { step: vi.fn(), run: vi.fn(), play: vi.fn(), pause: vi.fn(), delete: vi.fn() };

describe('the replay board', () => {
  it('draws each session, sized by its bars, with no invented relation', () => {
    const scene = sceneFromReplay([session]);
    expect(scene.nodes).toHaveLength(1);
    const node = scene.nodes[0]!;
    expect(node.label).toBe('XAUUSD · H1');
    expect(node.metric).toBe('idle · bar 2/2');
    expect(node.measured).toBe(true);
    expect(scene.edges).toEqual([]);
  });

  it('states an empty board rather than drawing nothing', () => {
    const tree = drillFromReplay([], actions);
    expect(tree.children).toEqual([]);
    expect(tree.leafReason).toMatch(/No replay session exists yet/);
  });
});

describe('a session drills to its payload, bars and trades', () => {
  const tree = () => drillFromReplay([session], actions);

  it('reaches the payload symbol five levels down', () => {
    let node: DrillNode = tree();
    const path = [node.title];
    for (const id of ['replay:group:idle', 'replay:replay_1', 'replay:replay_1:raw', 'replay:replay_1:raw/symbol']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path).toEqual(['Replay', 'Idle', 'XAUUSD · H1', 'payload — arrays elided', 'symbol']);
    expect(node.subtitle).toBe('string · XAUUSD');
  });

  it('opens the bars to a real OHLC value, and the trade to its own payload', () => {
    const barsNode = tree().children![0]!.children![0]!.children!.find((c) => c.id === 'replay:replay_1:bars')!;
    expect(barsNode.children).toHaveLength(2);
    const firstOpen = barsNode.children![0]!.children!.find((c) => c.id === 'replay:replay_1:bars:first/open')!;
    expect(firstOpen.subtitle).toBe('number · 2062.1');

    const tradesNode = tree().children![0]!.children![0]!.children!.find((c) => c.id === 'replay:replay_1:trades')!;
    expect(tradesNode.children).toHaveLength(1);
    expect(tradesNode.children![0]!.title).toBe('t1');
  });

  it('acts through the session record, with that session id', () => {
    const record = tree().children![0]!.children![0]!;
    expect(record.actions?.map((a) => a.label)).toEqual(['Step 1 bar', 'Run 10 bars', 'Play', 'Pause', 'Delete']);
    record.actions?.find((a) => a.id === 'step')?.run();
    record.actions?.find((a) => a.id === 'delete')?.run();
    expect(actions.step).toHaveBeenCalledWith('replay_1');
    expect(actions.delete).toHaveBeenCalledWith('replay_1');
  });
});
