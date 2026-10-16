/**
 * A money figure may not call itself live while its source is failing.
 *
 * `/pnl` showed `● LIVE $183,220.00` beside the equity headline. The figure comes from
 * `GET /api/pnl/summary`, polled every 30s — and react-query **keeps the last good payload when a poll
 * fails**, so the badge kept asserting liveness over an arbitrarily old reading. The literal label was
 * unconditional; nothing in it was derived from a read that had happened (F-222, the same defect the audit
 * recorded on the nuclear feed and the World Monitor card, one level up: here the stale value is money).
 *
 * The rule (`lib/pnlFreshness.ts`), pure so every state is reachable without a clock:
 *
 *   down outranks everything — a failed attempt is the strongest fact available, and it is exactly the
 *   state in which the old figure is most likely to be mistaken for the current one;
 *   live requires a read that landed within two poll intervals;
 *   a read older than that is `○ STALE`, stated as "the last known equity, not the current one";
 *   no successful read yet is `SYNCING…`, never a number dressed as one.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { equityReading, formatAge, readingProvenance } from '../lib/pnlFreshness';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

const POLL = 30_000;
const T0 = 1_700_000_000_000;
const at = (ms: number, extra: Partial<Parameters<typeof equityReading>[0]> = {}) =>
  equityReading({ value: 183_220.0, readAt: T0, now: T0 + ms, failed: false, pollMs: POLL, ...extra });

describe('an equity reading states which read it came from', () => {
  it('says LIVE only for a read that landed inside the freshness bound', () => {
    for (const age of [0, 4_000, 59_999, 60_000]) {
      const r = at(age);
      expect(r.state, `age ${age}ms`).toBe('live');
      expect(r.tone).toBe('ok');
      expect(r.label).toContain('● LIVE');
      expect(r.label).toContain('183,220.00');
      expect(r.title).toMatch(/re-reads it every 30s/);
    }
  });

  it('stops claiming LIVE one millisecond past the bound, and says the figure is old', () => {
    const r = at(60_001);
    expect(r.state).toBe('stale');
    expect(r.tone).toBe('warn');
    expect(r.label).not.toContain('LIVE');
    expect(r.label).toContain('○ STALE');
    expect(r.label).toContain('1m ago');
    expect(r.title).toMatch(/last known equity, not the current one/);
  });

  it('reports an outage even when the last payload is still in hand', () => {
    // The whole defect in one assertion: fresh-looking payload, failing feed.
    const r = at(1_000, { failed: true });
    expect(r.state).toBe('down');
    expect(r.tone).toBe('danger');
    expect(r.label).not.toContain('LIVE');
    expect(r.label).toMatch(/^NO FEED · last \$183,220\.00 · just now$/);
    expect(r.title).toMatch(/last value that succeeded/);
  });

  it('says there is no reading at all rather than showing a blank or a zero', () => {
    const r = equityReading({ value: undefined, readAt: 0, now: T0, failed: false, pollMs: POLL });
    expect(r.state).toBe('syncing');
    expect(r.label).toBe('SYNCING…');
    expect(r.tone).toBe('muted');

    const failedFirst = equityReading({ value: undefined, readAt: 0, now: T0, failed: true, pollMs: POLL });
    expect(failedFirst.state).toBe('down');
    expect(failedFirst.label).toBe('NO FEED · no reading yet');
  });

  it('does not invent a number when the payload has none', () => {
    for (const bad of [undefined, Number.NaN, Number.POSITIVE_INFINITY]) {
      const r = at(1_000, { value: bad as number | undefined });
      expect(r.state, String(bad)).toBe('syncing');
      expect(r.label).not.toMatch(/\$/);
    }
  });

  it('treats a clock that runs backwards as age zero, not as a negative age', () => {
    const r = at(-5_000);
    expect(r.ageMs).toBe(0);
    expect(r.state).toBe('live');
  });

  it('never writes "just now ago"', () => {
    // Measured in the browser proof: the live title read "…just now ago…" because the phrase was
    // concatenated from the age instead of chosen by it.
    for (const age of [0, 1_000, 59_000, 61_000]) {
      const r = at(age);
      expect(r.label, `label at ${age}ms`).not.toMatch(/just now ago/);
      expect(r.title, `title at ${age}ms`).not.toMatch(/just now ago/);
    }
    const down = at(1_000, { failed: true });
    expect(down.label).not.toMatch(/just now ago/);
    expect(down.title).not.toMatch(/just now ago/);
    expect(at(0).title).toBe('Equity read from /api/pnl/summary just now; the page re-reads it every 30s.');
  });

  it('renders ages coarsely and monotonic', () => {
    expect(formatAge(0)).toBe('just now');
    expect(formatAge(4_999)).toBe('just now');
    expect(formatAge(5_000)).toBe('5s');
    expect(formatAge(59_000)).toBe('59s');
    expect(formatAge(60_000)).toBe('1m');
    expect(formatAge(3_600_000)).toBe('1h');
    expect(formatAge(7_200_000)).toBe('2h');
  });
});

describe('figures that share the polled read say when it was', () => {
  /** A read that happened at T0, read `ms` later — 0 means "read this instant". */
  const prov = (ms: number, failed = false) =>
    readingProvenance({ readAt: T0, now: T0 + ms, failed, pollMs: POLL });

  it('puts the read\'s age where `Live` used to be', () => {
    expect(prov(0)).toBe('updated just now');
    expect(prov(30_000)).toBe('updated 30s ago');
    expect(prov(240_000)).toBe('last read 4m ago');
  });

  it('states the outage instead of the word Live', () => {
    expect(prov(1_000, true)).toBe('last known — the latest read failed');
    expect(prov(0)).not.toMatch(/Live/);
    expect(readingProvenance({ readAt: 0, now: T0, failed: false, pollMs: POLL })).toBe('waiting for the first read');
    for (const line of [prov(0), prov(30_000), prov(240_000), prov(1_000, true)]) {
      expect(line).not.toMatch(/\bLive\b/);
    }
  });
});

