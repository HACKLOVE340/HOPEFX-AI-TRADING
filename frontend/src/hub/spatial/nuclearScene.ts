/**
 * nuclearScene.ts — `/nuclear` as records, and the two risk statements it prints at once.
 *
 * The page carried two different answers to the same question. The strip at the top read
 * `GEOPOLITICAL RISK 0/100 · NORMAL` from the supervisor's own status snapshot; the panel on the
 * right read `GLOBAL RISK 100/100 · STRONGLY BULLISH` from `/api/news/geopolitical/assessment`.
 * Both were on screen at the same time, both called themselves geopolitical risk, and neither said
 * which feed it came from.
 *
 * This module does not decide which is right. It puts both figures in one place, names the source
 * under each, and refuses to draw an edge between them: nothing in the payloads compares the two,
 * so an edge would be an invention. The chart is a record too — when the feed has sent status
 * snapshots and no candles, that is a fact about the socket, not a quiet market.
 *
 * Pure: no React, no fetch, no clock. The caller supplies what the store holds.
 */
import { payloadTree, type DrillNode } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface NuclearSnapshotView {
  readonly severity: number | null;
  readonly level: string | null;
  readonly action: string | null;
  readonly confidence: number | null;
  readonly matchedTerms: number | null;
  readonly tradingPaused: boolean | null;
  readonly explanation: string | null;
}

export interface NuclearFeedView {
  readonly transport: string;
  readonly wsStatus: string;
  readonly received: number;
  readonly applied: number;
  readonly dropped: number;
  readonly lastDiagnosis: string | null;
  readonly connectedSince: number | null;
}

export interface NuclearGaugeView {
  readonly score: number | null;
  readonly label: string | null;
  readonly flashing: boolean | null;
}

export interface NuclearMonitorView {
  readonly state: 'loading' | 'error' | 'ready';
  readonly score: number | null;
  readonly outlook: string | null;
  readonly conflicts: number | null;
  readonly sanctions: number | null;
  readonly hotspots: number | null;
  readonly events: readonly {
    readonly title: string;
    readonly region: string;
    readonly severity: string;
    readonly risk: number;
    readonly status: string | null;
    readonly source: string | null;
  }[];
  readonly recommendations: readonly string[];
  readonly raw: unknown;
}

export interface NuclearChartView {
  readonly activeTimeframe: string;
  readonly bars1m: number;
  readonly bars5m: number;
  readonly bars1h: number;
  readonly price: { readonly bid: number; readonly ask: number; readonly mid: number; readonly spread: number; readonly source: string } | null;
}

export interface NuclearInput {
  readonly snapshot: NuclearSnapshotView;
  readonly feed: NuclearFeedView;
  readonly gauge: NuclearGaugeView;
  readonly monitor: NuclearMonitorView;
  readonly chart: NuclearChartView;
  readonly protection: {
    readonly protectedView: boolean;
    readonly tradingPaused: boolean | null;
    readonly killSwitch: boolean | null;
    readonly killSwitchReason: string | null;
  };
  /** The caller's own record of the snapshot as the socket delivered it, for the raw level. */
  readonly rawSnapshot: unknown;
  /** Fires the page's own explain panel open; an action, not a link. */
  readonly openExplain?: () => void;
  /** Sets the chart's timeframe on the page itself. */
  readonly setTimeframe?: (tf: '1m' | '5m' | '1h') => void;
}

const text = (v: unknown): string | null =>
  v === null || v === undefined || v === '' ? null : String(v);

const num = (v: number | null, digits = 2): string | number | null =>
  v === null || !Number.isFinite(v) ? null : Number(v.toFixed(digits));

const bool = (v: boolean | null): string | null => (v === null ? null : v ? 'yes' : 'no');

/** One record. `fields` are what the payload says; `note` carries why a value is absent. */
const record = (
  id: string,
  title: string,
  subtitle: string,
  kind: string,
  fields: DrillNode['fields'],
  children: readonly DrillNode[],
  measured = true,
): DrillNode => ({ id, title, subtitle, kind, fields, children, measured });

export const NUCLEAR_SCENE_ID = 'nuclear:root';

