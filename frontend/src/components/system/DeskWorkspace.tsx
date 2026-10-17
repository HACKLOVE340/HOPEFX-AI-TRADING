/**
 * DeskWorkspace.tsx — the desk as a place, not a summary.
 *
 * Left: the figures, the limits that guard them, and the account's recent gate runs, drawn in
 * space. Height is usage against a stated cap; a limit with no usage reading sits flat and dashed
 * and says so. Right: the same records as a tree that ends in the payload itself, so every label
 * can be checked against the bytes the server sent.
 *
 * The strip above the scene is the one thing here that *computes*: the largest notional the stated
 * limits allow at this equity, and whether the number in the box fits. It says plainly that it is
 * arithmetic over the server's numbers, not a gate decision — the gates read market state too.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { tradingApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromDesk,
  headroom,
  sceneFromDesk,
  type ApiAccount,
  type ApiDecision,
  type ApiLimits,
} from '../../hub/spatial/deskScene';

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

export const DeskWorkspace: React.FC<{ height?: number }> = ({ height = 480 }) => {
  const accountQuery = useQuery<ApiAccount>({
    queryKey: ['desk', 'account'],
    queryFn: async () => (await tradingApi.account()).data,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
  });
  const limitsQuery = useQuery<ApiLimits>({
    queryKey: ['desk', 'limits'],
    queryFn: async () => (await tradingApi.riskLimits()).data,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
  });
  const decisionsQuery = useQuery<{ decisions?: readonly ApiDecision[] }>({
    queryKey: ['desk', 'decisions'],
    queryFn: async () => (await tradingApi.riskDecisions({ limit: 10 })).data,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
  });

  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [notional, setNotional] = useState('');

  const account = accountQuery.data;
  const limits = limitsQuery.data;
  const decisions = useMemo(() => decisionsQuery.data?.decisions ?? [], [decisionsQuery.data]);

  const scene = useMemo(() => sceneFromDesk(account, limits, decisions), [account, limits, decisions]);
  const tree = useMemo(() => drillFromDesk(account, limits, decisions, limits?.measured_at), [account, limits, decisions]);

  const capacity = headroom(account, limits, 0).capacity;
  const parsed = Number(notional);
  const check = useMemo(
    () => (notional.trim() ? headroom(account, limits, Number.isFinite(parsed) ? parsed : 0) : null),
    [account, limits, notional, parsed],
  );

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

  const loading = accountQuery.isLoading || limitsQuery.isLoading || decisionsQuery.isLoading;
  const failed = accountQuery.isError || limitsQuery.isError || decisionsQuery.isError;

  if (loading) return <div style={box}>Reading the account, the limits and the decisions…</div>;
  if (failed) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The {accountQuery.isError ? 'account' : limitsQuery.isError ? 'risk-limit' : 'decision'} read failed. Nothing is drawn
        rather than drawing a flat book —{' '}
        <button
          type="button"
          onClick={() => {
            void accountQuery.refetch();
            void limitsQuery.refetch();
            void decisionsQuery.refetch();
          }}
          style={retry}
        >
          retry
        </button>
      </div>
    );
  }

  const halted = limits?.used?.halted === true;

  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--link)', display: 'inline-block' }} /> figure
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--accent)', display: 'inline-block' }} /> limit
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'var(--loss)', display: 'inline-block' }} /> at cap / refused
        </span>
        <span>height = used share of the cap · dashed = no usage reading</span>
        <span
          style={{
            marginLeft: 'auto',
            padding: '1px 9px',
            borderRadius: 999,
            border: `1px solid ${halted ? 'var(--loss)' : 'var(--border)'}`,
            color: halted ? 'var(--loss)' : 'var(--text-dim)',
            fontWeight: 700,
          }}
        >
          {halted ? `halted · ${limits?.used?.halt_reason ?? 'no reason recorded'}` : 'trading not halted'}
        </span>
      </div>

      {/* The one operation on this page: how much room is left, from the server's own numbers. */}
      <form
        onSubmit={(event) => event.preventDefault()}
        style={{
          display: 'grid',
          gridTemplateColumns: 'auto minmax(120px, 180px) 1fr',
          alignItems: 'center',
          gap: 10,
          padding: '8px 12px',
          border: '1px solid var(--border)',
          borderRadius: 'var(--r-md)',
          background: 'var(--surface)',
        }}
      >
        <label htmlFor="desk-notional" style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>
          Check a notional
        </label>
        <input
          id="desk-notional"
          inputMode="decimal"
          value={notional}
          onChange={(event) => setNotional(event.target.value)}
          placeholder={capacity ? String(capacity) : 'amount'}
          aria-describedby="desk-headroom"
          aria-label="Notional to check against the limits"
          style={{
            minHeight: 34,
            padding: '0 8px',
            border: '1px solid var(--border)',
            borderRadius: 'var(--r-sm)',
            background: 'var(--bg)',
            color: 'var(--text)',
            fontSize: 'var(--fs-body)',
            fontVariantNumeric: 'tabular-nums',
          }}
        />
        <p id="desk-headroom" style={{ margin: 0, fontSize: 'var(--fs-body)', lineHeight: 1.5, color: 'var(--text-dim)' }}>
          {check ? (
            <>
              <strong style={{ color: check.fits === null ? 'var(--text-dim)' : check.fits ? 'var(--gain)' : 'var(--loss)' }}>
                {check.fits === null ? 'cannot be checked' : check.fits ? 'fits the stated limits' : 'would breach a limit'}
              </strong>{' '}
              — {check.arithmetic}. Arithmetic over the server's limits, not a gate decision: the gates also read
              market state this page does not.
            </>
          ) : (
            <>Capacity right now: {capacity === null ? 'not computable from this snapshot' : `$${capacity.toLocaleString()}`}. A number above checks it against the size cap and the free slots.</>
          )}
        </p>
      </form>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Spatial map of the desk: equity, margin, daily P&L, ${limits?.limits?.length ?? 0} limits and ${Math.min(decisions.length, 4)} of ${decisions.length} recent decisions drawn.`}
          emptyLabel="The account returned no figures to draw."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector
          root={tree}
          initialPath={resolved}
          focusPath={resolved}
          height={height}
          onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)}
        />
      </div>
    </div>
  );
};
