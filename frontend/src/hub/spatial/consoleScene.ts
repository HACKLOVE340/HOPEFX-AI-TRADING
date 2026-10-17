/**
 * consoleScene.ts — the console's sources, as records instead of a strip of badges.
 *
 * The Command Center polls nine authoritative slices (`useAICommandCenter`). A strip that says
 * "ML health: READY" cannot be interrogated: it does not name the endpoint, the age of the read, the
 * shape of the payload, or the reason a slice is degraded. This adapter turns each slice into a node
 * whose size is the payload it carries and whose status is the console's own, and a drill tree in
 * which every source opens to its endpoint, its last read, the payload exactly as returned, and —
 * when it returned nothing — a floor that says so.
 *
 * No edge is drawn. The console knows which endpoint feeds which slice, but it has no verified
 * record of one slice delegating to another, and a guessed relation on a trust surface is worse than
 * no relation at all.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialNode } from './SpatialScene';

export interface SourceSlice {
  readonly data?: unknown;
  readonly status: string;
  readonly source: string;
  readonly updatedAt?: number;
  readonly error?: string;
}

export type SourceMap = Readonly<Record<string, SourceSlice>>;

export interface ConsoleActions {
  readonly refresh: () => void;
}

/** Human names and the endpoint each slice is read from. Order is the console's own poll order. */
export const SOURCE_META: ReadonlyArray<{ id: string; name: string; endpoint: string }> = [
  { id: 'prices', name: 'Market data', endpoint: 'GET /api/trading/prices' },
  { id: 'brain', name: 'Brain state', endpoint: 'GET /api/trading/brain-state' },
  { id: 'risk', name: 'Risk gate', endpoint: 'GET /api/trading/risk' },
  { id: 'mlHealth', name: 'ML health', endpoint: 'GET /api/ml/health' },
  { id: 'dataHealth', name: 'Data layer', endpoint: 'GET /api/data-layer/health' },
  { id: 'symbols', name: 'Instruments', endpoint: 'GET /api/trading/symbols' },
  { id: 'teams', name: 'Teams', endpoint: 'GET /api/accounts/teams' },
  { id: 'backtests', name: 'Backtests', endpoint: 'GET /api/backtesting/list' },
  { id: 'walkForward', name: 'Walk-forward', endpoint: 'GET /api/backtesting/walk-forward' },
];

const field = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

/** What the payload is, in one shape: never a count that pretends to be a measurement. */
export function shapeOf(data: unknown): { kind: string; count: number | null } {
  if (Array.isArray(data)) return { kind: 'array', count: data.length };
  if (data && typeof data === 'object') return { kind: 'record', count: Object.keys(data as Record<string, unknown>).length };
  if (data === undefined || data === null) return { kind: 'nothing', count: null };
  return { kind: typeof data, count: null };
}

const ageSeconds = (updatedAt: number | undefined, now: number): number | null =>
  typeof updatedAt === 'number' && updatedAt > 0 ? Math.max(0, Math.round((now - updatedAt) / 1000)) : null;

const ageLabel = (updatedAt: number | undefined, now: number): string => {
  const age = ageSeconds(updatedAt, now);
  return age === null ? 'never read' : age < 90 ? `${age}s ago` : `${Math.round(age / 60)}m ago`;
};

/** The nodes: every slice, sized by what it returned, toned by whether it answered. */
export function sceneFromConsole(sources: SourceMap, now: number): { nodes: SpatialNode[]; edges: [] } {
  const present = SOURCE_META.filter((meta) => sources[meta.id]);
  const nodes: SpatialNode[] = present.map((meta, index) => {
    const slice = sources[meta.id] as SourceSlice;
    const shape = shapeOf(slice.data);
    const answered = slice.status === 'ready' && shape.kind !== 'nothing';
    const angle = (-Math.PI / 2) + (index / Math.max(1, present.length)) * Math.PI * 2;
    return {
      id: `source:${meta.id}`,
      label: meta.name,
      kind: slice.status === 'degraded' ? 'risk' : 'source',
      position: { x: Math.cos(angle) * 1.25, y: Math.sin(angle) * 1.0, z: (index % 3) * 0.12 },
      size: answered ? Math.min(18, 8 + (shape.count ?? 0) * 0.35) : 6,
      metric: slice.status === 'ready' ? `ready · ${ageLabel(slice.updatedAt, now)}` : `${slice.status} · no answer`,
      measured: answered,
    };
  });
  return { nodes, edges: [] };
}

