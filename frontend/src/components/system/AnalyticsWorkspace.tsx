/**
 * AnalyticsWorkspace.tsx — the curve, its samples and the trades behind it.
 *
 * One surface instead of a hub of links: the equity line in space (height is the sample's place in
 * the observed range), each sample openable, and each trade openable down to the row the source sent.
 *
 * It does not compute a win rate or a Sharpe. Those are the summary's own fields, and when the summary
 * returns `null` the surface prints the reason the field is empty — "no closed trades, so a win rate
 * has no denominator" — rather than a dash that could be read as 0%.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromAnalytics,
  sceneFromAnalytics,
  type EquitySample,
  type PerformanceSummary,
  type TradeRow,
} from '../../hub/spatial/analyticsScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

const RANGES = [
  { id: '1d', label: '1D', hours: 24 },
  { id: '7d', label: '7D', hours: 24 * 7 },
  { id: '30d', label: '30D', hours: 24 * 30 },
  { id: 'all', label: 'ALL', hours: Infinity },
] as const;

export const AnalyticsWorkspace: React.FC<{ height?: number }> = ({ height = 440 }) => {
  const [range, setRange] = useState<(typeof RANGES)[number]['id']>('all');
  const [recordKey, setRecordKey] = useState<string | null>(null);

  const curve = useQuery<EquitySample[]>({
    queryKey: ['analytics', 'curve'],
    queryFn: async () => (await api.get('/performance/equity-curve')).data,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const summary = useQuery<PerformanceSummary>({
    queryKey: ['analytics', 'summary'],
    queryFn: async () => (await api.get('/performance/summary')).data,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const trades = useQuery<{ trades?: readonly TradeRow[] }>({
    queryKey: ['analytics', 'trades'],
    queryFn: async () => (await api.get('/trading/trades', { params: { limit: 100 } })).data,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });

  const hours = RANGES.find((r) => r.id === range)?.hours ?? Infinity;
  const windowed = useMemo(() => {
    const rows = curve.data ?? [];
    if (!Number.isFinite(hours)) return rows;
    const cutoff = Date.now() - hours * 3600_000;
    const kept = rows.filter((s) => {
      const t = s.timestamp ? Date.parse(s.timestamp) : Number.NaN;
      return Number.isFinite(t) ? t >= cutoff : true;
    });
    return kept.length ? kept : rows;
  }, [curve.data, hours]);

  const tradeRows = useMemo<readonly TradeRow[]>(() => trades.data?.trades ?? [], [trades.data]);
  const rangeLabel = RANGES.find((r) => r.id === range)?.label ?? 'ALL';
  const scene = useMemo(() => sceneFromAnalytics(windowed, summary.data, tradeRows), [windowed, summary.data, tradeRows]);
  const tree = useMemo(() => drillFromAnalytics(windowed, summary.data, tradeRows, rangeLabel), [windowed, summary.data, tradeRows, rangeLabel]);

  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    const walk = (node: typeof tree, key: string): typeof tree[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  if (curve.isLoading || summary.isLoading) return <div style={box}>Reading the curve and the summary…</div>;
  if (curve.isError || summary.isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The {curve.isError ? 'equity-curve' : 'summary'} read failed. Nothing is drawn rather than drawing a flat line —{' '}
        <button
          type="button"
          onClick={() => {
            void curve.refetch();
            void summary.refetch();
          }}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-label)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  const rate = summary.data?.win_rate;
  const winRateText = rate === null || rate === undefined ? 'unmeasured' : `${(rate * (rate <= 1 ? 100 : 1)).toFixed(1)}%`;

  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div role="group" aria-label="Window" style={{ display: 'inline-flex', border: '1px solid var(--border)', borderRadius: 999, overflow: 'hidden' }}>
          {RANGES.map((r) => (
            <button
              key={r.id}
              type="button"
              onClick={() => setRange(r.id)}
              aria-pressed={range === r.id}
              style={{
                border: 'none',
                padding: '4px 12px',
                background: range === r.id ? 'var(--accent)' : 'transparent',
                color: range === r.id ? 'var(--accent-ink)' : 'var(--text-dim)',
                fontWeight: range === r.id ? 800 : 600,
                fontSize: 'var(--fs-body)',
                cursor: 'pointer',
              }}
            >
              {r.label}
            </button>
          ))}
        </div>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
          {windowed.length} samples · {tradeRows.length} trade rows · win rate {winRateText}
        </span>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
          {/* The read state, in the same sentence the workspace board uses: a
              page that only ever shows its data cannot say a read failed. */}
          read {[curve, summary, trades].filter((q) => q.isSuccess).length}/3 sources
          {[curve, summary, trades].some((q) => q.isError) ? ' · 1 failed' : ''}
          {[curve, summary, trades].some((q) => q.isLoading) ? ' · not read yet' : ' · all answered'}
        </span>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginLeft: 'auto' }}>
          height = the sample inside the observed range
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Equity curve over ${rangeLabel}: ${windowed.length} samples, ${tradeRows.length} trades.`}
          emptyLabel="No equity sample was published for this window — that is empty, not flat."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved}
          focusPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>
    </div>
  );
};