describe('the P&L page hands the badge a reading it can derive from', () => {
  const page = read('pages/PnLDashboard.tsx');
  // Strip comments before the negative assertion: the repair's own docblock quotes the old label.
  const code = page.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

  it('keeps no unconditional liveness label in the page', () => {
    expect(code).not.toMatch(/● LIVE/);
    expect(code).not.toMatch(/STALE|NO FEED/); // the labels live in the tested rule, not here
  });

  it('feeds the badge the read time and the failure flag, not just the value', () => {
    expect(code).toMatch(/<EquityReadingBadge/);
    expect(code).toMatch(/readAt=\{summaryQ\.dataUpdatedAt\}/);
    expect(code).toMatch(/failed=\{summaryQ\.isError\}/);
    expect(code).toMatch(/equityReading\(\{ value: equity, readAt, now, failed, pollMs: SUMMARY_POLL_MS \}\)/);
  });

  it('keeps the badge aging its own reading, with the timer cleaned up', () => {
    expect(code).toMatch(/const \[now, setNow\] = useState\(\(\) => Date\.now\(\)\)/);
    expect(code).toMatch(/window\.setInterval\(\(\) => setNow\(Date\.now\(\)\), 5_000\)/);
    expect(code).toMatch(/return \(\) => window\.clearInterval\(t\)/);
  });

  it('polls the summary on the same interval the badge measures against', () => {
    expect(code).toMatch(/const SUMMARY_POLL_MS = 30_000/);
    expect(code).toMatch(/refetchInterval: SUMMARY_POLL_MS/);
  });

  it('never labels a shared figure `Live`, and settles it with the read that produced it', () => {
    expect(code).not.toMatch(/sub="Live"/);
    expect(code).toMatch(/sub=\{<ReadingProvenance readAt=\{summaryQ\.dataUpdatedAt\} failed=\{summaryQ\.isError\} \/>\}/);
    expect(code).toMatch(/readingProvenance\(\{ readAt, now, failed, pollMs: SUMMARY_POLL_MS \}\)/);
    expect(code).toMatch(/function useReadingNow\(\): number/);
  });

  it('refuses to average over zero fills', () => {
    // `Avg Slippage 0.00 bps / Per fill` and `Avg Latency 0.0 ms / Order → fill` were arithmetic over an
    // empty set, printed as measurements next to tiles that honestly said `Need 30+ fills`.
    const gated = code.match(/summary\.total_fills > 0 \? `\$\{fmtNum/g) ?? [];
    expect(gated.length).toBe(2);
    expect(code).toMatch(/sub=\{summary && summary\.total_fills > 0 \? 'Per fill' : 'No fills yet'\}/);
    expect(code).toMatch(/sub=\{summary && summary\.total_fills > 0 \? 'Order → fill' : 'No fills yet'\}/);
  });

  it('flashes only on a fresh reading', () => {
    expect(code).toMatch(/reading\.state === 'live' && flash !== 'transparent'/);
  });
});
