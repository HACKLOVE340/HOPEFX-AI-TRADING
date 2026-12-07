/**
 * Sidebar.tsx
 * Role-aware, subscription-aware collapsible sidebar with search.
 *
 * Rules:
 *  - Admin/superadmin see ALL groups including the Admin group
 *  - Traders see items up to their plan tier; locked items show a lock badge
 *  - Admin-only items are completely hidden from non-admins
 *  - Groups with no visible items are hidden entirely
 *  - Search box filters all visible nav items in real-time
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  useStore, selectIsAuth, selectUser, selectWsStatus, selectPlan,
  selectFavorites, selectCollapsedGroups, selectRecentPaths,
} from '../../store';
import { ChevronDown, Star, Search, X, History, Power, LogIn, ArrowLeft } from 'lucide-react';
import { ThemeToggle } from '../ThemeToggle';
import { isAdmin, isSuperAdmin, hasFeatureAccess, PLAN_FEATURES, PLAN_LABELS, PLAN_COLORS } from '../../lib/subscription';
import { NAV_ITEMS, NAV_GROUPS, visibleHubs, topLevelItems } from './navConfig';
import { hubEnabled } from '../../hub/flag';
import type { NavItem } from './navConfig';
import { authApi, notificationsApi } from '../../hooks/useApi';
import BuildStamp from '../system/BuildStamp';
import type { Plan } from '../../lib/subscription';
import { SIDEBAR_LANE, releaseLane, reserveLane } from '../../hub/floatingLanes';

// ── WS status dot ─────────────────────────────────────────────────────────────
const WsDot: React.FC = () => {
  const status = useStore(selectWsStatus);
  const color =
    status === 'connected'  ? 'var(--gain)' :
    status === 'connecting' ? 'var(--warn)' :
    status === 'error'      ? 'var(--loss)' : 'var(--text-dim)';
  return (
    <span
      title={`WebSocket: ${status}`}
      style={{
        width: 7, height: 7, borderRadius: '50%', display: 'inline-block',
        background: color,
        boxShadow: status === 'connected' ? `0 0 5px ${color}` : 'none',
        flexShrink: 0,
      }}
    />
  );
};

// ── Plan badge ────────────────────────────────────────────────────────────────
const PlanBadge: React.FC<{ plan: Plan; role: string }> = ({ plan, role }) => {
  if (role === 'admin' || role === 'superadmin') {
    return (
      <span style={{
        fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 6px', borderRadius: 4,
        background: 'var(--accent-soft)', color: 'var(--link)', border: '1px solid var(--accent-edge)',
        textTransform: 'uppercase', letterSpacing: '0.05em',
      }}>
        ADMIN
      </span>
    );
  }
  const color = PLAN_COLORS[plan];
  return (
    <span style={{
      fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 6px', borderRadius: 4,
      // F-123: same hex-alpha surgery as the academy chip; color-mix keeps the
      // ground and the border when the plan colour is a token.
      background: `color-mix(in srgb, ${color} 10%, var(--surface))`, color,
      border: `1px solid color-mix(in srgb, ${color} 35%, var(--surface))`,
      textTransform: 'uppercase', letterSpacing: '0.05em',
    }}>
      {PLAN_LABELS[plan]}
    </span>
  );
};

// ── Tier badge ────────────────────────────────────────────────────────────────
//
// The five tiers are a ladder, and the badge used to render all four paid ones
// in the same muted slate — so the sidebar could tell you an item was locked
// but not whether it was one step away or four. Each tier now carries its own
// colour, ascending, so the shape of what is above you is readable at a glance
// rather than by reading four words.
//
// Free never appears: an item unlocked at free is not locked at all.
const TIER_INK: Record<string, string> = {
  starter:      'var(--text-dim)',
  professional: 'var(--accent)',
  pro:          'var(--accent)',
  enterprise:   'var(--ai-model)',
  elite:        'var(--warn)',
};

const LockBadge: React.FC<{ requiredPlan: string }> = ({ requiredPlan }) => {
  const ink = TIER_INK[requiredPlan.toLowerCase()] ?? 'var(--text-faint)';
  return (
    <span style={{
      fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '1px 5px',
      borderRadius: 'var(--r-sm)',
      background: 'var(--sunken)', color: ink, border: `1px solid ${ink}`,
      textTransform: 'uppercase', letterSpacing: 'var(--tracking-label)',
      marginLeft: 'auto', flexShrink: 0, lineHeight: 1.5,
    }}>
      {requiredPlan}
    </span>
  );
};

/** True when `pathname` is `path` or lies under it by whole segments. */
export function pathMatches(path: string, pathname: string): boolean {
  return pathname === path || pathname.startsWith(path.endsWith('/') ? path : `${path}/`);
}

