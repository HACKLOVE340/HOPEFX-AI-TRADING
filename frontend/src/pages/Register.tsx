/**
 * Register.tsx
 * Account creation with:
 * - Password strength indicator
 * - Show/hide password toggles
 * - Loading skeleton while submitting
 * - Granular validation error messages
 * - Plan pre-selection via ?plan= query param
 * - Referral code support via ?ref= query param
 */

import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { useStore } from '../store';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { sessionBoardConfig, useSessionAnswer } from '../hub/spatial/sessionBoard';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import { authApi, prefetchCsrfToken } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { Activity, AlertCircle, Check, CheckCircle2, Eye, EyeOff, Loader2 } from 'lucide-react';
import AppBackground from '../components/AppBackground';

// ── Plan badge ────────────────────────────────────────────────────────────────

/**
 * The badge names the plan the visitor arrived from; it does not quote a price
 * (audit #59).
 *
 * It used to read "Starter — $1,800/mo" from a hardcoded table — a third copy
 * of prices whose canonical source is api/billing.py::_PLANS, with nothing
 * keeping it in step. Registration is free and the real price is shown at
 * checkout, sourced from the catalogue and charged server-side, so quoting a
 * figure here could only ever be redundant or wrong.
 */
const PLAN_LABELS: Record<string, { label: string; color: string }> = {
  starter:      { label: 'Starter plan',      color: 'var(--gain)' },
  professional: { label: 'Professional plan', color: 'var(--link)' },
  // legacy alias kept for URL backward-compat (?plan=pro)
  pro:          { label: 'Professional plan', color: 'var(--link)' },
  enterprise:   { label: 'Enterprise plan',   color: 'var(--link)' },
  elite:        { label: 'Elite plan',        color: 'var(--accent)' },
};

// ── Password strength ─────────────────────────────────────────────────────────

interface StrengthResult {
  score: number;   // 0–4
  label: string;
  color: string;
}

/** The zero-score entry, named so the fallback is not itself an index access. */
const NO_STRENGTH: StrengthResult = { score: 0, label: '', color: 'var(--text-faint)' };

function measureStrength(pw: string): StrengthResult {
  if (!pw) return { score: 0, label: '', color: 'var(--text-faint)' };
  let score = 0;
  if (pw.length >= 8)  score++;
  if (pw.length >= 12) score++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
  if (/[0-9]/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  score = Math.min(score, 4);
  const map: StrengthResult[] = [
    NO_STRENGTH,
    { score: 1, label: 'Weak',      color: 'var(--loss)' },
    { score: 2, label: 'Fair',      color: 'var(--warn)' },
    { score: 3, label: 'Good',      color: 'var(--link)' },
    { score: 4, label: 'Strong',    color: 'var(--gain)' },
  ];
  // Clamp rather than index blind: an out-of-range score reports the
  // weakest rating, never `undefined` (audit #38).
  return map[Math.min(Math.max(score, 0), map.length - 1)] ?? NO_STRENGTH;
}

function PasswordStrengthBar({ password }: { password: string }) {
  const strength = useMemo(() => measureStrength(password), [password]);
  if (!password) return null;
  return (
    <div style={{ marginTop: 8 }}>
      <div style={{ display: 'flex', gap: 4, marginBottom: 4 }}>
        {[1, 2, 3, 4].map(i => (
          <div
            key={i}
            style={{
              flex: 1, height: 3, borderRadius: 2,
              background: i <= strength.score ? strength.color : 'var(--raised)',
              transition: 'background 0.2s',
            }}
          />
        ))}
      </div>
      {strength.label && (
        <span style={{ fontSize: 'var(--fs-label)', color: strength.color, fontWeight: 600 }}>
          {strength.label}
        </span>
      )}
    </div>
  );
}

// ── Skeleton ──────────────────────────────────────────────────────────────────

function shimBar(w: number | string, h: number, mb = 0): React.CSSProperties {
  return {
    width: w, height: h, marginBottom: mb, borderRadius: 6,
    background: 'linear-gradient(90deg,var(--raised) 25%,var(--surface-hover) 50%,var(--raised) 75%)',
    backgroundSize: '200% 100%',
    animation: 'shimmer 1.4s infinite',
  };
}

function SkeletonField() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
      <div style={shimBar(60, 10, 8)} />
      <div style={shimBar('100%', 42)} />
    </div>
  );
}

