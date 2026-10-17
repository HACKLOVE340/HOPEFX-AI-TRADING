/**
 * The policy page holds no figures. The one fact it can state about this browser is which account
 * the policy applies to — and it must keep saying "signed out" when the server says 401 (refused),
 * not render that as a failure to read.
 */
import { describe, expect, it, vi } from 'vitest';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { sessionBoardConfig } from '../hub/spatial/sessionBoard';

const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};
const text = (node: DrillNode): string =>
  [node.title, node.subtitle ?? '', ...(node.fields ?? []).map((f) => `${f.label}=${String(f.value)}`), ...(node.children ?? []).map(text)]
    .join(' | ');

describe('the privacy page', () => {
  it('says the policy applies to the signed-out browser when the session is refused', () => {
    const config = sessionBoardConfig({
      title: 'Privacy board',
      path: '/privacy',
      session: { status: 401, ok: false, body: { detail: 'Not authenticated' } },
      note: 'this page holds no data of its own',
    });
    const board = drillFromAuto(config);
    expect(config.sources[0]?.state).toBe('refused');
    expect(text(find(board, 'auto:session:session')!)).toContain('401');
    expect(text(find(board, 'auto:session:session')!)).toContain('Not authenticated');
  });

  it('names the signed-in account when there is one', () => {
    const config = sessionBoardConfig({
      title: 'Privacy board',
      path: '/privacy',
      session: { status: 200, ok: true, body: { email: 'someone@hopefx.example', role: 'viewer' } },
      note: 'this page holds no data of its own',
    });
    expect(config.sources[0]?.state).toBe('ready');
    expect(text(drillFromAuto(config))).toContain('someone@hopefx.example');
  });
});

describe('the privacy page, when the network never answers', () => {
  it('reports a failed read instead of an endless question', () => {
    const config = sessionBoardConfig({
      title: 'Privacy board', path: '/privacy',
      session: { status: 0, ok: false, body: null },
      note: 'this page holds no data of its own',
    });
    const read = find(drillFromAuto(config), 'auto:session:session')!;
    expect(config.sources[0]?.state).toBe('error');
    expect(text(read)).toContain('did not complete');
    expect(text(read)).not.toContain('nobody is signed in');
  });
});
