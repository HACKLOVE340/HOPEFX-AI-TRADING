/**
 * pnlFreshness — what an equity reading is allowed to claim about itself.
 *
 * The P&L page polls `GET /api/pnl/summary` every 30s and react-query keeps the
 * last **good** payload when a later poll fails. A badge that prints `● LIVE`
 * beside that number therefore keeps asserting liveness through an outage, and
 * presents the last successful read as the current one — the exact failure the
 * audit recorded against the nuclear feed and the World Monitor card
 * (F-217 / F-221), one level up: here the stale value is money.
 *
 * So the label is derived from the read that actually happened:
 *
 *   syncing — no successful read yet                     (muted)
 *   live    — read landed within two poll intervals      (ok)
 *   stale   — last read is older than that; no failure   (warn)
 *   down    — the most recent attempt failed             (danger)
 *
 * `down` outranks `stale` and `live`: a failed attempt is the strongest thing
 * known about the feed, and it is the state in which the figure beside the
 * badge is most likely to be mistaken for a current one.
 *
 * Pure by construction — `now`, `readAt` and the poll interval are arguments,
 * so every state is reachable in a unit test without waiting for a clock.
 */

export type ReadingState = 'syncing' | 'live' | 'stale' | 'down';
export type ReadingTone = 'ok' | 'warn' | 'danger' | 'muted';

export interface ReadingInput {
  /** Value from the last successful read; undefined before the first one lands. */
  value?: number | undefined;
  /** When the last successful read landed (ms epoch); 0 before the first one. */
  readAt: number;
  /** The clock, passed in so the rule stays pure. */
  now: number;
  /** The most recent read attempt failed. react-query keeps the last good payload. */
  failed: boolean;
  /** The interval the page asked for, in ms — the source of the freshness bound. */
  pollMs: number;
}

export interface Reading {
  state: ReadingState;
  /** Age of the last successful read (0 when there has not been one). */
  ageMs: number;
  /** What the badge shows. */
  label: string;
  tone: ReadingTone;
  /** What a hover (or a screen reader) gets: which read this figure came from. */
  title: string;
}

const money = (v: number): string =>
  `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const seconds = (ms: number): string => `${Math.round(ms / 1000)}s`;

/** "just now" / "42s" / "4m" / "2h" — coarse on purpose; this is an age, not a stopwatch. */
export function formatAge(ms: number): string {
  if (ms < 5_000) return 'just now';
  if (ms < 60_000) return seconds(ms);
  if (ms < 3_600_000) return `${Math.floor(ms / 60_000)}m`;
  return `${Math.floor(ms / 3_600_000)}h`;
}

export function equityReading(input: ReadingInput): Reading {
  const { value, readAt, now, failed, pollMs } = input;
  const hasValue = typeof value === 'number' && Number.isFinite(value);
  const ageMs = readAt > 0 ? Math.max(0, now - readAt) : 0;
  const age = formatAge(ageMs);
  const agePhrase = age === 'just now' ? 'just now' : `${age} ago`;

  if (failed) {
    return {
      state: 'down',
      ageMs,
      tone: 'danger',
      label: hasValue
        ? `NO FEED · last ${money(value as number)} · ${agePhrase}`
        : 'NO FEED · no reading yet',
      title: hasValue
        ? `Reading /api/pnl/summary failed. This is the last value that succeeded, ${agePhrase} — not the current equity.`
        : 'Reading /api/pnl/summary is failing and no read has ever succeeded, so there is no equity figure to show.',
    };
  }

  if (readAt <= 0 || !hasValue) {
    return {
      state: 'syncing',
      ageMs: 0,
      tone: 'muted',
      label: 'SYNCING…',
      title: 'Waiting for the first successful read of /api/pnl/summary.',
    };
  }

  const live = ageMs <= pollMs * 2;
  return {
    state: live ? 'live' : 'stale',
    ageMs,
    tone: live ? 'ok' : 'warn',
    label: `${live ? '● LIVE' : '○ STALE'} ${money(value as number)} · ${agePhrase}`,
    title: live
      ? `Equity read from /api/pnl/summary ${agePhrase}; the page re-reads it every ${seconds(pollMs)}.`
      : `No successful read for ${age}. This figure is the last known equity, not the current one.`,
  };
}

/**
 * The line under a figure that came from the same poll as the equity reading.
 *
 * `Open Positions` carried the literal sub-label `Live` — a liveness claim with no read behind it, on a page
 * whose whole feed can be down. The sub-label is now the age of the read that produced the number, so it
 * cannot outlive the reading it describes. `value` is irrelevant here and is passed as the `value` of a
 * `readAt` that exists, only so the same state rule decides the wording.
 */
export function readingProvenance(input: Omit<ReadingInput, 'value'>): string {
  const reading = equityReading({ ...input, value: input.readAt > 0 ? 0 : undefined });
  switch (reading.state) {
    case 'live':    return reading.ageMs < 5_000 ? 'updated just now' : `updated ${formatAge(reading.ageMs)} ago`;
    case 'stale':   return `last read ${formatAge(reading.ageMs)} ago`;
    case 'down':    return 'last known — the latest read failed';
    case 'syncing': return 'waiting for the first read';
  }
}
