/**
 * ResetPassword.tsx
 * Sets a new password using the token from the reset email link.
 * URL format: /reset-password?token=<jwt>
 */

import React, { useState, useEffect } from 'react';
import { useSearchParams, Link, useNavigate } from 'react-router-dom';
import { Activity, AlertCircle, ArrowLeft, Check, CheckCircle2, Eye, EyeOff, Loader2 } from 'lucide-react';
import { authApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';

/** The zero-score entry, named so the fallback is not itself an index access. */
const NO_STRENGTH = { score: 0, label: '', color: 'var(--border-strong)' };

function measureStrength(pw: string): { score: number; label: string; color: string } {
  if (!pw) return { score: 0, label: '', color: 'var(--text-muted)' };
  let score = 0;
  if (pw.length >= 8)  score++;
  if (pw.length >= 12) score++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
  if (/[0-9]/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  score = Math.min(score, 4);
  const map = [
    NO_STRENGTH,
    { score: 1, label: 'Weak',   color: 'var(--loss)' },
    { score: 2, label: 'Fair',   color: 'var(--warn)' },
    { score: 3, label: 'Good',   color: 'var(--link)' },
    { score: 4, label: 'Strong', color: 'var(--gain)' },
  ];
  // Clamp rather than index blind: an out-of-range score reports the
  // weakest rating, never `undefined` (audit #38).
  return map[Math.min(Math.max(score, 0), map.length - 1)] ?? NO_STRENGTH;
}

const ResetPassword: React.FC = () => {
  const [params]    = useSearchParams();
  const navigate    = useNavigate();
  const token       = params.get('token') ?? '';

  const [password,  setPassword]  = useState('');
  const [confirm,   setConfirm]   = useState('');
  const [showPass,  setShowPass]  = useState(false);
  const [showConf,  setShowConf]  = useState(false);
  const [loading,   setLoading]   = useState(false);
  const [success,   setSuccess]   = useState(false);
  const [error,     setError]     = useState('');
  const [focusField, setFocusField] = useState<string | null>(null);

  const strength = measureStrength(password);

  useEffect(() => {
    document.title = 'Set New Password — HOPEFX';
    return () => { document.title = 'HOPEFX'; };
  }, []);

  // No token in URL — show error immediately
  if (!token) {
    return (
      <div style={s.page}>
        <div style={s.card}>
          <Link to="/" style={s.logoLink}>
            <div style={s.logoIcon}><Activity size={14} color='var(--link)' /></div>
            <span style={s.logo}>HOPE<span style={{ color: 'var(--link)' }}>FX</span></span>
          </Link>
          <div style={{ textAlign: 'center', padding: '8px 0' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 'var(--space-16)' }}>
              <AlertCircle size={32} color="var(--loss)" />
            </div>
            <h2 style={s.heading}>Invalid reset link</h2>
            <p style={s.subtext}>
              This password reset link is missing or invalid.
              Please request a new one.
            </p>
            <Link to="/forgot-password" style={s.btn as React.CSSProperties}>
              Request new link
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password)           { setError('New password is required.'); return; }
    if (password.length < 8) { setError('Password must be at least 8 characters.'); return; }
    if (password !== confirm) { setError('Passwords do not match.'); return; }
    setError('');
    setLoading(true);
    try {
      await authApi.resetPassword(token, password);
      setSuccess(true);
      setTimeout(() => navigate('/login'), 3000);
    } catch (err: unknown) {
      const msg = extractApiError(err, '').toLowerCase();
      if (msg.includes('expired') || msg.includes('invalid'))
        setError('This reset link has expired or already been used. Please request a new one.');
      else
        setError(extractApiError(err, 'Failed to reset password. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const inputStyle = (field: string): React.CSSProperties => ({
    ...s.input,
    border:    `1px solid ${focusField === field ? 'var(--link)' : 'var(--border-strong)'}`,
    boxShadow: focusField === field ? '0 0 0 3px color-mix(in srgb, var(--link) 15%, var(--surface))' : 'none',
  });

  return (
    <div style={s.page}>
      <div style={s.card}>
        <Link to="/" style={s.logoLink}>
          <div style={s.logoIcon}><Activity size={14} color='var(--link)' /></div>
          <span style={s.logo}>HOPE<span style={{ color: 'var(--link)' }}>FX</span></span>
        </Link>

        {success ? (
          <div style={{ textAlign: 'center', padding: '8px 0' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 'var(--space-16)' }}>
              <CheckCircle2 size={32} color="var(--gain)" />
            </div>
            <h2 style={s.heading}>Password updated</h2>
            <p style={s.subtext}>
              Your password has been changed successfully.
              Redirecting to sign in…
            </p>
            <Link to="/login" style={s.backLink}>
              <ArrowLeft size={12} /> Sign in now
            </Link>
          </div>
        ) : (
          <>
            <h2 style={s.heading}>Set new password</h2>
            <p style={s.subtext}>Choose a strong password for your account.</p>

            <form onSubmit={handleSubmit} style={s.form} noValidate>
              {/* New password */}
              <div style={s.field}>
                <label id="password-label" style={s.label} htmlFor="password">New password</label>
                <div style={{ position: 'relative' }}>
                  <input aria-labelledby="password-label"
                    id="password"
                    type={showPass ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => { setPassword(e.target.value); setError(''); }}
                    onFocus={() => setFocusField('password')}
                    onBlur={() => setFocusField(null)}
                    style={{ ...inputStyle('password'), paddingRight: 'var(--space-44)' }}
                    placeholder="Min. 8 characters"
                    autoComplete="new-password" autoFocus
                  />
                  <button type="button" onClick={() => setShowPass(v => !v)} style={s.eyeBtn} tabIndex={-1}
                    aria-label={showPass ? 'Hide password' : 'Show password'}>
                    {showPass ? <EyeOff size={16} color="var(--text-muted)" /> : <Eye size={16} color="var(--text-muted)" />}
                  </button>
                </div>
                {/* Strength bar */}
                {password && (
                  <div style={{ marginTop: 'var(--space-8)' }}>
                    <div style={{ display: 'flex', gap: 'var(--space-4)', marginBottom: 'var(--space-4)' }}>
                      {[1,2,3,4].map(i => (
                        <div key={i} style={{
                          flex: 1, height: 3, borderRadius: 2,
                          background: i <= strength.score ? strength.color : 'var(--raised)',
                          transition: 'background 0.2s',
                        }} />
                      ))}
                    </div>
                    {strength.label && <span style={{ fontSize: 'var(--fs-label)', color: strength.color, fontWeight: 600 }}>{strength.label}</span>}
                  </div>
                )}
              </div>

              {/* Confirm */}
              <div style={s.field}>
                <label id="confirm-label" style={s.label} htmlFor="confirm">Confirm new password</label>
                <div style={{ position: 'relative' }}>
                  <input aria-labelledby="confirm-label"
                    id="confirm"
                    type={showConf ? 'text' : 'password'}
                    value={confirm}
                    onChange={(e) => { setConfirm(e.target.value); setError(''); }}
                    onFocus={() => setFocusField('confirm')}
                    onBlur={() => setFocusField(null)}
                    style={{
                      ...inputStyle('confirm'),
                      paddingRight: 'var(--space-44)',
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
                  <button type="button" onClick={() => setShowConf(v => !v)} style={s.eyeBtn} tabIndex={-1}
                    aria-label={showConf ? 'Hide password' : 'Show password'}>
                    {showConf ? <EyeOff size={16} color="var(--text-muted)" /> : <Eye size={16} color="var(--text-muted)" />}
                  </button>
                </div>
                {confirm && confirm === password && (
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--gain)', marginTop: 'var(--space-4)' }}><Check size={12} aria-hidden style={{ verticalAlign: '-1px' }} /> Passwords match</span>
                )}
              </div>

              {error && (
                <div style={s.error} role="alert">
                  <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 'var(--space-1)' }} />
                  <span>{error}</span>
                </div>
              )}

              <button type="submit" style={{ ...s.btn, opacity: loading ? 0.7 : 1 }} disabled={loading}>
                {loading
                  ? <><Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} /> Updating…</>
                  : 'Update password'
                }
              </button>
            </form>

            <div style={s.footer}>
              <Link to="/login" style={s.backLink}>
                <ArrowLeft size={12} /> Back to sign in
              </Link>
            </div>
          </>
        )}
      </div>
      <style>{`@keyframes spin{to{transform:rotate(360deg)}}`}</style>
    </div>
  );
};

const s: Record<string, React.CSSProperties> = {
  page: {
    minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
    background: 'radial-gradient(ellipse at 50% 0%,rgb(var(--link-rgb) / 0.06) 0%,var(--surface) 60%)',
    padding: 'clamp(12px, 4vw, 24px)',
  },
  card: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 16,
    padding: 'clamp(20px, 6vw, 40px) clamp(16px, 5vw, 36px)',
    width: '100%', maxWidth: 420,
    boxShadow: '0 20px 60px rgba(0,0,0,0.5)',
  },
  logoLink: { display: 'flex', alignItems: 'center', gap: 'var(--space-8)', justifyContent: 'center', textDecoration: 'none', marginBottom: 'var(--space-20)' },
  logoIcon: {
    width: 28, height: 28, borderRadius: 8,
    background: 'rgb(var(--link-rgb) / 0.15)', border: '1px solid rgb(var(--link-rgb) / 0.3)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
  },
  logo:    { fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--text-strong)', letterSpacing: -0.5 },
  heading: { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', textAlign: 'center', margin: '0 0 8px' },
  subtext: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.6, margin: '0 0 24px' },
  form:    { display: 'flex', flexDirection: 'column', gap: 'var(--space-16)' },
  field:   { display: 'flex', flexDirection: 'column' },
  label:   { fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: 'var(--space-6)' },
  input: {
    background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8,
    padding: '12px 14px', fontSize: 'var(--fs-value)', /* prevents iOS zoom */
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
    display: 'flex', alignItems: 'flex-start', gap: 'var(--space-8)',
    background: 'color-mix(in srgb, var(--loss) 8%, var(--surface))', border: '1px solid rgb(var(--loss-rgb) / 0.25)',
    borderRadius: 8, padding: '10px 14px', fontSize: 'var(--fs-body)', color: 'var(--loss)', lineHeight: 1.5,
  },
  btn: {
    background: 'linear-gradient(135deg,var(--info) 0%,var(--info) 100%)',
    color: 'var(--text)', border: 'none', borderRadius: 8, padding: '14px',
    fontSize: 'var(--fs-value)', fontWeight: 700, cursor: 'pointer',
    minHeight: 48, width: '100%',
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 'var(--space-8)',
    transition: 'opacity 0.15s', textDecoration: 'none', touchAction: 'manipulation',
  },
  footer:   { display: 'flex', justifyContent: 'center', marginTop: 'var(--space-20)' },
  backLink: { display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textDecoration: 'none', minHeight: 44 },
};

export default ResetPassword;
