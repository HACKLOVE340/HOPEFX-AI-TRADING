/**
 * P&L with an unstarted engine.
 *
 * The live payload returns zeros and nulls with its own note. These tests pin the difference the
 * page must keep: a null ratio is unmeasured, an empty series is zero observations, and the engine's
 * note is carried verbatim rather than softened.
 */
import { describe, expect, it } from 'vitest';
import { drillFromPnl, sceneFromPnl, type ApiPnlSummary } from '../hub/spatial/pnlScene';
import type { DrillNode } from '../hub/spatial/drill';

const empty = { equity: [], drawdown: [], fills: [], positions: [] };
const summary: ApiPnlSummary = {
  equity: 0,
  starting_equity: 0,
  total_return_pct: 0,
  total_fills: 0,
  open_positions: 0,
  win_rate: null,
  sharpe_ratio: null,
  max_drawdown_pct: 0,
  current_drawdown_pct: 0,
  avg_slippage_bps: 0,
  avg_latency_ms: 0,
  last_fill_at: null,
  note: 'Engine not started. No closed trades in DB yet.',
};
const actions = { refresh: async () => {} };

describe('the P&L board', () => {
  it('marks the null ratios unmeasured instead of drawing a zero', () => {
    const scene = sceneFromPnl(summary, empty);
    const win = scene.nodes.find((n) => n.id === 'pnl:win_rate');
    const sharpe = scene.nodes.find((n) => n.id === 'pnl:sharpe');
    expect(win?.label).toBe('unmeasured');
    expect(win?.metric).toBe('win rate · null');
    expect(win?.measured).toBe(false);
    expect(sharpe?.label).toBe('unmeasured');
  });

  it('draws the empty curves as zero-point records, not blank canvas', () => {
    const scene = sceneFromPnl(summary, empty);
    expect(scene.nodes.find((n) => n.id === 'pnl:curve')?.label).toBe('0 points');
    expect(scene.nodes.find((n) => n.id === 'pnl:fills')?.label).toBe('0 fills');
    expect(scene.edges).toEqual([]);
  });
});

describe('the drill keeps the refusal', () => {
  const tree = () => drillFromPnl(summary, empty, actions);

  it('carries the engine note verbatim at the root', () => {
    const note = tree().fields!.find((f) => f.key === 'note');
    expect(note?.value).toBe('Engine not started. No closed trades in DB yet.');
  });

  it('reaches the null win rate five levels down', () => {
    let node: DrillNode = tree();
    const path = [node.title];
    for (const id of ['pnl:group:measures', 'pnl:win_rate', 'pnl:win_rate/raw', 'pnl:win_rate/raw/win_rate']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path.length).toBe(5);
    expect(node.subtitle).toMatch(/null — the source returned no value/);
    expect(node.leafReason).toMatch(/null is the source not answering, not a zero/i);
  });

  it('ends an empty series on zero observations', () => {
    let node: DrillNode = tree();
    for (const id of ['pnl:group:records', 'pnl:fills', 'pnl:fills/raw', 'pnl:fills/raw/entries']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
    }
    expect(node.title).toBe('entries');
    expect(node.fields!.find((f) => f.key === 'value')?.value).toBe(0);
    expect(node.leafReason).toMatch(/Zero observations/);
  });
});
