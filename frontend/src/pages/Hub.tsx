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
import {
  hubByPath, itemsInHub, NAV_GROUPS,
  ANALYTICS_SUBGROUPS, ANALYTICS_SUBGROUP_LABELS, analyticsSubgroupOf,
} from '../components/sidebar/navConfig';
import { NAV_DESCRIPTIONS } from '../components/sidebar/navDescriptions';
import { useStore, selectUser } from '../store';
import { hasFeatureAccess, isAdmin, isSuperAdmin, normalisePlan } from '../lib/subscription';
import { hubChatContext } from '../hub/chatContext';

/**
 * Cards for one hub, split into what this account can open and what it cannot.
 *
 * Locked items are shown rather than hidden. A product that hides what you
 * have not bought cannot tell you what buying would give you, and the
 * sidebar's own lock badges have always taken the opposite view.
 */
function toCards(items: ReturnType<typeof itemsInHub>, locked = false): SubPage[] {
  // A locked card goes to the one upgrade page (Volume 01, V1-06), not into
  // the page only to land on its gate wall.
  return items.map((item) => ({
    to: locked ? '/upgrade' : item.path,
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

  // Cards follow the role, as the sidebar's rows do (Volume 01, V1-04): an
  // admin was shown superadmin-only cards that each opened into a guard.
  const items = useMemo(() => {
    if (!hub) return [];
    const role = user?.role ?? 'user';
    const admin = isAdmin(role);
    const superAdmin = isSuperAdmin(role);
    return itemsInHub(hub.id).filter((item) =>
      (!item.superAdminOnly || superAdmin) && (!item.adminOnly || admin));
  }, [hub, user]);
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

  // A URL naming a hub that does not exist is a 404's job, not a blank page's.
  if (!hub) return <Navigate to="/dashboard" replace />;
  // Keep the existing /ai route and its Super Admin guard; only replace its presentation.
  // AI Core is the one AI surface. The AI Hub scene is retired (owner, 2026-10-23).
  if (hub.id === 'ai') return <Navigate to="/ai-core" replace />;

  const groupLabel = NAV_GROUPS.find((g) => g.id === hub.group)?.label ?? hub.label;

  return (
    <PageShell
      width="wide"
      title={hub.label}
      subtitle={hub.description}
      icon={hub.icon}
      breadcrumbs={[{ label: 'Dashboard', href: '/dashboard' }, { label: hub.label }]}
      badge={<Tag tone="accent">{hub.superAdminOnly ? 'Super Admin only' : `${items.length} pages`}</Tag>}
      /* A hub IS the "where to next" page; a second one at its foot would be
         the same grid twice. */
      related={false}
    >

      <button
        type="button"
        onClick={() => navigate('/ai-workspace?tab=assistant', { state: { hubContext: assistantContext } })}
        style={{ marginBottom: 'var(--space-16)', border: '1px solid var(--border-strong)', borderRadius: 8, background: 'var(--accent-soft)', color: 'var(--link)', padding: '8px 12px', fontWeight: 700, cursor: 'pointer' }}
      >
        Ask Assistant about this Hub
      </button>

      {hub.id === 'analytics' ? (
        // V1-02 split: three labelled sections instead of one flat grid of
        // 20 cards. Each section only renders what this account can open;
        // a section with nothing open (everything in it is gated) is skipped
        // rather than shown empty.
        (Object.keys(ANALYTICS_SUBGROUPS) as (keyof typeof ANALYTICS_SUBGROUPS)[]).map((key) => {
          const sectionOpen = open.filter((i) => analyticsSubgroupOf(i.path) === key);
          if (sectionOpen.length === 0) return null;
          return (
            <section key={key} style={{ marginBottom: 'var(--space-20)' }}>
              <h2 style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-8)' }}>
                {ANALYTICS_SUBGROUP_LABELS[key]}
              </h2>
              <SubPageGrid items={toCards(sectionOpen)} label={`${ANALYTICS_SUBGROUP_LABELS[key]} pages`} />
            </section>
          );
        })
      ) : open.length > 0 && (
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
            <SubPageGrid items={toCards(locked, true)} label={`${groupLabel} pages on a higher plan`} />

      <div style={{ display: 'flex', gap: 'var(--space-14)', flexWrap: 'wrap', marginTop: 'var(--space-14)' }}>
        <Link to="/upgrade" style={{ fontSize: 'var(--fs-label)', color: 'var(--link)', textDecoration: 'none', fontWeight: 700 }}>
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
