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

import React, { useMemo } from 'react';
import { Link, useLocation, useNavigate, Navigate } from 'react-router-dom';

import { PageShell } from '../components/system/PageShell';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { SubPageGrid, type SubPage } from '../components/system/SubPageGrid';
import { Tag } from '../components/system/Data';
import { hubByPath, itemsInHub, NAV_GROUPS } from '../components/sidebar/navConfig';
import { NAV_DESCRIPTIONS } from '../components/sidebar/navDescriptions';
import { useStore, selectUser } from '../store';
import { hasFeatureAccess, isAdmin, normalisePlan } from '../lib/subscription';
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
    const plan = normalisePlan(user?.plan);
    const admin = isAdmin(role);
    const o: typeof items = [];
    const l: typeof items = [];
    for (const item of items) {
      const allowed = admin || !item.featureKey || hasFeatureAccess(role, plan, item.featureKey);
      (allowed ? o : l).push(item);
    }
    return { open: o, locked: l };
  }, [items, user]);

  // Hooks run before any return, so an unknown hub does not change the hook order.
  const hubBoardSpec = hub ? HUB_BOARDS[hub.id as keyof typeof HUB_BOARDS] : undefined;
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
