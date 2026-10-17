/**
 * "No" is an answer. A 500 is not.
 *
 * `/api/auth/me` answers a stranger with `401 Not authenticated`. That is the platform working
 * correctly on a sign-in screen, a registration form and a not-found page, and painting it in the
 * language reserved for a read that did not complete tells the reader something false. The board's
 * vocabulary now separates the two: `refused` (the server answered, and the answer was no) from
 * `error` (the read did not complete).
 *
 * The refusal is still a record with provenance — the exchange, its status, and the body the server
 * sent — so the drill reaches a real fact at depth rather than stopping at a blank.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { markExchangeEnd, markExchangeStart, resetExchangeLedger, latestExchange } from '../hub/spatial/provenance';
import { describeAuto, drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { sessionBoardConfig, type SessionAnswer } from '../hub/spatial/sessionBoard';

function record(endpoint: string, data: unknown, status: number): void {
  const config = { method: 'get', url: endpoint.replace(/^\/api/, ''), baseURL: '/api' };
  markExchangeStart(config, 1_000);
  markExchangeEnd(config, { status, data, headers: { 'content-type': 'application/json' } }, new Error(`HTTP ${status}`), 1_040);
}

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

const UNAUTHENTICATED: SessionAnswer = { status: 401, ok: false, body: { detail: 'Not authenticated' } };
const BROKEN: SessionAnswer = { status: 502, ok: false, body: { detail: 'upstream down' } };
const SIGNED_IN: SessionAnswer = { status: 200, ok: true, body: { email: 'trader@hopefx.io', role: 'trader' } };

beforeEach(() => resetExchangeLedger());

describe('a refusal is recorded as a refusal', () => {
  it('says nobody is signed in rather than that the read failed', () => {
    record('/api/auth/me', UNAUTHENTICATED.body, 401);
    const config = sessionBoardConfig({ title: 'Session board', path: '/login', session: UNAUTHENTICATED });
    const source = config.sources[0];
    expect(source?.state).toBe('refused');
    expect(source?.error).toContain('nobody is signed in');
    const node = find(drillFromAuto(config), 'auto:session:session');
    expect(node?.kind).not.toBe('risk');
    expect(text(node!)).toContain('refused');
    expect(text(node!)).not.toContain('read failed');
  });

  it('still drills the refusal body to depth, with the 401 exchange above it', () => {
    record('/api/auth/me', UNAUTHENTICATED.body, 401);
    const node = find(drillFromAuto(sessionBoardConfig({ title: 'Session board', path: '/login', session: UNAUTHENTICATED })), 'auto:session:session');
    expect(maxDepth(node!)).toBeGreaterThanOrEqual(5);
    const exchange = find(node!, 'auto:session:session:ex:exchange');
    expect(text(exchange!)).toContain('GET /api/auth/me');
    expect(text(exchange!)).toContain('401');
    expect(text(node!)).toContain('Not authenticated');
  });

  it('puts the address the visitor asked for beside the read, not inside it', () => {
    const config = sessionBoardConfig({ title: 'Route board', path: '/this-page-does-not-exist', session: UNAUTHENTICATED });
    expect(config.subtitle).toBe('/this-page-does-not-exist · /api/auth/me');
    expect(config.sources[0]?.payload).toEqual({ detail: 'Not authenticated' });
  });

  it('counts a refusal in the board sentence as an answer with its status', () => {
    record('/api/auth/me', UNAUTHENTICATED.body, 401);
    const sentence = describeAuto(sessionBoardConfig({ title: 'Session board', path: '/login', session: UNAUTHENTICATED }));
    expect(sentence).toContain('This session refused (401)');
  });
});

describe('a real failure stays a failure', () => {
  it('paints a 502 as a risk with the reason', () => {
    record('/api/auth/me', BROKEN.body, 502);
    const config = sessionBoardConfig({ title: 'Session board', path: '/login', session: BROKEN });
    expect(config.sources[0]?.state).toBe('error');
    const node = find(drillFromAuto(config), 'auto:session:session');
    expect(node?.kind).toBe('risk');
    expect(text(node!)).toContain('read failed');
  });

  it('never borrows the earlier 401 as the 502’s provenance', () => {
    record('/api/auth/me', UNAUTHENTICATED.body, 401);
    record('/api/auth/me', BROKEN.body, 502);
    const config = sessionBoardConfig({ title: 'Session board', path: '/login', session: BROKEN });
    const exchange = find(drillFromAuto(config), 'auto:session:session:ex:exchange');
    expect(text(exchange!)).toContain('502');
    expect(text(exchange!)).not.toContain('401');
  });
});

describe('a signed-in visitor sees the account', () => {
  it('marks the source ready and opens the account fields', () => {
    record('/api/auth/me', SIGNED_IN.body, 200);
    const config = sessionBoardConfig({ title: 'Session board', path: '/login', session: SIGNED_IN });
    expect(config.sources[0]?.state).toBe('ready');
    const node = find(drillFromAuto(config), 'auto:session:session');
    expect(text(node!)).toContain('trader@hopefx.io');
  });
});

describe('the exchange lookup for a refusal is the refusal itself', () => {
  it('returns the last unsuccessful exchange for that path', () => {
    record('/api/auth/me', { detail: 'Not authenticated' }, 401);
    const entry = latestExchange('/api/auth/me', (e) => !e.ok);
    expect(entry?.status).toBe(401);
  });
});
