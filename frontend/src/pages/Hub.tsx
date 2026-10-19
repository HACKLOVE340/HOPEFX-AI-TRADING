/**
 * Hub — the page behind a sidebar entry.
 *
 * The sidebar listed 61 destinations in one flat column. Fifteen of them were
 * under Analytics; eleven were under Account, and four of those eleven were
 * already sections inside Settings. A column that long stops being navigation
 * and becomes an index: the eight or nine things a trader opens daily sat
 * among fifty they open twice a year, in the same type, at the same weight.
 *
 * So the column now holds the daily ones, and everything else lives one click
 * behind a named hub. Nothing was removed and no route changed — each item is
 * a described, clickable card here instead of one more line there, which is
 * strictly more information than the sidebar could give it.
 *
 * One component serves every hub. The content comes from `navConfig.ts`, which
 * is already the single source of truth for what exists, who may see it and
 * what plan unlocks it — so a new page appears here by being added there, and
 * cannot be added to the app while being invisible in it.
 */

import React, { useCallback, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';

import { PageShell } from '../components/system/PageShell';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { SubPageGrid, type SubPage } from '../components/system/SubPageGrid';
import { Tag } from '../components/system/Data';
import {
  canOpenNavItem,
  canSeeNavItem,
  hubByPath,
  itemsInHub,
  NAV_GROUPS,
} from '../components/sidebar/navConfig';
import { NAV_DESCRIPTIONS } from '../components/sidebar/navDescriptions';
import { useStore, selectUser } from '../store';
import { hubChatContext } from '../hub/chatContext';
import { OperationsConsole } from '../components/system/OperationsConsole';
import { AnalyticsWorkspace } from '../components/system/AnalyticsWorkspace';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { api } from '../hooks/useApi';

/**
 * A hub that only lists its children is an index, not a workspace — the owner's
 * complaint about "where to next" pages, measured by F-41 as one control and no
 * live surface. Three of the five hubs now carry the same board every operational
 * page carries, built from the reads their own children make, with the cards
 * still below (Directive C: nothing removed).
 */
const HUB_BOARDS = {
  ai: {
    id: 'ai-hub',
    title: 'AI hub — what the desk is running',
    note: 'every figure below is the body the server sent for this account',
    sources: [
      { id: 'brain', label: 'Brain status', endpoint: '/api/brain/status', note: 'the model router the AI pages read' },
      { id: 'signals', label: 'AI signals', endpoint: '/api/ai/signals', note: 'what the signal layer is emitting now' },
    ],
  },
  community: {
    id: 'community-hub',
    title: 'Community — the ranking and the copying',
    note: 'ranked from the same leaderboard the Leaderboard page shows',
    sources: [
      { id: 'ranking', label: 'Ranked traders', endpoint: '/api/leaderboard', note: 'the monthly ranking this hub opens on' },
      { id: 'copying', label: 'Copy trading', endpoint: '/api/copy-trading/status', note: 'whether this account is copying anyone' },
    ],
  },
  account: {
    id: 'account-hub',
    title: 'Account — what is stored right now',
    note: 'the same reads the Settings board makes; nothing here saves',
    sources: [
      { id: 'profile', label: 'Profile', endpoint: '/api/profiles/me', note: 'the identity the platform holds' },
      { id: 'sessions', label: 'Sessions', endpoint: '/api/auth/sessions', note: 'every device holding a session' },
      { id: 'twofactor', label: 'Two-factor', endpoint: '/api/2fa/status', note: 'off is a setting, not an error, but it is silent' },
      { id: 'plan', label: 'Subscription', endpoint: '/api/billing/subscription', note: 'the plan the gates read' },
    ],
  },
} as const;

const EMPTY_BOARD = { id: 'hub-none', title: 'Hub', sources: [] } as const;

/**
 * Cards for one hub, split into what this account can open and what it cannot.
 *
 * Locked items are shown rather than hidden. A product that hides what you
 * have not bought cannot tell you what buying would give you, and the
 * sidebar's own lock badges have always taken the opposite view.
 */
function toCards(items: ReturnType<typeof itemsInHub>): SubPage[] {
  return items.map((item) => ({
    to: item.path,
    title: item.label,
    description: NAV_DESCRIPTIONS[item.path] ?? 'Open this page.',
    icon: item.icon,
  }));
}

type AccountProfile = {
  username?: string | null;
  display_name?: string | null;
  verified?: boolean | null;
};

type AccountSession = {
  session_id?: string | null;
  ip_address?: string | null;
  device_info?: string | null;
  last_seen_at?: string | null;
  is_current?: boolean | null;
};

type AccountSessionsResponse = { sessions?: AccountSession[] } | AccountSession[];
type AccountTwoFactor = { enabled?: boolean | null; backup_codes_remaining?: number | null };
type AccountSubscription = {
  tier?: string | null;
  plan?: string | null;
  status?: string | null;
  auto_renew?: boolean | null;
  end_date?: string | null;
};
type AccountUnread = number | { count?: number; unread_count?: number };

type AccountQuery<T> = {
  data: T | undefined;
  isPending: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => Promise<unknown>;
};

type AccountAction = {
  kind: 'idle' | 'pending' | 'success' | 'refused' | 'error';
  message: string;
  key?: string;
};

function errorStatus(error: unknown): number | undefined {
  const response = (error as { response?: { status?: number } } | null)?.response;
  return response?.status;
}

function errorMessage(error: unknown, fallback: string): string {
  const response = (error as { response?: { data?: { detail?: string } } } | null)?.response;
  return response?.data?.detail || (error instanceof Error ? error.message : fallback);
}

function accountSessions(data: AccountSessionsResponse | undefined): AccountSession[] | undefined {
  if (Array.isArray(data)) return data;
  return data?.sessions;
}

function unreadCount(data: AccountUnread | undefined): number | undefined {
  if (typeof data === 'number') return data;
  if (data && typeof data === 'object') return data.unread_count ?? data.count;
  return undefined;
}

function isEmptyObject(value: unknown): boolean {
  return value == null || (typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length === 0);
}

function AccountReadCard<T>({
  label,
  endpoint,
  query,
  empty,
  children,
}: {
  label: string;
  endpoint: string;
  query: AccountQuery<T>;
  empty: (data: T | undefined) => boolean;
  children: React.ReactNode;
}) {
  const status = errorStatus(query.error);
  const refused = status === 401 || status === 403;
  const notFound = status === 404;
  return (
    <article style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 14, background: 'var(--surface)', minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'baseline', marginBottom: 8 }}>
        <strong style={{ color: 'var(--text-strong)' }}>{label}</strong>
        <code style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>{endpoint}</code>
      </div>
      {query.isPending && <p role="status" style={{ color: 'var(--text-muted)', margin: 0 }}>Loading {label.toLowerCase()}…</p>}
      {query.isError && (
        <div role="alert" style={{ color: refused || notFound ? 'var(--warn)' : 'var(--loss)' }}>
          <p style={{ margin: '0 0 8px' }}>
            {refused ? `${label} access was denied.` : notFound ? `${label} was not found.` : `${label} could not be read: ${errorMessage(query.error, 'request failed')}`}
          </p>
          <button type="button" onClick={() => void query.refetch()} style={accountButton}>
            Retry {label}
          </button>
        </div>
      )}
      {!query.isPending && !query.isError && empty(query.data) && (
        <p style={{ color: 'var(--text-muted)', margin: 0 }}>No {label.toLowerCase()} data was returned. This is an empty result, not a failed read.</p>
      )}
      {!query.isPending && !query.isError && !empty(query.data) && children}
    </article>
  );
}

