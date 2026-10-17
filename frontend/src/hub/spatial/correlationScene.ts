/**
 * correlationScene.ts — `/correlation` as a graph of what was asked, what answered, and what is missing.
 *
 * The page's honest state is an empty matrix. That is not a blank page: the response names the
 * window it was asked for, the five symbols it was asked about, the one symbol it found history
 * for, and the four remedies. The board draws exactly that — a request, a universe, the symbols
 * that could not be correlated, and the COT report from its own endpoint, which is present.
 *
 * No edge is drawn between two symbols: no pair was measured, so no relation exists to draw.
 * The COT series is deliberately unconnected to the matrix — the payloads never compared them.
 *
 * Pure: no React, no fetch, no clock.
 */
import { payloadTree, type DrillNode } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export type CorrelationStatus = 'loading' | 'error' | 'ready';

export interface CotView {
  /** True only when the report carries a date and is not marked unavailable. */
  readonly available: boolean;
  readonly unavailable: boolean;
  readonly stale: boolean;
  readonly reportDate: string | null;
  readonly sentiment: string | null;
  readonly strength: string | null;
  readonly netLong: number | null;
  readonly longs: number | null;
  readonly shorts: number | null;
  readonly weeklyChange: number | null;
  readonly source: string | null;
  readonly note: string | null;
}

export interface CorrelationInput {
  readonly state: CorrelationStatus;
  readonly error: string | null;
  readonly window: number;
  readonly symbols: readonly string[];
  readonly matrix: Readonly<Record<string, Readonly<Record<string, number>>>>;
  readonly missing: readonly string[];
  readonly insights: readonly string[];
  readonly note: string | null;
  readonly updatedAt: string | null;
  readonly raw: unknown;
  readonly cot: CotView | null;
  readonly cotError: string | null;
  readonly cotRaw: unknown;
  readonly onWindow: (window: number) => void;
  readonly onReload: () => void;
}

export const CORRELATION_ROOT_ID = 'correlation:root';

/** Ordered pairs the matrix actually carries a finite value for. */
export function measuredPairs(matrix: Readonly<Record<string, Readonly<Record<string, number>>>>): number {
  let n = 0;
  for (const row of Object.values(matrix)) {
    for (const value of Object.values(row ?? {})) {
      if (typeof value === 'number' && Number.isFinite(value)) n += 1;
    }
  }
  return n;
}

const fmt = (v: number | null): number | null =>
  v === null || !Number.isFinite(v) ? null : Number(v.toFixed(4));

