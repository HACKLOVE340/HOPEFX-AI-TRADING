/**
 * `/mobile` is the mobile API; the page lives at `/mobile-app` until that mount can move.
 *
 * The page reads two answers: the pairing configuration and the devices paired to this account.
 * A failed sessions read used to leave `[]` in state — identical to "no devices paired" — which on a
 * security page is the worst possible confusion.
 */
import { describe, expect, it, vi } from 'vitest';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { mobileBoardConfig } from '../pages/MobilePage';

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

describe('the mobile board', () => {
  it('reads the pairing config and the paired-device list', () => {
    const config = mobileBoardConfig({
      config: { pair_code: 'ABC123' }, sessions: [{ session_id: 's1' }], sessionsFailed: false,
      loading: false, reload: vi.fn(),
    });
    expect(config.sources.map((s) => s.endpoint)).toEqual([
      '/api/mobile/config',
      '/api/mobile/sessions',
    ]);
    expect(config.sources.every((s) => s.state === 'ready')).toBe(true);
  });

  it('calls a failed device read a failure, not an empty list', () => {
    const config = mobileBoardConfig({
      config: { pair_code: 'ABC123' }, sessions: [], sessionsFailed: true,
      loading: false, reload: vi.fn(),
    });
    const node = find(drillFromAuto(config), 'auto:mobile:sessions');
    expect(config.sources[1]?.state).toBe('error');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).toContain('an unknown list is not an empty one');
    expect(text(node!)).not.toContain('array · 0 entries');
  });

  it('passes the page’s own reload to the board', () => {
    const reload = vi.fn();
    const config = mobileBoardConfig({ config: null, sessions: [], sessionsFailed: false, loading: true, reload });
    expect(config.sources[0]?.state).toBe('loading');
    config.reload?.();
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
