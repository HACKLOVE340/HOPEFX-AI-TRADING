/**
 * OrderBookWorkspace.tsx — the book and its decisions, in one place.
 *
 * The blotter below answers "what is working". This answers "what did the platform do with what I
 * sent, and why" — the refused attempts that never became rows, the gates that ran, and the exact
 * request each gate decided against. A refusal is drawn below the order line because it never
 * reached the broker; the only edge drawn is a decision that names the order it permitted.
 *
 * The surface inspects. It cannot place, cancel or re-send: an animated map that can move an order
 * is an order path with a picture on top.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { tradingApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import { drillFromOrders, sceneFromOrders, type ApiDecision, type ApiOrder, type DecisionsPayload, type OrdersPayload } from '../../hub/spatial/ordersScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};
const retry: React.CSSProperties = {
  background: 'transparent',
  border: '1px solid currentColor',
  borderRadius: 'var(--r-sm)',
  color: 'inherit',
  fontSize: 'var(--fs-micro)',
  padding: '2px 8px',
  cursor: 'pointer',
};

export const OrderBookWorkspace: React.FC<{
  height?: number;
  /** The page's own rows. When supplied, this surface is a view of them, not a second reader. */
  orders?: readonly ApiOrder[];
  /** True while the page's first read is still in flight — an empty book is not a result yet. */
  loading?: boolean;
}> = ({ height = 500, orders: pageOrders, loading: pageLoading = false }) => {
  const ownsRead = pageOrders === undefined;
  // The page has already read this list. Fetching it a second time here made the board a second
  // reader of the same endpoint — two requests, two chances to disagree, and a test double could
  // not tell which call it was answering. When the page supplies its rows, the board uses them.
  const ordersQuery = useQuery<OrdersPayload>({
    queryKey: ['orders', 'workspace'],
    queryFn: async () => (await tradingApi.orders({ limit: 100 })).data,
    enabled: ownsRead,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });
  const decisionsQuery = useQuery<DecisionsPayload>({
    queryKey: ['orders', 'decisions'],
    queryFn: async () => (await tradingApi.riskDecisions({ limit: 100 })).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });

  const [recordKey, setRecordKey] = useState<string | null>(null);

  const orders = useMemo<readonly ApiOrder[]>(
    () => pageOrders ?? ordersQuery.data?.orders ?? [],
    [pageOrders, ordersQuery.data],
  );
  const decisions = useMemo<readonly ApiDecision[]>(() => decisionsQuery.data?.decisions ?? [], [decisionsQuery.data]);
  const scene = useMemo(() => sceneFromOrders(orders, decisions), [orders, decisions]);
  const tree = useMemo(() => drillFromOrders(orders, decisions), [orders, decisions]);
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

  if (pageLoading || ordersQuery.isLoading || decisionsQuery.isLoading) {
    return <div style={box}>Reading the book and its decisions…</div>;
  }

  if (ordersQuery.isError || decisionsQuery.isError) {
    const refetch = () => {
      void ordersQuery.refetch();
      void decisionsQuery.refetch();
    };
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The {ordersQuery.isError ? 'orders' : 'decisions'} read failed. Nothing is drawn rather than drawing an empty book —{' '}
        <button type="button" onClick={refetch} style={retry}>
          retry
        </button>
      </div>
    );
  }

  const refused = decisions.filter((d) => String(d.outcome) === 'refused').length;

  return (
    <div style={{ display: 'grid', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--accent)', display: 'inline-block' }} /> order
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--gain)', display: 'inline-block' }} /> permitted
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--loss)', display: 'inline-block' }} /> refused
        </span>
        <span>edge = a decision naming the order it permitted · size = quantity / gates run</span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Spatial map of ${orders.length} orders and ${decisions.length} pre-trade decisions, ${refused} of them refusals.`}
          emptyLabel="Nothing attempted yet — no order and no decision."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>

      {(orders.length > 0 || decisions.length > 0) && (
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          <span>
            <strong style={{ color: 'var(--text-strong)' }}>{orders.length}</strong> orders
          </span>
          <span>
            <strong style={{ color: 'var(--text-strong)' }}>{decisions.length}</strong> decisions
          </span>
          <span>
            <strong style={{ color: refused ? 'var(--loss)' : 'var(--text-strong)' }}>{refused}</strong> refused
          </span>
          <span>{decisionsQuery.data?.measured === false ? 'the ledger did not say it was measured' : 'ledger read, measured'}</span>
        </div>
      )}
    </div>
  );
};
