/**
 * OperationsConsole.tsx — the control plane, operated in place.
 *
 * This is the page the sidebar calls Operations, so it operates. Pause and resume are real calls to
 * the endpoints the order path reads, each one confirmed with the consequence spelled out, and the
 * scene re-reads afterwards. Nothing here can place, close or route an order: a control surface that
 * can trade is an order path with a picture on it.
 *
 * Only an admin sees the controls enabled. Everyone else sees them, disabled, with the reason —
 * hiding a control says nothing about why it is unavailable.
 */
import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { adminApi, superadminApi } from '../../hooks/useApi';
import { useConfirm } from '../ConfirmDialog';
import { useToast } from '../Toast';
import { useStore, selectUser } from '../../store';
import { isAdmin } from '../../lib/subscription';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromOperations,
  engineState,
  sceneFromOperations,
  type ApiDashboardData,
  type ApiEngineMetrics,
  type ApiEngineStatus,
} from '../../hub/spatial/operationsScene';

const panel: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

export const OperationsConsole: React.FC<{ height?: number }> = ({ height = 460 }) => {
  const queryClient = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const user = useStore(selectUser);
  const canControl = isAdmin((user?.role ?? 'user') as never);

  const dashboard = useQuery<ApiDashboardData>({
    queryKey: ['ops', 'dashboard'],
    queryFn: async () => (await adminApi.overview()).data,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
  });
  const engine = useQuery<ApiEngineStatus>({
    queryKey: ['ops', 'engine'],
    queryFn: async () => (await superadminApi.engineStatus()).data,
    staleTime: 8_000,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const metrics = useQuery<ApiEngineMetrics>({
    queryKey: ['ops', 'metrics'],
    queryFn: async () => (await superadminApi.engineMetrics()).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
    retry: false,
  });

  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [busy, setBusy] = useState<'pause' | 'resume' | null>(null);
  const [lastAction, setLastAction] = useState<string | null>(null);

  const state = engineState(engine.data);
  const paused = state === 'paused';

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['ops'] }),
      queryClient.invalidateQueries({ queryKey: ['desk'] }),
      queryClient.invalidateQueries({ queryKey: ['orders'] }),
    ]);
  };

  const pause = async () => {
    const ok = await confirm({
      title: 'Pause trading?',
      description:
        'New orders will be refused by the trading_paused gate until this is resumed. Open positions are not closed and stops still sit at the broker.',
      confirmLabel: 'Pause trading',
      variant: 'danger',
    });
    if (!ok) return;
    setBusy('pause');
    try {
      await superadminApi.pauseTrading(`Paused from /operations by ${user?.email ?? 'an admin'}`);
      setLastAction(`Paused at ${new Date().toLocaleTimeString()} — the trading_paused gate now refuses new orders.`);
      toast.success('Trading paused');
      await refresh();
    } catch (error) {
      toast.error(`Pause failed — ${(error as { message?: string })?.message ?? 'no answer'}`);
    } finally {
      setBusy(null);
    }
  };

  const resume = async () => {
    const ok = await confirm({
      title: 'Resume trading?',
      description: 'New orders will pass the pause gate again and continue to the risk checks.',
      confirmLabel: 'Resume',
      variant: 'warning',
    });
    if (!ok) return;
    setBusy('resume');
    try {
      await superadminApi.resumeTrading();
      setLastAction(`Resumed at ${new Date().toLocaleTimeString()} — the pause gate no longer blocks.`);
      toast.success('Trading resumed');
      await refresh();
    } catch (error) {
      toast.error(`Resume failed — ${(error as { message?: string })?.message ?? 'no answer'}`);
    } finally {
      setBusy(null);
    }
  };

  const controls = useMemo(
    () => ({
      canControl,
      whyNot: canControl ? null : 'Pausing and resuming are admin actions; this account can read the state but not change it.',
      paused,
      pause,
      resume,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the callbacks read only these values
    [canControl, paused, user?.email],
  );

  const scene = useMemo(() => sceneFromOperations(dashboard.data, engine.data), [dashboard.data, engine.data]);
  const tree = useMemo(() => drillFromOperations(dashboard.data, engine.data, metrics.data, controls), [dashboard.data, engine.data, metrics.data, controls]);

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

  if (dashboard.isLoading) return <div style={panel}>Reading the control plane…</div>;
  if (dashboard.isError) {
    return (
      <div style={{ ...panel, borderColor: 'var(--loss)' }}>
        The operations read failed. Modules and risk are absent, not healthy —{' '}
        <button type="button" onClick={() => void dashboard.refetch()} style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-label)', padding: '2px 8px', cursor: 'pointer' }}>
          retry
        </button>
      </div>
    );
  }

  const modules = Object.entries(dashboard.data?.module_status ?? {});
  const notReady = modules.filter(([, ready]) => !ready).map(([name]) => name);

  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <span
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '3px 11px',
            borderRadius: 999,
            border: `1px solid ${state === 'running' ? 'var(--gain)' : state === 'standby' ? 'var(--border)' : 'var(--loss)'}`,
            color: state === 'running' ? 'var(--gain)' : state === 'standby' ? 'var(--text-dim)' : 'var(--loss)',
            fontSize: 'var(--fs-body)',
            fontWeight: 800,
            textTransform: 'uppercase',
            letterSpacing: '0.04em',
          }}
        >
          <i aria-hidden style={{ width: 7, height: 7, borderRadius: 999, background: 'currentColor', display: 'inline-block' }} />
          engine {state}
        </span>

        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
          {/* What was actually read, so a still screen is not mistaken for a
              page that never asked. */}
          read {[dashboard, engine, metrics].filter((q) => q.isSuccess).length}/3 sources
          {[dashboard, engine, metrics].some((q) => q.isError) ? ' · 1 failed' : ''}
          {[dashboard, engine, metrics].some((q) => q.isLoading) ? ' · not read yet' : ' · all answered'}
        </span>

        <button
          type="button"
          onClick={() => void pause()}
          disabled={!canControl || paused || busy !== null}
          title={!canControl ? controls.whyNot ?? undefined : paused ? 'Already paused' : 'Refuse new orders'}
          style={{
            minHeight: 36,
            padding: '0 14px',
            borderRadius: 'var(--r-sm)',
            border: '1px solid var(--loss)',
            background: !canControl || paused ? 'transparent' : 'var(--loss)',
            color: !canControl || paused ? 'var(--text-faint)' : 'var(--on-danger)',
            fontWeight: 700,
            fontSize: 'var(--fs-body)',
            cursor: !canControl || paused ? 'not-allowed' : 'pointer',
          }}
        >
          {busy === 'pause' ? 'Pausing…' : 'Pause trading'}
        </button>
        <button
          type="button"
          onClick={() => void resume()}
          disabled={!canControl || !paused || busy !== null}
          title={!canControl ? controls.whyNot ?? undefined : !paused ? 'Not paused' : 'Allow new orders again'}
          style={{
            minHeight: 36,
            padding: '0 14px',
            borderRadius: 'var(--r-sm)',
            border: '1px solid var(--border)',
            background: 'transparent',
            color: !canControl || !paused ? 'var(--text-faint)' : 'var(--text-strong)',
            fontWeight: 700,
            fontSize: 'var(--fs-body)',
            cursor: !canControl || !paused ? 'not-allowed' : 'pointer',
          }}
        >
          {busy === 'resume' ? 'Resuming…' : 'Resume'}
        </button>

        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', lineHeight: 1.5 }}>
          {canControl ? 'Both actions are confirmed and audited; neither closes a position.' : controls.whyNot}
        </span>
      </div>

      <p style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.55 }}>
        A pause refuses <strong>new orders</strong> at the <code>trading_paused</code> gate. Open positions are not
        closed and stops still sit at the broker; the kill switch is a separate control and is shown on the
        Engine record.
      </p>

      {lastAction && (
        <p role="status" style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text)', borderLeft: '3px solid var(--accent)', paddingLeft: 9 }}>
          {lastAction}
        </p>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Control plane: engine ${state}, ${modules.length} modules with ${notReady.length} not ready, kill switch ${
            dashboard.data?.risk_status?.kill_switch ? 'active' : 'not fired'
          }.`}
          emptyLabel="Nothing reported — the control plane returned no records."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved}
          focusPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>

      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
        <span>{modules.length - notReady.length} of {modules.length} modules ready</span>
        <span>kill switch {dashboard.data?.risk_status?.kill_switch ? 'ACTIVE' : 'not fired'}</span>
        <span>heartbeat {engine.data?.heartbeat_ok ? 'ok' : 'not reported'}</span>
        <span>uptime {dashboard.data?.system_health?.uptime ?? '—'}</span>
      </div>
    </div>
  );
};
