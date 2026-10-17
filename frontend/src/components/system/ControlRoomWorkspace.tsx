/**
 * ControlRoomWorkspace.tsx — the platform's arming state, above the sections that can change it.
 *
 * The sections below can halt the engine, fire the kill switch and move money. This board cannot: it
 * reads seven endpoints, states what they say, and offers one control per record that opens the
 * matching section **on this page**. Everything a reader learns here is a payload value, including
 * the gate's own refusal text.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { api } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromControlRoom,
  sceneFromControlRoom,
  type ApiAlertingFired,
  type ApiBrokerHealth,
  type ApiEngineStatus,
  type ApiFeatureFlags,
  type ApiKillSwitch,
  type ApiLiveTradingGate,
  type ApiUsersPage,
  type ControlRoomActions,
  type ControlRoomSources,
} from '../../hub/spatial/controlRoomScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

const get = async <T,>(path: string): Promise<T> => (await api.get<T>(path)).data;

const SOURCES = 7;

export const ControlRoomWorkspace: React.FC<{ onOpenSection: (section: string) => void; height?: number }> = ({
  onOpenSection,
  height = 340,
}) => {
  const queryClient = useQueryClient();
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [readAt, setReadAt] = useState<number | null>(null);

  const engine = useQuery<ApiEngineStatus>({ queryKey: ['control-room', 'engine'], queryFn: () => get('/superadmin/engine/status'), staleTime: 15_000, refetchOnWindowFocus: false });
  const killSwitch = useQuery<ApiKillSwitch>({ queryKey: ['control-room', 'kill-switch'], queryFn: () => get('/kill-switch/status'), staleTime: 30_000, refetchOnWindowFocus: false });
  const gate = useQuery<ApiLiveTradingGate>({ queryKey: ['control-room', 'gate'], queryFn: () => get('/status/live-trading/gate'), staleTime: 30_000, refetchOnWindowFocus: false });
  const users = useQuery<ApiUsersPage>({ queryKey: ['control-room', 'users'], queryFn: () => get('/superadmin/users'), staleTime: 60_000, refetchOnWindowFocus: false });
  const alerts = useQuery<ApiAlertingFired>({ queryKey: ['control-room', 'alerts'], queryFn: () => get('/superadmin/alerting/fired'), staleTime: 30_000, refetchOnWindowFocus: false });
  const brokers = useQuery<ApiBrokerHealth>({ queryKey: ['control-room', 'brokers'], queryFn: () => get('/superadmin/brokers/health'), staleTime: 60_000, refetchOnWindowFocus: false });
  const flags = useQuery<ApiFeatureFlags>({ queryKey: ['control-room', 'flags'], queryFn: () => get('/superadmin/feature-flags'), staleTime: 60_000, refetchOnWindowFocus: false });

  const newestRead = Math.max(
    engine.dataUpdatedAt, killSwitch.dataUpdatedAt, gate.dataUpdatedAt,
    users.dataUpdatedAt, alerts.dataUpdatedAt, brokers.dataUpdatedAt, flags.dataUpdatedAt,
  );
  useEffect(() => {
    if (newestRead > 0) setReadAt(newestRead);
  }, [newestRead]);

  const refresh = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ['control-room'] });
  }, [queryClient]);

  const actions: ControlRoomActions = useMemo(
    () => ({ refresh, openSection: (section: string) => onOpenSection(section) }),
    [refresh, onOpenSection],
  );

  const sources: ControlRoomSources = useMemo(
    () => ({
      engine: engine.data,
      killSwitch: killSwitch.data,
      gate: gate.data,
      users: users.data,
      alerts: alerts.data,
      brokers: brokers.data,
      flags: flags.data,
    }),
    [engine.data, killSwitch.data, gate.data, users.data, alerts.data, brokers.data, flags.data],
  );

  const scene = useMemo(() => sceneFromControlRoom(sources), [sources]);
  const tree = useMemo(() => drillFromControlRoom(sources, actions, readAt), [sources, actions, readAt]);

  const settled = [engine, killSwitch, gate, users, alerts, brokers, flags].filter((q) => q.data !== undefined).length;

  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    type Node = typeof tree;
    const walk = (node: Node, key: string): Node[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  if (gate.isLoading && settled === 0) return <div style={box}>Reading the control plane…</div>;
  if (gate.isError && settled === 0) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The control plane did not answer, so no state is drawn.{' '}
        <button
          type="button"
          onClick={() => void refresh()}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-body)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  const gateChecks = gate.data?.checks ? Object.values(gate.data.checks) : [];
  const fails = gateChecks.filter((c) => c?.passed === false).length;
  const gateState = gate.data ? (gate.data.allowed ? 'allowed' : `refused · ${fails}/${gateChecks.length}`) : 'no answer';

  return (
    <div data-testid="control-room" style={{ display: 'grid', gap: 10, marginBottom: 16 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Control room: live-trading gate ${gateState}. Engine ${engine.data?.status ?? 'unknown'} in ${engine.data?.mode ?? 'unknown'} mode, kill switch ${killSwitch.data?.active ? 'active' : 'clear'}, ${users.data?.total ?? 0} accounts, ${alerts.data?.total ?? 0} alerts fired, ${brokers.data?.brokers?.length ?? 0} brokers.`}
          emptyLabel="No control-plane source answered."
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

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span data-testid="control-room-strip">
          {settled}/{SOURCES} sources · gate {gateState} · engine {engine.data?.status ?? '—'} · kill switch {killSwitch.data?.active ? 'ACTIVE' : 'clear'} · {users.data?.total ?? 0} accounts
        </span>
        <span>read {readAt ? new Date(readAt).toLocaleTimeString('en-GB', { hour12: false }) : '—'}</span>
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
