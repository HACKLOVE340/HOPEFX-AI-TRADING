/**
 * The page-reads table is derived, not hand-written — and this is what keeps it that way.
 *
 * `PageReads` draws a board from `PAGE_READS`, the table `scripts/gen_page_reads.mjs` writes out of
 * the pages' own API calls. A generated file that nobody regenerates is worse than no file: it
 * would describe endpoints a page stopped calling months ago, and the board would say *"not asked
 * yet"* about a read that was deleted. So the first test here re-runs the generator in `--check`
 * mode and fails if the committed table is stale.
 *
 * The rest are the invariants the generator promises and the board relies on:
 *
 *  · every path is a GET path under `/api` — the board cannot describe a request it never saw;
 *  · no `/auth/` — the session probe names a person and is already the privacy board's subject;
 *  · no query strings — the body cache keys by path, so `?limit=20` would never match;
 *  · a concrete URL resolves through its dynamic route, so `/orders/abc` finds `/orders/:id`.
 */
import { execFileSync } from 'node:child_process';
import { describe, expect, it } from 'vitest';
import { PAGE_READS } from '../generated/pageReads';
import { labelOf, pageReadsFor } from '../components/system/PageReads';

describe('the reads table a page never has to write', () => {
  it('is current — the committed file is what the generator produces today', () => {
    const out = execFileSync('node', ['scripts/gen_page_reads.mjs', '--check'], {
      cwd: process.cwd(),
      encoding: 'utf8',
    });
    expect(out).toContain('is current');
  });

  it('describes a real share of the routes, not a token few', () => {
    expect(Object.keys(PAGE_READS).length).toBeGreaterThanOrEqual(80);
  });

  it('names only GET-shaped paths under /api, with no query and no credentials', () => {
    for (const [route, paths] of Object.entries(PAGE_READS)) {
      expect(paths.length, route).toBeGreaterThan(0);
      expect(paths.length, route).toBeLessThanOrEqual(6);
      for (const path of paths) {
        expect(path.startsWith('/api/'), `${route} → ${path}`).toBe(true);
        expect(path.includes('?'), `${route} → ${path}`).toBe(false);
        expect(/\/auth(\/|$)/.test(path), `${route} → ${path}`).toBe(false);
        expect(path.includes('${'), `${route} → ${path}`).toBe(false);
      }
    }
  });

  it('resolves a concrete URL through its dynamic route', () => {
    const order = pageReadsFor('/orders/0f8c2a91');
    expect(order.length).toBeGreaterThan(0);
    expect(order).toEqual(PAGE_READS['/orders/:id']);
  });

  it('gives an unknown URL nothing rather than a neighbouring page’s feeds', () => {
    expect(pageReadsFor('/nothing-here/at-all')).toEqual([]);
  });

  it('turns a path into a label a reader can scan', () => {
    expect(labelOf('/api/trading/orders')).toBe('Trading orders');
    expect(labelOf('/api/profiles/{param}/signals')).toBe('Profiles signals');
  });
});
