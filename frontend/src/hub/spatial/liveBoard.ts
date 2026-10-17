/**
 * liveBoard.ts — a board built from the bodies the page already received.
 *
 * `autoScene` needs a payload per source. Hand-written pages hold theirs in local state, and until
 * now every page that wanted a board had to hoist that state and write a builder. That is the
 * reason fifty routes still had no depth: the work per page was not the board, it was the wiring.
 *
 * This module removes the wiring. `useApi` records every successful GET body under its exchange
 * path (`lastBodies.ts`); this hook turns a list of paths into a board that is always in step with
 * what the page received — no second request, no state to hoist, and numbers that are the payload's
 * because they *are* the payload.
 *
 * What it will not do: invent a source. A path with no body is `loading` (with the reason: not
 * asked yet, or asked and its body is not held), a 401/403 is `refused`, and anything else that
 * came back not-ok is `error` carrying the ledger's own description. The exchange node under each
 * source still comes from the ledger, so the drill reaches the request that produced the figure.
 */
import { useEffect, useReducer, useRef, useState } from 'react';
import type { AutoBoardConfig, AutoSource } from './autoScene';
import { latestExchange } from './provenance';
import { lastBody, lastBodyLike, subscribeBodies } from './lastBodies';

/** Re-render when a body arrives. The version is only a dependency; it is not a claim. */
export function useBodyVersion(): number {
  const [version, bump] = useReducer((n: number) => n + 1, 0);
  useEffect(() => subscribeBodies(bump), []);
  return version;
}

export interface LiveSourceSpec {
  /** Stable slug for ids. */
  readonly id: string;
  /** What this surface calls the feed. */
  readonly label: string;
  /** The path the page calls, e.g. `/api/notifications`. */
  readonly endpoint: string;
  /** A sentence about what the source is for. Shown as the body's server note. */
  readonly note?: string | null;
  /**
   * For a detail route whose id is not known when the board is built, e.g. `/api/teams/`.
   * The newest read under this prefix becomes the source, and its real path is what the record
   * names — so the exchange attributed to it is the one that actually answered.
   */
  readonly prefix?: string;
}

export interface LiveBoardSpec {
  readonly id: string;
  readonly title: string;
  readonly subtitle?: string;
  readonly note?: string | null;
  readonly sources: readonly LiveSourceSpec[];
}

/** A trailing slash is the same endpoint; the ledger and the table must agree on that. */
function samePath(a: string, b: string): boolean {
  const trim = (p: string) => (p.length > 1 ? p.replace(/\/+$/, '') : p);
  return trim(a) === trim(b);
}

/** One source, described from the body cache and the ledger — and from nothing else. */
export function liveSource(spec: LiveSourceSpec, boardNote?: string | null): AutoSource {
  const like = spec.prefix ? lastBodyLike(spec.prefix) : null;
  const held = like ? like.held : lastBody(spec.endpoint);
  const endpoint = like ? like.path : spec.endpoint;
  if (held) {
    return {
      id: spec.id,
      label: spec.label,
      endpoint,
      state: 'ready',
      payload: held.body,
      note: spec.note ?? boardNote ?? null,
    };
  }
  const exchange = spec.prefix
    ? latestExchange(spec.prefix, (entry) => entry.path.startsWith(spec.prefix as string))
    : latestExchange(spec.endpoint, (entry) => samePath(entry.path, spec.endpoint));
  if (exchange) {
    const status = exchange.status;
    if (status === 401 || status === 403) {
      return {
        id: spec.id,
        label: spec.label,
        endpoint: spec.endpoint,
        state: 'refused',
        payload: null,
        error: `the platform answered HTTP ${status} — nobody is signed in for this read`,
        note: spec.note ?? boardNote ?? null,
      };
    }
    if (!exchange.ok) {
      return {
        id: spec.id,
        label: spec.label,
        endpoint: spec.endpoint,
        state: 'error',
        payload: undefined,
        error: exchange.error ?? (status === null ? 'the request did not complete' : `HTTP ${status}`),
        note: spec.note ?? boardNote ?? null,
      };
    }
    // The request answered but this surface holds no body for it — say that, and do not draw
    // children under a body nobody has.
    return {
      id: spec.id,
      label: spec.label,
      endpoint: spec.endpoint,
      state: 'loading',
      payload: undefined,
      note: 'the exchange is recorded, but its body is not held here — the request is the record',
    };
  }
  return {
    id: spec.id,
    label: spec.label,
    endpoint: spec.endpoint,
    state: 'loading',
    payload: undefined,
    note: 'not asked on this surface yet',
  };
}

/** Pure: build the board for `spec`. */
export function liveBoardConfig(spec: LiveBoardSpec): AutoBoardConfig {
  return {
    id: spec.id,
    title: spec.title,
    subtitle: spec.subtitle,
    sources: spec.sources.map((source) => liveSource(source, spec.note)),
  };
}

/**
 * The board, staying in step with the page. Rerenders when any body arrives.
 *
 * The spec is read through a ref so an inline object literal at the call site does not rebuild the
 * board on every render; the board changes when the *shape* of the spec changes (ids and paths) or
 * when a new body lands.
 */
export function useLiveBoard(spec: LiveBoardSpec): AutoBoardConfig {
  const version = useBodyVersion();
  const ref = useRef(spec);
  ref.current = spec;
  const key = spec.sources.map((source) => `${source.id}@${source.endpoint}`).join('|');

  // Rebuild when the shape of the spec changes or a body lands. This is React's documented
  // "adjust state while rendering" pattern: the previous board is kept, and the new one is built
  // once per change rather than on every render of the page.
  const [built, setBuilt] = useState(() => ({ key, version, config: liveBoardConfig(spec) }));
  if (built.key !== key || built.version !== version) {
    setBuilt({ key, version, config: liveBoardConfig(spec) });
    return built.config;
  }
  return built.config;
}