export function sceneFromNuclear(input: NuclearInput): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const { snapshot, feed, gauge, monitor, chart, protection } = input;
  const nodes: SpatialNode[] = [
    {
      id: 'nuclear:feed',
      label: 'Nuclear WS',
      kind: 'agent',
      position: { x: -2.4, y: 1.15, z: 0 },
      size: 11 + Math.min(5, feed.received / 4),
      metric: `${feed.transport} · ${feed.received} recv`,
    },
    {
      id: 'nuclear:snapshot',
      label: 'Supervisor',
      kind: 'dept',
      position: { x: 0, y: 1.15, z: 0.2 },
      size: 12 + Math.min(6, (snapshot.severity ?? 0) * 0.6),
      metric: snapshot.severity === null ? 'no snapshot' : `severity ${snapshot.severity}/10 · ${snapshot.level ?? '—'}`,
      measured: snapshot.severity !== null,
    },
    {
      id: 'nuclear:monitor',
      label: 'World monitor',
      kind: 'risk',
      position: { x: 2.4, y: 1.15, z: 0 },
      size: 11 + Math.min(7, (monitor.score ?? 0) / 14),
      metric:
        monitor.state === 'ready'
          ? `${monitor.score ?? '—'}/100 · ${monitor.outlook ?? '—'}`
          : monitor.state === 'error'
            ? 'read failed'
            : 'reading…',
      measured: monitor.state === 'ready',
    },
    {
      id: 'nuclear:chart',
      label: 'Chart',
      kind: 'action',
      position: { x: -2.4, y: -1.15, z: 0 },
      size: 10 + Math.min(6, (chart.bars1m + chart.bars5m + chart.bars1h) / 30),
      metric: `${chart.bars1m + chart.bars5m + chart.bars1h} bars · ${chart.activeTimeframe}`,
      measured: chart.bars1m + chart.bars5m + chart.bars1h > 0 || chart.price !== null,
    },
    {
      id: 'nuclear:gauge',
      label: 'Gauge',
      kind: 'dept',
      position: { x: 0, y: -1.15, z: 0 },
      size: 10 + Math.min(5, (gauge.score ?? 0) / 20),
      metric: gauge.score === null ? 'no gauge' : `${gauge.score}/100 · ${gauge.label ?? '—'}`,
      measured: gauge.score !== null,
    },
    {
      id: 'nuclear:protection',
      label: 'Protection',
      kind: 'agent',
      position: { x: 2.4, y: -1.15, z: 0 },
      size: 11,
      metric: protection.protectedView ? 'nuclear mode — trading halted' : 'normal mode',
      measured: true,
    },
  ];
  // No edges. `snapshot` and `monitor` answer the same question from different feeds and nothing
  // in the payloads relates them; an edge would say they had been compared.
  return { nodes, edges: [] };
}

