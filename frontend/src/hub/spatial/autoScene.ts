/**
 * autoScene.ts — a board for any payload, from a description of the read that produced it.
 *
 * The hand-written boards (registry, orders, wallet, P&L, replay, control room, nuclear,
 * correlation) each carry an opinion about their domain. That opinion is why they are good, and
 * also why forty other routes still had none: every one needed its own scene before it could be
 * used. That is a structural bottleneck, not a shortage of effort.
 *
 * This module removes it. Given the endpoints a page already reads — their state, their errors and
 * the payloads — it builds the same shape every other board has: a request node per source, one
 * node per top-level group, and a drill that reaches the exchange that produced the figure
 * (`hub/spatial/provenance.ts`), then the body, then the group, then the record, then the field.
 * Depth is at least five for an object payload and at least four for an empty one, because the
 * exchange is always there.
 *
 * Honesty rules, unchanged: an error is not an empty list, an empty list is not a failure, a null
 * is the source not answering, and every number in the annotations is read from the payload.
 */
import { payloadTree, type DrillAction, type DrillNode } from './drill';
import { exchangeDrill, latestExchange } from './provenance';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

/**
 * What a source is doing.
 *
 * `refused` exists because an answer that says *no* is not a failure: `/api/auth/me` answers a
 * stranger with `401 Not authenticated`, and that is the platform working correctly. Painting it as
 * a risk (the language reserved for a read that did not complete) tells the reader something false.
 */
export type SourceState = 'loading' | 'error' | 'refused' | 'ready';

export interface AutoSource {
  /** Stable slug — used for ids, so it must not change between renders. */
  readonly id: string;
  /** What the page calls this feed. */
  readonly label: string;
  /** The path the instrumented client called, without the host — e.g. `/api/calendar/high-impact`. */
  readonly endpoint: string;
  readonly params?: Readonly<Record<string, string | number>>;
  readonly state: SourceState;
  readonly error?: string | null;
  readonly payload: unknown;
  /** An optional sentence the server returned with the payload. */
  readonly note?: string | null;
}

export interface AutoBoardConfig {
  readonly id: string;
  readonly title: string;
  readonly subtitle?: string;
  readonly sources: readonly AutoSource[];
  readonly reload?: () => void;
}

type Entries = readonly (readonly [string, unknown])[];

/** Top-level groups of a payload. Objects and arrays expose their entries; anything else is one value. */
export function groupsOf(payload: unknown): Entries {
  if (Array.isArray(payload)) return payload.map((item, index) => [String(index), item] as const);
  if (payload && typeof payload === 'object') return Object.entries(payload as Record<string, unknown>);
  if (payload === undefined) return [];
  return [['value', payload] as const];
}

export function shapeSentence(payload: unknown): string {
  if (payload === undefined) return 'no payload';
  if (payload === null) return 'null — the source returned no value';
  if (Array.isArray(payload)) return `array · ${payload.length} entries`;
  if (typeof payload === 'object') return `object · ${Object.keys(payload as Record<string, unknown>).length} fields`;
  return `${typeof payload} · ${String(payload)}`;
}

/** How many records a group holds, when it holds any. Used for the node's radius — never for a claim. */
function groupWeight(value: unknown): number {
  if (Array.isArray(value)) return value.length;
  if (value && typeof value === 'object') return Object.keys(value as Record<string, unknown>).length;
  return 1;
}

const sourcePrefix = (config: AutoBoardConfig, source: AutoSource): string => `auto:${config.id}:${source.id}`;

/**
 * The exchange this source may claim. A path is not unique to one read: the same endpoint was
 * called by another page, earlier. So the claim is narrowed by the state the page is in — a ready
 * source owns the last success, a failed one owns the last failure, and a source still waiting owns
 * nothing at all, because no answer has arrived to attribute.
 */
function exchangeFor(source: AutoSource) {
  if (source.state === 'ready') return latestExchange(source.endpoint, (e) => e.ok);
  if (source.state === 'error' || source.state === 'refused') return latestExchange(source.endpoint, (e) => !e.ok);
  return null;
}