/** The tree: console → source → payload → key → value, all the way down. */
export function drillFromConsole(sources: SourceMap, now: number, actions: ConsoleActions): DrillNode {
  const present = SOURCE_META.filter((meta) => sources[meta.id]);
  const statuses = present.map((meta) => sources[meta.id]?.status ?? 'loading');
  const ready = statuses.filter((status) => status === 'ready').length;
  const degraded = statuses.filter((status) => status === 'degraded').length;

  const sourceNode = (meta: { id: string; name: string; endpoint: string }): DrillNode => {
    const slice = sources[meta.id] as SourceSlice;
    const shape = shapeOf(slice.data);
    const answered = slice.status === 'ready' && shape.kind !== 'nothing';
    const id = `source:${meta.id}`;
    return {
      id,
      title: meta.name,
      subtitle: `${slice.status} · ${meta.endpoint} · ${ageLabel(slice.updatedAt, now)}`,
      kind: 'source',
      measured: answered,
      fields: [
        field('endpoint', 'endpoint', meta.endpoint, { mono: true }),
        field('state', 'state', slice.status, { tone: slice.status === 'degraded' ? 'bad' : answered ? 'ok' : 'warn' }),
        field('read', 'last read', slice.updatedAt ? new Date(slice.updatedAt).toISOString() : null, { mono: true }),
        field('shape', 'payload', shape.kind === 'nothing' ? null : `${shape.kind}${shape.count === null ? '' : ` · ${shape.count}`}`, {
          source: shape.kind === 'nothing' ? 'the source returned no payload' : undefined,
        }),
        field('error', 'error', slice.error ?? null, { tone: slice.error ? 'bad' : undefined }),
      ],
      children: [
        payloadTree('as recorded', slice.data ?? { state: slice.status, error: slice.error ?? null }, `${id}/raw`),
      ],
      leafReason: answered
        ? undefined
        : slice.status === 'degraded'
          ? `The console could not read ${meta.endpoint}. This record is the refusal — not a zero and not a stale figure.`
          : `No payload has arrived from ${meta.endpoint} yet. The record keeps the state rather than printing a figure that was never measured.`,
    };
  };

  return {
    id: 'console',
    title: 'Command center',
    subtitle: `${present.length} sources · ${ready} ready · ${degraded} degraded`,
    kind: 'console',
    measured: true,
    fields: [
      field('sources', 'sources polled', present.length, { mono: true }),
      field('ready', 'ready', ready, { mono: true, tone: ready === present.length ? 'ok' : undefined }),
      field('degraded', 'degraded', degraded, { mono: true, tone: degraded ? 'bad' : undefined }),
      field('loading', 'loading', statuses.filter((status) => status === 'loading').length, { mono: true }),
      field('edges', 'relations drawn', 0, {
        mono: true,
        source: 'no slice has a verified record of delegating to another, so the mesh draws no edges',
      }),
    ],
    // Grouped by the state the console measured, so the walk has a level that is itself a record:
    // console → Ready/Degraded → source → payload → key. The groups are derived from `status`, not
    // typed by hand, and an empty group is not drawn.
    children: (['ready', 'degraded', 'loading'] as const).flatMap((state): DrillNode[] => {
      const members = present.filter((meta) => sources[meta.id]?.status === state);
      if (members.length === 0) return [];
      const title = state === 'ready' ? 'Ready' : state === 'degraded' ? 'Degraded' : 'Loading';
      return [{
        id: `console:group:${state}`,
        title,
        subtitle: `${members.length} source${members.length === 1 ? '' : 's'}`,
        kind: 'group',
        measured: state !== 'loading',
        fields: [field('count', 'sources', members.length, { mono: true }), field('state', 'state', state)],
        children: members.map(sourceNode),
      }];
    }),
    leafReason: undefined,
    actions: [{ id: 'refresh', label: 'Re-read all', run: () => actions.refresh() }],
  };
}
