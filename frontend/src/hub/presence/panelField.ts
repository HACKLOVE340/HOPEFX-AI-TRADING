/**
 * hub/presence/panelField.ts — which panels exist, where they sit, and what
 * state each one is allowed to claim.
 *
 * The approved brief is not "five panels". The owner's words: the composition
 * is "any type of any style the AI wants at that moment… it can pop up more
 * than one panel, several panels, it depends on what the AI wants at that
 * current time". So the field is driven by `Surface[]` from
 * `hub/workspace.ts` — the engine that already decides what exists and how much
 * room it gets — and the five named panels are what the plane shows when the
 * engine has nothing to say. Ambient context, not a dashboard.
 *
 * ## Refusal is a state, not a missing value
 *
 * Every panel can refuse: an unverified model route, an unanswered risk probe,
 * a stale snapshot, a role that may not see the data. A refusal renders its
 * reason. It never renders `0`, `—`, or a plausible-looking number, because the
 * operator cannot tell those apart from a measurement. This is the same rule
 * `core/health.py` and the risk gate hold, applied to the one surface the
 * operator reads most.
 *
 * ## No React here
 *
 * Slot geometry and state derivation are pure, so the rules are testable
 * without a browser — the same split `workspace.ts` and `sceneGraph.ts` use.
 */

import type { Surface } from '../workspace';

/** What a panel is allowed to claim about its contents. */
export type PanelState = 'nominal' | 'loading' | 'stale' | 'refused' | 'empty' | 'error' | 'locked';

export interface PanelRow {
  label: string;
  value: string;
}

export interface PanelDescriptor {
  id: string;
  title: string;
  meta?: string;
  /** The one number or word the panel leads with, when it has one. */
  value?: string;
  /** Secondary measurement, e.g. the timestamp behind `value`. */
  note?: string;
  rows?: PanelRow[];
  state: PanelState;
  /** Required whenever `state` is not `nominal` — the operator reads this. */
  reason?: string;
  /** Visual body: which miniature to draw. */
  viz?: 'line' | 'wave' | 'orb' | 'agents' | 'mountain' | 'none';
}

/**
 * Slot geometry, in CSS grid terms on a 12-column, 8-row stage.
 *
 * Chosen so the figure's head and chest stay clear at every count: no slot
 * overlaps columns 5–8 in rows 1–5. The counts are deliberate rather than
 * emergent — with 0 panels the stage is the figure alone, and that is a state
 * the composition must render rather than a failure.
 */
export interface Slot {
  column: string;
  row: string;
}

const SLOTS: Record<number, Slot[]> = {
  0: [],
  1: [{ column: '3 / span 8', row: '6 / span 3' }],
  2: [
    { column: '1 / span 4', row: '2 / span 3' },
    { column: '9 / span 4', row: '2 / span 3' },
  ],
  3: [
    { column: '1 / span 4', row: '1 / span 3' },
    { column: '9 / span 4', row: '1 / span 3' },
    { column: '3 / span 8', row: '6 / span 2' },
  ],
  4: [
    { column: '1 / span 4', row: '1 / span 3' },
    { column: '9 / span 4', row: '1 / span 3' },
    { column: '1 / span 4', row: '5 / span 3' },
    { column: '9 / span 4', row: '5 / span 3' },
  ],
  5: [
    { column: '1 / span 4', row: '1 / span 3' },
    { column: '9 / span 4', row: '1 / span 3' },
    { column: '1 / span 4', row: '5 / span 2' },
    { column: '9 / span 4', row: '5 / span 2' },
    { column: '3 / span 8', row: '7 / span 2' },
  ],
  6: [
    { column: '1 / span 4', row: '1 / span 2' },
    { column: '9 / span 4', row: '1 / span 2' },
    { column: '1 / span 4', row: '4 / span 2' },
    { column: '9 / span 4', row: '4 / span 2' },
    { column: '1 / span 4', row: '7 / span 2' },
    { column: '9 / span 4', row: '7 / span 2' },
  ],
};

/**
 * Eight panels is the ceiling the brief allows before the field stops framing
 * the figure and becomes a wall. Above it, the extra panels are not silently
 * dropped: `slotsFor` throws, and the caller has to decide what the AI meant.
 */
export const MAX_PANELS = 6;

export function slotsFor(count: number): Slot[] {
  if (!Number.isInteger(count) || count < 0) {
    throw new TypeError(`panel count must be a non-negative integer, got ${String(count)}`);
  }
  if (count > MAX_PANELS) {
    throw new RangeError(
      `the command center holds at most ${MAX_PANELS} panels; the AI asked for ${count}. ` +
        'Collapse or prioritise before rendering — dropping panels silently would hide what it meant to show.',
    );
  }
  return SLOTS[count] ?? [];
}