const accountButton: React.CSSProperties = {
  border: '1px solid var(--border-strong)', borderRadius: 6, background: 'transparent',
  color: 'var(--text-strong)', padding: '5px 9px', cursor: 'pointer', fontSize: 'var(--fs-label)',
};

/**
 * The account hub owns these reads rather than presenting another directory.
 * Each source keeps its own loading, empty, denied/not-found, and retry state;
 * mutations stay on this page and report success/refusal/error explicitly.
 */
function AccountWorkspace() {
  const queryClient = useQueryClient();
  const [action, setAction] = useState<AccountAction>({ kind: 'idle', message: '' });
  const profile = useQuery<AccountProfile>({ queryKey: ['account-hub', 'profile'], queryFn: async () => (await api.get<AccountProfile>('/profiles/me')).data, retry: false });
  const sessions = useQuery<AccountSessionsResponse>({ queryKey: ['account-hub', 'sessions'], queryFn: async () => (await api.get<AccountSessionsResponse>('/auth/sessions')).data, retry: false });
  const twoFactor = useQuery<AccountTwoFactor>({ queryKey: ['account-hub', 'two-factor'], queryFn: async () => (await api.get<AccountTwoFactor>('/2fa/status')).data, retry: false });
  const subscription = useQuery<AccountSubscription>({ queryKey: ['account-hub', 'subscription'], queryFn: async () => (await api.get<AccountSubscription>('/billing/subscription')).data, retry: false });
  const notifications = useQuery<AccountUnread>({ queryKey: ['account-hub', 'notifications'], queryFn: async () => (await api.get<AccountUnread>('/notifications/unread-count')).data, retry: false });
  const sessionRows = accountSessions(sessions.data);
  const unread = unreadCount(notifications.data);

  const retryAll = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ['account-hub'] });
  }, [queryClient]);

  const runAction = useCallback(async (key: string, operation: () => Promise<unknown>, success: string) => {
    setAction({ kind: 'pending', message: 'Working…', key });
    try {
      await operation();
      setAction({ kind: 'success', message: success, key });
    } catch (error: unknown) {
      const status = errorStatus(error);
      setAction({
        kind: status === 401 || status === 403 ? 'refused' : 'error',
        message: status === 401 || status === 403 ? 'The server refused that account action.' : errorMessage(error, 'The account action failed. Retry when ready.'),
        key,
      });
    }
  }, []);

  const revokeSession = useCallback((session: AccountSession) => {
    const id = session.session_id;
    if (!id) {
      setAction({ kind: 'refused', message: 'This session has no server id, so it cannot be revoked safely.', key: 'session' });
      return;
    }
    if (session.is_current) {
      setAction({ kind: 'refused', message: 'The current session stays active here; use sign out from the account menu instead.', key: `session:${id}` });
      return;
    }
    void runAction(`session:${id}`, async () => {
      await api.delete(`/auth/sessions/${encodeURIComponent(id)}`);
      await queryClient.invalidateQueries({ queryKey: ['account-hub', 'sessions'] });
    }, 'Session revoked.');
  }, [queryClient, runAction]);

  const markAllRead = useCallback(() => {
    if (!unread) {
      setAction({ kind: 'refused', message: 'There are no unread notifications to mark as read.', key: 'notifications' });
      return;
    }
    void runAction('notifications', async () => {
      await api.post('/notifications/mark-all-read');
      await queryClient.invalidateQueries({ queryKey: ['account-hub', 'notifications'] });
    }, 'All notifications were marked as read.');
  }, [queryClient, runAction, unread]);

  return (
    <section aria-label="Account and security workspace" data-testid="account-workspace" style={{ marginBottom: 18 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
        <div>
          <h2 style={{ margin: 0, color: 'var(--text-strong)', fontSize: 'var(--fs-title)' }}>Account and security</h2>
          <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>Live identity, access, subscription, and notification summaries owned by this page.</p>
        </div>
        <button type="button" onClick={() => void retryAll()} style={accountButton}>Re-read account</button>
      </div>
      {action.kind !== 'idle' && (
        <p role={action.kind === 'error' || action.kind === 'refused' ? 'alert' : 'status'} style={{ color: action.kind === 'success' ? 'var(--gain)' : action.kind === 'pending' ? 'var(--text-muted)' : action.kind === 'refused' ? 'var(--warn)' : 'var(--loss)', margin: '0 0 10px' }}>
          {action.message}
        </p>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 10 }}>
        <AccountReadCard label="Profile" endpoint="/api/profiles/me" query={profile} empty={isEmptyObject}>
          <p style={{ margin: 0, color: 'var(--text-strong)' }}>{profile.data?.display_name || profile.data?.username || 'Unnamed account'}</p>
          <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>{profile.data?.verified ? 'Verified profile' : 'Profile not verified'}</p>
          <Link to="/settings?tab=profile" style={{ display: 'inline-block', marginTop: 10, color: 'var(--link)' }}>Open profile settings</Link>
        </AccountReadCard>
	        <AccountReadCard label="Two-factor" endpoint="/api/2fa/status" query={twoFactor} empty={isEmptyObject}>
	          <p style={{ margin: 0, color: twoFactor.data?.enabled === true ? 'var(--gain)' : twoFactor.data?.enabled === false ? 'var(--warn)' : 'var(--text-muted)' }}>{twoFactor.data?.enabled === true ? 'Enabled' : twoFactor.data?.enabled === false ? 'Disabled — password is the only factor' : 'Status not stated'}</p>
	          <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>{typeof twoFactor.data?.backup_codes_remaining === 'number' ? `${twoFactor.data.backup_codes_remaining} backup codes remaining` : 'Backup codes not reported'}</p>
          <Link to="/2fa-setup" style={{ display: 'inline-block', marginTop: 10, color: 'var(--link)' }}>Manage two-factor</Link>
        </AccountReadCard>
        <AccountReadCard label="Subscription" endpoint="/api/billing/subscription" query={subscription} empty={isEmptyObject}>
          <p style={{ margin: 0, color: 'var(--text-strong)' }}>{subscription.data?.tier || subscription.data?.plan || 'Plan not stated'}</p>
          <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>{subscription.data?.status || 'Status not stated'}{subscription.data?.auto_renew === false ? ' · renewal off' : ''}</p>
          <Link to="/settings?tab=billing" style={{ display: 'inline-block', marginTop: 10, color: 'var(--link)' }}>Open billing settings</Link>
        </AccountReadCard>
	        <AccountReadCard label="Notifications" endpoint="/api/notifications/unread-count" query={notifications} empty={(data) => unreadCount(data) == null || unreadCount(data) === 0}>
          <p style={{ margin: 0, color: 'var(--text-strong)' }}>{unread} unread notification{unread === 1 ? '' : 's'}</p>
          <button type="button" onClick={markAllRead} disabled={!unread || (action.kind === 'pending' && action.key === 'notifications')} style={{ ...accountButton, marginTop: 10, opacity: unread ? 1 : 0.6 }}>
            Mark all as read
          </button>
        </AccountReadCard>
        <AccountReadCard label="Active sessions" endpoint="/api/auth/sessions" query={sessions} empty={(data) => (accountSessions(data)?.length ?? 0) === 0}>
          <div style={{ display: 'grid', gap: 8 }}>
            {sessionRows?.map((session, index) => {
              const id = session.session_id || `row-${index}`;
              return (
                <div key={id} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', borderTop: index ? '1px solid var(--hairline)' : undefined, paddingTop: index ? 8 : 0 }}>
                  <span style={{ color: 'var(--text-muted)', minWidth: 0 }}>{session.device_info || session.ip_address || 'Device not named'}{session.is_current ? ' · current' : ''}</span>
                  <button type="button" onClick={() => revokeSession(session)} disabled={session.is_current || (action.kind === 'pending' && action.key === `session:${session.session_id}`)} style={{ ...accountButton, opacity: session.is_current ? 0.6 : 1 }}>Revoke</button>
                </div>
              );
            })}
          </div>
        </AccountReadCard>
      </div>
    </section>
  );
}


const Hub: React.FC = () => {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const user = useStore(selectUser);
  const hub = hubByPath(pathname);

  const items = useMemo(() => (hub ? itemsInHub(hub.id) : []), [hub]);
  const assistantContext = useMemo(() => hub && hubChatContext({
    known: true,
    path: pathname,
    label: hub.label,
    area: hub.group,
    landmarks: [],
    problems: [],
    inspected: false,
    reason: 'Hub navigation context has no landmark inspection.',
  }), [hub, pathname]);

  const { open, locked } = useMemo(() => {
    // Exactly the predicate Sidebar.tsx uses for its lock badges. Two
    // independent answers to "can this account open this page" is one answer
    // too many: they drift, and the one the user sees becomes a coin toss.
    const role = user?.role ?? 'user';
    const o: typeof items = [];
    const l: typeof items = [];
    for (const item of items) {
      if (!canSeeNavItem(item, role)) continue;
      (canOpenNavItem(item, role, user?.plan) ? o : l).push(item);
    }
    return { open: o, locked: l };
  }, [items, user]);

  // Hooks run before any return, so an unknown hub does not change the hook order.
  const hubBoardSpec = hub && hub.id !== 'account' ? HUB_BOARDS[hub.id as keyof typeof HUB_BOARDS] : undefined;
  const hubBoard = useLiveBoard(hubBoardSpec ?? EMPTY_BOARD);

  // One read per source, through the same client every page uses, so the board's
  // proof is the exchange ledger rather than a second, private fetch.
  React.useEffect(() => {
    if (!hubBoardSpec) return;
    for (const source of hubBoardSpec.sources) {
      void api.get(source.endpoint.replace(/^\/api/, '')).catch(() => {
        // A refusal or a failure is a state the board renders as such; the hub
        // must not claim a figure it did not receive.
      });
    }
  }, [hubBoardSpec]);

  // A URL naming a hub that does not exist is a 404's job, not a blank page's.
  if (!hub) return <Navigate to="/dashboard" replace />;

  const groupLabel = NAV_GROUPS.find((g) => g.id === hub.group)?.label ?? hub.label;

  // The Operations hub is not a directory of operations — it operates. The console goes above the
  // cards, and the cards stay below: nothing was removed (Directive C).
  const isOperations = pathname === '/operations';
  const isAnalytics = pathname === '/analytics';

  return (
    <PageShell
      width="wide"
      title={hub.label}
      subtitle={hub.description}
      icon={hub.icon}
      breadcrumbs={[{ label: 'Dashboard', href: '/dashboard' }, { label: hub.label }]}
      badge={<Tag tone="accent">{`${items.length} pages`}</Tag>}
      /* A hub IS the "where to next" page; a second one at its foot would be
         the same grid twice. */
      related={false}
    >

      <button
        type="button"
        onClick={() => navigate('/ai-assistant', { state: { hubContext: assistantContext } })}
        style={{ marginBottom: 16, border: '1px solid var(--border-strong)', borderRadius: 8, background: 'var(--accent-soft)', color: 'var(--link)', padding: '8px 12px', fontWeight: 700, cursor: 'pointer' }}
      >
        Ask Assistant about this Hub
      </button>

      {hub.id === 'account' && <AccountWorkspace />}

      {hubBoardSpec && (
        <section
          aria-label={`${hubBoardSpec.title} — live board`}
          className="mb-block rounded-md2 border border-edge bg-surface"
          data-testid={`${hubBoardSpec.id}-workspace`}
        >
          <header className="flex flex-wrap items-baseline justify-between gap-s1 border-b border-hairline px-card py-row">
            <h2 className="text-title font-bold text-strong">{hubBoardSpec.title}</h2>
            <span className="text-label text-dim">{hubBoardSpec.note}</span>
          </header>
          <div className="p-card">
            <PayloadWorkspace config={hubBoard} testId={`${hubBoardSpec.id}-board`} height={300} />
          </div>
        </section>
      )}

      {isAnalytics && (
        <section aria-label="Analytics — curve, samples and trades" className="mb-block rounded-md2 border border-edge bg-surface">
          <header className="flex flex-wrap items-baseline justify-between gap-s1 border-b border-hairline px-card py-row">
            <h2 className="text-title font-bold text-strong">What the curve is made of</h2>
            <span className="text-label text-dim">every sample and every trade opens to the row the source sent</span>
          </header>
          <div className="p-card">
            <AnalyticsWorkspace height={440} />
          </div>
        </section>
      )}

      {isOperations && (
        <section aria-label="Operations — control plane" className="mb-block rounded-md2 border border-edge bg-surface">
          <header className="flex flex-wrap items-baseline justify-between gap-s1 border-b border-hairline px-card py-row">
            <h2 className="text-title font-bold text-strong">Control plane — operated here</h2>
            <span className="text-label text-dim">pause and resume are the same calls the order path reads</span>
          </header>
          <div className="p-card">
            <OperationsConsole height={460} />
          </div>
        </section>
      )}

      {open.length > 0 && (
        <SubPageGrid items={toCards(open)} label={`${groupLabel} pages`} />
      )}

      {locked.length > 0 && (
        <Surface
          tone="quiet"
          title="On a higher plan"
          titleId="hub-locked"
          aside={`${locked.length} more`}
        >
          <SurfaceBody>
            {/* Shown, not hidden. A product that hides what you have not
                bought cannot tell you what buying would give you — and the
                sidebar's lock badges have always taken this view. */}
            <SubPageGrid items={toCards(locked)} label={`${groupLabel} pages on a higher plan`} />

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 14 }}>
        <Link to="/pricing" style={{ fontSize: 'var(--fs-label)', color: 'var(--link)', textDecoration: 'none', fontWeight: 700 }}>
          What the locked cards unlock — plans →
        </Link>
        <Link to="/docs" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textDecoration: 'none' }}>
          Documentation for every page in this hub →
        </Link>
      </div>
          </SurfaceBody>
        </Surface>
      )}
    </PageShell>
  );
};

export default Hub;