export function sceneFromCorrelation(input: CorrelationInput): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const { state, window: win, symbols, missing, cot, insights } = input;
  const measuredSymbols = symbols.length;

  const nodes: SpatialNode[] = [
    {
      id: 'correlation:request',
      label: 'Request',
      kind: 'action',
      position: { x: -2.6, y: 0.9, z: 0 },
      size: 10 + Math.min(5, win / 30),
      metric: `GET correlation · window ${win}d`,
      measured: true,
    },
    {
      id: 'correlation:universe',
      label: 'Universe',
      kind: 'dept',
      position: { x: 0, y: 0.9, z: 0.15 },
      size: 11 + Math.min(7, (missing.length + measuredSymbols) * 0.7),
      metric: `${measuredSymbols} measured · ${missing.length} without history`,
      measured: state === 'ready',
    },
    {
      id: 'correlation:cot',
      label: 'COT report',
      kind: 'agent',
      position: { x: 2.6, y: 0.9, z: 0 },
      size: 10 + Math.min(7, Math.log10(Math.abs(cot?.netLong ?? 0) + 1) * 1.6),
      metric: cot
        ? cot.available
          ? `${cot.sentiment ?? '—'} · net ${cot.netLong ?? '—'}`
          : 'unavailable — zeros are placeholders'
        : input.cotError
          ? 'read failed'
          : 'not reported',
      measured: cot?.available === true,
    },
    {
      id: 'correlation:insights',
      label: 'Insights',
      kind: 'event',
      position: { x: -1.3, y: -1.0, z: 0 },
      size: 9 + Math.min(6, insights.length),
      metric: `${insights.length} from the server`,
      measured: state === 'ready',
    },
  ];

  // Each requested symbol sits on an arc under the universe. Its size is whether history exists —
  // the one fact the payload states about it.
  missing.forEach((symbol, index) => {
    const t = missing.length === 1 ? 0.5 : index / (missing.length - 1);
    nodes.push({
      id: `correlation:symbol:${symbol}`,
      label: symbol,
      kind: measuredSymbols > 0 ? 'risk' : 'default',
      position: { x: -2.2 + t * 4.4, y: -1.0, z: index % 2 === 0 ? -0.2 : 0.2 },
      size: 7,
      metric: 'no OHLCV history',
      measured: false,
    });
  });

  const edges: SpatialEdge[] = [
    // The response's own `window` is the request's parameter: provenance, not decoration.
    { from: 'correlation:request', to: 'correlation:universe', kind: `window ${win} answered` },
  ];
  for (const symbol of missing) {
    edges.push({ from: 'correlation:universe', to: `correlation:symbol:${symbol}`, kind: 'named in symbols_missing_data' });
  }
  // No COT edge and no symbol-to-symbol edge: neither payload relates them.
  return { nodes, edges };
}