// ── Trading mode badge ────────────────────────────────────────────────────────
// Volume 01, V1-12 (owner, 2026-11-23): an unreadable mode is UNKNOWN, never
// silence, and LIVE is the alarm (loss colour) while PAPER is calm.
type TradingMode = 'paper' | 'live' | 'unknown';

const MODE_LOOK: Record<TradingMode, { label: string; color: string; detail: string }> = {
  live:    { label: 'LIVE',    color: 'var(--loss)',     detail: ' — real orders will be placed' },
  paper:   { label: 'PAPER',   color: 'var(--text-dim)', detail: ' — no real orders' },
  unknown: { label: 'UNKNOWN', color: 'var(--warn)',     detail: ' — the mode could not be read' },
};

export const TradingModeBadge: React.FC<{ collapsed: boolean }> = ({ collapsed }) => {
  const [mode, setMode] = useState<TradingMode>('unknown');

  useEffect(() => {
    let cancelled = false;
    const fetch_mode = async () => {
      let next: TradingMode = 'unknown';
      try {
        const res = await fetch('/api/health/live');
        if (res.ok) {
          const data = await res.json();
          if (data?.trading_mode === 'live') next = 'live';
          else if (data?.trading_mode === 'paper') next = 'paper';
        }
      } catch {
        next = 'unknown';
      }
      if (!cancelled) setMode(next);
    };
    fetch_mode();
    const interval = setInterval(fetch_mode, 60_000);
    return () => { cancelled = true; clearInterval(interval); };
  }, []);

  const { label, color, detail } = MODE_LOOK[mode];
  const isLive = mode === 'live';
  const title = `Trading mode: ${label}${detail}`;

  if (collapsed) {
    return (
      <span
        role="status"
        aria-label={title}
        title={title}
        data-mode={mode}
        style={{
          width: 8, height: 8, borderRadius: '50%', display: 'block',
          background: color, margin: '0 auto',
          boxShadow: isLive ? `0 0 6px ${color}` : 'none',
        }}
      />
    );
  }

  return (
    <span
      role="status"
      aria-label={title}
      title={title}
      data-mode={mode}
      style={{
        fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 7px', borderRadius: 4,
        background: `color-mix(in srgb, ${color} 12%, var(--surface))`, color,
        border: `1px solid color-mix(in srgb, ${color} 35%, transparent)`,
        textTransform: 'uppercase', letterSpacing: '0.08em',
        display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)',
      }}
    >
      <span aria-hidden style={{
        width: 5, height: 5, borderRadius: '50%', background: color,
        boxShadow: isLive ? `0 0 4px ${color}` : 'none',
        flexShrink: 0,
      }} />
      {label}
    </span>
  );
};

// ── Collapsible group label ─────────────────────────────────────────────────
// In the expanded sidebar the header is a button that collapses/expands the
// group. In the icon-only sidebar it degrades to a plain divider.
const GroupLabel: React.FC<{
  label: string;
  collapsed: boolean;
  groupCollapsed?: boolean;
  onToggle?: () => void;
  /** Id of the list this header shows and hides (aria-controls). */
  controls?: string;
}> = ({ label, collapsed, groupCollapsed, onToggle, controls }) => {
  if (collapsed) return <div style={{ height: 1, background: 'var(--raised)', margin: '6px 8px' }} />;
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={!groupCollapsed}
      aria-controls={controls}
      style={{
        display: 'flex', alignItems: 'center', gap: 'var(--space-6)', width: '100%',
        background: 'transparent', border: 'none', cursor: 'pointer',
        fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
        letterSpacing: '0.08em', padding: '14px 14px 4px', textAlign: 'left',
        fontFamily: 'inherit',
      }}
    >
      <ChevronDown
        size={11}
        strokeWidth={2.5}
        aria-hidden
        style={{
          transition: 'transform 0.15s',
          transform: groupCollapsed ? 'rotate(-90deg)' : 'rotate(0deg)',
          flexShrink: 0,
        }}
      />
      {label}
    </button>
  );
};