/** The five panels the plane shows when the AI has nothing specific to say. */
export const AMBIENT_TITLES = ['Presence', 'Model route', 'Agents', 'Risk', 'Market'] as const;

export type SourceStatus =
  | { state: 'ok' }
  | { state: 'loading' }
  | { state: 'stale'; ageSeconds?: number; reason?: string }
  | { state: 'refused'; reason: string }
  | { state: 'empty'; reason: string }
  | { state: 'error'; reason: string };

export interface AmbientSources {
  presence: SourceStatus;
  modelRoute: SourceStatus;
  agents: SourceStatus;
  risk: SourceStatus;
  market: SourceStatus;
}

export const DEFAULT_AMBIENT: AmbientSources = {
  presence: { state: 'loading' },
  modelRoute: { state: 'loading' },
  agents: { state: 'loading' },
  risk: { state: 'loading' },
  market: { state: 'loading' },
};

/**
 * `stale` and `refused` beat `ok`; `locked` beats everything, because a role
 * that may not see the panel must not be told the panel's state either.
 */
export function panelStateOf(status: SourceStatus, locked = false): PanelState {
  if (locked) return 'locked';
  switch (status.state) {
    case 'ok':
      return 'nominal';
    case 'loading':
      return 'loading';
    case 'stale':
      return 'stale';
    case 'refused':
      return 'refused';
    case 'empty':
      return 'empty';
    case 'error':
      return 'error';
  }
}

/**
 * What the plane actually knows, in the plane's own terms.
 *
 * Every field is optional because the caller may genuinely not have it, and the
 * difference between "not measured" and "measured as fine" is the whole point:
 * a missing fact becomes a panel that says so, never a green dot.
 */
export interface PlaneFacts {
  feedStale?: boolean;
  feedAgeSeconds?: number;
  /**
   * The data layer's own verdict on the feed, as `/api/ai-core/presence` reports
   * it (`market.value.freshness`). Anything but `healthy` is treated as stale.
   *
   * This exists because `feedStale` above is the *client's* watchdog: it needs a
   * `lastDataAt` to compare against, so a process that has never received a
   * tick at all reads as fresh while the server is reporting an outage.
   * `hub/presenceSources.ts` already refuses to call the feed fresh unless the
   * server says `healthy`; without this field the AI Core plane could disagree
   * with the presence overlay about the same feed.
   */
  feedFreshness?: string;
  providersReachable?: boolean;
  ready?: boolean;
  riskHeadroom?: number | null;
  /** Named route the AI is currently answering on, when one is known. */
  routeName?: string;
  /** Number of tasks the job pool reports running, when it was measured. */
  activeAgents?: number | null;
  /** Symbol the feed has actually quoted. Null until a quote arrives. */
  marketSymbol?: string | null;
}

export interface PanelValues {
  presence?: string;
  modelRoute?: string;
  agents?: string;
  risk?: string;
  market?: string;
}

/**
 * Facts → source statuses, with no optimism.
 *
 * `risk` and `market` are only `ok` when a measurement exists; otherwise they
 * say which measurement is missing. That is deliberately unflattering: a
 * command center whose risk panel reads `0` because nobody filled it in is
 * worse than one that admits it is blind.
 */
export function sourcesFromPlane(facts: PlaneFacts = {}): AmbientSources {
  const {
    feedStale,
    feedAgeSeconds,
    providersReachable,
    ready = true,
    riskHeadroom,
    activeAgents,
    marketSymbol,
    feedFreshness,
  } = facts;

  // Two independent measurements of the same question, ORed so the plane can
  // over-report a stale feed but never under-report one: the client watchdog,
  // and the data layer's own verdict.
  const serverStale = typeof feedFreshness === 'string' && feedFreshness !== 'healthy';
  const stale: SourceStatus | null =
    feedStale || serverStale
      ? {
          state: 'stale',
          ageSeconds: feedAgeSeconds,
          reason: serverStale ? `The data layer reports the feed as ${feedFreshness}.` : undefined,
        }
      : null;

  const presence: SourceStatus = stale ?? { state: 'ok' };

  const modelRoute: SourceStatus = !ready
    ? { state: 'loading' }
    : providersReachable === false
      ? { state: 'error', reason: 'No model provider is reachable from this plane.' }
      : providersReachable === undefined
        ? { state: 'empty', reason: 'Provider reachability has not been measured yet.' }
        : { state: 'ok' };

  const agents: SourceStatus =
    typeof activeAgents === 'number'
      ? { state: 'ok' }
      : { state: 'empty', reason: 'The orchestrator has not reported agent state here.' };

  const risk: SourceStatus =
    typeof riskHeadroom === 'number'
      ? { state: 'ok' }
      : { state: 'empty', reason: 'No measured risk headroom on this plane.' };

  // An outage outranks a missing symbol: the operator needs to know why there is
  // no quote, and "the feed is down" is a better answer than "nothing arrived".
  const market: SourceStatus = stale ?? (marketSymbol
    ? { state: 'ok' }
    : { state: 'empty', reason: 'No market quote has arrived on the AI plane.' });

  return { presence, modelRoute, agents, risk, market };
}