export function sceneFromAuto(config: AutoBoardConfig): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const nodes: SpatialNode[] = [];
  const edges: SpatialEdge[] = [];
  const count = Math.max(1, config.sources.length);

  config.sources.forEach((source, index) => {
    const t = count === 1 ? 0.5 : index / (count - 1);
    const hubX = -2.4 + t * 4.8;
    const prefix = sourcePrefix(config, source);
    const exchange = exchangeFor(source);
    const groups = groupsOf(source.payload);

    nodes.push({
      id: prefix,
      label: source.label,
      kind: source.state === 'error' ? 'risk' : source.state === 'refused' ? 'field' : 'dept',
      position: { x: hubX, y: 1.05, z: 0 },
      size: 11 + Math.min(6, Math.sqrt(Math.max(1, groupWeight(source.payload)))),
      metric:
        source.state === 'error'
          ? 'read failed'
          : source.state === 'refused'
            ? `refused${exchange?.status ? ` · ${exchange.status}` : ''}`
            : source.state === 'loading'
              ? 'reading…'
              : exchange
              ? `${exchange.status ?? '—'} · ${exchange.durationMs ?? '—'} ms · ${shapeSentence(source.payload)}`
              : shapeSentence(source.payload),
      measured: source.state === 'ready',
    });

    groups.forEach(([key, value], position) => {
      const spread = Math.min(1.1, 4.8 / Math.max(2, groups.length));
      const x = hubX + (position - (groups.length - 1) / 2) * (spread * 0.55);
      const id = `${prefix}:g:${key}`;
      nodes.push({
        id,
        label: key,
        kind: Array.isArray(value) ? 'event' : value && typeof value === 'object' ? 'agent' : 'field',
        position: { x, y: -0.85 - (position % 2) * 0.35, z: 0.15 },
        size: 6 + Math.min(5, Math.sqrt(Math.max(1, groupWeight(value)))),
        metric: shapeSentence(value),
        measured: source.state === 'ready',
      });
      edges.push({
        from: prefix,
        to: id,
        kind: source.state === 'error' ? 'named in the failure' : `returned in the body`,
      });
    });

    // A source that failed draws no children: an invented group under a failed read is a claim.
    if (source.state === 'error') {
      nodes.push({
        id: `${prefix}:failed`,
        label: 'Read failed',
        kind: 'risk',
        position: { x: hubX, y: -0.9, z: 0 },
        size: 8,
        metric: source.error ? source.error.slice(0, 60) : 'no reason returned',
        measured: false,
      });
      edges.push({ from: prefix, to: `${prefix}:failed`, kind: 'the request did not answer' });
    }
  });

  return { nodes, edges };
}

function sourceNode(config: AutoBoardConfig, source: AutoSource): DrillNode {
  const prefix = sourcePrefix(config, source);
  const exchange = exchangeFor(source);
  const params = source.params ? Object.entries(source.params) : [];
  const groups = groupsOf(source.payload);
  const error = source.error ?? null;

  const exchangeNode = exchangeDrill(exchange, `${prefix}:ex`, source.payload);

  const payloadNode: DrillNode = {
    id: `${prefix}:payload`,
    title: 'Body as received',
    subtitle: shapeSentence(source.payload),
    kind: 'record',
    measured: source.state === 'ready',
    fields: [
      { key: 'shape', label: 'shape', value: shapeSentence(source.payload) },
      { key: 'groups', label: 'top-level groups', value: groups.length, mono: true },
      { key: 'bytes', label: 'bytes', value: exchange?.bytes ?? null, mono: true },
      { key: 'note', label: 'server note', value: source.note ?? null },
    ],
    children:
      source.state === 'error'
        ? []
        : groups.length === 0
          ? []
          : [payloadTree('payload', source.payload, `${prefix}:payload:tree`)],
    leafReason:
      source.state === 'error'
        ? 'The read failed, so there is no body to open. The error is the record.'
        : source.payload === undefined
          ? 'No payload has arrived yet. Loading is not an empty result.'
          : groups.length === 0
            ? 'The payload is an empty container. That is a real answer — zero records — and not the same as a failed read.'
            : undefined,
  };

  return {
    id: prefix,
    title: source.label,
    subtitle:
      source.state === 'error'
        ? `read failed — ${error ?? 'no reason returned'}`
        : source.state === 'refused'
          ? `refused — ${error ?? 'the server said no'}`
          : source.state === 'loading'
            ? 'still reading'
            : `${source.endpoint} → ${shapeSentence(source.payload)}`,
    kind: source.state === 'error' ? 'risk' : 'dept',
    measured: source.state === 'ready',
    fields: [
      { key: 'endpoint', label: 'endpoint', value: source.endpoint, mono: true },
      { key: 'params', label: 'parameters', value: params.length ? params.map(([k, v]) => `${k}=${v}`).join('&') : null, mono: true },
      { key: 'state', label: 'state', value: source.state, mono: true, tone: source.state === 'error' ? 'bad' : source.state === 'refused' ? 'warn' : 'ok' },
      { key: 'status', label: 'http status', value: exchange?.status ?? null, mono: true },
      { key: 'duration', label: 'duration', value: exchange?.durationMs ?? null, mono: true },
      { key: 'bytes', label: 'bytes', value: exchange?.bytes ?? null, mono: true },
      { key: 'request_id', label: 'request id', value: exchange?.requestId ?? null, mono: true },
      { key: 'error', label: 'error', value: error, tone: 'bad' },
      { key: 'note', label: 'note', value: source.note ?? null, mono: false },
    ],
    children: [exchangeNode, payloadNode, ...groups.map(([key, value]) => groupNode(prefix, key, value, source.state === 'ready'))],
  };
}