// ── Reusable nav item row ───────────────────────────────────────────────────
// Shared by the Favorites section, recents, search results and grouped nav so
// pin/lock/badge behaviour stays consistent everywhere.
interface NavItemRowProps {
  item:             NavItem;
  active:           boolean;
  locked:           boolean;
  collapsed:        boolean;
  unreadCount:      number;
  isFavorite:       boolean;
  onToggleFavorite: (path: string) => void;
  onNavigate?:      () => void;
}

const NavItemRow: React.FC<NavItemRowProps> = ({
  item, active, locked, collapsed, unreadCount, isFavorite, onToggleFavorite, onNavigate,
}) => (
  // The pin is a sibling of the link, not inside it (Volume 01, V1-11): a
  // button inside an <a> is invalid interactive nesting.
  <div className="hopefx-navrow-wrap" style={{ position: 'relative', display: 'flex', alignItems: 'center', marginRight: 'var(--space-8)' }}>
  <NavLink
    to={locked ? '/upgrade' : item.path}
    className="hopefx-navrow"
    data-active={active || undefined}
    title={collapsed ? (locked ? `${item.label} — upgrade to ${item.plan}` : item.label) : undefined}
    /* Collapsed: the visible label is gone and the icon is aria-hidden, so the
       link would otherwise have no accessible name at all (F170/F172). */
    aria-label={collapsed ? (locked ? `${item.label} — upgrade to ${item.plan}` : item.label) : undefined}
    onClick={onNavigate}
    /* Pro-max density. The row was 44px tall with 10px of padding, which is
       right for a thumb and wasteful for a mouse: this sidebar carries eight
       groups and the tail of the list was always below the fold. `min-height`
       now comes from --nav-row, which the stylesheet sets to 32px on a fine
       pointer and keeps at 44px on a coarse one, so a touch target is never
       traded away for density. Roughly four more items per screen on a laptop.

       `locked` used to dim the whole row to 0.6 opacity on top of an already
       muted grey — under 3:1 against the sidebar, so the one state that most
       needs reading was the hardest to read. The badge carries that meaning
       now, in the tier's own colour, and the label keeps its contrast. */
    style={{
      display: 'flex', alignItems: 'center',
      gap: 'var(--sp-3)', padding: '0 var(--sp-4)',
      minHeight: 'var(--nav-row)',
      textDecoration: 'none', fontSize: 'var(--fs-body)', fontWeight: 500,
      transition: 'background var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out)',
      borderRadius: '0 var(--r-sm) var(--r-sm) 0', flex: 1, minWidth: 0,
      background:  active ? 'var(--accent-soft)' : 'transparent',
      color:       active ? 'var(--link)' : locked ? 'var(--text-muted)' : 'var(--text-dim)',
      borderLeft:  active ? '3px solid var(--link)' : '3px solid transparent',
      justifyContent: collapsed ? 'center' : 'flex-start',
      position: 'relative',
      // A locked row still navigates (to /upgrade), so it is not a refused action.
      cursor: 'pointer',
    }}
  >
    {/* Lucide component, not a glyph: inherits `currentColor` so the icon
        tracks active/locked/hover state, and is hidden from screen readers
        because the adjacent label already names the destination (F170). */}
    <item.icon size={16} strokeWidth={1.75} aria-hidden style={{ flexShrink: 0 }} />
    {!collapsed && (
      <>
        {/* ellipsis + title: long labels ("AI Chart Dashboard", "Copy Trading")
            were hard-clipped mid-word by nowrap+hidden at every viewport width */}
        <span
          title={item.label}
          style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', flex: 1 }}
        >
          {item.label}
        </span>
        {/* The badge names the plan the gate requires, from the same table
            that decides the lock (Volume 01, V1-05). */}
        {locked && <LockBadge requiredPlan={(item.featureKey && PLAN_FEATURES[item.featureKey]) || item.plan || 'upgrade'} />}
        {item.path === '/notifications' && unreadCount > 0 && (
          <span style={{
            minWidth: 16, height: 16, borderRadius: 8,
            background: 'var(--loss)', color: 'var(--on-danger)',
            fontSize: 'var(--fs-micro)', fontWeight: 800, lineHeight: '16px',
            textAlign: 'center', padding: '0 4px', flexShrink: 0,
          }}>
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </>
    )}
    {collapsed && item.path === '/notifications' && unreadCount > 0 && (
      <span style={{
        position: 'absolute', top: 4, right: 4,
        width: 8, height: 8, borderRadius: '50%',
        background: 'var(--loss)',
      }} />
    )}
  </NavLink>
        {/* Pin / unpin — appears on row hover, stays visible when pinned */}
        {!locked && !collapsed && (
          <button
            className={`hopefx-pin${isFavorite ? ' pinned' : ''}`}
            title={isFavorite ? 'Unpin from favorites' : 'Pin to favorites'}
            aria-label={isFavorite ? 'Unpin from favorites' : 'Pin to favorites'}
            onClick={(e) => { e.preventDefault(); e.stopPropagation(); onToggleFavorite(item.path); }}
            type="button"
            style={{
              position: 'absolute', right: 'var(--space-6)', top: '50%', transform: 'translateY(-50%)',
              background: 'transparent', border: 'none', cursor: 'pointer',
              color: isFavorite ? 'var(--warn)' : 'var(--text-faint)',
              lineHeight: 1, padding: 'var(--space-2)', flexShrink: 0,
              display: 'flex', alignItems: 'center',
            }}
          >
            <Star size={12} strokeWidth={2} aria-hidden fill={isFavorite ? 'currentColor' : 'none'} />
          </button>
        )}
  </div>
);

// ── Search box ────────────────────────────────────────────────────────────────
const SearchBox: React.FC<{ value: string; onChange: (v: string) => void }> = ({ value, onChange }) => (
  <div style={{
    padding: '6px 10px',
    borderBottom: '1px solid var(--border)',
  }}>
    <div style={{
      display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
      background: 'var(--surface)', border: '1px solid var(--border)',
      borderRadius: 6, padding: '5px 8px',
    }}>
      <Search size={12} strokeWidth={2} aria-hidden style={{ color: 'var(--text-faint)', flexShrink: 0 }} />
      <input aria-label="Search"
        type="text"
        placeholder="Search…"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{
          background: 'transparent', border: 'none', outline: 'none',
          color: 'var(--text)', fontSize: 'var(--fs-body)', width: '100%',
          fontFamily: 'inherit',
        }}
      />
      {value && (
        <button
          onClick={() => onChange('')}
          aria-label="Clear search"
          title="Clear search"
          style={{
            background: 'transparent', border: 'none', cursor: 'pointer',
            color: 'var(--text-faint)', padding: 0, lineHeight: 1,
            display: 'flex', alignItems: 'center',
          }}
        >
          <X size={13} strokeWidth={2.5} aria-hidden />
        </button>
      )}
    </div>
  </div>
);

// ── Main Sidebar ──────────────────────────────────────────────────────────────
interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
  /** Called after any nav-link click — used by mobile drawer to close itself */
  onNavigate?: () => void;
}

