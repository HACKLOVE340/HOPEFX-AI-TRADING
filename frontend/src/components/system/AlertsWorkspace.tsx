/**
 * AlertsWorkspace.tsx — the alert rules as a board you can operate.
 *
 * The page below already creates rules and lists them. This board exists because a list is not a record:
 * a rule opens in place to its conditions, its firings and the payload the engine sent, and it pauses,
 * resumes and deletes from there. The list stays underneath (Directive C).
 *
 * The page dispatches `hopefx:alerts-changed` after its own writes; the board listens and re-reads, so
 * the two views cannot drift while both are on screen.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { watchlistApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromAlerts,
  sceneFromAlerts,
  type AlertsActions,
  type ApiTrigger,
} from '../../hub/spatial/alertsScene';
import type { ApiAlert } from '../../hub/spatial/watchScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

export const AlertsWorkspace: React.FC<{ height?: number }> = ({ height = 400 }) => {
  const queryClient = useQueryClient();
  const [recordKey, setRecordKey] = useState<string | null>(null);

  const alerts = useQuery<ApiAlert[]>({
    queryKey: ['alerts', 'rules'],
    queryFn: async () => (await watchlistApi.alerts()).data,
    staleTime: 10_000,
    refetchInterval: 15_000,
    refetchOnWindowFocus: false,
  });
  const triggers = useQuery<ApiTrigger[]>({
    queryKey: ['alerts', 'triggers'],
    queryFn: async () => (await watchlistApi.triggers()).data,
    staleTime: 10_000,
    refetchInterval: 15_000,
    refetchOnWindowFocus: false,
  });

  const refresh = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['alerts', 'rules'] }),
      queryClient.invalidateQueries({ queryKey: ['alerts', 'triggers'] }),
    ]);
  }, [queryClient]);

  useEffect(() => {
    const onChanged = () => void refresh();
    window.addEventListener('hopefx:alerts-changed', onChanged);
    return () => window.removeEventListener('hopefx:alerts-changed', onChanged);
  }, [refresh]);

  const rules = useMemo(() => (Array.isArray(alerts.data) ? alerts.data : []), [alerts.data]);
  const firings = useMemo(() => (Array.isArray(triggers.data) ? triggers.data : []), [triggers.data]);

  const actions: AlertsActions = useMemo(
    () => ({
      pause: async (id) => {
        await watchlistApi.pauseAlert(id);
        await refresh();
      },
      resume: async (id) => {
        await watchlistApi.resumeAlert(id);
        await refresh();
      },
      remove: async (id) => {
        await watchlistApi.deleteAlert(id);
        await refresh();
      },
      canEdit: true,
      whyNot: null,
    }),
    [refresh],
  );

  const scene = useMemo(() => sceneFromAlerts(rules, firings), [rules, firings]);
  const tree = useMemo(() => drillFromAlerts(rules, firings, actions), [rules, firings, actions]);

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

  if (alerts.isLoading) return <div style={box}>Reading the alert rules…</div>;
  if (alerts.isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The alert rules could not be read. Nothing is drawn rather than drawing an empty board —{' '}
        <button
          type="button"
          onClick={() => void alerts.refetch()}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-body)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  const active = rules.filter((r) => r.status !== 'paused').length;

  return (
    <div data-testid="alerts-workspace" style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Price alerts: ${rules.length} rule${rules.length === 1 ? "" : "s"}, ${firings.length} recorded firing${firings.length === 1 ? "" : "s"}.`}
          emptyLabel="No rules yet — create one with the button above."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved}
          focusPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{rules.length} rule{rules.length === 1 ? '' : 's'}</span>
        <span>{active} active</span>
        <span>{rules.length - active} paused</span>
        <span>{firings.length} recorded firing{firings.length === 1 ? '' : 's'}</span>
        <span style={{ marginLeft: 'auto' }}>A rule notifies. It never places, closes or sizes an order.</span>
      </div>
    </div>
  );
};