function groupNode(prefix: string, key: string, value: unknown, ready: boolean): DrillNode {
  const isArray = Array.isArray(value);
  const entries: Entries = Array.isArray(value)
    ? value.map((item, index) => [String(index), item] as const)
    : value && typeof value === 'object'
      ? Object.entries(value as Record<string, unknown>)
      : [];
  return {
    id: `${prefix}:g:${key}`,
    title: key,
    subtitle: shapeSentence(value),
    kind: isArray ? 'event' : value && typeof value === 'object' ? 'agent' : 'field',
    measured: ready,
    fields: [
      { key: 'type', label: 'type', value: Array.isArray(value) ? 'array' : typeof value, mono: true },
      { key: 'count', label: isArray ? 'entries' : 'fields', value: entries.length, mono: true },
      { key: 'value', label: 'value', value: entries.length === 0 && !isArray ? String(value) : null, mono: true },
    ],
    children:
      entries.length === 0
        ? []
        : entries.map(([childKey, child]) => payloadTree(childKey, child, `${prefix}:g:${key}/${childKey}`)),
    leafReason:
      entries.length === 0
        ? isArray
          ? 'The server returned an empty array. Zero records is an answer; a failed read is a different record and is marked as one.'
          : 'This field holds a single value, so the walk ends here.'
        : undefined,
  };
}

export function drillFromAuto(config: AutoBoardConfig): DrillNode {
  const failures = config.sources.filter((s) => s.state === 'error').length;
  const measured = config.sources.filter((s) => s.state === 'ready').length;
  const actions: DrillAction[] = config.reload
    ? [{ id: `auto:${config.id}:reload`, label: 'Read every source again', run: () => config.reload?.() }]
    : [];

  return {
    id: `auto:${config.id}`,
    title: config.title,
    subtitle: config.subtitle ?? `${measured} of ${config.sources.length} sources answered${failures ? ` · ${failures} failed` : ''}`,
    kind: 'dept',
    measured: measured > 0,
    fields: [
      { key: 'sources', label: 'sources', value: config.sources.length, mono: true },
      { key: 'measured', label: 'answered', value: measured, mono: true, tone: measured ? 'ok' : 'warn' },
      { key: 'failed', label: 'failed', value: failures, mono: true, tone: failures ? 'bad' : 'ok' },
    ],
    children: config.sources.map((source) => sourceNode(config, source)),
    actions,
  };
}

export function describeAuto(config: AutoBoardConfig): string {
  const parts = config.sources.map((source) => {
    const exchange = exchangeFor(source);
    if (source.state === 'error') return `${source.label} failed`;
    if (source.state === 'refused') return `${source.label} refused${exchange?.status ? ` (${exchange.status})` : ''}`;
    if (source.state === 'loading') return `${source.label} reading`;
    return `${source.label} ${shapeSentence(source.payload)}${exchange?.status ? ` (${exchange.status}, ${exchange.durationMs} ms)` : ''}`;
  });
  // The subtitle is where a page states the fact that is not a payload (the address that failed to
  // resolve, the store a board is drawn from). It belongs in the scene's sentence, or a sighted
  // reader never hears it.
  const heading = config.subtitle ? `${config.title} — ${config.subtitle}` : config.title;
  return `${heading}: ${parts.join(' · ')}. Every group opens to the exchange that produced it.`;
}
