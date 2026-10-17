/**
 * Login.tsx
 *
 * Supports email or username login, optional TOTP, show/hide password,
 * loading skeleton, granular error messages, and role-based post-login routing.
 *
 * Role landing pages:
 *   superadmin → /superadmin
 *   admin      → /audit
 *   trader     → /dashboard
 *   user       → /dashboard
 */

import React, { useState, useEffect , useMemo } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useStore } from '../store';
import { authApi, prefetchCsrfToken } from '../hooks/useApi';
import type { UserRole } from '../store';
import { Eye, EyeOff, Activity, AlertCircle, Loader2, ShieldCheck } from 'lucide-react';
import { extractApiError, isSafeRedirectPath } from '../lib/utils';
import AppBackground from '../components/AppBackground';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { sessionBoardConfig, useSessionAnswer } from '../hub/spatial/sessionBoard';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';

// ── Error normaliser ──────────────────────────────────────────────────────────

function humaniseError(raw: string | undefined): string {
  if (!raw) return 'Invalid credentials. Please try again.';
  const l = raw.toLowerCase();
  if (l.includes('invalid credentials') || l.includes('incorrect') || l.includes('wrong password'))
    return 'Invalid credentials. Please check your email/username and password.';
  if (l.includes('not found') || l.includes('no user'))
    return 'No account found with that email or username.';
  if (l.includes('disabled') || l.includes('suspended') || l.includes('banned'))
    return 'Your account has been suspended. Contact support@hopefx.io.';
  if (l.includes('email') && l.includes('verif'))
    return 'Please verify your email address before logging in.';
  if (l.includes('too many') || l.includes('rate limit') || l.includes('locked'))
    return 'Too many login attempts. Please wait a minute and try again.';
  if (l.includes('2fa') || l.includes('two-factor') || l.includes('otp') || l.includes('totp'))
    return 'Two-factor authentication code is invalid or expired. Check your authenticator app.';
  if (l.includes('service unavailable') || l.includes('503'))
    return 'Authentication service is temporarily unavailable. Try again shortly.';
  return raw.length > 120 ? 'Login failed. Please check your credentials and try again.' : raw;
}

// ── Skeleton ──────────────────────────────────────────────────────────────────

function SkeletonField() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
      <div style={shimBar(60, 10, 8)} />
      <div style={shimBar('100%', 42)} />
    </div>
  );
}

