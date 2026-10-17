/**
 * The structural fix: depth no longer ends where the payload's shape ends.
 *
 * Every figure on screen arrived through a request whose method, path, redacted parameters,
 * status, duration, size and payload shape are known. The ledger keeps them, and the board hangs
 * them under the source — so a flat payload still reaches five levels, and an empty one reaches
 * four. What the ledger must never keep is a body or a credential.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  describeExchange,
  exchangeDrill,
  exchanges,
  latestExchange,
  markExchangeEnd,
  markExchangeStart,
  resetExchangeLedger,
} from '../hub/spatial/provenance';
import { drillFromAuto, groupsOf, sceneFromAuto, shapeSentence, type AutoBoardConfig } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};

const depthOf = (node: DrillNode, id: string, depth = 1): number => {
  if (node.id === id) return depth;
  for (const child of node.children ?? []) {
    const d = depthOf(child, id, depth + 1);
    if (d > 0) return d;
  }
  return 0;
};

beforeEach(() => resetExchangeLedger());

describe('the exchange ledger records the truth about a read and nothing else', () => {
  it('records method, path, redacted query, status, duration, size and shape', () => {
    const config = {
      method: 'get',
      url: '/calendar/high-impact',
      baseURL: '/api',
      params: { window: 30, api_key: 'sk-should-not-appear', token: 'abc' },
    };
    const id = markExchangeStart(config, 1_000);
    markExchangeEnd(config, { status: 200, data: [{ id: 1 }, { id: 2 }], headers: { 'content-type': 'application/json' } }, undefined, 1_250);
    const entry = exchanges().find((e) => e.id === id);
    expect(entry).toBeDefined();
    expect(entry?.path).toBe('/api/calendar/high-impact');
    expect(entry?.query.window).toBe('30');
    expect(entry?.query.api_key).toBe('•••');
    expect(entry?.query.token).toBe('•••');
    expect(entry?.status).toBe(200);
    expect(entry?.ok).toBe(true);
    expect(entry?.durationMs).toBe(250);
    expect(entry?.shape).toEqual({ kind: 'array', keys: [], count: 2 });
    // No body is stored anywhere in the record.
    expect(JSON.stringify(entry)).not.toContain('sk-should-not-appear');
  });

  it('records a failure as a failure, with its status and reason', () => {
    const config = { method: 'post', url: '/trading/orders', baseURL: '/api' };
    markExchangeStart(config, 5_000);
    markExchangeEnd(config, { status: 503, data: { detail: 'gate refused' } }, new Error('Request failed'), 5_100);
    const entry = latestExchange('/api/trading/orders');
    expect(entry?.ok).toBe(false);
    expect(entry?.status).toBe(503);
    expect(entry?.error).toMatch(/HTTP 503/);
  });

  it('finds the newest exchange for a path and ignores the rest', () => {
    const a = { method: 'get', url: '/news/latest', baseURL: '/api' };
    const b = { method: 'get', url: '/calendar/upcoming', baseURL: '/api' };
    markExchangeStart(a, 1); markExchangeEnd(a, { status: 200, data: { total: 0 } }, undefined, 2);
    markExchangeStart(b, 3); markExchangeEnd(b, { status: 200, data: [] }, undefined, 4);
    expect(latestExchange('/api/news')?.path).toBe('/api/news/latest');
    expect(latestExchange('/api/nothing')).toBeNull();
  });
});

describe('the exchange drills five levels without inventing anything', () => {
  it('reaches a query parameter, the response status and the body field', () => {
    const config = { method: 'get', url: '/advanced/correlation', baseURL: '/api', params: { window: 30 } };
    markExchangeStart(config, 1_000);
    markExchangeEnd(config, { status: 200, data: { symbols: [], window: 30 }, headers: { 'x-request-id': 'req-9' } }, undefined, 1_400);
    const node = exchangeDrill(latestExchange('/api/advanced/correlation'), 'x', { symbols: [], window: 30 });

    expect(depthOf(node, 'x:exchange:request:q:window')).toBe(3);
    expect(depthOf(node, 'x:exchange:response:body/window')).toBe(4);
    const status = node.children?.[1]?.fields?.find((f) => f.key === 'status');
    expect(status?.value).toBe(200);
    const requestId = node.children?.[1]?.fields?.find((f) => f.key === 'request_id');
    expect(requestId?.value).toBe('req-9');
    const body = find(node, 'x:exchange:response:body/window');
    expect(body?.subtitle).toMatch(/number · 30/);
  });

  it('says plainly when no exchange was recorded', () => {
    const node = exchangeDrill(null, 'none');
    expect(node.measured).toBe(false);
    expect(node.leafReason).toMatch(/not the same as no request/);
    expect(describeExchange(null)).toMatch(/No exchange was recorded/);
  });

  it('states the sentence with the measured status and duration', () => {
    const config = { method: 'get', url: '/pnl/summary', baseURL: '/api' };
    markExchangeStart(config, 1_000);
    markExchangeEnd(config, { status: 200, data: {} }, undefined, 1_120);
    expect(describeExchange(latestExchange('/api/pnl'))).toBe('GET /api/pnl/summary → 200 in 120 ms, 2 bytes.');
  });
});

describe('any payload gets a board, and the board reaches the exchange', () => {
  const config = (over: Partial<AutoBoardConfig> = {}): AutoBoardConfig => ({
    id: 'cal',
    title: 'Calendar board',
    sources: [{
      id: 'events',
      label: 'High impact',
      endpoint: '/api/calendar/high-impact',
      state: 'ready',
      payload: [],
    }],
    ...over,
  });

  it('draws a source and its groups, with one edge per group and no invention', () => {
    const { nodes, edges } = sceneFromAuto({
      id: 'g', title: 'Geo', sources: [{
        id: 'a', label: 'Assessment', endpoint: '/api/news/geopolitical/assessment', state: 'ready',
        payload: { global_risk_score: 100, key_events: [{}, {}] },
      }],
    });
    expect(nodes.map((n) => n.id)).toEqual(['auto:g:a', 'auto:g:a:g:global_risk_score', 'auto:g:a:g:key_events']);
    expect(edges).toHaveLength(2);
    expect(nodes[1]?.metric).toBe('number · 100');
    expect(nodes[2]?.metric).toBe('array · 2 entries');
  });

  it('a flat object still reaches five levels through the exchange', () => {
    const http = { method: 'get', url: '/signals/summary', baseURL: '/api' };
    markExchangeStart(http, 1_000);
    markExchangeEnd(http, { status: 200, data: { active_signals: 0 } }, undefined, 1_090);

    const tree = drillFromAuto({
      id: 'sig', title: 'Signals',
      sources: [{ id: 'summary', label: 'Summary', endpoint: '/api/signals/summary', state: 'ready', payload: { active_signals: 0 } }],
    });
    // root → source → exchange → response → body → field
    expect(depthOf(tree, 'auto:sig:summary:ex:exchange:response:body/active_signals')).toBe(6);
    expect(depthOf(tree, 'auto:sig:summary:payload:tree/active_signals')).toBe(5);
    const status = find(tree, 'auto:sig:summary:ex:exchange:response');
    expect(status?.subtitle).toMatch(/200 · ok/);
  });

  it('an empty array is an answer with a reason, not a failed read', () => {
    const payload = find(drillFromAuto(config()), 'auto:cal:events:payload');
    expect(payload?.measured).toBe(true);
    expect(payload?.leafReason).toMatch(/empty container.*real answer/);
    expect(shapeSentence([])).toBe('array · 0 entries');
  });

  it('a failed read draws no body and names the failure', () => {
    const failed = config({ sources: [{
      id: 'events', label: 'High impact', endpoint: '/api/calendar/high-impact',
      state: 'error', error: 'the calendar request did not answer', payload: undefined,
    }] });
    const tree = drillFromAuto(failed);
    const source = find(tree, 'auto:cal:events');
    expect(source?.measured).toBe(false);
    const payload = find(tree, 'auto:cal:events:payload');
    expect(payload?.children ?? []).toHaveLength(0);
    expect(payload?.leafReason).toMatch(/error is the record/);
    expect(sceneFromAuto(failed).nodes.map((n) => n.id)).toContain('auto:cal:events:failed');
  });

  it('groups a scalar payload as one value rather than nothing', () => {
    expect(groupsOf(7)).toEqual([['value', 7]]);
    expect(shapeSentence(null)).toMatch(/null — the source returned no value/);
  });

  it('offers a reload that acts on the page, not a link away', () => {
    const reload = vi.fn();
    const tree = drillFromAuto(config({ reload }));
    const action = tree.actions?.[0];
    expect(action?.label).toBe('Read every source again');
    void action?.run();
    expect(reload).toHaveBeenCalled();
  });
});
