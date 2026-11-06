/**
 * The flagship panel: the equity curve must have one point per *sample*, not per day.
 *
 * Measured on the running platform 2026-10-14: `GET /api/performance/equity-curve`
 * answered two samples one second apart —
 *
 *     {"timestamp":"2026-10-14T17:40:45.657645","equity":100000.0, ...}
 *     {"timestamp":"2026-10-14T17:40:46.657645","equity":99999.8631, ...}
 —
 * and the panel mounted an empty 1058×240 chart with a TradingView watermark on it. The
 * cause was in this page: the chart's time key was `timestamp.slice(0, 10)` (the calendar
 * date) and the dedupe kept one point per key, so every sample of a day collapsed onto
 * one and the series had a single point. One point draws nothing at all.
 *
 * The second half of the same defect is in the sandbox's language tag. `lightweight-charts`
 * defaults its `localization.locale` to `navigator.language`; this environment reports
 * `en-US@posix`, which is not valid BCP-47, so `Intl` threw inside the library's paint pass
 * (`RangeError: Invalid language tag: en-US@posix`) and every canvas stayed at its 300×150
 * default bitmap with nothing on the page saying so.
 */
import { describe, expect, it, vi } from 'vitest';

import { toChartPoints } from '../pages/Dashboard';
import { APP_LOCALE, formatDate, formatNumber } from '../lib/locale';

const sample = (timestamp: string, equity: number) => ({ timestamp, equity, drawdown: 0 });

describe('the equity curve is drawn from samples, not from calendar days', () => {
  it('keeps every sample, even when a whole day shares one date', () => {
    const points = toChartPoints([
      sample('2026-10-14T17:40:45.657645', 100000.0),
      sample('2026-10-14T17:40:46.657645', 99999.86),
    ]);
    // The defect: a date key collapsed these to ONE point, and one point draws nothing.
    expect(points).toHaveLength(2);
    expect(points.map((p) => p.value)).toEqual([100000.0, 99999.86]);
  });

  it('reads a zone-less timestamp as UTC, the way the loader indexes the CSVs', () => {
    const [point] = toChartPoints([sample('2026-10-14T17:40:45', 100000)]);
    // 17:40:45Z, and NOT 17:40:45 shifted by the reader's own offset.
    expect(point?.time).toBe(Date.parse('2026-10-14T17:40:45Z') / 1000);
    const withZone = toChartPoints([sample('2026-10-14T17:40:45+02:00', 100000)]);
    expect(withZone[0]?.time).toBe(Date.parse('2026-10-14T15:40:45Z') / 1000);
  });

  it('sorts ascending whatever order the API used', () => {
    const points = toChartPoints([
      sample('2026-10-14T17:40:46Z', 2),
      sample('2026-10-14T17:40:45Z', 1),
    ]);
    expect(points.map((p) => p.value)).toEqual([1, 2]);
  });

  it('keeps the last sample inside a second, because that is the axis resolution', () => {
    const points = toChartPoints([
      sample('2026-10-14T17:40:45.000000', 1),
      sample('2026-10-14T17:40:45.900000', 2),
    ]);
    expect(points).toHaveLength(1);
    expect(points[0]?.value).toBe(2);
  });

  it('drops samples it cannot place on a time axis instead of inventing one', () => {
    const points = toChartPoints([
      sample('not-a-time', 5),
      sample('', 6),
      { timestamp: '2026-10-14T17:40:45Z', equity: Number.NaN, drawdown: 0 },
      sample('2026-10-14T17:40:45Z', 7),
    ] as never);
    expect(points).toHaveLength(1);
    expect(points[0]?.value).toBe(7);
  });

  it('survives null and undefined without throwing', () => {
    expect(toChartPoints(null as never)).toEqual([]);
    expect(toChartPoints(undefined as never)).toEqual([]);
    expect(toChartPoints([])).toEqual([]);
  });
});

describe('a malformed browser language tag cannot take a surface down', () => {
  it('resolves to a tag Intl accepts, even here', () => {
    expect(() => new Intl.NumberFormat(APP_LOCALE)).not.toThrow();
    expect(APP_LOCALE).toMatch(/^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/);
  });

  it('falls back when the browser reports a tag Intl refuses', async () => {
    // The environment this was found in: `navigator.language === 'en-US@posix'`, which is
    // not BCP-47. Vitest's own jsdom reports a valid tag, so without this stub the test
    // above passes against an implementation that simply returns `navigator.language` —
    // a control that cannot fail. Re-import the module with the reported tag replaced.
    const langDesc = Object.getOwnPropertyDescriptor(window.navigator, 'language');
    const langsDesc = Object.getOwnPropertyDescriptor(window.navigator, 'languages');
    Object.defineProperty(window.navigator, 'language', { configurable: true, get: () => 'en-US@posix' });
    Object.defineProperty(window.navigator, 'languages', { configurable: true, get: () => ['en-US@posix'] });
    vi.resetModules();
    try {
      const mod = await import('../lib/locale');
      expect(mod.APP_LOCALE).toBe('en-US');
      expect(() => new Intl.NumberFormat(mod.APP_LOCALE)).not.toThrow();
      expect(mod.formatNumber(1234.5)).toBe('1,234.5');
    } finally {
      if (langDesc) Object.defineProperty(window.navigator, 'language', langDesc);
      else delete (window.navigator as unknown as { language?: string }).language;
      if (langsDesc) Object.defineProperty(window.navigator, 'languages', langsDesc);
      else delete (window.navigator as unknown as { languages?: readonly string[] }).languages;
      vi.resetModules();
    }
  });

  it('formats a number and a date without throwing, whatever the tag', () => {
    // In this environment `navigator.language` is `en-US@posix`, so these calls are the
    // regression: before `lib/locale.ts` they were built from that tag and threw.
    expect(formatNumber(99999.8631, { style: 'currency', currency: 'USD' })).toContain('99,999.86');
    expect(formatNumber(Number.NaN)).toBe('—');
    expect(formatDate('2026-10-14T17:40:45Z')).not.toBe('—');
    expect(formatDate('not-a-date')).toBe('—');
  });
});
