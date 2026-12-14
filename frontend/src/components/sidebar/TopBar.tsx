/**
 * TopBar — persistent desktop-only top bar.
 *
 * Volume 01 (owner, 2026-11-23): "add a top bar with trading mode,
 * notifications (bell + unread count), user menu and command search."
 * Before this there was no desktop top bar at all, only the mobile
 * hamburger bar in App.tsx — V1-DQS: "no top bar on desktop".
 *
 * Deliberately thin: it reuses existing pieces rather than inventing new
 * ones — TradingModeBadge (V1-12) for the mode, openCommandPalette() (the
 * existing Cmd+K palette) for search, and the same notifications/unread
 * polling Sidebar.tsx already does.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Bell, Search, User as UserIcon, ChevronDown } from 'lucide-react';

import { TradingModeBadge } from './Sidebar';
import { ThemeToggle } from '../ThemeToggle';
import { openCommandPalette } from '../CommandPalette';
import { authApi, notificationsApi } from '../../hooks/useApi';
import { useStore, selectIsAuth, selectUser, selectPlan } from '../../store';
import { APP_Z_INDEX } from '../../lib/layers';
import { StatusStrip } from '../system/StatusStrip';

const TopBar: React.FC = () => {
  const navigate = useNavigate();
  const isAuth   = useStore(selectIsAuth);
  const user     = useStore(selectUser);
  const plan     = useStore(selectPlan);
  const clearAuth = useStore((s) => s.clearAuth);
  const [unreadCount, setUnreadCount] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!isAuth) return;
    const fetchUnread = () =>
      notificationsApi.list({ page: 1, limit: 1, unread_only: true })
        .then((r: { data?: unknown }) => {
          const d = r.data as { total?: number } | unknown[] | undefined;
          const n = Array.isArray(d) ? d.length : ((d as { total?: number } | undefined)?.total ?? 0);
          setUnreadCount(typeof n === 'number' ? n : 0);
        })
        .catch(() => {/* non-fatal */});
    fetchUnread();
    const id = setInterval(fetchUnread, 60_000);
    return () => clearInterval(id);
  }, [isAuth]);

  // Close the user menu on outside click or Escape, like every other menu in
  // this app (CommandPalette, the group toggles) — see hopefx-dead-controls.
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenuOpen(false); };
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onClick);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onClick);
    };
  }, [menuOpen]);

  const handleSignOut = async () => {
    try { await authApi.logout(); } catch { /* ignore network errors on logout */ }
    clearAuth();
    setMenuOpen(false);
    navigate('/login', { replace: true });
  };

  if (!isAuth) return null;

  const unreadLabel = unreadCount > 0
    ? `Notifications, ${unreadCount > 99 ? '99+' : unreadCount} unread`
    : 'Notifications';

  return (
    <>
    <div
      className="top-bar"
      style={{
        display: 'flex', alignItems: 'center', justifyContent: 'flex-end',
        gap: 'var(--space-12)', padding: '0 var(--space-16)',
        height: 'var(--topbar-h, 48px)', flexShrink: 0,
        borderBottom: '1px solid var(--border)',
        background: 'var(--surface)',
        position: 'sticky', top: 0, zIndex: APP_Z_INDEX.chrome,
      }}
    >
      <TradingModeBadge collapsed={false} />

      <button
        type="button"
        onClick={openCommandPalette}
        aria-label="Search (Ctrl or Cmd + K)"
        title="Search (Cmd+K)"
        style={{
          display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
          background: 'transparent', border: '1px solid var(--border-strong)',
          borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer',
          padding: '6px 10px', fontSize: 'var(--fs-body)',
        }}
      >
        <Search size={14} aria-hidden /> Search
      </button>

      <Link
        to="/notifications"
        aria-label={unreadLabel}
        title={unreadLabel}
        style={{
          position: 'relative', display: 'flex', alignItems: 'center',
          justifyContent: 'center', width: 32, height: 32,
          borderRadius: 8, color: 'var(--text-muted)', textDecoration: 'none',
        }}
      >
        <Bell size={16} aria-hidden />
        {unreadCount > 0 && (
          <span
            aria-hidden
            style={{
              position: 'absolute', top: 2, right: 2, minWidth: 14, height: 14,
              padding: '0 3px', borderRadius: 7, background: 'var(--loss)',
              color: 'var(--on-danger)', fontSize: 'var(--fs-tiny)', fontWeight: 700, lineHeight: '14px',
              textAlign: 'center',
            }}
          >
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </Link>

      <ThemeToggle />

      <div ref={menuRef} style={{ position: 'relative' }}>
        <button
          type="button"
          onClick={() => setMenuOpen((o) => !o)}
          aria-label="User menu"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          style={{
            display: 'flex', alignItems: 'center', gap: 'var(--space-4)',
            background: 'transparent', border: '1px solid var(--border-strong)',
            borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer',
            padding: '4px 8px',
          }}
        >
          <UserIcon size={14} aria-hidden />
          <span style={{ fontSize: 'var(--fs-body)', maxWidth: 100, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {user?.username ?? 'Account'}
          </span>
          <ChevronDown size={12} aria-hidden />
        </button>

        {menuOpen && (
          <div
            role="menu"
            aria-label="User menu"
            style={{
              position: 'absolute', right: 0, top: '100%', marginTop: 6,
              minWidth: 180, background: 'var(--surface)', border: '1px solid var(--border-strong)',
              borderRadius: 10, boxShadow: '0 8px 24px rgba(0,0,0,0.35)',
              zIndex: APP_Z_INDEX.chrome + 1, padding: 'var(--space-4)',
            }}
          >
            <Link role="menuitem" to="/profile" onClick={() => setMenuOpen(false)} style={menuItemStyle}>Profile</Link>
            <Link role="menuitem" to="/settings" onClick={() => setMenuOpen(false)} style={menuItemStyle}>Settings</Link>
            <Link role="menuitem" to="/upgrade" onClick={() => setMenuOpen(false)} style={menuItemStyle}>Plan{plan ? ` (${plan})` : ''}</Link>
            <button role="menuitem" onClick={handleSignOut} style={{ ...menuItemStyle, width: '100%', textAlign: 'left', background: 'transparent', border: 'none', cursor: 'pointer' }}>Sign out</button>
          </div>
        )}
      </div>
    </div>
    {/* Global status strip (INSTITUTIONAL_PAGE_STANDARD §C, batch 0):
        mode, engine, kill switch, feed age, model age, connection, each
        from its own route or "Unavailable" with the reason. */}
    <StatusStrip />
    </>
  );
};

const menuItemStyle: React.CSSProperties = {
  display: 'block', padding: '8px 10px', borderRadius: 6,
  color: 'var(--text-dim)', textDecoration: 'none', fontSize: 'var(--fs-body)',
};

export default TopBar;
