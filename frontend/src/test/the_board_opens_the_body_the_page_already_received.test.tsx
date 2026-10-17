/**
 * A board with no wiring.
 *
 * `lastBodies` holds the body the page already received; `liveBoard` turns a list of paths into
 * the same drill every other board has. The rules under test are the ones that make that safe:
 * a refusal is a refusal, a failure is a failure, an unasked path is not an empty answer, and no
 * credential-bearing response is ever held.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { lastBody, recordBody, resetLastBodies } from '../hub/spatial/lastBodies';
import { liveBoardConfig } from '../hub/spatial/liveBoard';
import { markExchangeEnd, markExchangeStart, resetExchangeLedger } from '../hub/spatial/provenance';

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};
const text = (node: DrillNode): string =>
  [node.title, node.subtitle ?? '', ...(node.fields ?? []).map((f) => `${f.label}=${String(f.value)}`), ...(node.children ?? []).map(text)].join(' | ');
const depth = (node: DrillNode): number =>
  1 + Math.max(0, ...(node.children ?? []).map(depth));

function exchange(method: string, path: string, status: number, data?: unknown): void {
  const config: { method: string; url: string; baseURL: string; __exchangeId?: number } = { method, url: path, baseURL: '' };
  markExchangeStart(config);
  markExchangeEnd(config, { status, data }, undefined);
}

const board = () => liveBoardConfig({
  id: 'security',
  title: 'Security board',
  sources: [
    { id: 'lockdown', label: 'Lockdown state', endpoint: '/api/security/lockdown' },
    { id: 'alerts', label: 'Critical alerts', endpoint: '/api/security/alerts' },
    { id: 'attacks', label: 'Attack feed', endpoint: '/api/security/attacks' },
    { id: 'blocked', label: 'Blocked addresses', endpoint: '/api/security/blocked-ips' },
  ],
});

beforeEach(() => {
  resetLastBodies();
  resetExchangeLedger();
});

describe('a board built from the bodies the page already received', () => {
  it('opens the answer, reaches the leaf, and states the field the payload holds', () => {
    exchange('get', '/api/security/lockdown', 200, { lockdown_active: false, reason: 'none' });
    recordBody('/api/security/lockdown', { lockdown_active: false, reason: 'none' });

    const config = board();
    expect(config.sources[0]?.state).toBe('ready');
    const source = find(drillFromAuto(config), 'auto:security:lockdown')!;
    expect(depth(source)).toBeGreaterThanOrEqual(5);
    // The leaf states the field, the JSON type it held and its value — read from the body, not
    // from the figure on screen.
    expect(text(source)).toContain('lockdown_active');
    expect(text(source)).toContain('value=false');
    expect(text(source)).toContain('value=none');
  });

  it('keeps a refusal a refusal and a failure a failure', () => {
    exchange('get', '/api/security/alerts', 401);
    exchange('get', '/api/security/attacks', 500);

    const config = board();
    expect(config.sources[1]?.state).toBe('refused');
    expect(config.sources[2]?.state).toBe('error');
    const tree = drillFromAuto(config);
    expect(text(find(tree, 'auto:security:alerts')!)).toContain('401');
    expect(text(find(tree, 'auto:security:attacks')!)).toContain('500');
    // A failed source dresses no invented group: the body node exists, but it has no tree.
    expect(find(tree, 'auto:security:attacks:payload:tree')).toBeNull();
    expect(find(tree, 'auto:security:attacks:payload')?.leafReason ?? '').toContain('The read failed');
  });

  it('does not paint an unasked path as an empty answer', () => {
    const config = board();
    expect(config.sources[3]?.state).toBe('loading');
    expect(config.sources[3]?.payload).toBeUndefined();
    const leaf = text(find(drillFromAuto(config), 'auto:security:blocked')!);
    expect(leaf).toContain('not asked on this surface yet');
    expect(leaf).not.toContain('0 entries');
  });

  it('never holds a credential-bearing response', () => {
    recordBody('/api/auth/login', { access_token: 'secret-token', refresh_token: 'other' });
    recordBody('/api/auth/me', { email: 'someone@hopefx.example' });
    recordBody('/api/billing/payment-methods', [{ last4: '4242' }]);
    expect(lastBody('/api/auth/login')).toBeNull();
    expect(lastBody('/api/auth/me')).toBeNull();
    expect(lastBody('/api/billing/payment-methods')).toBeNull();
  });

  it('keeps at most 48 paths, dropping the oldest request first', () => {
    for (let i = 0; i < 60; i += 1) recordBody(`/api/probe/${i}`, { i });
    expect(lastBody('/api/probe/0')).toBeNull();
    expect(lastBody('/api/probe/59')).not.toBeNull();
  });

  it('matches the body by path, ignoring host and query', () => {
    recordBody('https://hopefx.example/api/notifications?page=2&limit=20', { items: [] });
    expect(lastBody('/api/notifications')).not.toBeNull();
    const config = liveBoardConfig({
      id: 'notifications', title: 'Inbox board',
      sources: [{ id: 'page', label: 'This page', endpoint: '/api/notifications' }],
    });
    expect(config.sources[0]?.state).toBe('ready');
  });
});
