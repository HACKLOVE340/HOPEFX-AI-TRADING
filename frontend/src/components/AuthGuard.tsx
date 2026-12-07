/**
 * AuthGuard — redirects unauthenticated users to /login.
 * Preserves the attempted URL so login can redirect back.
 *
 * Session-restore flow (page refresh)
 * ------------------------------------
 * The access token is intentionally NOT persisted to localStorage.
 * After a page refresh isAuthenticated=true but token=null.
 * We call /api/auth/me immediately — the 401 response interceptor in
 * useApi.ts will transparently call /auth/refresh with the httpOnly
 * refresh-token cookie, obtain a new access token, update Zustand, and
 * retry the /me request.  AuthGuard stays in the spinner ("syncing") until
 * the /me round-trip (including any silent refresh) completes.
 *
 * This prevents the page-refresh-kicks-to-/login bug without persisting
 * the access token to localStorage.
 */

import React, { useEffect, useRef, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useStore, selectIsAuth } from '../store';
import { hasRole } from '../lib/subscription';
import { authApi } from '../hooks/useApi';
import { Lock } from 'lucide-react';

interface AuthGuardProps {
  children: React.ReactNode;
  requiredRole?: import('../store').UserRole;
}



function isTokenExpired(token: string | null): boolean {
  if (!token) return false; // null token = not restored yet, not expired
  try {
    const claims = token.split('.')[1];
    // A token without a payload segment is malformed — treat it as expired
    // rather than asserting the segment exists.
    if (!claims) return true;
    const payload = JSON.parse(atob(claims.replace(/-/g, '+').replace(/_/g, '/')));
    return typeof payload.exp === 'number' && payload.exp * 1000 < Date.now();
  } catch {
    return true;
  }
}