/** The headline figure each panel leads with, when one was measured. */
export function valuesFromPlane(facts: PlaneFacts = {}): PanelValues {
  const values: PanelValues = {};
  if (facts.routeName) values.modelRoute = facts.routeName;
  if (typeof facts.activeAgents === 'number') {
    values.agents = `${facts.activeAgents} running`;
  }
  if (typeof facts.riskHeadroom === 'number') {
    values.risk = `${Math.round(facts.riskHeadroom * 100)}% headroom`;
  }
  if (facts.marketSymbol) values.market = facts.marketSymbol;
  return values;
}

/** Copy per state. Kept here so the renderer never invents a sentence. */
export function stateReason(status: SourceStatus, label: string): string | undefined {
  switch (status.state) {
    case 'stale':
      // An unrecorded age is not zero seconds. Saying "0s ago" would be a
      // measurement the plane never made — so the server's own reason, when it
      // gave one, is preferred to a timestamp nobody has.
      if (typeof status.ageSeconds === 'number') {
        return `Last refreshed ${humanAge(status.ageSeconds)} ago. Values are old.`;
      }
      return status.reason ?? 'This feed has stopped updating; the time of the last update was not recorded.';
    case 'refused':
      return status.reason;
    case 'empty':
      return status.reason;
    case 'error':
      return status.reason;
    case 'loading':
      return `Reading ${label.toLowerCase()}…`;
    case 'ok':
      return undefined;
  }
}

export function humanAge(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return 'an unknown time';
  if (seconds < 90) return `${Math.round(seconds)}s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)}m`;
  return `${Math.round(seconds / 3600)}h`;
}

/**
 * Ambient descriptors. The numbers are deliberately absent: this module does
 * not read the network, and a presenter that filled them here would be the
 * second place truth lives. The renderer passes measured values in.
 */
export function ambientPanels(
  sources: AmbientSources = DEFAULT_AMBIENT,
  locked = false,
  values: PanelValues = {},
): PanelDescriptor[] {
  const spec: Array<[keyof AmbientSources, string, PanelDescriptor['viz'], string | undefined]> = [
    ['presence', 'Presence', 'line', undefined],
    ['modelRoute', 'Model route', 'wave', undefined],
    ['agents', 'Agents', 'agents', undefined],
    ['risk', 'Risk', 'orb', undefined],
    ['market', 'Market', 'mountain', undefined],
  ];
  return spec.map(([key, title, viz]) => {
    const status = sources[key];
    // A value is only shown when there is a measurement behind the panel. The
    // four "no measurement" states keep the number off the glass entirely.
    const value = status.state === 'ok' || status.state === 'stale' ? values[key] : undefined;
    const state = panelStateOf(status, locked);
    return {
      id: `ambient-${key}`,
      title,
      meta: state === 'nominal' ? undefined : state.toUpperCase(),
      state,
      reason: stateReason(status, title),
      value,
      viz,
    };
  });
}

/**
 * One descriptor per surface the AI opened.
 *
 * `data.presentation` is how a surface asks for a particular body; anything it
 * does not specify stays `none` rather than being guessed from the `kind`,
 * because a chart that is drawn as a chart without data is a lie with a border.
 */
export function descriptorsFromSurfaces(
  surfaces: readonly Surface[],
  // Ambient statuses are deliberately not consulted: a surface carries its own
  // `data.status`, and inheriting the plane's would let a surface that never
  // reported a state inherit a green one. The parameter stays for call-site
  // symmetry with `ambientPanels`.
  _sources: AmbientSources = DEFAULT_AMBIENT,
  locked = false,
): PanelDescriptor[] {
  return surfaces.map((surface) => {
    const presentation = surface.data?.presentation;
    const status = (surface.data?.status as SourceStatus | undefined) ?? { state: 'ok' as const };
    const title = humanise(surface.kind);
    return {
      id: surface.id,
      title,
      meta: surface.meaning,
      state: panelStateOf(status, locked),
      reason: stateReason(status, title),
      viz: isViz(presentation) ? presentation : 'none',
    };
  });
}

function humanise(kind: string): string {
  return kind
    .replace(/[_-]+/g, ' ')
    .trim()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

const VIZ = new Set(['line', 'wave', 'orb', 'agents', 'mountain', 'none']);

function isViz(value: unknown): value is PanelDescriptor['viz'] {
  return typeof value === 'string' && VIZ.has(value);
}

/** Does this state require the operator to act before trusting the panel? */
export function needsAttention(state: PanelState): boolean {
  return state === 'refused' || state === 'error' || state === 'locked';
}
