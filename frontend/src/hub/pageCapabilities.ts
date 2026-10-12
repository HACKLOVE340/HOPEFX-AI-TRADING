/**
 * hub/pageCapabilities.ts — what the AI may do on the page it is standing on.
 *
 * ## Two lists, never merged
 *
 * `readable` is what it can look at. `requestable` is what it can ask for. They
 * are separate fields and there is deliberately no combined one, because a
 * caller handed a single list would reasonably conclude that everything on it
 * can be done.
 *
 * `ai/agent/loop.py` holds the same split between `permitted` and
 * `platform_context` for the same reason, and `ai/hub/app_surface.py` reports
 * `visible` and `invokable` as two numbers rather than one. This is that
 * discipline arriving at the page level.
 *
 * The gate itself is unchanged and is not here: anything that acts still goes
 * through `ai/tools/bus.py`, the permission registry and the sixteen
 * constitutional invariants, with an authenticated operator. A presence overlay
 * must not become a second way to place a trade.
 *
 * ## A write with no tool is unavailable, not absent
 *
 * "The AI cannot do this" and "this does not exist" are different answers to an
 * operator asking why nothing happened. Writes with no registered tool are
 * listed in `unavailable` with the reason rather than filtered out.
 */

export interface SurfaceEntry {
  method: string;
  path: string;
  mode: string;
  area: string;
  summary?: string;
  auth?: string;
  tool?: string;
  invokable?: boolean;
}

export const APP_SURFACE_CONTRACT_VERSION = 1;

/** The capability request has four honest lifecycle outcomes. */
export type SurfaceState = 'unloaded' | 'visible' | 'not-visible' | 'unknown';

export interface ParsedAppSurface {
  state: SurfaceState;
  entries: SurfaceEntry[];
  reason: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isSurfaceEntry(value: unknown): value is SurfaceEntry {
  if (!isRecord(value) || typeof value.method !== 'string' || typeof value.path !== 'string') return false;
  if (typeof value.mode !== 'string' || typeof value.area !== 'string') return false;
  if (value.summary !== undefined && typeof value.summary !== 'string') return false;
  if (value.auth !== undefined && typeof value.auth !== 'string') return false;
  if (value.tool !== undefined && typeof value.tool !== 'string') return false;
  return value.invokable === undefined || typeof value.invokable === 'boolean';
}

/**
 * Parse only the backend's public, versioned shape. A malformed response is
 * unknown, never an empty visible surface that could be mistaken for access
 * being intentionally absent.
 */
export function parseAppSurface(body: unknown): ParsedAppSurface {
  if (!isRecord(body) || body.version !== APP_SURFACE_CONTRACT_VERSION || !Array.isArray(body.capabilities)) {
    return {
      state: 'unknown',
      entries: [],
      reason: 'The capability surface returned an unknown contract; availability is unknown.',
    };
  }
  if (!body.capabilities.every(isSurfaceEntry)) {
    return {
      state: 'unknown',
      entries: [],
      reason: 'The capability surface returned invalid entries; availability is unknown.',
    };
  }
  return { state: 'visible', entries: body.capabilities, reason: '' };
}

export function surfaceFromResponse(status: number, body: unknown): ParsedAppSurface {
  if (status === 403) {
    return { state: 'not-visible', entries: [], reason: '' };
  }
  if (status < 200 || status >= 300) {
    return {
      state: 'unknown',
      entries: [],
      reason: `The capability surface returned HTTP ${status}; availability is unknown.`,
    };
  }
  return parseAppSurface(body);
}

export interface Unavailable {
  path: string;
  reason: string;
}

export interface PageCapabilities {
  /** What the AI can look at here. */
  readable: SurfaceEntry[];
  /** What it can ask to have done here, still behind the tool bus's gates. */
  requestable: SurfaceEntry[];
  /** Writes that exist and cannot be invoked, and why. */
  unavailable: Unavailable[];
  counts: { readable: number; requestable: number; unavailable: number };
  /** Populated when this area offers nothing, so an empty list has an explanation. */
  reason: string;
}

export function pageCapabilities(request: {
  area: string;
  surface: readonly SurfaceEntry[];
}): PageCapabilities {
  const here = request.surface.filter((entry) => entry.area === request.area);

  const readable = here.filter((entry) => entry.mode === 'read');
  const requestable = here.filter((entry) => entry.mode !== 'read' && entry.invokable === true);
  const unavailable = here
    .filter((entry) => entry.mode !== 'read' && entry.invokable !== true)
    .map((entry) => ({
      path: entry.path,
      reason: 'no tool is registered for it, so the AI cannot invoke it',
    }));

  const empty = readable.length === 0 && requestable.length === 0;
  return {
    readable,
    requestable,
    unavailable,
    counts: { readable: readable.length, requestable: requestable.length, unavailable: unavailable.length },
    reason: empty
      ? `nothing in the ${request.area} area is exposed to the AI; this page is one it can be present on and not act in`
      : '',
  };
}
