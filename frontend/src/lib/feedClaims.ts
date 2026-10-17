/**
 * feedClaims — the two labels the shell used to assert, derived instead.
 *
 * F-222 recorded four literal liveness labels. Three are repaired; these are the last two, and they need
 * different sources because they are about different things:
 *
 *   `NewsTicker` printed `● LIVE` beside the headline strip. It is fed by `news_item` frames on the
 *   platform socket, so what it may claim is whether that socket is connected and how old the newest
 *   headline is — a connected socket with an old headline is `QUIET`, not `LIVE`.
 *
 *   `SuperAdminDashboard` printed a pulsing green `LIVE` pill beside the engine-health badge that already
 *   said, in the same row, `last confirmed …` or `never reached`. Two statements about one engine, one of
 *   them decorative. The engine reports its own `mode`, so the pill now shows that mode, and says it is
 *   unconfirmed until a read succeeds — the same rule the badge beside it follows.
 *
 * Both are pure: the clock and every input are arguments, so every state is reachable in a test.
 */

export type ClaimTone = 'ok' | 'warn' | 'danger' | 'muted';

export interface Claim {
  label: string;
  tone: ClaimTone;
  title: string;
}

const age = (ms: number): string => {
  if (ms < 60_000) return `${Math.max(1, Math.round(ms / 1000))}s`;
  if (ms < 3_600_000) return `${Math.floor(ms / 60_000)}m`;
  return `${Math.floor(ms / 3_600_000)}h`;
};

/** A headline older than this is not "live", even on a connected socket. */
export const NEWS_QUIET_AFTER_MS = 10 * 60_000;

export interface NewsTickerInput {
  wsStatus: string;
  /** Newest headline's published time in ms, or null when it carries no usable timestamp. */
  newestAt: number | null;
  now: number;
}

export function newsTickerState({ wsStatus, newestAt, now }: NewsTickerInput): Claim {
  if (wsStatus !== 'connected') {
    return {
      label: '○ FEED DOWN',
      tone: 'danger',
      title:
        `The platform socket is ${wsStatus || 'not open'}, so these headlines are the last ones received. ` +
        'They are not being refreshed.',
    };
  }
  if (newestAt === null) {
    return {
      label: '● CONNECTED',
      tone: 'muted',
      title:
        'The socket is connected, but these headlines carry no usable published time, so their age cannot ' +
        'be stated. No freshness claim is made.',
    };
  }
  const ageMs = Math.max(0, now - newestAt);
  if (ageMs <= NEWS_QUIET_AFTER_MS) {
    return {
      label: '● LIVE',
      tone: 'ok',
      title: `Socket connected; newest headline published ${age(ageMs)} ago.`,
    };
  }
  return {
    label: `○ QUIET · ${age(ageMs)}`,
    tone: 'warn',
    title: `Socket connected, but the newest headline is ${age(ageMs)} old — the feed is quiet, not live.`,
  };
}

/** How long an engine read stays usable for the mode pill. The page refreshes on its own countdown. */
export const ENGINE_READ_FRESH_MS = 90_000;

export interface EngineModeInput {
  /** The engine's own mode string from its health read, when one has landed. */
  mode: string | null | undefined;
  /** When the last successful health read landed; 0 before the first. */
  readAt: number;
  now: number;
  /** The most recent health read failed. */
  failed?: boolean;
}

export function engineModeClaim({ mode, readAt, now, failed = false }: EngineModeInput): Claim {
  if (failed) {
    return {
      label: 'UNCONFIRMED',
      tone: 'warn',
      title: 'The engine health read failed, so its mode cannot be confirmed right now.',
    };
  }
  if (readAt <= 0 || mode == null || mode === '') {
    return {
      label: '…',
      tone: 'muted',
      title: 'Waiting for the first engine health read.',
    };
  }
  const ageMs = Math.max(0, now - readAt);
  const stale = ageMs > ENGINE_READ_FRESH_MS;
  const normalised = String(mode).trim().toUpperCase();
  const live = normalised === 'LIVE';
  return {
    label: stale ? `${normalised} · STALE` : normalised,
    tone: stale ? 'warn' : live ? 'ok' : 'warn',
    title: stale
      ? `The engine reported mode "${mode}" ${age(ageMs)} ago; that reading is stale, so the mode may have changed.`
      : `The engine reports mode "${mode}", read ${age(ageMs)} ago.`,
  };
}
