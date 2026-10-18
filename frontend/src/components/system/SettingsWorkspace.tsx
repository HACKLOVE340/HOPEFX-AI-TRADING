/**
 * SettingsWorkspace.tsx — twelve stored objects as one board, above the tabs.
 *
 * The page below is a set of forms; this board answers the question the forms cannot: what is this
 * account, *right now*, and which of its answers need a reader's attention. Three records are tinted
 * as risk because they are off (two-factor, notification channels, API keys) — a setting that is off
 * is not an error, but silence is.
 *
 * Every record carries the tab it belongs to, and that action **switches the panel on this page**. No
 * route change: `?tab=` is updated in place and the board stays mounted above it.
 *
 * Nothing here saves anything. The only mutation is a re-read.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { api } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromSettings,
  sceneFromSettings,
  type ApiAccessibility,
  type ApiApiKey,
  type ApiAppearance,
  type ApiBroker,
  type ApiNotificationPrefs,
  type ApiPrivacy,
  type ApiProfile,
  type ApiSessionRow,
  type ApiTradingPrefs,
  type ApiTwoFactor,
  type SettingsActions,
  type SettingsSources,
} from '../../hub/spatial/settingsScene';
import type { ApiSubscription } from '../../hub/spatial/walletScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

const get = async <T,>(path: string): Promise<T> => (await api.get<T>(path)).data;

const SOURCES = 12;

export const SettingsWorkspace: React.FC<{ onOpenTab: (tab: string) => void; height?: number }> = ({
  onOpenTab,
  height = 360,
}) => {
  const queryClient = useQueryClient();
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [readAt, setReadAt] = useState<number | null>(null);

  const profile = useQuery<ApiProfile>({ queryKey: ['settings-board', 'profile'], queryFn: () => get('/profiles/me'), staleTime: 60_000, refetchOnWindowFocus: false });
  const sessions = useQuery<{ sessions?: ApiSessionRow[] }>({ queryKey: ['settings-board', 'sessions'], queryFn: () => get('/auth/sessions'), staleTime: 30_000, refetchOnWindowFocus: false });
  const twoFactor = useQuery<ApiTwoFactor>({ queryKey: ['settings-board', 'two-factor'], queryFn: () => get('/2fa/status'), staleTime: 60_000, refetchOnWindowFocus: false });
  const subscription = useQuery<ApiSubscription>({ queryKey: ['settings-board', 'subscription'], queryFn: () => get('/billing/subscription'), staleTime: 60_000, refetchOnWindowFocus: false });
  const broker = useQuery<ApiBroker>({ queryKey: ['settings-board', 'broker'], queryFn: () => get('/settings/broker'), staleTime: 60_000, refetchOnWindowFocus: false });
  const trading = useQuery<ApiTradingPrefs>({ queryKey: ['settings-board', 'trading'], queryFn: () => get('/settings/trading'), staleTime: 60_000, refetchOnWindowFocus: false });
  const notifications = useQuery<ApiNotificationPrefs>({ queryKey: ['settings-board', 'notifications'], queryFn: () => get('/settings/notifications'), staleTime: 60_000, refetchOnWindowFocus: false });
  const keys = useQuery<{ api_keys?: ApiApiKey[] }>({ queryKey: ['settings-board', 'api-keys'], queryFn: () => get('/settings/api-keys'), staleTime: 60_000, refetchOnWindowFocus: false });
  const integrations = useQuery<Record<string, unknown>>({ queryKey: ['settings-board', 'integrations'], queryFn: () => get('/settings/integrations'), staleTime: 60_000, refetchOnWindowFocus: false });
  const privacy = useQuery<ApiPrivacy>({ queryKey: ['settings-board', 'privacy'], queryFn: () => get('/settings/privacy'), staleTime: 60_000, refetchOnWindowFocus: false });
  const appearance = useQuery<ApiAppearance>({ queryKey: ['settings-board', 'appearance'], queryFn: () => get('/settings/appearance'), staleTime: 60_000, refetchOnWindowFocus: false });
  const accessibility = useQuery<ApiAccessibility>({ queryKey: ['settings-board', 'accessibility'], queryFn: () => get('/settings/accessibility'), staleTime: 60_000, refetchOnWindowFocus: false });

  const newestRead = Math.max(
    profile.dataUpdatedAt, sessions.dataUpdatedAt, twoFactor.dataUpdatedAt, subscription.dataUpdatedAt,
    broker.dataUpdatedAt, trading.dataUpdatedAt, notifications.dataUpdatedAt, keys.dataUpdatedAt,
    integrations.dataUpdatedAt, privacy.dataUpdatedAt, appearance.dataUpdatedAt, accessibility.dataUpdatedAt,
  );
  useEffect(() => {
    if (newestRead > 0) setReadAt(newestRead);
  }, [newestRead]);

  const refresh = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ['settings-board'] });
  }, [queryClient]);

  const actions: SettingsActions = useMemo(
    () => ({ refresh, openTab: (tab: string) => onOpenTab(tab) }),
    [refresh, onOpenTab],
  );

  const sources: SettingsSources = useMemo(
    () => ({
      profile: profile.data,
      sessions: Array.isArray(sessions.data?.sessions) ? sessions.data?.sessions : undefined,
      twoFactor: twoFactor.data,
      subscription: subscription.data,
      broker: broker.data,
      trading: trading.data,
      notifications: notifications.data,
      keys: Array.isArray(keys.data?.api_keys) ? keys.data?.api_keys : undefined,
      integrations: integrations.data,
      privacy: privacy.data,
      appearance: appearance.data,
      accessibility: accessibility.data,
    }),
    [profile.data, sessions.data, twoFactor.data, subscription.data, broker.data, trading.data, notifications.data, keys.data, integrations.data, privacy.data, appearance.data, accessibility.data],
  );

  const scene = useMemo(() => sceneFromSettings(sources), [sources]);
  const tree = useMemo(() => drillFromSettings(sources, actions, readAt), [sources, actions, readAt]);

  const settled = [profile, sessions, twoFactor, subscription, broker, trading, notifications, keys, integrations, privacy, appearance, accessibility]
    .filter((q) => q.data !== undefined).length;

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

  if (profile.isLoading && settled === 0) return <div style={box}>Reading the twelve settings sources…</div>;
  if (profile.isError && settled === 0) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The account could not be read, so no board is drawn — a settings surface that guessed would be
        worse than one that says it has nothing.{' '}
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

  const attention = tree.fields?.find((f) => f.key === 'attention')?.value ?? 0;
  const tf = twoFactor.data?.enabled === true;
  const plan = subscription.data?.tier ?? subscription.data?.plan ?? 'no plan';
  const channelCount = [notifications.data?.discord_enabled, notifications.data?.slack_enabled, notifications.data?.telegram_enabled, notifications.data?.email_enabled].filter((v) => v === true).length;

  return (
    <div data-testid="settings-workspace" style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Settings state: ${settled} of ${SOURCES} sources read, ${attention} need attention. Two-factor ${tf ? 'on' : 'off'}, plan ${plan}, ${channelCount} of 4 notification channels, ${keys.data?.api_keys?.length ?? 0} API keys.`}
          emptyLabel="No settings source answered."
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
        <span data-testid="settings-strip">
          {settled}/{SOURCES} sources{settled === SOURCES ? ' · all answered' : ` · ${SOURCES - settled} not read yet`} ·{' '}
          {String(attention)} need attention · two-factor {tf ? 'on' : 'off'} · {plan} · {channelCount}/4 channels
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