export function drillFromCorrelation(input: CorrelationInput): DrillNode {
  const { state, error, window: win, symbols, missing, insights, note, updatedAt, raw, cot, cotError, cotRaw, matrix } = input;
  const pairs = measuredPairs(matrix);

  const windowNode: DrillNode = {
    id: 'correlation:window',
    title: 'Window',
    subtitle: `${win} days — the request's only parameter`,
    kind: 'action',
    measured: true,
    fields: [
      { key: 'window', label: 'window', value: win, mono: true },
      { key: 'updated_at', label: 'answered at', value: updatedAt, mono: true },
      { key: 'pairs', label: 'pairs measured', value: pairs, mono: true },
    ],
    children: [],
    leafReason:
      'Choosing a window re-reads the endpoint on this page. No window changes what history exists: the same five symbols were absent at every window tried.',
    actions: [14, 30, 60, 90].map((days) => ({
      id: `correlation:window:${days}`,
      label: days === win ? `Reading ${days}d now` : `Read ${days}d here`,
      disabledReason: days === win ? 'This is the window currently answered.' : undefined,
      run: () => input.onWindow(days),
    })),
  };

  const requestNode: DrillNode = {
    id: 'correlation:request',
    title: 'Correlation request',
    subtitle: `GET /api/advanced/correlation?window=${win}`,
    kind: 'action',
    measured: true,
    fields: [
      { key: 'endpoint', label: 'endpoint', value: '/api/advanced/correlation', mono: true },
      { key: 'window', label: 'window', value: win, mono: true },
      { key: 'status', label: 'state', value: state, mono: true, tone: state === 'error' ? 'bad' : 'ok' },
      { key: 'symbols', label: 'symbols measured', value: symbols.length, mono: true },
      { key: 'missing', label: 'symbols without history', value: missing.length, mono: true, tone: missing.length > 0 ? 'warn' : 'ok' },
      { key: 'note', label: 'server note', value: note },
    ],
    children: [
      {
        id: 'correlation:request:reload',
        title: 'Read again',
        subtitle: 'the page’s own retry, from this record',
        kind: 'action',
        measured: true,
        actions: [{ id: 'correlation:reload', label: 'Read the endpoint again', run: () => input.onReload() }],
        leafReason: 'Re-issues the same request from this page. It cannot create history the data layer does not hold.',
      },
      ...(raw == null ? [] : [payloadTree('as recorded', raw, 'correlation:request/raw')]),
    ],
  };

  const universeNode: DrillNode = {
    id: 'correlation:universe',
    title: 'Universe',
    subtitle: `${symbols.length} measured · ${missing.length} named without history`,
    kind: 'dept',
    measured: state === 'ready',
    fields: [
      { key: 'requested', label: 'requested', value: symbols.length + missing.length, mono: true },
      { key: 'measured', label: 'measured', value: symbols.length, mono: true, tone: symbols.length > 0 ? 'ok' : 'warn' },
      { key: 'missing', label: 'without history', value: missing.length, mono: true, tone: 'warn' },
      { key: 'pairs', label: 'pairs measured', value: pairs, mono: true },
    ],
    children: missing.map((symbol) => ({
      id: `correlation:symbol:${symbol}`,
      title: symbol,
      subtitle: 'named in symbols_missing_data — no OHLCV history',
      kind: 'risk',
      measured: false,
      fields: [
        { key: 'symbol', label: 'symbol', value: symbol, mono: true },
        { key: 'in_matrix', label: 'in matrix', value: 'no', tone: 'warn' },
        { key: 'in_missing', label: 'in symbols_missing_data', value: 'yes' },
        { key: 'pairs', label: 'pairs with it', value: 0, mono: true },
      ],
      children: [
        payloadTree(
          'as recorded',
          { symbol, in_matrix: false, in_symbols_missing_data: true, pairs_measured: 0 },
          `correlation:symbol:${symbol}/raw`,
        ),
      ],
    })),
  };

  const insightsNode: DrillNode = {
    id: 'correlation:insights',
    title: 'Insights',
    subtitle: `${insights.length} returned`,
    kind: 'event',
    measured: state === 'ready',
    fields: [{ key: 'count', label: 'insights', value: insights.length, mono: true }],
    children: insights.map((text, index) => ({
      id: `correlation:insight:${index}`,
      title: text,
      subtitle: `insight ${index + 1} of ${insights.length}`,
      kind: 'event',
      measured: true,
      fields: [{ key: 'text', label: 'text', value: text }],
      children: [],
      leafReason: 'An insight is a sentence the server composed; it carries no further record.',
    })),
    leafReason:
      insights.length === 0
        ? 'The server returned no insights because it measured no pair. An empty list is the honest result; the page does not invent one.'
        : undefined,
  };

  const cotNode: DrillNode = cot && cot.available
    ? {
        id: 'correlation:cot',
        title: 'CFTC COT — gold',
        subtitle: `${cot.sentiment ?? '—'} · ${cot.strength ?? '—'} · report ${cot.reportDate ?? '—'}`,
        kind: 'agent',
        measured: true,
        fields: [
          { key: 'sentiment', label: 'sentiment', value: cot.sentiment, mono: true, tone: cot.sentiment === 'BULLISH' ? 'ok' : 'bad' },
          { key: 'strength', label: 'strength', value: cot.strength },
          { key: 'net_long', label: 'net speculator long', value: fmt(cot.netLong), mono: true },
          { key: 'longs', label: 'long positions', value: cot.longs, mono: true },
          { key: 'shorts', label: 'short positions', value: cot.shorts, mono: true },
          { key: 'weekly', label: 'weekly change', value: fmt(cot.weeklyChange), mono: true },
          { key: 'report_date', label: 'report date', value: cot.reportDate, mono: true },
          { key: 'source', label: 'source', value: cot.source, mono: true },
          {
            key: 'compared',
            label: 'compared with the matrix',
            value: 'no',
            tone: 'warn',
            source: 'the two endpoints are read independently; the board draws no edge between them',
          },
        ],
        children: [
          {
            id: 'correlation:cot:figures',
            title: 'Figures',
            subtitle: 'the numbers, before any sentence about them',
            kind: 'field',
            measured: true,
            fields: [
              { key: 'net', label: 'net', value: cot.netLong, mono: true },
              { key: 'long', label: 'long', value: cot.longs, mono: true },
              { key: 'short', label: 'short', value: cot.shorts, mono: true },
            ],
            children: cotRaw == null ? [] : [payloadTree('as recorded', cotRaw, 'correlation:cot/raw')],
            leafReason:
              cotRaw == null
                ? 'The endpoint answered, but its payload was not retained by the page.'
                : undefined,
          },
        ],
      }
    : {
        id: 'correlation:cot',
        title: 'CFTC COT — gold',
        subtitle: cot ? 'unavailable — the zeros in the payload are placeholders' : cotError ? 'read failed' : 'not reported',
        kind: 'agent',
        measured: false,
        fields: [
          { key: 'unavailable', label: 'unavailable', value: cot ? 'yes' : null, tone: 'warn' },
          { key: 'stale', label: 'stale', value: cot ? (cot.stale ? 'yes' : 'no') : null, tone: cot?.stale ? 'warn' : 'ok' },
          { key: 'report_date', label: 'report date', value: cot?.reportDate || null, mono: true },
          { key: 'error', label: 'reason', value: cotError },
          { key: 'note', label: 'server note', value: cot?.note ?? null },
          {
            key: 'zeros',
            label: 'net long printed by the payload',
            value: cot?.netLong ?? null,
            mono: true,
            tone: 'warn',
            source: 'the endpoint sent 0 while marking itself unavailable — a placeholder, not a flat market',
          },
        ],
        children: [],
        leafReason: cot
          ? cot.note ?? 'The report is marked unavailable. Its zeros are placeholders, not positions.'
          : cotError
            ? 'The COT endpoint failed. This card is the only thing that changes; the correlation request is separate.'
            : 'The COT endpoint returned no report.',
      };

  return {
    id: CORRELATION_ROOT_ID,
    title: 'Correlation & sentiment',
    subtitle: `${state === 'error' ? 'the read failed' : `${symbols.length} measured · ${missing.length} without history · ${insights.length} insights`}`,
    kind: 'dept',
    measured: state === 'ready',
    fields: [
      { key: 'window', label: 'window', value: win, mono: true },
      { key: 'measured', label: 'symbols measured', value: symbols.length, mono: true, tone: symbols.length > 0 ? 'ok' : 'warn' },
      { key: 'missing', label: 'without OHLCV', value: missing.length, mono: true, tone: 'warn' },
      { key: 'pairs', label: 'pairs', value: pairs, mono: true },
      { key: 'insights', label: 'insights', value: insights.length, mono: true },
      { key: 'updated', label: 'answered at', value: updatedAt, mono: true },
      // Absent when there is no error: a null on the root would be listed as an unmeasured
      // figure beside six measured ones, and "no error" would read as a missing value.
      ...(error === null ? [] : [{ key: 'error', label: 'read error', value: error, tone: 'bad' as const }]),
    ],
    children: [requestNode, windowNode, universeNode, insightsNode, cotNode],
  };
}

export function describeCorrelation(input: CorrelationInput): string {
  const { state, error, window: win, symbols, missing, insights, cot, matrix } = input;
  const pairs = measuredPairs(matrix);
  if (state === 'error') {
    return `Correlation: the read failed — ${error ?? 'no reason returned'}. Nothing is drawn as zero.`;
  }
  if (state === 'loading') {
    return `Correlation: reading the ${win}-day window. No figure is a zero until the endpoint answers.`;
  }
  return (
    `Correlation: window ${win} days · ${symbols.length} symbols measured · ${missing.length} without OHLCV · ` +
    `${pairs} pairs · ${insights.length} insights · COT ${cot ? (cot.available ? `${cot.sentiment ?? '—'} net ${cot.netLong ?? '—'}` : 'marked unavailable — zeros are placeholders') : 'not reported'}. ` +
    'No pair was measured, so no relation is drawn between two symbols.'
  );
}