export const AuthGuard: React.FC<AuthGuardProps> = ({ children, requiredRole }) => {
  const isAuth    = useStore(selectIsAuth);
  const token     = useStore((s) => s.token);
  const user      = useStore((s) => s.user);
  const setAuth   = useStore((s) => s.setAuth);
  const clearAuth = useStore((s) => s.clearAuth);
  const location  = useLocation();

  // syncing=true for any authenticated session until the server confirms the
  // user profile.  Covers both first-load (token already in memory) and
  // page-refresh (token=null, silent refresh running in interceptor).
  //
  // synced tracks the token value that was last verified so re-login within
  // the same session (new token) always triggers a fresh /me fetch.
  const syncedToken = useRef<string | null | undefined>(undefined);

  // A returning session is detected by a persisted user in the store even
  // when isAuth=false (isAuthenticated is reset to false on rehydration so
  // no component trusts it before the silent-refresh round-trip completes).
  // Start syncing if we have a persisted user OR if isAuth is already true
  // (covers the case where setAuth was called before this component mounts).
  // A cold deep link with NO persisted user (site storage cleared, a new
  // browser profile restored from cookies, a link opened in a fresh window)
  // still carries the httpOnly refresh cookie. Try it once before sending the
  // person to /login (audit O-01: such a link went straight to /login and
  // never called refresh, although the session was valid).
  const coldTried = useRef(false);
  const [syncing, setSyncing] = useState(true);

  useEffect(() => {
    // No session in the store. Ask the refresh cookie once; _silentRefresh
    // fetches the profile and calls setAuth itself when it succeeds, which
    // re-runs this effect with a session.
    if (!isAuth && user === null) {
      syncedToken.current = undefined;
      if (coldTried.current) {
        setSyncing(false);
        return;
      }
      coldTried.current = true;
      setSyncing(true);
      // Through a resolved promise so a synchronous throw is caught too.
      Promise.resolve()
        .then(() => authApi.restoreSessionEx())
        .catch(() => undefined)
        .finally(() => {
          const st = useStore.getState();
          if (!st.isAuthenticated && st.user === null) setSyncing(false);
        });
      return;
    }

    // Token is present but has expired → clear session immediately.
    // token=null is NOT expired — it means the access token hasn't been
    // restored from the refresh cookie yet (silent refresh in flight).
    if (token && isTokenExpired(token)) {
      clearAuth();
      setSyncing(false);
      return;
    }

    // Fetch fresh user profile whenever the token changes (covers login,
    // silent refresh, and re-login within the same session).
    // undefined means "never synced"; null means "token not yet restored".
    if (syncedToken.current !== token) {
      syncedToken.current = token;
      setSyncing(true);
      // Cold load / refresh: the in-memory token was cleared but a session is
      // persisted. The httpOnly access-token cookie makes /me succeed WITHOUT
      // triggering the 401→silent-refresh path, so the in-memory token (and
      // isAuthenticated) would never be restored and the user would be bounced
      // to /login. Restore the session from the refresh cookie first so the
      // token + isAuthenticated are re-established before we decide.
      const ensureSession: Promise<{ ok: boolean; definite: boolean }> = token
        ? Promise.resolve({ ok: true, definite: false })
        : authApi.restoreSessionEx().then((o) =>
            o.token ? { ok: true, definite: false } : { ok: false, definite: o.definite },
          );

      ensureSession
        .then(({ ok, definite }) => {
          if (!ok) {
            // No session could be restored. Only a DEFINITIVE rejection (the
            // refresh token itself was refused) ends the session; a transient
            // failure (network / timeout / rate-limit) leaves the persisted
            // user intact so the next load self-heals instead of forcing a
            // re-login on a user whose session was fine.
            if (definite) clearAuth();
            return;
          }
          return authApi.me()
            .then((res) => {
              const fresh = res.data;
              // Grab the token after restoreSession / the interceptor set it.
              const currentToken = useStore.getState().token;
              if (fresh && currentToken) {
                const changed =
                  fresh.role  !== user?.role  ||
                  fresh.email !== user?.email ||
                  fresh.plan  !== user?.plan;
                if (changed) setAuth(currentToken, fresh);
              }
            })
            .catch((meErr: unknown) => {
              // Only force logout if the token was EXPLICITLY rejected (401).
              // A transient /me failure (network blip, timeout, 5xx) must NOT
              // log the user out right after a successful login — we still hold
              // a valid token, and the response interceptor handles genuine 401s
              // (with a silent refresh). Logging out on any error caused an
              // "logged in then immediately kicked out" bug when the machine was
              // busy (feeds/WS churn) and /me timed out.
              const status = (meErr as { response?: { status?: number } })?.response?.status;
              if (status === 401) clearAuth();
            });
        })
        .catch(() => {
          // ensureSession (silent refresh on a cold load) failed transiently —
          // keep the persisted session; the interceptor retries on the next
          // request and the next load self-heals.
        })
        .finally(() => setSyncing(false));
    }
  }, [isAuth, token, user, setAuth, clearAuth]);

  // While restoring session or fetching fresh profile, show a neutral spinner.
  if (syncing) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center',
        justifyContent: 'center', background: 'var(--surface)',
      }}>
        <div style={{
          width: 32, height: 32, borderRadius: '50%',
          border: '3px solid var(--border)', borderTopColor: 'var(--link)',
          animation: 'spin 0.7s linear infinite',
        }} />
        <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    );
  }

  // Not authenticated after all restoration attempts → send to login.
  if (!isAuth) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requiredRole && user) {
    // F10-02: `hasRole` and `ROLE_RANK` live in lib/subscription. This file
    // carried its own byte-identical copy of the rank table plus an inline
    // re-implementation of the comparison — a second role mechanism alongside
    // AdminGuard/SuperAdminGuard, with different denial copy. They agree today;
    // S13-01's record in this codebase is that duplicated pairs do not stay
    // agreeing.
    if (!hasRole(user.role, requiredRole)) {
      return (
        <div
          role="alert"
          style={{
            minHeight: '100vh', display: 'flex', flexDirection: 'column',
            alignItems: 'center', justifyContent: 'center',
            background: 'var(--surface)', color: 'var(--text-strong)',
            fontFamily: 'Inter, system-ui, sans-serif', gap: 'var(--space-12)',
          }}
        >
          <Lock size={40} strokeWidth={1.5} aria-hidden />
          <h2 style={{ margin: 0, fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)' }}>
            Access Denied
          </h2>
          <p style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', textAlign: 'center', maxWidth: 360 }}>
            This page requires the{' '}
            <span style={{ color: 'var(--link)', fontWeight: 600 }}>{requiredRole}</span>{' '}
            role. Your current role (<span style={{ color: 'var(--text-dim)', fontWeight: 600 }}>{user.role}</span>)
            does not have sufficient permissions.
          </p>
        </div>
      );
    }
  }

  return <>{children}</>;
};

export default AuthGuard;
