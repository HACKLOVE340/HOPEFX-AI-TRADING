/**
 * The nuclear board's contract.
 *
 * `/nuclear` printed two “geopolitical risk” figures from two feeds at the same time and never
 * said which was which. These tests pin what the board must state — and what it must refuse to
 * invent: no edge between the two scores, no zero for a failed read, no candles for a socket that
 * has sent none.
 */
import { describe, expect, it } from 'vitest';
import {
  describeNuclear,
  drillFromNuclear,
  sceneFromNuclear,
  type NuclearInput,
} from '../hub/spatial/nuclearScene';
import type { DrillNode } from '../hub/spatial/drill';

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};

const base = (over: Partial<NuclearInput> = {}): NuclearInput => ({
  snapshot: {
    severity: 0,
    level: 'L0',
    action: 'NORMAL',
    confidence: 0,
    matchedTerms: 0,
    tradingPaused: false,
    explanation: 'No nuclear signal matched.',
  },
  feed: {
    transport: 'WS UP · NO DATA',
    wsStatus: 'connected',
    received: 8,
    applied: 8,
    dropped: 0,
    lastDiagnosis: 'the feed has sent status snapshots and no candles',
    connectedSince: 1_792_240_000_000,
  },
  gauge: { score: null, label: null, flashing: null },
  monitor: {
    state: 'ready',
    score: 100,
    outlook: 'strongly_bullish',
    conflicts: 3,
    sanctions: 1,
    hotspots: 2,
    events: [
      { title: 'Russia-Ukraine war', region: 'Eastern Europe', severity: 'critical', risk: 100, status: 'static_fallback', source: 'world_monitor' },
      { title: 'Houthi Red Sea attacks', region: 'Middle East', severity: 'high', risk: 81, status: null, source: 'world_monitor' },
    ],
    recommendations: ['Reduce exposure to risk assets'],
    raw: { global_risk_score: 100, key_events: [{ risk_score: 100 }] },
  },
  chart: {
    activeTimeframe: '1m',
    bars1m: 0,
    bars5m: 0,
    bars1h: 0,
    price: null,
  },
  protection: { protectedView: false, tradingPaused: false, killSwitch: false, killSwitchReason: null },
  rawSnapshot: { severity: 0, nuclear_level: 0, action: 'normal', matched_terms: [] },
  ...over,
});

describe('the nuclear board states both risk figures and refuses an edge', () => {
  it('carries the supervisor and the world monitor side by side', () => {
    const { nodes, edges } = sceneFromNuclear(base());
    const ids = nodes.map((n) => n.id);
    expect(ids).toContain('nuclear:snapshot');
    expect(ids).toContain('nuclear:monitor');
    // The two figures come from different feeds and no payload relates them.
    expect(edges).toHaveLength(0);
    const sentence = describeNuclear(base());
    expect(sentence).toMatch(/supervisor 0\/10/);
    expect(sentence).toMatch(/world monitor 100\/100 strongly_bullish/);
    expect(sentence).toMatch(/No edge is drawn/);
    // The gauge is absent, and an absent gauge is not a zero.
    expect(sentence).toMatch(/gauge —\/100/);
  });

  it('says the two scores were never compared, in the record itself', () => {
    const monitor = find(drillFromNuclear(base()), 'nuclear:monitor');
    expect(monitor).not.toBeNull();
    const field = monitor?.fields?.find((f) => f.key === 'not_compared');
    expect(field?.value).toBe('no');
    expect(field?.source).toMatch(/does not average them/);
  });
});

describe('every level below the board is a payload fact', () => {
  it('reaches an event’s own risk score through the raw record', () => {
    const tree = drillFromNuclear(base());
    const monitor = find(tree, 'nuclear:monitor');
    const event = find(monitor as DrillNode, 'nuclear:monitor:event:0');
    expect(event?.fields?.find((f) => f.key === 'risk')?.value).toBe(100);
    const raw = find(event as DrillNode, 'nuclear:monitor:event:0/raw');
    const risk = find(raw as DrillNode, 'nuclear:monitor:event:0/raw/risk');
    expect(risk?.subtitle).toMatch(/number · 100/);
  });

  it('keeps the supervisor’s raw snapshot as a level below the summary', () => {
    const snapshot = find(drillFromNuclear(base()), 'nuclear:snapshot');
    const raw = find(snapshot as DrillNode, 'nuclear:snapshot/raw');
    const severity = find(raw as DrillNode, 'nuclear:snapshot/raw/severity');
    expect(severity?.subtitle).toMatch(/number · 0/);
  });
});

describe('absences are stated, never drawn as zero', () => {
  it('a chart with no candles says which half is missing and acts on the page', () => {
    const calls: string[] = [];
    const tree = drillFromNuclear(base({ setTimeframe: (tf) => calls.push(tf) }));
    const oneMinute = find(tree, 'nuclear:chart:1m');
    expect(oneMinute?.measured).toBe(false);
    expect(oneMinute?.leafReason).toMatch(/not a quiet market/);
    const action = oneMinute?.actions?.[0];
    expect(action?.label).toBe('Show 1m here');
    void action?.run();
    expect(calls).toEqual(['1m']);
  });

  it('a failed world-monitor read is unknown, not calm', () => {
    const failed = base({
      monitor: { ...base().monitor, state: 'error', score: null, outlook: null, events: [], raw: null },
    });
    const monitor = find(drillFromNuclear(failed), 'nuclear:monitor');
    expect(monitor?.measured).toBe(false);
    expect(monitor?.fields?.find((f) => f.key === 'global_risk')?.value).toBeNull();
    const refused = find(monitor as DrillNode, 'nuclear:monitor:failed');
    expect(refused?.leafReason).toMatch(/unknown, not calm/);
    expect(describeNuclear(failed)).toMatch(/world monitor error/);
  });

  it('a socket that has received nothing does not become a zero-drop claim', () => {
    const empty = base({
      feed: { ...base().feed, received: 0, applied: 0, dropped: 0, lastDiagnosis: null },
    });
    const feed = find(drillFromNuclear(empty), 'nuclear:feed');
    expect(feed?.fields?.find((f) => f.key === 'received')?.value).toBe(0);
    expect(describeNuclear(empty)).toMatch(/0 received, 0 dropped/);
  });
});