function shimBar(w: number | string, h: number, mb = 0): React.CSSProperties {
  return {
    width: w, height: h, marginBottom: mb, borderRadius: 6,
    background: 'linear-gradient(90deg,var(--raised) 25%,var(--surface-hover) 50%,var(--raised) 75%)',
    backgroundSize: '200% 100%',
    animation: 'shimmer 1.4s infinite',
  };
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function looksLikeEmail(val: string): boolean {
  return val.includes('@');
}

// ── Component ─────────────────────────────────────────────────────────────────

const Login: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const setAuth  = useStore((s) => s.setAuth);

  const [identifier,  setIdentifier]  = useState('');
  const [password,    setPassword]    = useState('');
  const [totpCode,    setTotpCode]    = useState('');
  const [showTotp,    setShowTotp]    = useState(false);
  const [showPass,    setShowPass]    = useState(false);
  const [error,       setError]       = useState('');
  const [loading,     setLoading]     = useState(false);
  const [focusField,  setFocusField]  = useState<string | null>(null);

  // Honour ?next= param set by the 401 interceptor in useApi.ts
  const params        = new URLSearchParams(location.search);
  const nextParam     = params.get('next');
  const requestedFrom = nextParam
    || (location.state as { from?: { pathname: string } })?.from?.pathname;

  useEffect(() => {
    // The `shimmer` keyframes used to be injected into <head> here at runtime.
    // index.css already defines them globally (audit #68) — as it does `spin` —
    // so this was a third copy of a rule that was always present.
    document.title = 'Sign In — HOPEFX';
    return () => { document.title = 'HOPEFX'; };
  }, []);

  function resolveDestination(role: UserRole): string {
    if (requestedFrom && requestedFrom !== '/login' && isSafeRedirectPath(requestedFrom)) {
      const isSuperAdminRoute = requestedFrom.startsWith('/superadmin');
      const isAdminRoute      = ['/audit', '/security', '/auto-heal', '/whitelabel'].some(
        (p) => requestedFrom.startsWith(p),
      );
      const canAccess =
        (isSuperAdminRoute && role === 'superadmin') ||
        (isAdminRoute      && (role === 'admin' || role === 'superadmin')) ||
        (!isSuperAdminRoute && !isAdminRoute);
      if (canAccess) return requestedFrom;
    }
    if (role === 'superadmin') return '/superadmin';
    if (role === 'admin')      return '/audit';
    return '/dashboard';
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const id = identifier.trim();
    if (!id)       { setError('Email or username is required.'); return; }
    if (!password) { setError('Password is required.'); return; }
    setError('');
    setLoading(true);

    try {
      const payload = looksLikeEmail(id)
        ? { email: id.toLowerCase(), password, totp_code: totpCode || undefined }
        : { username: id, password, totp_code: totpCode || undefined };

      const res = await authApi.login(payload);

      // Tokens are in httpOnly cookies set by the server — but cookies are
      // unavailable in cookie-blocked embeds (cross-site iframe on WebKit),
      // so keep the access AND refresh tokens in Zustand memory as well and
      // let the refresh call fall back to sending it in the request body.
      if (!res.data?.access_token) {
        throw new Error('Login response did not include an access token.');
      }
      setAuth(res.data.access_token, res.data.user, res.data.refresh_token ?? null);
      // Fire CSRF prefetch without awaiting — it runs in the background so
      // navigation is instant. The interceptor will retry on the first POST
      // if the token isn't ready yet.
      void prefetchCsrfToken();
      navigate(resolveDestination(res.data.user.role as UserRole), { replace: true });
    } catch (err: unknown) {
      const detail = extractApiError(err, '');
      setLoading(false);

      // Reveal TOTP field when server signals 2FA is required.
      if (detail && (detail.toLowerCase().includes('2fa') || detail.toLowerCase().includes('totp'))) {
        setShowTotp(true);
      }

      setError(humaniseError(detail || undefined));
    }
  };

  const inputStyle = (field: string): React.CSSProperties => ({
    ...s.input,
    border: `1px solid ${
      error && !loading
        ? (focusField === field ? 'var(--loss)' : '#7f1d1d')
        : (focusField === field ? 'var(--link)' : 'var(--border-strong)')
    }`,
    boxShadow: focusField === field
      ? (error && !loading ? '0 0 0 3px rgb(var(--loss-rgb) / 0.15)' : '0 0 0 3px rgb(var(--info-rgb) / 0.15)')
      : 'none',
  });

  // A sign-in screen makes one honest read: the session answer. A stranger gets 401, stated as a
  // refusal; a visitor who is already signed in gets the account. No figure is invented.
  const session = useSessionAnswer();
  const board = useMemo<AutoBoardConfig>(
    () => sessionBoardConfig({ title: 'Session board', path: '/login', session, note: 'the sign-in form posts to /api/auth/login when you submit' }),
    [session],
  );

  return (
    <div style={s.page}>
      <AppBackground variant="auth" />
      <div style={s.card}>
        {/* Logo */}
        <Link className="figure-door-link" to="/" style={s.logoLink}>
          <div style={s.logoIcon}><Activity size={14} color='var(--link)' /></div>
          <span style={s.logo}>HOPE<span style={{ color: 'var(--link)' }}>FX</span></span>
        </Link>
        <p style={s.tagline}>AI-Powered Trading Platform</p>

        {loading && !error ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginTop: 8 }}>
            <SkeletonField />
            <SkeletonField />
            <div style={shimBar('100%', 46)} />
          </div>
        ) : (
          <form onSubmit={handleSubmit} style={s.form} noValidate>

            {/* Email or Username */}
            <div style={s.field}>
              <label style={s.label} htmlFor="identifier" id="identifier-label">Email or Username</label>
              <input
                id="identifier" aria-labelledby="identifier-label"
                type="text"
                value={identifier}
                onChange={(e) => { setIdentifier(e.target.value); setError(''); setShowTotp(false); }}
                onFocus={() => setFocusField('identifier')}
                onBlur={() => setFocusField(null)}
                style={inputStyle('identifier')}
                placeholder="trader@hopefx.io or username"
                autoComplete="username"
                autoFocus
                disabled={loading}
                inputMode={looksLikeEmail(identifier) ? 'email' : 'text'}
              />
            </div>

            {/* Password */}
            <div style={s.field}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                <label style={s.label} htmlFor="password" id="password-label">Password</label>
                <Link className="figure-door-link" to="/forgot-password" style={s.forgotLink}>Forgot password?</Link>
              </div>
              <div style={{ position: 'relative' }}>
                <input
                  id="password" aria-labelledby="password-label"
                  type={showPass ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => { setPassword(e.target.value); setError(''); }}
                  onFocus={() => setFocusField('password')}
                  onBlur={() => setFocusField(null)}
                  style={{ ...inputStyle('password'), paddingRight: 44 }}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  disabled={loading}
                />
                <button
                  type="button"
                  onClick={() => setShowPass(v => !v)}
                  style={s.eyeBtn}
                  aria-label={showPass ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  {showPass
                    ? <EyeOff size={16} color="var(--text-muted)" />
                    : <Eye    size={16} color="var(--text-muted)" />}
                </button>
              </div>
            </div>

            {/* TOTP — revealed when server signals 2FA is required */}
            {showTotp && (
              <div style={s.field}>
                <label style={s.label} htmlFor="totp" id="totp-label">
                  <ShieldCheck size={11} style={{ marginRight: 4, verticalAlign: 'middle' }} />
                  Authenticator Code
                </label>
                <input
                  id="totp" aria-labelledby="totp-label"
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6,8}"
                  maxLength={8}
                  value={totpCode}
                  onChange={(e) => { setTotpCode(e.target.value.replace(/\D/g, '')); setError(''); }}
                  onFocus={() => setFocusField('totp')}
                  onBlur={() => setFocusField(null)}
                  style={{ ...inputStyle('totp'), letterSpacing: 4, fontFamily: 'monospace', fontSize: 'var(--fs-title)'}}
                  placeholder="000000"
                  autoComplete="one-time-code"
                  // autoFocus is deliberate here: this field is revealed only
                  // after the server asks for 2FA, so focus follows the step the
                  // user was just moved to rather than stealing it on page load.
                  // (The `eslint-disable` that stood here named
                  // jsx-a11y/no-autofocus, a rule this config never enabled —
                  // eslint reported it as an unused directive on every run.)
                  autoFocus
                  disabled={loading}
                />
                <p style={s.totpHint}>Enter the 6-digit code from your authenticator app.</p>
              </div>
            )}

            {/* Error */}
            {error && (
              <div style={s.error} role="alert" aria-live="assertive">
                <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              style={{ ...s.btn, opacity: loading ? 0.7 : 1 }}
              disabled={loading}
            >
              {loading
                ? <><Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} /> Signing in…</>
                : 'Sign In'}
            </button>
          </form>
        )}

        <div style={s.footer}>
          <Link className="figure-door-link" to="/register" style={s.link}>Create account</Link>
          <span style={{ color: 'var(--text-faint)' }}>·</span>
          <Link className="figure-door-link" to="/forgot-password" style={s.link}>Forgot password</Link>
          <span style={{ color: 'var(--text-faint)' }}>·</span>
          <Link className="figure-door-link" to="/system-status" style={s.link}>System Status</Link>
          <span style={{ color: 'var(--text-faint)' }}>·</span>
          <a href="mailto:support@hopefx.io" style={s.link}>Support</a>
        </div>
      </div>

      <div style={{ width: '100%', maxWidth: 760, position: 'relative', zIndex: 1 }}>
        <PayloadWorkspace config={board} testId="login-workspace" height={190} />
      </div>
    </div>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page: {
    position: 'relative',
    minHeight: '100vh',
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    background: 'var(--bg)',   /* F-116: was #070b14 — a fixed dark ground under the theme's
                                    ink, so in the light theme the sign-in card measured 1.07:1 */
    /* Enough padding so card never touches screen edges on any phone */
    padding: 'clamp(12px, 4vw, 24px)',
  },
  card: {
    position: 'relative',
    zIndex: 1,
    background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
    backdropFilter: 'blur(14px)',
    WebkitBackdropFilter: 'blur(14px)',
    border: '1px solid rgb(var(--info-rgb) / 0.18)',
    borderRadius: 16,
    /* Responsive padding: 20px on narrow phones, 36px on wider screens */
    padding: 'clamp(20px, 6vw, 40px) clamp(16px, 5vw, 36px)',
    width: '100%',
    maxWidth: 420,
    boxShadow: '0 24px 70px rgba(0,0,0,0.55), 0 0 0 1px rgba(255,255,255,0.02) inset',
  },
  logoLink: {
    display: 'flex', alignItems: 'center', gap: 8,
    justifyContent: 'center', textDecoration: 'none', marginBottom: 4,
  },
  logoIcon: {
    width: 28, height: 28, borderRadius: 8,
    background: 'color-mix(in srgb, var(--info) 15%, var(--surface))',
    border: '1px solid rgb(var(--info-rgb) / 0.3)',
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    flexShrink: 0,
  },
  logo:    { fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--text-strong)', letterSpacing: -0.5 },
  tagline: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', margin: '4px 0 24px' },
  form:    { display: 'flex', flexDirection: 'column', gap: 16 },
  field:   { display: 'flex', flexDirection: 'column' },
  label: {
    fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-dim)',
    textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: 6,
  },
  input: {
    background: 'var(--surface)',
    border: '1px solid var(--border-strong)',
    borderRadius: 8,
    padding: '12px 14px',
    /* 16px prevents iOS Safari from zooming on focus */
    fontSize: 'var(--fs-value)',
    color: 'var(--text-strong)',
    outline: 'none',
    transition: 'border-color 0.15s, box-shadow 0.15s',
    width: '100%',
    boxSizing: 'border-box',
    /* Smooth momentum scrolling on iOS */
    WebkitAppearance: 'none',
  },
  eyeBtn: {
    position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)',
    background: 'none', border: 'none', cursor: 'pointer',
    /* 44×44 touch target */
    minWidth: 44, minHeight: 44,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    touchAction: 'manipulation',
  },
  forgotLink: { fontSize: 'var(--fs-body)', color: 'var(--link)', textDecoration: 'none', fontWeight: 500, minHeight: 44, display: 'inline-flex', alignItems: 'center' },
  totpHint:   { fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 6 },
  error: {
    display: 'flex', alignItems: 'flex-start', gap: 8,
    background: 'rgb(var(--loss-rgb) / 0.08)',
    border: '1px solid rgb(var(--loss-rgb) / 0.25)',
    borderRadius: 8, padding: '10px 14px',
    fontSize: 'var(--fs-body)', color: 'var(--loss)', lineHeight: 1.5,
  },
  btn: {
    background: 'linear-gradient(135deg, var(--info) 0%, var(--info) 100%)',
    color: 'var(--text)', border: 'none', borderRadius: 8,
    padding: '14px', fontSize: 'var(--fs-value)', fontWeight: 700,
    cursor: 'pointer', marginTop: 4,
    /* 48px min height for comfortable touch */
    minHeight: 48,
    transition: 'opacity 0.15s, transform 0.15s',
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
    touchAction: 'manipulation',
    width: '100%',
  },
  footer: {
    display: 'flex', flexWrap: 'wrap', justifyContent: 'center',
    gap: '8px 12px', marginTop: 24, fontSize: 'var(--fs-body)',
  },
  link: { color: 'var(--text-muted)', textDecoration: 'none', minHeight: 44, display: 'inline-flex', alignItems: 'center' },
};

export default Login;
