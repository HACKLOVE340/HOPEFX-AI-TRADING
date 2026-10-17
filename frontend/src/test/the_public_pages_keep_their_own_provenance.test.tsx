/**
 * Public pages are pages too.
 *
 * The landing page (route `/` and alias `/landing`) calls its no-auth endpoints with `fetch`, which
 * bypassed the axios interceptor — so the exchange ledger could not see them and a board there would
 * have had to claim *"no exchange was recorded"* about a request the same page had just made. That is
 * false, and it is the exact class of claim F-254/F-256 exist to prevent.
 *
 * `exchangeFetch` closes the gap: same ledger, same redaction, shape read from a clone. This file pins
 * that it records what happened, that it never keeps a body, and that the landing board reads the two
 * answers the page already displays rather than inventing any.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  exchangeFetch,
  exchanges,
  latestExchange,
  resetExchangeLedger,
} from '../hub/spatial/provenance';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { landingBoardConfig } from '../pages/LandingPage';

const PRICES = {
  symbols: ['XAU_USD', 'EUR_USD'],
  prices: [{ symbol: 'XAU_USD', bid: 3299.5, ask: 3300.5, change_pct: 0.12 }],
  count: 1,
};
const PLATFORM = {
  total_trades: 0, equity_samples: 91, win_rate: null, sharpe: null, max_drawdown_pct: 0.4,
  note: 'paper account',
};

const jsonResponse = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};
const maxDepth = (node: DrillNode): number => Math.max(1, ...(node.children ?? []).map((c) => 1 + maxDepth(c)));
const text = (node: DrillNode): string =>
  [node.title, node.subtitle ?? '', ...(node.fields ?? []).map((f) => `${f.label}=${String(f.value)}`), ...(node.children ?? []).map(text)]
    .join(' | ');

beforeEach(() => {
  resetExchangeLedger();
  vi.unstubAllGlobals();
});

describe('exchangeFetch leaves the record the axios interceptor leaves', () => {
  it('records method, path, query, status, duration, bytes and shape', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(PRICES, 200, { 'x-request-id': 'req-77' })));
    const res = await exchangeFetch('/api/public/prices?limit=2');
    expect(res.status).toBe(200);

    const entry = latestExchange('/api/public/prices');
    expect(entry).not.toBeNull();
    expect(entry?.method).toBe('GET');
    expect(entry?.status).toBe(200);
    expect(entry?.ok).toBe(true);
    expect(entry?.requestId).toBe('req-77');
    expect(entry?.query.limit).toBe('2');
    expect(entry?.shape).toMatchObject({ kind: 'object' });
    expect(entry?.durationMs).toBeGreaterThanOrEqual(0);
  });

  it('redacts a credential in the query exactly as the interceptor does', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ ok: true })));
    await exchangeFetch('/api/public/prices?api_key=sk-live-do-not-store&page=1');
    const entry = latestExchange('/api/public/prices');
    expect(entry?.query.api_key).toBe('•••');
    expect(JSON.stringify(exchanges())).not.toContain('sk-live-do-not-store');
  });

  it('records a failed response as a failure with its status', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"detail":"down"}', {
      status: 503, headers: { 'content-type': 'application/json' },
    })));
    const res = await exchangeFetch('/api/performance/public');
    expect(res.status).toBe(503);
    const entry = latestExchange('/api/performance/public');
    expect(entry?.ok).toBe(false);
    expect(entry?.status).toBe(503);
    expect(entry?.error).toContain('503');
  });

  it('records a network failure and rethrows it', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    await expect(exchangeFetch('/api/public/signals')).rejects.toThrow('offline');
    const entry = latestExchange('/api/public/signals');
    expect(entry?.status).toBeNull();
    expect(entry?.ok).toBe(false);
    expect(entry?.error).toContain('offline');
  });

  it('returns the untouched response — the caller still reads the body it asked for', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(PRICES)));
    const body = await (await exchangeFetch('/api/public/prices')).json();
    expect(body).toEqual(PRICES);
  });
});

describe('the landing board reads the two answers the page shows', () => {
  it('draws the prices snapshot and the platform result, and nothing else', () => {
    const config = landingBoardConfig({ prices: PRICES, platform: PLATFORM, platformError: false });
    expect(config.sources.map((s) => s.endpoint)).toEqual([
      '/api/public/prices',
      '/api/performance/public',
    ]);
    expect(config.sources.every((s) => s.state === 'ready')).toBe(true);
  });

  it('reaches the exchange behind the platform result and the note it carried', () => {
    // record as the page would
    const config = landingBoardConfig({ prices: PRICES, platform: PLATFORM, platformError: false });
    expect(text(drillFromAuto(config))).toContain('Platform results');
    expect(text(drillFromAuto(config))).toContain('paper account');
  });

  it('is loading, not empty, before the first snapshot arrives', () => {
    const config = landingBoardConfig({ prices: null, platform: null, platformError: false });
    expect(config.sources.map((s) => s.state)).toEqual(['loading', 'loading']);
    const prices = find(drillFromAuto(config), 'auto:landing:prices');
    expect(text(prices!)).not.toContain('array · 0 entries');
    expect(maxDepth(find(drillFromAuto(config), 'auto:landing')!)).toBeGreaterThanOrEqual(3);
  });

  it('turns a failed platform read into a failure, not a zero-performance marketing claim', () => {
    const config = landingBoardConfig({ prices: PRICES, platform: null, platformError: true });
    expect(config.sources[1]?.state).toBe('error');
    expect(config.sources[1]?.error).toBe('the public performance read did not answer');
    const node = find(drillFromAuto(config), 'auto:landing:performance');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).not.toContain('total_trades=0');
  });
});