// ── Error normaliser ──────────────────────────────────────────────────────────

function humaniseError(raw: string | undefined): string {
  if (!raw) return 'Registration failed. Please try again.';
  const l = raw.toLowerCase();
  if (l.includes('already') && l.includes('email'))
    return 'An account with this email already exists. Try logging in.';
  if (l.includes('already') && l.includes('username'))
    return 'That username is already taken. Please choose another.';
  if (l.includes('invalid email'))
    return 'Please enter a valid email address.';
  if (l.includes('password') && l.includes('short'))
    return 'Password must be at least 8 characters.';
  if (l.includes('rate limit') || l.includes('too many'))
    return 'Too many registration attempts. Please wait a minute.';
  return raw.length > 120 ? 'Registration failed. Please check your details and try again.' : raw;
}

/** Affiliate code stashed by LandingPage when the visitor arrived via `/?ref=`. */
function readStoredRef(): string {
  try { return sessionStorage.getItem('hopefx_ref') ?? ''; } catch { return ''; }
}

// ── Component ─────────────────────────────────────────────────────────────────

const Register: React.FC = () => {
  const navigate       = useNavigate();
  const [params]       = useSearchParams();
  // No default. Arriving at /register with no ?plan= used to fall back to
  // 'starter', so the page read "Create your free account" with a green
  // "Starter — $1,800/mo" badge directly beneath it. Registration is free; the
  // badge is only meaningful when the visitor actually came from a plan link.
  const plan           = params.get('plan');
  // Accept the code from the URL, or from the landing page's sessionStorage
  // capture — links already shared in the wild point at `/?ref=CODE`, which lands
  // on LandingPage rather than here.
  const refCode        = params.get('ref') ?? readStoredRef();
  const setAuth        = useStore((s) => s.setAuth);

  const [email,     setEmail]     = useState('');
  const [username,  setUsername]  = useState('');
  const [password,  setPassword]  = useState('');
  const [confirm,   setConfirm]   = useState('');
  const [showPass,  setShowPass]  = useState(false);
  const [showConf,  setShowConf]  = useState(false);
  const [error,     setError]     = useState('');
  const [success,   setSuccess]   = useState('');
  const [loading,   setLoading]   = useState(false);
  const [focusField, setFocusField] = useState<string | null>(null);
  const [trialWarning, setTrialWarning] = useState('');

  const planInfo = plan ? PLAN_LABELS[plan] : undefined;

  useEffect(() => {
    // The `shimmer` keyframes used to be injected into <head> here at runtime.
    // index.css already defines them globally (audit #68) — as it does `spin` —
    // so this was a third copy of a rule that was always present.
    document.title = 'Create Account — HOPEFX';
    return () => { document.title = 'HOPEFX'; };
  }, []);

  const validate = (): string | null => {
    if (!email.trim())       return 'Email is required.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return 'Please enter a valid email address.';
    if (!username.trim())    return 'Username is required.';
    if (username.length < 3) return 'Username must be at least 3 characters.';
    if (username.length > 30) return 'Username must be 30 characters or fewer.';
    if (!/^[a-zA-Z0-9_-]+$/.test(username))
      return 'Username may only contain letters, numbers, underscores, and hyphens.';
    if (!password)           return 'Password is required.';
    if (password.length < 8) return 'Password must be at least 8 characters.';
    if (password !== confirm) return 'Passwords do not match.';
    return null;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const validationError = validate();
    if (validationError) { setError(validationError); return; }
    setError('');
    void _doRegister();
  };

  const handleButtonClick = () => {
    const err = validate();
    if (err) { setError(err); return; }
    setError('');
    void _doRegister();
  };

  const _doRegister = async () => {
    setLoading(true);
    try {
      await authApi.register({
        email:    email.trim().toLowerCase(),
        username: username.trim(),
        password,
      });

      // Auto-login immediately after registration so the session is established
      // before activateFreeTier, which now takes the account from the token.
      try {
        const loginRes = await authApi.login({ email: email.trim().toLowerCase(), password });
        const { access_token, user } = loginRes.data;

        // Tokens are in httpOnly cookies set by the server.
        // Store access token in Zustand memory — axios interceptor reads it from there.
        setAuth(access_token, user);

        // Activate the trial. setAuth() above put the token in the store, so the
        // server resolves the account itself.
        try {
          await authApi.activateFreeTier(refCode || undefined);
        } catch (tierErr: unknown) {
          // Non-fatal for navigation, but not invisible: without the trial the
          // user lands on a dashboard where every gated feature shows an upgrade
          // wall, and nothing explains why — they were never told a trial existed.
          console.warn('[Register] Free tier activation failed:', tierErr);
          setTrialWarning(
            "Your account was created, but we couldn't start your free trial. " +
            'Contact support and we will activate it.'
          );
        }

        // Warm CSRF cache before navigating so the first POST after registration
        // (e.g. 2FA setup, onboarding) never races against a cold CSRF fetch.
        await prefetchCsrfToken();
        navigate('/dashboard', { replace: true });
        return;
      } catch (loginErr: unknown) {
        console.warn('[Register] Auto-login after registration failed:', loginErr);
      }

      setSuccess('Account created! Redirecting to login…');
      setTimeout(() => navigate('/login'), 2000);
    } catch (err: unknown) {
      setError(humaniseError(extractApiError(err, 'Registration failed. Please try again.')));
    } finally {
      setLoading(false);
    }
  };

  const inputStyle = (field: string): React.CSSProperties => ({
    ...s.input,
    border:    `1px solid ${focusField === field ? 'var(--link)' : 'var(--border-strong)'}`,
    boxShadow: focusField === field ? '0 0 0 3px rgb(var(--info-rgb) / 0.15)' : 'none',
  });

  // Same read as the sign-in screen: who the platform thinks you are. A visitor creating an account
  // is nobody yet, and the board says so instead of drawing an empty account as a measured one.
  const session = useSessionAnswer();
  const board = useMemo<AutoBoardConfig>(
    () => sessionBoardConfig({ title: 'Session board', path: '/register', session, note: 'creating an account posts to /api/auth/register' }),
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
        <p style={s.tagline}>Create your free account</p>

        {/* Plan badge — only when the visitor arrived from a plan link. */}
        {planInfo && (
          <div style={{ ...s.planBadge, border: `1px solid ${planInfo.color}`, color: planInfo.color }}>
            {planInfo.label}
          </div>
        )}

        {success ? (
          <div style={s.successBox}>
            <CheckCircle2 size={18} style={{ flexShrink: 0 }} />
            <span>{success}</span>
          </div>
        ) : loading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 8 }}>
            <SkeletonField />
            <SkeletonField />
            <SkeletonField />
            <SkeletonField />
            <div style={shimBar('100%', 46)} />
          </div>
        ) : (
          <form onSubmit={handleSubmit} style={s.form} noValidate>
            {/* Email */}
            <div style={s.field}>
              <label style={s.label} htmlFor="email" id="email-label">Email</label>
              <input
                id="email" aria-labelledby="email-label" type="email" value={email}
                onChange={(e) => { setEmail(e.target.value); setError(''); }}
                onFocus={() => setFocusField('email')}
                onBlur={() => setFocusField(null)}
                style={inputStyle('email')}
                placeholder="trader@example.com"
                autoComplete="email" autoFocus
              />
            </div>

            {/* Username */}
            <div style={s.field}>
              <label style={s.label} htmlFor="username" id="username-label">Username</label>
              <input
                id="username" aria-labelledby="username-label" type="text" value={username}
                onChange={(e) => { setUsername(e.target.value); setError(''); }}
                onFocus={() => setFocusField('username')}
                onBlur={() => setFocusField(null)}
                style={inputStyle('username')}
                placeholder="goldtrader99"
                autoComplete="username"
              />
              {username && !/^[a-zA-Z0-9_-]+$/.test(username) && (
                <span style={s.fieldHint}>Only letters, numbers, _ and - allowed</span>
              )}
            </div>

            {/* Password */}
            <div style={s.field}>
              <label style={s.label} htmlFor="password" id="password-label">Password</label>
              <div style={{ position: 'relative' }}>
                <input
                  id="password" aria-labelledby="password-label"
                  type={showPass ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => { setPassword(e.target.value); setError(''); }}
                  onFocus={() => setFocusField('password')}
                  onBlur={() => setFocusField(null)}
                  style={{ ...inputStyle('password'), paddingRight: 44 }}
                  placeholder="Min. 8 characters"
                  autoComplete="new-password"
                />
                <button
                  type="button" onClick={() => setShowPass(v => !v)}
                  style={s.eyeBtn} aria-label={showPass ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  {showPass ? <EyeOff size={16} color="var(--text-muted)" /> : <Eye size={16} color="var(--text-muted)" />}
                </button>
              </div>
              <PasswordStrengthBar password={password} />
            </div>

            {/* Confirm password */}
            <div style={s.field}>
              <label style={s.label} htmlFor="confirm" id="confirm-label">Confirm Password</label>
              <div style={{ position: 'relative' }}>
                <input
                  id="confirm" aria-labelledby="confirm-label"
                  type={showConf ? 'text' : 'password'}
                  value={confirm}
                  onChange={(e) => { setConfirm(e.target.value); setError(''); }}
                  onFocus={() => setFocusField('confirm')}
                  onBlur={() => setFocusField(null)}
                  style={{
                    ...inputStyle('confirm'),
                    paddingRight: 44,
                    border: `1px solid ${
                      confirm && confirm !== password
                        ? 'rgb(var(--loss-rgb) / 0.5)'
                        : confirm && confirm === password
                          ? 'rgb(var(--gain-rgb) / 0.5)'
                          : focusField === 'confirm' ? 'var(--link)' : 'var(--border-strong)'
                    }`,
                  }}
                  placeholder="Repeat password"
                  autoComplete="new-password"
                />
                <button
                  type="button" onClick={() => setShowConf(v => !v)}
                  style={s.eyeBtn} aria-label={showConf ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  {showConf ? <EyeOff size={16} color="var(--text-muted)" /> : <Eye size={16} color="var(--text-muted)" />}
                </button>
              </div>
              {confirm && confirm === password && (
                <span style={{ ...s.fieldHint, color: 'var(--gain)', marginTop: 4 }}>
                  <Check size={12} aria-hidden style={{ verticalAlign: '-1px' }} /> Passwords match
                </span>
              )}
            </div>

            {/* Referral badge */}
            {refCode && (
              <div style={s.refBadge}>
                Referral code applied: <strong>{refCode}</strong>
              </div>
            )}

            {/* Error */}
            {error && (
              <div style={s.error} role="alert">
                <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                <span>{error}</span>
              </div>
            )}

            {/* The account exists but the trial did not start — say so rather
                than dropping the user on a dashboard of upgrade walls. */}
            {trialWarning && (
              <div
                role="status"
                style={{
                  display: 'flex', alignItems: 'flex-start', gap: 8,
                  background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 8,
                  padding: '10px 14px', color: 'var(--warn)', fontSize: 'var(--fs-body)', marginBottom: 16,
                }}
              >
                <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                <span>{trialWarning}</span>
              </div>
            )}

            <button
              type="button"
              onClick={handleButtonClick}
              style={{ ...s.btn, opacity: loading ? 0.7 : 1 }}
              disabled={loading}
            >
              {loading
                ? <><Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} /> Creating account…</>
                : 'Create Account'
              }
            </button>

            <p style={s.terms}>
              By registering you agree to our{' '}
              <Link className="figure-door-link" to="/terms" style={s.link}>Terms of Service</Link> and{' '}
              <Link className="figure-door-link" to="/privacy" style={s.link}>Privacy Policy</Link>.
              Paper trading is free — no credit card required.
            </p>
          </form>
        )}

        <div style={s.footer}>
          Already have an account?{' '}
          <Link className="figure-door-link" to="/login" style={{ ...s.link, color: 'var(--link)' }}>Sign in →</Link>
        </div>
      </div>

      <div style={{ width: '100%', maxWidth: 760, position: 'relative', zIndex: 1 }}>
        <PayloadWorkspace config={board} testId="register-workspace" height={190} />
      </div>

      <style>{`@keyframes spin{to{transform:rotate(360deg)}}`}</style>
    </div>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page: {
    position: 'relative',
    minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 16,
    background: 'var(--bg)',   /* F-116: was #070b14 — a fixed dark ground under the theme's
                                    ink, so in the light theme the sign-in card measured 1.07:1 */
    padding: 'clamp(12px, 4vw, 24px)',
  },
  card: {
    position: 'relative', zIndex: 1,
    background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
    backdropFilter: 'blur(14px)', WebkitBackdropFilter: 'blur(14px)',
    border: '1px solid rgb(var(--info-rgb) / 0.18)', borderRadius: 16,
    padding: 'clamp(20px, 6vw, 40px) clamp(16px, 5vw, 36px)',
    width: '100%', maxWidth: 440,
    boxShadow: '0 24px 70px rgba(0,0,0,0.55), 0 0 0 1px rgba(255,255,255,0.02) inset',
  },
  logoLink: { display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'center', textDecoration: 'none', marginBottom: 4 },
  logoIcon: {
    width: 28, height: 28, borderRadius: 8,
    background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.3)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
  },
  logo:    { fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--text-strong)', letterSpacing: -0.5 },
  tagline: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', margin: '4px 0 16px' },
  planBadge: {
    fontSize: 'var(--fs-body)', fontWeight: 700, letterSpacing: 0.5,
    borderRadius: 20, padding: '4px 14px',
    width: 'fit-content', margin: '0 auto 24px',
    display: 'flex', justifyContent: 'center',
  } as React.CSSProperties,
  form:      { display: 'flex', flexDirection: 'column', gap: 14 },
  field:     { display: 'flex', flexDirection: 'column' },
  label:     { fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: 6 },
  fieldHint: { fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 4 },
  input: {
    background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8,
    padding: '12px 14px',
    fontSize: 'var(--fs-value)', /* prevents iOS zoom on focus */
    color: 'var(--text-strong)', outline: 'none',
    transition: 'border-color 0.15s,box-shadow 0.15s', width: '100%', boxSizing: 'border-box',
    WebkitAppearance: 'none',
  },
  eyeBtn: {
    position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)',
    background: 'none', border: 'none', cursor: 'pointer',
    minWidth: 44, minHeight: 44,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    touchAction: 'manipulation',
  },
  error: {
    display: 'flex', alignItems: 'flex-start', gap: 8,
    background: 'rgb(var(--loss-rgb) / 0.08)', border: '1px solid rgb(var(--loss-rgb) / 0.25)',
    borderRadius: 8, padding: '10px 14px', fontSize: 'var(--fs-body)', color: 'var(--loss)', lineHeight: 1.5,
  },
  successBox: {
    display: 'flex', alignItems: 'center', gap: 10,
    background: 'color-mix(in srgb, var(--gain) 8%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.08)',
    borderRadius: 8, padding: '16px', fontSize: 'var(--fs-body)', color: 'var(--gain)',
    lineHeight: 1.6, marginBottom: 8,
  },
  refBadge: {
    background: 'rgb(var(--info-rgb) / 0.08)', border: '1px solid rgb(var(--info-rgb) / 0.25)',
    borderRadius: 8, padding: '8px 12px', fontSize: 'var(--fs-body)', color: 'var(--focus)',
  },
  btn: {
    background: 'linear-gradient(135deg,var(--info) 0%,var(--info) 100%)',
    color: 'var(--text)', border: 'none', borderRadius: 8, padding: '14px',
    fontSize: 'var(--fs-value)', fontWeight: 700, cursor: 'pointer', marginTop: 4,
    minHeight: 48, width: '100%',
    transition: 'opacity 0.15s',
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
    touchAction: 'manipulation',
  },
  terms:  { fontSize: 'var(--fs-label)', color: 'var(--text-faint)', textAlign: 'center', lineHeight: 1.6, margin: 0 },
  footer: { textAlign: 'center', marginTop: 20, fontSize: 'var(--fs-body)', color: 'var(--text-muted)' },
  link:   { color: 'var(--text-muted)', textDecoration: 'none', minHeight: 44, display: 'inline-flex', alignItems: 'center' },
};

export default Register;
