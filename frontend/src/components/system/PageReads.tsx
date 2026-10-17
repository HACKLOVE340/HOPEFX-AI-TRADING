/**
 * PageReads.tsx — the board a page gets from the reads it already declares.
 *
 * `PayloadWorkspace` needs a list of endpoints. Thirty-three surfaces had one written by hand; the
 * rest had the reads but not the list, which is where eighty pages stalled. The list is not missing
 * — `useApi` maps every `xxxApi.method()` to its path and every page names the methods it calls, so
 * `scripts/gen_page_reads.mjs` derives the table and this component turns it into a board.
 *
 * Two properties matter more than the wiring:
 *
 *  · **It cannot invent a read.** Each source is resolved through `liveSource`, which answers only
 *    from the body cache and the exchange ledger: a path the page has not asked yet is *loading*,
 *    a 401/403 is *refused*, and anything else non-ok is *error* carrying the ledger's sentence.
 *  · **It makes no request.** The page's own read is the only one; the board opens its result.
 */
import React, { useMemo } from 'react';
import { useLocation } from 'react-router-dom';
import { PayloadWorkspace } from './PayloadWorkspace';
import { useLiveBoard, type LiveSourceSpec } from '../../hub/spatial/liveBoard';
import { PAGE_READS } from '../../generated/pageReads';

/** `/api/trading/orders` → `Trading orders`. */
export function labelOf(endpoint: string): string {
  const words = endpoint
    .replace(/^\/api\//, '')
    .split('/')
    .filter((seg) => seg && seg !== '{param}')
    .slice(-2)
    .join(' ')
    .replace(/[-_]+/g, ' ')
    .trim();
  if (!words) return 'Read';
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The endpoints a concrete URL reads: the table's own key, or the pattern whose shape it fits. */
export function pageReadsFor(pathname: string, table: Readonly<Record<string, readonly string[]>> = PAGE_READS): readonly string[] {
  const exact = table[pathname];
  if (exact) return exact;
  const wanted = pathname.split('/').filter(Boolean);
  let best: { key: string; paths: readonly string[] } | null = null;
  for (const [key, paths] of Object.entries(table)) {
    const shape = key.split('/').filter(Boolean);
    if (shape.length !== wanted.length) continue;
    const fits = shape.every((seg, i) => seg.startsWith(':') || seg === wanted[i]);
    if (!fits) continue;
    if (!best || key.length > best.key.length) best = { key, paths };
  }
  return best?.paths ?? [];
}

export const PageReads: React.FC<{
  /** A page whose own board already opens an exchange can keep it out of this one. */
  exclude?: readonly string[];
  height?: number;
  testId?: string;
}> = ({ exclude, height = 220, testId = 'page-reads' }) => {
  const { pathname } = useLocation();
  const endpoints = useMemo(() => {
    const skip = new Set(exclude ?? []);
    return pageReadsFor(pathname).filter((p) => !skip.has(p)).slice(0, 5);
  }, [pathname, exclude]);
  const sources = useMemo<LiveSourceSpec[]>(
    () => endpoints.map((endpoint) => {
      const param = endpoint.indexOf('{param}');
      return {
        id: endpoint.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '') || 'read',
        label: labelOf(endpoint),
        endpoint,
        ...(param >= 0 ? { prefix: endpoint.slice(0, param) } : {}),
      };
    }),
    [endpoints],
  );
  const board = useLiveBoard({
    id: `page-reads:${pathname}`,
    title: 'Reads on this page',
    subtitle: `${endpoints.length} ${endpoints.length === 1 ? 'feed' : 'feeds'} this page calls`,
    sources,
  });

  if (endpoints.length === 0) return null;
  return <PayloadWorkspace config={board} height={height} testId={testId} />;
};