export function drillFromNuclear(input: NuclearInput): DrillNode {
  const { snapshot, feed, gauge, monitor, chart, protection } = input;

  const monitorChildren: DrillNode[] = [];
  if (monitor.state === 'loading') {
    monitorChildren.push({
      id: 'nuclear:monitor:pending',
      title: 'Still reading',
      subtitle: 'the world monitor has not answered yet',
      kind: 'event',
      measured: false,
      leafReason: 'The assessment request is still in flight. An empty monitor is not a calm world.',
    });
  } else if (monitor.state === 'error') {
    monitorChildren.push({
      id: 'nuclear:monitor:failed',
      title: 'Read failed',
      subtitle: 'the world monitor did not answer',
      kind: 'event',
      measured: false,
      leafReason: 'The assessment endpoint failed. Nothing here is a zero: the score is unknown, not calm.',
    });
  } else {
    monitor.events.forEach((event, index) => {
      monitorChildren.push({
        id: `nuclear:monitor:event:${index}`,
        title: event.title,
        subtitle: `${event.region} · ${event.severity} · risk ${event.risk}`,
        kind: 'event',
        fields: [
          { key: 'region', label: 'region', value: event.region },
          { key: 'severity', label: 'severity', value: event.severity, tone: event.severity === 'critical' || event.severity === 'high' ? 'bad' : 'warn' },
          { key: 'risk', label: 'risk score', value: event.risk, mono: true },
          { key: 'status', label: 'status', value: event.status },
          { key: 'source', label: 'source', value: event.source, mono: true },
        ],
        children: [payloadTree('as recorded', event, `nuclear:monitor:event:${index}/raw`)],
      });
    });
    monitorChildren.push(payloadTree('as recorded', monitor.raw, 'nuclear:monitor/raw'));
  }

  const chartTimeframe = (tf: '1m' | '5m' | '1h', count: number): DrillNode => ({
    id: `nuclear:chart:${tf}`,
    title: tf,
    subtitle: count === 0 ? 'no bars on this timeframe' : `${count} bars`,
    kind: 'field',
    measured: count > 0,
    fields: [
      { key: 'bars', label: 'bars', value: count, mono: true },
      { key: 'active', label: 'selected', value: chart.activeTimeframe === tf ? 'yes' : 'no' },
    ],
    children: [],
    leafReason:
      count === 0
        ? 'The feed has sent no candles for this timeframe. An empty chart is a statement about the socket, not a quiet market.'
        : undefined,
    actions: input.setTimeframe
      ? [{ id: `nuclear:tf:${tf}`, label: `Show ${tf} here`, run: () => input.setTimeframe?.(tf) }]
      : [],
  });

  const chartBars = chart.bars1m + chart.bars5m + chart.bars1h;

  const root: DrillNode = {
    id: NUCLEAR_SCENE_ID,
    title: 'Nuclear risk',
    subtitle: 'two risk statements, one socket, and a chart that has nothing to draw',
    kind: 'dept',
    measured: true,
    fields: [
      {
        key: 'supervisor_severity',
        label: 'supervisor severity',
        value: snapshot.severity,
        mono: true,
        tone: (snapshot.severity ?? 0) >= 7 ? 'bad' : (snapshot.severity ?? 0) >= 4 ? 'warn' : 'ok',
        source: 'the supervisor status snapshot on /ws/nuclear',
      },
      {
        key: 'monitor_score',
        label: 'world monitor score',
        value: monitor.score,
        mono: true,
        tone: (monitor.score ?? 0) >= 70 ? 'bad' : (monitor.score ?? 0) >= 40 ? 'warn' : 'ok',
        source: 'GET /api/news/geopolitical/assessment',
      },
      {
        key: 'gauge_score',
        label: 'gauge score',
        value: gauge.score,
        mono: true,
        source: 'the store gauge, fed by the same socket',
      },
      { key: 'bars', label: 'candles received', value: chartBars, mono: true },
      { key: 'dropped', label: 'messages dropped', value: feed.dropped, mono: true, tone: feed.dropped > 0 ? 'warn' : 'ok' },
      { key: 'protected', label: 'nuclear mode', value: bool(protection.protectedView), mono: true },
    ],
    children: [
      record(
        'nuclear:snapshot',
        'Supervisor snapshot',
        snapshot.severity === null ? 'the socket has sent no snapshot' : `${snapshot.level ?? '—'} · severity ${snapshot.severity}/10`,
        'dept',
        [
          { key: 'severity', label: 'severity', value: snapshot.severity, mono: true },
          { key: 'level', label: 'level', value: snapshot.level },
          { key: 'action', label: 'action', value: snapshot.action, mono: true },
          { key: 'confidence', label: 'confidence', value: num(snapshot.confidence, 3), mono: true },
          { key: 'matched_terms', label: 'matched terms', value: snapshot.matchedTerms, mono: true },
          { key: 'trading_paused', label: 'trading paused', value: bool(snapshot.tradingPaused), tone: snapshot.tradingPaused ? 'bad' : 'ok' },
          { key: 'explanation', label: 'explanation', value: snapshot.explanation },
        ],
        [
          ...(input.rawSnapshot == null
            ? []
            : [payloadTree('as recorded', input.rawSnapshot, 'nuclear:snapshot/raw')]),
          {
            id: 'nuclear:snapshot:explain',
            title: 'Why the supervisor says this',
            subtitle: 'the page’s own explain panel',
            kind: 'action',
            measured: true,
            actions: input.openExplain
              ? [{ id: 'nuclear:open-explain', label: 'Open the explain panel', run: input.openExplain }]
              : [],
            leafReason: input.openExplain
              ? 'The panel opens on this page; nothing is fetched and no order is armed.'
              : 'The explain panel is not mounted on this page.',
          },
        ],
        snapshot.severity !== null,
      ),
      record(
        'nuclear:gauge',
        'Geopolitical gauge',
        gauge.score === null ? 'no gauge in the store' : `${gauge.score}/100 · ${gauge.label ?? '—'}`,
        'dept',
        [
          { key: 'score', label: 'score', value: gauge.score, mono: true },
          { key: 'label', label: 'label', value: gauge.label },
          { key: 'flashing', label: 'flashing', value: bool(gauge.flashing) },
        ],
        [payloadTree('as recorded', { score: gauge.score, label: gauge.label, flashing: gauge.flashing }, 'nuclear:gauge/raw')],
        gauge.score !== null,
      ),
      record(
        'nuclear:monitor',
        'World monitor',
        monitor.state === 'ready'
          ? `${monitor.score ?? '—'}/100 · ${monitor.outlook ?? '—'}`
          : monitor.state === 'error'
            ? 'read failed — the score is unknown'
            : 'still reading',
        'risk',
        [
          { key: 'global_risk', label: 'global risk', value: monitor.score, mono: true },
          { key: 'gold_outlook', label: 'gold outlook', value: monitor.outlook, mono: true },
          { key: 'conflicts', label: 'active conflicts', value: monitor.conflicts, mono: true },
          { key: 'sanctions', label: 'sanctions', value: monitor.sanctions, mono: true },
          { key: 'hotspots', label: 'hotspots', value: monitor.hotspots, mono: true },
          { key: 'events', label: 'key events', value: monitor.events.length, mono: true },
          {
            key: 'not_compared',
            label: 'compared with supervisor',
            value: 'no',
            tone: 'warn',
            source: 'no payload relates the two scores; the board draws no edge and does not average them',
          },
        ],
        monitorChildren,
        monitor.state === 'ready',
      ),
      record(
        'nuclear:feed',
        'Nuclear socket',
        `${feed.transport} · ${feed.received} received · ${feed.dropped} dropped`,
        'agent',
        [
          { key: 'transport', label: 'transport', value: feed.transport, mono: true },
          { key: 'ws', label: 'socket', value: feed.wsStatus, mono: true },
          { key: 'received', label: 'received', value: feed.received, mono: true },
          { key: 'applied', label: 'applied', value: feed.applied, mono: true },
          { key: 'dropped', label: 'dropped', value: feed.dropped, mono: true, tone: feed.dropped > 0 ? 'warn' : 'ok' },
          { key: 'diagnosis', label: 'last diagnosis', value: feed.lastDiagnosis },
          {
            key: 'connected_since',
            label: 'connected since',
            value: feed.connectedSince === null ? null : new Date(feed.connectedSince).toISOString(),
            mono: true,
          },
        ],
        [
          payloadTree(
            'as recorded',
            {
              transport: feed.transport,
              wsStatus: feed.wsStatus,
              received: feed.received,
              applied: feed.applied,
              dropped: feed.dropped,
              lastDiagnosis: feed.lastDiagnosis,
              connectedSince: feed.connectedSince,
            },
            'nuclear:feed/raw',
          ),
        ],
        true,
      ),
      record(
        'nuclear:chart',
        'Chart',
        chartBars === 0 ? 'no candles — the feed sent none' : `${chartBars} candles across three timeframes`,
        'action',
        [
          { key: 'timeframe', label: 'selected', value: chart.activeTimeframe, mono: true },
          { key: '1m', label: '1m bars', value: chart.bars1m, mono: true },
          { key: '5m', label: '5m bars', value: chart.bars5m, mono: true },
          { key: '1h', label: '1h bars', value: chart.bars1h, mono: true },
          { key: 'bid', label: 'bid', value: chart.price ? num(chart.price.bid, 5) : null, mono: true },
          { key: 'ask', label: 'ask', value: chart.price ? num(chart.price.ask, 5) : null, mono: true },
          { key: 'source', label: 'price source', value: chart.price?.source ?? null, mono: true },
        ],
        [chartTimeframe('1m', chart.bars1m), chartTimeframe('5m', chart.bars5m), chartTimeframe('1h', chart.bars1h)],
        chartBars > 0 || chart.price !== null,
      ),
      record(
        'nuclear:protection',
        'Protection state',
        protection.protectedView ? 'nuclear mode — all trading halted' : 'normal mode',
        'agent',
        [
          { key: 'protected_view', label: 'protected view', value: bool(protection.protectedView) },
          { key: 'trading_paused', label: 'trading paused', value: bool(protection.tradingPaused), tone: protection.tradingPaused ? 'bad' : 'ok' },
          { key: 'kill_switch', label: 'kill switch', value: bool(protection.killSwitch), tone: protection.killSwitch ? 'bad' : 'ok' },
          { key: 'kill_reason', label: 'kill reason', value: protection.killSwitchReason },
          {
            key: 'order_path',
            label: 'order path from this page',
            value: 'none',
            tone: 'ok',
            source: 'the board reads the store and opens panels; it cannot arm, release or send anything',
          },
        ],
        [],
        true,
      ),
    ],
  };

  // A leaf that has neither children, a reason nor an action is a bug in the caller's tree.
  return root;
}

/** The sentence the canvas carries for a screen reader — and the one the proof asserts. */
export function describeNuclear(input: NuclearInput): string {
  const { snapshot, feed, gauge, monitor, chart, protection } = input;
  const parts = [
    `supervisor ${snapshot.severity === null ? 'no snapshot' : `${snapshot.severity}/10 ${snapshot.level ?? ''}`.trim()}`,
    `world monitor ${monitor.state === 'ready' ? `${monitor.score ?? '—'}/100 ${monitor.outlook ?? ''}`.trim() : monitor.state}`,
    `gauge ${gauge.score ?? '—'}/100`,
    `${feed.received} received, ${feed.dropped} dropped`,
    `${chart.bars1m + chart.bars5m + chart.bars1h} candles`,
    protection.protectedView ? 'trading halted' : 'trading not in nuclear mode',
  ];
  return `Nuclear risk: ${parts.join(' · ')}. No edge is drawn: nothing compares the two risk scores.`;
}

export { text };
