/**
 * PnlWorkspace.tsx — the P&L record when the engine has nothing to report.
 *
 * The page below the board already proves its freshness (equityReading). This board answers a
 * different question: *what does the engine actually hold?* Each measure and each series is a record,
 * and an empty series is a fact of the response — 0 points — rather than a blank chart.
 *
 * It reads the same query keys as the page, so react-query serves one request per interval and the
 * two surfaces cannot disagree about what the engine returned.
 */
import React, { useCallback, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { pnlApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromPnl,
  sceneFromPnl,
  type ApiPnlSummary,
  type PnlActions,
} from '../../hub/spatial/pnlScene';
import type { DrillNode } from '../../hub/spatial/drill';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

const asArray = (raw: unknown): unknown[] => (Array.isArray(raw) ? raw : []);

export const PnlWorkspace: React.FC<{ height?: number }> = ({ height = 400 }) => {
  const queryClient = useQueryClient();
  const [recordKey, setRecordKey] = useState<string | null>(null);

  const summaryQ = useQuery<ApiPnlSummary>({
    queryKey: ['pnl', 'summary'],
    queryFn: async () => (await pnlApi.summary()).data as ApiPnlSummary,
    refetchInterval: 30_000,
    staleTime: 15_000,
  });
  const equityQ = useQuery<unknown[]>({
    queryKey: ['pnl', 'equity-curve'],
    queryFn: async () => asArray((await pnlApi.equityCurve()).data),
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
  const drawdownQ = useQuery<unknown[]>({
    queryKey: ['pnl', 'drawdown-curve'],
    queryFn: async () => asArray((await pnlApi.drawdownCurve()).data),
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
  const fillsQ = useQuery<unknown[]>({
    queryKey: ['pnl', 'trade-log', 0],
    queryFn: async () => asArray((await pnlApi.tradeLog({ limit: 25, offset: 0 })).data),
    refetchInterval: 30_000,
    staleTime: 15_000,
  });
  const positionsQ = useQuery<unknown[]>({
    queryKey: ['pnl', 'open-positions'],
    queryFn: async () => asArray((await pnlApi.openPositions()).data),
    refetchInterval: 10_000,
    staleTime: 5_000,
  });

  const refresh = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['pnl', 'summary'] }),
      queryClient.invalidateQueries({ queryKey: ['pnl', 'equity-curve'] }),
      queryClient.invalidateQueries({ queryKey: ['pnl', 'drawdown-curve'] }),
      queryClient.invalidateQueries({ queryKey: ['pnl', 'trade-log'] }),
      queryClient.invalidateQueries({ queryKey: ['pnl', 'open-positions'] }),
    ]);
  }, [queryClient]);

  const actions: PnlActions = useMemo(() => ({ refresh }), [refresh]);
  const curves = useMemo(
    () => ({
      equity: equityQ.data ?? [],
      drawdown: drawdownQ.data ?? [],
      fills: fillsQ.data ?? [],
      positions: positionsQ.data ?? [],
    }),
    [equityQ.data, drawdownQ.data, fillsQ.data, positionsQ.data],
  );

  const scene = useMemo(() => sceneFromPnl(summaryQ.data, curves), [summaryQ.data, curves]);
  const tree = useMemo(() => drillFromPnl(summaryQ.data, curves, actions), [summaryQ.data, curves, actions]);

  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    const walk = (node: DrillNode, key: string): DrillNode[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  if (summaryQ.isLoading) return <div style={box}>Reading the engine's P&L…</div>;
  if (summaryQ.isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The P&L summary could not be read, so no figure is shown —{' '}
        <button
          type="button"
          onClick={() => void summaryQ.refetch()}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-body)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  const summary = summaryQ.data;
  const equity = typeof summary?.equity === 'number' ? `$${summary.equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : 'no equity';
  const stamp = summaryQ.dataUpdatedAt ? new Date(summaryQ.dataUpdatedAt).toLocaleTimeString('en-GB', { hour12: false }) : '—';
  // A test double (or a proxy) can hand back a shape that is not the endpoint's. Read defensively:
  // a board that throws takes the whole P&L page down, and the page has more truth to tell than this
  // one strip.
  const note = typeof summary?.note === 'string' ? summary.note : 'the summary carries no note';
  const winRateLabel = typeof summary?.win_rate === 'number' ? `win rate ${summary.win_rate.toFixed(1)}%` : 'win rate unmeasured';

  return (
    <div data-testid="pnl-workspace" style={{ display: 'grid', gap: 8 }}>
      {/* Full width: eight records need the plate budget a wide canvas buys, and the record sits
          under the board instead of squeezing the diagram into a 540px column. */}
      <SpatialScene
        nodes={scene.nodes}
        edges={scene.edges}
        height={height}
        describe={`P&L: ${equity}, ${summary?.total_fills ?? 0} fills, ${curves.equity.length} equity points, ${curves.positions.length} open positions. Engine note: ${note}`}
        emptyLabel="The engine returned no P&L record."
        onSelect={(id) => setRecordKey(id)}
      />
      <DrilldownInspector
        root={tree}
        initialPath={resolved}
        focusPath={resolved}
        height={280}
        onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)}
      />
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{equity}</span>
        <span>{summary?.total_fills ?? 0} fills</span>
        <span>{curves.equity.length} equity points</span>
        <span>{winRateLabel}</span>
        <span>read {stamp}</span>
        <span title={note}>engine note: {note.length > 72 ? `${note.slice(0, 72)}…` : note}</span>
        <button
          type="button"
          onClick={() => void refresh()}
          style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 5, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'transparent', color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '4px 10px', cursor: 'pointer' }}
        >
          <RefreshCw size={12} aria-hidden /> Re-read
        </button>
      </div>
    </div>
  );
};

export default PnlWorkspace;
