/**
 * The last two `● LIVE` labels in the shell: a news strip and an engine pill.
 *
 * F-222 recorded four literal liveness labels. The first two (the World Monitor card, the `/nuclear`
 * header) and the `/pnl` money badge are repaired; these are the remaining pair, and they are *different
 * claims* that happened to be written the same way:
 *
 *   `NewsTicker` said `● LIVE` beside a headline strip fed by `news_item` frames on the platform socket.
 *   What it may assert is whether that socket is connected and how old its newest headline is. A socket
 *   that is connected with a 40-minute-old headline is QUIET, not LIVE, and a strip whose socket is down
 *   is FEED DOWN — the headlines stay (they are the last ones received) but the claim changes.
 *
 *   `SuperAdminDashboard` had a *pulsing* green `LIVE` pill beside a badge that already said, in the same
 *   row, `last confirmed …` or `never reached`. The engine reports its own `mode`, so the pill now shows
 *   that, says UNCONFIRMED when the read failed, and STALE when the last read is old. It also stopped
 *   pulsing: motion that asserts activity is the same defect wearing an animation.
 *
 * The rule is the one the whole F-222 family holds: **a liveness label must come from something that
 * happened**, and when the source cannot say, the label must say so rather than pick a colour.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { engineModeClaim, newsTickerState, ENGINE_READ_FRESH_MS, NEWS_QUIET_AFTER_MS } from '../lib/feedClaims';
import { NewsTicker } from '../components/panels/NewsTicker';
import { useStore } from '../store';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');
const codeOf = (src: string) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

const T0 = 1_700_000_000_000;

describe('the news strip states the socket and the age of its newest headline', () => {
  it('never says LIVE when the socket is not connected', () => {
    for (const status of ['disconnected', 'connecting', 'reconnecting', '']) {
      const claim = newsTickerState({ wsStatus: status, newestAt: T0, now: T0 });
      expect(claim.label, status).not.toContain('LIVE');
      expect(claim.label).toBe('○ FEED DOWN');
      expect(claim.tone).toBe('danger');
      expect(claim.title).toMatch(/last ones received/);
    }
  });

  it('states LIVE only for a headline inside the quiet window', () => {
    const fresh = newsTickerState({ wsStatus: 'connected', newestAt: T0, now: T0 + 2 * 60_000 });
    expect(fresh.label).toBe('● LIVE');
    expect(fresh.tone).toBe('ok');

    const boundary = newsTickerState({ wsStatus: 'connected', newestAt: T0, now: T0 + NEWS_QUIET_AFTER_MS });
    expect(boundary.label).toBe('● LIVE');
  });

  it('calls an old headline what it is — quiet, not live', () => {
    const claim = newsTickerState({ wsStatus: 'connected', newestAt: T0, now: T0 + 41 * 60_000 });
    expect(claim.label).toBe('○ QUIET · 41m');
    expect(claim.tone).toBe('warn');
    expect(claim.title).toMatch(/quiet, not live/);
  });

  it('makes no freshness claim when the headline carries no usable time', () => {
    const claim = newsTickerState({ wsStatus: 'connected', newestAt: null, now: T0 });
    expect(claim.label).toBe('● CONNECTED');
    expect(claim.label).not.toContain('LIVE');
    expect(claim.title).toMatch(/No freshness claim is made/);
  });
});

describe('the engine pill states the mode the engine reported', () => {
  it('is UNCONFIRMED after a failed read, whatever it said before', () => {
    const claim = engineModeClaim({ mode: 'paper', readAt: T0, now: T0 + 1_000, failed: true });
    expect(claim.label).toBe('UNCONFIRMED');
    expect(claim.tone).toBe('warn');
  });

  it('shows the mode, and only calls LIVE what the engine calls live', () => {
    expect(engineModeClaim({ mode: 'paper', readAt: T0, now: T0 + 5_000 }).label).toBe('PAPER');
    expect(engineModeClaim({ mode: 'live', readAt: T0, now: T0 + 5_000 }).label).toBe('LIVE');
    expect(engineModeClaim({ mode: 'paper', readAt: T0, now: T0 + 5_000 }).tone).toBe('warn');
    expect(engineModeClaim({ mode: 'live', readAt: T0, now: T0 + 5_000 }).tone).toBe('ok');
  });

  it('marks an old reading stale rather than showing it as current', () => {
    const claim = engineModeClaim({ mode: 'paper', readAt: T0, now: T0 + ENGINE_READ_FRESH_MS + 1 });
    expect(claim.label).toBe('PAPER · STALE');
    expect(claim.tone).toBe('warn');
    expect(claim.title).toMatch(/stale, so the mode may have changed/);
  });

  it('waits for a reading instead of guessing one', () => {
    expect(engineModeClaim({ mode: null, readAt: 0, now: T0 }).label).toBe('…');
    expect(engineModeClaim({ mode: '', readAt: T0, now: T0 }).label).toBe('…');
    expect(engineModeClaim({ mode: null, readAt: 0, now: T0 }).tone).toBe('muted');
  });
});

describe('the components use those rules and no literal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('the ticker renders the derived label for the store state it is given', () => {
    const item = {
      title: 'A headline', source: 'wire', sentiment_score: 0.1, sentiment_label: 'neutral' as const,
      published_at: new Date(T0).toISOString(),
    };
    act(() => {
      useStore.setState({ newsItems: [item], wsStatus: 'disconnected' } as never);
    });
    const down = render(<NewsTicker />);
    expect(down.getByRole('status').textContent).toBe('○ FEED DOWN');
    down.unmount();

    act(() => {
      useStore.setState({ newsItems: [{ ...item, published_at: new Date().toISOString() }], wsStatus: 'connected' } as never);
    });
    const live = render(<NewsTicker />);
    expect(live.getByRole('status').textContent).toBe('● LIVE');
    live.unmount();
  });

  it('keeps no literal liveness label and no decorative pulse in either component', () => {
    const ticker = codeOf(read('components/panels/NewsTicker.tsx'));
    const admin = codeOf(read('pages/SuperAdminDashboard.tsx'));

    expect(ticker).not.toMatch(/● LIVE/);
    expect(ticker).toMatch(/newsTickerState\(\{ wsStatus, newestAt, now \}\)/);
    expect(ticker).toMatch(/role="status"/);

    // The pill used to be a literal LIVE with `animate-pulse` on its dot. Neither may return.
    expect(admin).not.toMatch(/>LIVE<\/span>/);
    expect(admin).toMatch(/modeClaim\.label/);
    expect(admin).toMatch(/modeClaim\.title/);
    expect(admin).toMatch(/engineModeClaim\(/);
    const pillStart = admin.indexOf('MODE_TOKENS[modeClaim.tone]');
    expect(pillStart).toBeGreaterThan(0);
  });
});
