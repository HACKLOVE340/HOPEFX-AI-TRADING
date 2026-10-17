/**
 * PositionsWorkspace.tsx — the book, as a place.
 *
 * A position is a record with levels under it: the position itself, the prices it sits between,
 * and the protection that would close it. The scene shows the same records in space — height is
 * the unrealised P&L as a share of the book's largest swing, radius is the notional, and a node
 * with no broker mark is drawn dashed because its price was never measured.
 *
 * The one affordance is inspection. Closing a position stays where the trading ticket puts it,
 * behind its own confirm — an animated surface must never be a shortcut to an order path.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ShieldAlert, ShieldCheck } from 'lucide-react';
import { tradingApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import { drillFromPositions, sceneFromPositions, type ApiPosition } from '../../hub/spatial/positionsScene';

type PositionsPayload = ApiPosition[] | { positions?: ApiPosition[]; unmeasured?: Record<string, string> };

const normalise = (data: PositionsPayload | undefined): { rows: readonly ApiPosition[]; reason: string | null } => {
  if (Array.isArray(data)) return { rows: data, reason: null };
  if (!data) return { rows: [], reason: 'the positions read returned nothing' };
  const reason = data.unmeasured?.positions ?? null;
  return { rows: data.positions ?? [], reason };
};

export const PositionsWorkspace: React.FC<{ height?: number }> = ({ height = 430 }) => {
  const { data, isLoading, isError, refetch } = useQuery<PositionsPayload>({
    queryKey: ['positions', 'workspace'],
    queryFn: async () => (await tradingApi.positions()).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [recordKey, setRecordKey] = useState<string | null>(null);

  const { rows, reason } = useMemo(() => normalise(data), [data]);
  const scene = useMemo(() => sceneFromPositions(rows), [rows]);
  const tree = useMemo(() => drillFromPositions(rows), [rows]);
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

  const onSelect = (id: string | null) => {
    setSelectedId(id);
    setRecordKey(id);
  };

  if (isLoading) {
    return <div style={box}>Reading the open book…</div>;
  }

  if (isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The positions read failed. Nothing is drawn rather than drawing an empty book —{' '}
        <button type="button" onClick={() => void refetch()} style={retry}>retry</button>
      </div>
    );
  }

  return (
    <div style={{ display: 'grid', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          height = unrealised P&amp;L · size = notional · dashed = no broker mark
        </span>
        {rows.length > 0 && (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 'var(--fs-micro)', color: rows.some((p) => !p.stop_loss) ? 'var(--warn)' : 'var(--ok)' }}>
            {rows.some((p) => !p.stop_loss) ? <ShieldAlert size={11} aria-hidden /> : <ShieldCheck size={11} aria-hidden />}
            {rows.filter((p) => !p.stop_loss).length} of {rows.length} without a stop
          </span>
        )}
        {reason && <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--warn)' }}>{reason}</span>}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(280px, 1fr) minmax(380px, 1.2fr)', gap: 8 }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          selectedId={selectedId}
          onSelect={onSelect}
          height={height}
          describe={`Spatial map of ${scene.nodes.length} open positions. Height is unrealised profit and loss; radius is notional.`}
          emptyLabel={reason ?? 'No open positions. An empty book is a measurement, not a failed read.'}
        />
        <DrilldownInspector root={tree} initialPath={resolved} onPathChange={(p) => setRecordKey(p[p.length - 1]?.id ?? null)} height={height} />
      </div>
    </div>
  );
};

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 4,
  padding: '10px 12px',
  fontSize: 'var(--fs-label)',
  color: 'var(--text-dim)',
  background: 'var(--surface)',
};

const retry: React.CSSProperties = {
  background: 'transparent',
  border: 'none',
  padding: 0,
  color: 'var(--link)',
  textDecoration: 'underline',
  cursor: 'pointer',
  fontSize: 'inherit',
};

export default PositionsWorkspace;