const Sidebar: React.FC<SidebarProps> = ({ collapsed, onToggle, onNavigate }) => {
  const location  = useLocation();
  const navigate  = useNavigate();
  const isAuth    = useStore(selectIsAuth);
  const user      = useStore(selectUser);
  const plan      = useStore(selectPlan);
  const clearAuth = useStore((s) => s.clearAuth);
  const favorites       = useStore(selectFavorites);
  const collapsedGroups = useStore(selectCollapsedGroups);
  const recentPaths     = useStore(selectRecentPaths);
  const toggleFavorite  = useStore((s) => s.toggleFavorite);
  const toggleGroup     = useStore((s) => s.toggleGroup);
  const pushRecentPath  = useStore((s) => s.pushRecentPath);
  const [search, setSearch] = useState('');
  const [unreadCount, setUnreadCount] = useState(0);
  const asideRef = useRef<HTMLElement | null>(null);

  // Claim the space the sidebar occupies, so the presence dock treats it like
  // any other persistent occupant. Without this the dock, having been moved off
  // the support launcher, chose bottom-left — which is here — and covered the
  // navigation and the left edge of the page footer.
  //
  // Measured rather than assumed: `collapsed` changes the width by 164px and
  // the mobile drawer is position:fixed, so a hardcoded rectangle would be
  // wrong in two states out of three.
  useEffect(() => {
    const publish = () => {
      const el = asideRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) {
        // Off-canvas drawer: it occupies nothing, so it must claim nothing —
        // a stale rectangle would push the presence away from empty space.
        releaseLane(SIDEBAR_LANE);
        return;
      }
      reserveLane(SIDEBAR_LANE, { x: r.x, y: r.y, width: r.width, height: r.height });
    };
    publish();
    window.addEventListener('resize', publish);
    const id = window.setTimeout(publish, 250); // after the width transition
    return () => {
      window.clearTimeout(id);
      window.removeEventListener('resize', publish);
      releaseLane(SIDEBAR_LANE);
    };
  }, [collapsed]);

  // Track recently-visited nav items (only real nav destinations, not aliases).
  useEffect(() => {
    // The longest item whose path is this page or a parent segment of it.
    const match = NAV_ITEMS
      .filter((i) => i.path !== '/' && pathMatches(i.path, location.pathname))
      .sort((a, b) => b.path.length - a.path.length)[0];
    if (match) pushRecentPath(match.path);
  }, [location.pathname, pushRecentPath]);

  useEffect(() => {
    if (!isAuth) return;
    const fetchUnread = () =>
      notificationsApi.list({ page: 1, limit: 1, unread_only: true })
        .then(r => {
          const d = r.data as { total?: number } | unknown[];
          const n = Array.isArray(d) ? d.length : ((d as { total?: number }).total ?? 0);
          setUnreadCount(typeof n === 'number' ? n : 0);
        })
        .catch(() => {/* non-fatal */});
    fetchUnread();
    const id = setInterval(fetchUnread, 60_000);
    return () => clearInterval(id);
  }, [isAuth]);

  const handleSignOut = async () => {
    try { await authApi.logout(); } catch { /* ignore network errors on logout */ }
    clearAuth();
    navigate('/login', { replace: true });
  };

  const admin      = user ? isAdmin(user.role) : false;
  const superAdmin = user ? isSuperAdmin(user.role) : false;

  // Build visible groups
  const visibleGroups = NAV_GROUPS.filter((g) => {
    if (g.id === 'superadmin') return superAdmin;
    if (g.id === 'admin')      return admin;
    return true;
  });

  /**
   * What the column itself shows: the daily destinations, plus one entry per
   * hub standing in for everything behind it.
   *
   * 61 items became 14. Nothing was removed — an item with a `hub` renders on
   * that hub's page with a sentence describing it, which is more than a
   * sidebar line could ever give it. Search below still reaches all 61, and
   * that is deliberate: collapsing the column must not make anything harder
   * to find for someone who already knows its name.
   */
  const sidebarItems = useMemo<NavItem[]>(
    () => [
      ...topLevelItems(),
      ...visibleHubs(hubEnabled()).map((h) => ({
        path: h.path,
        label: h.label,
        icon: h.icon,
        group: h.group,
        plan: h.plan,
        adminOnly: h.adminOnly,
        superAdminOnly: h.superAdminOnly,
      })),
    ],
    [],
  );

  // Filter nav items by search query. Deliberately over ALL items, including
  // the ones the column no longer lists.
  const searchLower = search.toLowerCase().trim();
  const filteredItems = useMemo(() => {
    if (!searchLower) return null;
    return NAV_ITEMS.filter((item) => {
      if (item.superAdminOnly && !superAdmin) return false;
      if (item.adminOnly && !admin) return false;
      return item.label.toLowerCase().includes(searchLower) ||
             item.path.toLowerCase().includes(searchLower);
    });
  }, [searchLower, admin, superAdmin]);

  // Per-item access/state helpers shared by all render paths.
  const isLocked = (item: NavItem) =>
    !admin && item.featureKey
      ? !hasFeatureAccess(user?.role ?? 'user', plan, item.featureKey)
      : false;
  // Segment match, not string prefix (Volume 01, V1-10): /support-console
  // lit Support and was recorded as a visit to it.
  const isActive = (item: NavItem) => pathMatches(item.path, location.pathname);
  const favoriteSet = useMemo(() => new Set(favorites), [favorites]);

  // Resolve pinned paths back to nav items the user is actually allowed to see.
  const favoriteItems = useMemo(() => {
    if (!favorites.length) return [];
    // Hubs carry a pin button too, so pins resolve against them as well as
    // the items (Volume 01, V1-08: a pinned hub was stored and never shown).
    const pinnable = [...NAV_ITEMS, ...sidebarItems.filter((h) => !NAV_ITEMS.some((i) => i.path === h.path))];
    return favorites
      .map((p) => pinnable.find((i) => i.path === p))
      .filter((i): i is NavItem => {
        if (!i) return false;
        if (i.superAdminOnly) return superAdmin;
        if (i.adminOnly)      return admin;
        return true;
      });
  }, [favorites, admin, superAdmin, sidebarItems]);

  // Recently-visited items: exclude the current page and anything already
  // pinned (to avoid duplication with Favorites), cap at 4.
  const recentItems = useMemo(() => {
    return recentPaths
      .filter((p) => p !== location.pathname && !favoriteSet.has(p))
      .map((p) => NAV_ITEMS.find((i) => i.path === p))
      .filter((i): i is NavItem => {
        if (!i) return false;
        if (i.superAdminOnly) return superAdmin;
        if (i.adminOnly)      return admin;
        return true;
      })
      .slice(0, 4);
  }, [recentPaths, location.pathname, favoriteSet, admin, superAdmin]);

  return (
    <aside ref={asideRef} style={{
      width: collapsed ? 60 : 224,
      background: 'var(--surface, var(--raised))',
      borderRight: '1px solid var(--border)',
      display: 'flex', flexDirection: 'column', flexShrink: 0,
      transition: 'width 0.2s ease', overflow: 'hidden',
      height: '100%',
      /* When used as a mobile drawer the parent sets position:fixed and height */
    }}>
      {/* Logo / header */}
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '0 14px', borderBottom: '1px solid var(--border)',
        minHeight: 56, flexShrink: 0,
        paddingTop: 'env(safe-area-inset-top, 0px)',
      }}>
        {collapsed
          ? (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-6)' }}>
              <span style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--link)' }}>H</span>
              <TradingModeBadge collapsed={true} />
            </div>
          )
          : (
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', minWidth: 0, flex: 1 }}>
              <span style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: 'var(--text-strong)', letterSpacing: -0.5, flexShrink: 0 }}>
                HOPE<span style={{ color: 'var(--link)' }}>FX</span>
              </span>
              <TradingModeBadge collapsed={false} />
            </div>
          )
        }
        {/* Toggle / close button — 44×44 touch target */}
        <button
          onClick={onToggle}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed}
          style={{
            background: 'transparent', border: 'none', color: 'var(--text-muted)',
            fontSize: 'var(--fs-title)', cursor: 'pointer',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            minWidth: 44, minHeight: 44, flexShrink: 0,
            borderRadius: 6,
          }}
        >
          <span aria-hidden>{collapsed ? '›' : '‹'}</span>
        </button>
      </div>

      {/* Search box — only when expanded */}
      {!collapsed && (
        <SearchBox value={search} onChange={setSearch} />
      )}

      {/* Nav */}
      <nav style={{
        flex: 1, padding: '6px 0',
        display: 'flex', flexDirection: 'column',
        overflowY: 'auto', overflowX: 'hidden',
      }}>
        {/* Hover-reveal behaviour for the pin button (can't be done inline). */}
        <style>{`
          .hopefx-pin { opacity: 0; transition: opacity 0.12s, color 0.12s; }
          .hopefx-navrow-wrap:hover .hopefx-pin { opacity: 0.7; }
          .hopefx-pin:focus-visible { opacity: 1; outline: 2px solid var(--focus); outline-offset: 1px; border-radius: var(--r-sm); }
          .hopefx-navrow:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }
          .hopefx-pin:hover { opacity: 1 !important; color: var(--warn) !important; }
          .hopefx-pin.pinned { opacity: 1; }
        `}</style>

        {/* ── Search results mode ── */}
        {filteredItems && !collapsed ? (
          filteredItems.length === 0 ? (
            <div style={{ padding: '16px 14px', fontSize: 'var(--fs-body)', color: 'var(--text-faint)', textAlign: 'center' }}>
              No results for "{search}"
            </div>
          ) : (
            <div>
              <div style={{
                fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
                letterSpacing: '0.08em', padding: '8px 14px 4px',
              }}>
                {filteredItems.length} result{filteredItems.length !== 1 ? 's' : ''}
              </div>
              {filteredItems.map((item) => (
                <NavItemRow
                  key={item.path}
                  item={item}
                  active={isActive(item)}
                  locked={isLocked(item)}
                  collapsed={false}
                  unreadCount={unreadCount}
                  isFavorite={favoriteSet.has(item.path)}
                  onToggleFavorite={toggleFavorite}
                  onNavigate={() => { setSearch(''); onNavigate?.(); }}
                />
              ))}
            </div>
          )
        ) : (
          /* ── Normal grouped nav ── */
          <>
            {/* Favorites — pinned items, expanded sidebar only */}
            {!collapsed && favoriteItems.length > 0 && (
              <div>
                <div style={{
                  fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
                  letterSpacing: '0.08em', padding: '8px 14px 4px',
                  display: 'flex', alignItems: 'center', gap: 'var(--space-5)',
                }}>
                  <Star size={11} strokeWidth={2} fill="currentColor" aria-hidden style={{ color: 'var(--warn)' }} /> Favorites
                </div>
                {favoriteItems.map((item) => (
                  <NavItemRow
                    key={`fav-${item.path}`}
                    item={item}
                    active={isActive(item)}
                    locked={isLocked(item)}
                    collapsed={false}
                    unreadCount={unreadCount}
                    isFavorite
                    onToggleFavorite={toggleFavorite}
                    onNavigate={onNavigate}
                  />
                ))}
              </div>
            )}

            {/* Recent — recently visited, expanded sidebar only */}
            {!collapsed && recentItems.length > 0 && (
              <div>
                <div style={{
                  fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
                  letterSpacing: '0.08em', padding: '8px 14px 4px',
                  display: 'flex', alignItems: 'center', gap: 'var(--space-5)',
                }}>
                  <History size={11} strokeWidth={2} aria-hidden /> Recent
                </div>
                {recentItems.map((item) => (
                  <NavItemRow
                    key={`recent-${item.path}`}
                    item={item}
                    active={isActive(item)}
                    locked={isLocked(item)}
                    collapsed={false}
                    unreadCount={unreadCount}
                    isFavorite={favoriteSet.has(item.path)}
                    onToggleFavorite={toggleFavorite}
                    onNavigate={onNavigate}
                  />
                ))}
              </div>
            )}

            {visibleGroups.map((group) => {
              const items = sidebarItems.filter((item) => {
                if (item.group !== group.id)  return false;
                if (item.superAdminOnly)      return superAdmin;
                if (item.adminOnly)           return admin;
                return true;
              });

              if (items.length === 0) return null;

              const groupCollapsed = !collapsed && collapsedGroups.includes(group.id);

              return (
                <div key={group.id}>
                  <GroupLabel
                    label={group.label}
                    collapsed={collapsed}
                    groupCollapsed={groupCollapsed}
                    onToggle={() => toggleGroup(group.id)}
                    controls={`nav-group-${group.id}`}
                  />
                  {/* Always rendered, so the header's aria-controls names an
                      element that exists while the group is closed. */}
                  <div id={`nav-group-${group.id}`} hidden={groupCollapsed}>
                  {!groupCollapsed && items.map((item) => (
                    <NavItemRow
                      key={item.path}
                      item={item}
                      active={isActive(item)}
                      locked={isLocked(item)}
                      collapsed={collapsed}
                      unreadCount={unreadCount}
                      isFavorite={favoriteSet.has(item.path)}
                      onToggleFavorite={toggleFavorite}
                      onNavigate={onNavigate}
                    />
                  ))}
                  </div>
                </div>
              );
            })}
          </>
        )}
      </nav>

      {/* Footer */}
      <div style={{
        borderTop: '1px solid var(--border)',
        padding: collapsed ? '10px 0' : '12px 14px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: collapsed ? 'center' : 'stretch',
        gap: 'var(--space-8)',
        flexShrink: 0,
      }}>
        {collapsed ? (
          /* ── Collapsed: icon-only footer ─────────────────────────────── */
          <>
            <div style={{ display: 'flex', justifyContent: 'center', padding: '2px 0' }}>
              <WsDot />
            </div>
            {isAuth ? (
              <button
                onClick={handleSignOut}
                title="Sign out"
                aria-label="Sign out"
                style={{
                  background: 'transparent', border: 'none', cursor: 'pointer',
                  color: 'var(--text-faint)', lineHeight: 1,
                  padding: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  borderRadius: 6,
                }}
              >
                <Power size={16} strokeWidth={1.75} aria-hidden />
              </button>
            ) : (
              <button
                onClick={() => navigate('/login')}
                title="Sign in"
                aria-label="Sign in"
                style={{
                  background: 'transparent', border: 'none', cursor: 'pointer',
                  color: 'var(--link)', lineHeight: 1,
                  padding: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  borderRadius: 6,
                }}
              >
                <LogIn size={16} strokeWidth={1.75} aria-hidden />
              </button>
            )}
          </>
        ) : (
          /* ── Expanded: full footer ───────────────────────────────────── */
          <>
            {isAuth && user ? (
              <>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)' }}>
                  <WsDot />
                  <span style={{
                    fontSize: 'var(--fs-body)', color: 'var(--text-dim)',
                    overflow: 'hidden', textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap', flex: 1,
                  }}>
                    {user.username}
                  </span>
                  <PlanBadge plan={plan} role={user.role} />
                </div>
                <button
                  onClick={handleSignOut}
                  style={{
                    background: 'transparent', border: '1px solid var(--border-strong)',
                    borderRadius: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-body)',
                    cursor: 'pointer', padding: '4px 8px', textAlign: 'left',
                  }}
                >
                  Sign out
                </button>
              </>
            ) : (
              <button
                onClick={() => navigate('/login')}
                style={{
                  background: 'var(--accent-soft)', border: 'none', borderRadius: 6,
                  color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer',
                  padding: '6px 10px', fontWeight: 600,
                  display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 'var(--space-6)',
                }}
              >
                Sign in
                <LogIn size={13} strokeWidth={2} aria-hidden />
              </button>
            )}
            <div style={{ paddingBottom: 4 }}>
              <BuildStamp />
            </div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', gap: 'var(--space-10)', alignItems: 'center' }}>
                <NavLink to="/" onClick={onNavigate} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)' }}>
                  <ArrowLeft size={12} strokeWidth={2} aria-hidden />
                  Landing
                </NavLink>
                <NavLink to="/docs" onClick={onNavigate} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', textDecoration: 'none' }} title="Documentation">
                  Docs
                </NavLink>
                <NavLink to="/system-status" onClick={onNavigate} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', textDecoration: 'none' }} title="System status">
                  Status
                </NavLink>
              </div>
              <ThemeToggle />
            </div>
          </>
        )}
      </div>
    </aside>
  );
};

export default Sidebar;
