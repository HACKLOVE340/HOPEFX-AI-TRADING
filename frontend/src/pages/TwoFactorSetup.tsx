/**
 * TwoFactorSetup — TOTP 2FA management page.
 *
 * Flow:
 *   1. Click "Enable 2FA" → backend generates TOTP secret + QR URI
 *   2. User scans QR with Google Authenticator / Authy
 *   3. User enters 6-digit code → backend verifies and activates
 *   4. Show backup codes with download option
 *   5. Disable 2FA (requires current TOTP code)
 *
 * Wires to:
 *   POST /api/2fa/setup        — generate secret + QR URI
 *   POST /api/2fa/verify       — verify code and activate
 *   POST /api/2fa/disable      — disable 2FA
 *   GET  /api/2fa/backup-codes — generate one-time backup codes
 *   GET  /api/2fa/status       — check enabled state + codes remaining
 *
 * The QR code is generated locally in the browser from the otpauth_uri. That
 * URI carries the TOTP shared secret, so it must not leave the client.
 */

import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import { useStore } from '../store';
import { api, prefetchCsrfToken, resetCsrfCache } from '../hooks/useApi';
import QRCode from '../components/QRCode';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { extractApiError } from '../lib/utils';
import { Spinner } from '../components/Spinner';
import { AlertTriangle, ArrowDownToLine, BarChart3, Camera, CheckCircle2, Key, Lock, LockOpen, Settings, ShieldCheck, User } from 'lucide-react';
// ── CSRF retry helper ─────────────────────────────────────────────────────────

async function withCsrfRetry<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (err: unknown) {
    const status = (err as { response?: { status?: number } })?.response?.status;
    if (status === 403) {
      resetCsrfCache();
      await prefetchCsrfToken();
      return fn();
    }
    throw err;
  }
}

// ── Types ─────────────────────────────────────────────────────────────────────

type Step = 'idle' | 'setup' | 'active' | 'backup';

interface SetupData {
  secret: string;
  otpauth_uri: string;
  // No `qr_url`: the API no longer returns a third-party image URL with the
  // otpauth URI (i.e. the TOTP shared secret) in its query string. The QR is
  // encoded locally from `otpauth_uri` — see components/QRCode.tsx.
}

interface StatusData {
  enabled: boolean;
  backup_codes_remaining: number;
}

type StatusReadState = 'loading' | 'ready' | 'error' | 'refused' | 'not-found';

// ── Helpers ───────────────────────────────────────────────────────────────────



/** Download backup codes as a plain-text file. */
function downloadBackupCodes(codes: string[], userId: string): void {
  const lines = [
    'HOPEFX — 2FA Backup Codes',
    'Generated: ' + new Date().toISOString(),
    'Account: ' + userId,
    '',
    'Each code can only be used once.',
    'Store this file securely and delete it after printing.',
    '',
    ...codes.map((c, i) => (i + 1) + '. ' + c),
  ];
  const blob = new Blob([lines.join('\n')], { type: 'text/plain' });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href     = url;
  a.download = 'hopefx-backup-codes.txt';
  a.click();
  URL.revokeObjectURL(url);
}

/** Copy text to clipboard with a fallback for older browsers. */
async function copyToClipboard(text: string): Promise<void> {
  if (navigator.clipboard) {
    await navigator.clipboard.writeText(text);
  } else {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
  }
}

// ── Code input ────────────────────────────────────────────────────────────────

interface CodeInputProps {
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
  placeholder?: string;
  /** id of the caller's visible <label>. The name is a reference to it. */
  labelId?: string;
}

function CodeInput({ value, onChange, disabled, placeholder = '000000', labelId }: CodeInputProps) {
  return (
    <input
      // The name comes from the caller's own visible label. This component is
      // used twice with DIFFERENT wording ("Enter the 6-digit code from your
      // app" / "Current TOTP code"), so a name baked in here would contradict
      // what one of the two users can see (WCAG 2.5.3).
      aria-labelledby={labelId}
      type="text"
      inputMode="numeric"
      maxLength={6}
      value={value}
      onChange={e => onChange(e.target.value.replace(/\D/g, ''))}
      placeholder={placeholder}
      disabled={disabled}
      style={{
        width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)',
        borderRadius: 8, color: 'var(--text-strong)', padding: '12px', fontSize: 'var(--fs-hero)',
        textAlign: 'center', letterSpacing: 10, marginBottom: 16,
        boxSizing: 'border-box', fontFamily: 'monospace',
        opacity: disabled ? 0.5 : 1,
      }}
    />
  );
}

// ── Main component ────────────────────────────────────────────────────────────

const TwoFactorSetup: React.FC = () => {
  const user = useStore(s => s.user);

  const [step, setStep]               = useState<Step>('idle');
  const [setupData, setSetupData]     = useState<SetupData | null>(null);
  const [status, setStatus]           = useState<StatusData | null>(null);
  const [statusState, setStatusState] = useState<StatusReadState>('loading');
  const [statusError, setStatusError] = useState('');
  const [code, setCode]               = useState('');
  const [disableCode, setDisableCode] = useState('');
  const [backupCodes, setBackupCodes] = useState<string[]>([]);
  const [error, setError]             = useState('');
  const [loading, setLoading]         = useState(false);
  const [copiedSecret, setCopiedSecret] = useState(false);
  const [copiedBackupCodes, setCopiedBackupCodes] = useState(false);

  // Fetch 2FA status on mount — and again whenever the board's control asks. The secret and the
  // backup codes are never part of this record: the board reads the enrolment state, not the key.
  const fetchStatus = useCallback(async () => {
    setStatusState('loading');
    setStatusError('');
    try {
      const response = await api.get<StatusData>('/2fa/status');
      setStatus({ enabled: response.data.enabled ?? false, backup_codes_remaining: response.data.backup_codes_remaining ?? 0 });
      setStatusState('ready');
    } catch (err: unknown) {
      const responseStatus = (err as { response?: { status?: number } })?.response?.status;
      const state: StatusReadState = responseStatus === 404
        ? 'not-found'
        : responseStatus === 401 || responseStatus === 403
          ? 'refused'
          : 'error';
      setStatusState(state);
      setStatusError(
        state === 'not-found'
          ? 'Two-factor authentication is not available on this instance.'
          : state === 'refused'
            ? 'You are not allowed to read two-factor authentication status.'
            : extractApiError(err, 'Unable to read two-factor authentication status.'),
      );
      console.warn('[TwoFactorSetup] status fetch failed:', err);
    }
  }, []);

  useEffect(() => { fetchStatus(); }, [fetchStatus]);

  const handleSetup = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await withCsrfRetry(() => api.post<SetupData>('/2fa/setup'));
      setSetupData(res.data);
      setStep('setup');
    } catch (e) {
      setError(extractApiError(e, 'Setup failed. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const handleVerify = async () => {
    if (code.length !== 6) { setError('Enter a 6-digit code'); return; }
    setLoading(true);
    setError('');
    try {
      const res = await withCsrfRetry(() =>
        api.post<{ success: boolean; message?: string }>('/2fa/verify', { code })
      );
      if (res.data.success) {
        setStatus(s => ({ ...(s ?? { backup_codes_remaining: 0 }), enabled: true }));
        setStatusState('ready');
        setStep('active');
        setCode('');
      } else {
        setError(res.data.message ?? 'Invalid code. Please try again.');
      }
    } catch (e) {
      setError(extractApiError(e, 'Verification failed. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const handleGetBackupCodes = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get<{ codes: string[]; warning?: string }>('/2fa/backup-codes');
      setBackupCodes(res.data.codes ?? []);
      setStatus(s => ({ ...(s ?? { enabled: true }), backup_codes_remaining: res.data.codes?.length ?? 0 }));
      setStep('backup');
    } catch (e) {
      setError(extractApiError(e, 'Failed to generate backup codes.'));
    } finally {
      setLoading(false);
    }
  };

  const handleDisable = async () => {
    if (disableCode.length !== 6) { setError('Enter a 6-digit code'); return; }
    setLoading(true);
    setError('');
    try {
      const res = await withCsrfRetry(() =>
        api.post<{ success: boolean; message?: string }>('/2fa/disable', { code: disableCode })
      );
      if (res.data.success) {
        setStatus({ enabled: false, backup_codes_remaining: 0 });
        setStatusState('ready');
        setStep('idle');
        setDisableCode('');
        setSetupData(null);
        setBackupCodes([]);
      } else {
        setError(res.data.message ?? 'Invalid code. Please try again.');
      }
    } catch (e) {
      setError(extractApiError(e, 'Disable failed. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const handleCopySecret = async () => {
    if (!setupData) return;
    try {
      await copyToClipboard(setupData.secret);
      setCopiedSecret(true);
      setError('');
      setTimeout(() => setCopiedSecret(false), 2500);
    } catch (e) {
      setError(extractApiError(e, 'Copy failed. Please copy the secret manually.'));
    }
  };

  const handleCopyBackupCodes = async () => {
    try {
      await copyToClipboard(backupCodes.join('\n'));
      setCopiedBackupCodes(true);
      setError('');
      setTimeout(() => setCopiedBackupCodes(false), 2500);
    } catch (e) {
      setError(extractApiError(e, 'Copy failed. Please copy the backup codes manually.'));
    }
  };

  const statusEnabled = statusState === 'ready' && status?.enabled === true;

  const board = useMemo<AutoBoardConfig>(() => ({
    id: '2fa',
    title: 'Security board',
    sources: [
      {
        id: 'status',
        label: 'Enrolment',
        endpoint: '/api/2fa/status',
        state: statusState === 'ready' ? 'ready' : statusState === 'loading' ? 'loading' : statusState === 'refused' ? 'refused' : 'error',
        error: statusState === 'ready' ? null : statusError || 'the 2FA status did not answer',
        payload: statusState === 'ready' ? status : undefined,
        note: 'the secret and the backup codes are never part of this record',
      },
    ],
    reload: fetchStatus,
  }), [status, statusError, statusState, fetchStatus]);

  return (
    <PageShell reads={false}
      title="Two-Factor Authentication"
      icon={ShieldCheck}
      subtitle="Add an extra layer of security using an authenticator app."
      breadcrumbs={[
        { label: 'Dashboard', href: '/dashboard' },
        { label: 'Settings', href: '/settings' },
        { label: '2FA Setup' },
      ]}
      width="standard"
      // Mid-enrolment, a "Where to next" row invites the reader to leave with a
      // half-configured authenticator and no backup codes. PageShell's own note
      // names this case: suppress it where leaving would lose the user's work.
      related={false}
      actions={
        <Link to="/settings" style={{
          fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textDecoration: 'none',
          padding: '6px 14px', border: '1px solid var(--border-strong)', borderRadius: 6,
        }}>
          ← Settings
        </Link>
      }
    >

      <PayloadWorkspace config={board} testId="2fa-workspace" height={210} />

      {/* Status banner: an unanswered security read is never presented as disabled. */}
      {statusState === 'loading' && (
        <div style={{ ...s.statusBanner, background: 'var(--raised)', border: '1px solid var(--border-strong)' }} role="status">
          <Spinner size="sm" />
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 600, color: 'var(--text-dim)' }}>Reading 2FA status…</div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>The security state is not known until the account responds.</div>
          </div>
        </div>
      )}
      {statusState === 'ready' && status && (
        <div style={{
          ...s.statusBanner,
          background: statusEnabled ? 'var(--gain)' : 'var(--raised)',
          border: '1px solid ' + (statusEnabled ? 'rgb(var(--gain-rgb) / .12)' : 'var(--border-strong)'),
        }}>
          <span style={{ fontSize: 'var(--fs-head)'}}>{statusEnabled ? <Lock size="1em" aria-label="Two-factor enabled" /> : <LockOpen size="1em" aria-label="Two-factor disabled" />}</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 600, color: statusEnabled ? 'var(--gain)' : 'var(--text-dim)' }}>
              2FA is {statusEnabled ? 'ENABLED' : 'DISABLED'}
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
              {statusEnabled
                ? 'Your account is protected with TOTP authentication.'
                : 'Enable 2FA to protect your account from unauthorized access.'}
            </div>
          </div>
          {statusEnabled && status.backup_codes_remaining > 0 && (
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'right' }}>
              <div style={{ color: 'var(--text-dim)', fontWeight: 600 }}>{status.backup_codes_remaining}</div>
              <div>backup codes</div>
            </div>
          )}
        </div>
      )}
      {statusState !== 'loading' && statusState !== 'ready' && (
        <div style={{ ...s.statusBanner, background: 'var(--raised)', border: '1px solid var(--loss)' }} role="alert">
          <AlertTriangle size="1.2em" aria-hidden />
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 600, color: 'var(--loss)' }}>
              {statusState === 'not-found' ? '2FA is not available' : statusState === 'refused' ? '2FA status access denied' : '2FA status unavailable'}
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{statusError}</div>
          </div>
          <button type="button" onClick={() => { void fetchStatus(); }} style={s.retryBtn}>Retry</button>
        </div>
      )}

      {error && (
        <div style={s.errorBox} role="alert">{error}</div>
      )}

      {/* ── IDLE ── */}
      {statusState === 'ready' && !statusEnabled && step === 'idle' && (
        <div style={s.card}>
          <h2 style={s.cardTitle}>Enable Two-Factor Authentication</h2>
          <p style={s.cardText}>
            You'll need an authenticator app like{' '}
            <strong style={{ color: 'var(--text)' }}>Google Authenticator</strong> or{' '}
            <strong style={{ color: 'var(--text)' }}>Authy</strong>. After setup, you'll enter a
            6-digit code each time you log in.
          </p>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
            <a href="https://play.google.com/store/apps/details?id=com.google.android.apps.authenticator2"
              target="_blank" rel="noopener noreferrer" style={s.appLink}
              aria-label="Google Authenticator (Android) — opens Google Play in a new tab">
              Google Authenticator (Android)
            </a>
            <a href="https://apps.apple.com/app/google-authenticator/id388497605"
              target="_blank" rel="noopener noreferrer" style={s.appLink}
              aria-label="Google Authenticator (iOS) — opens the App Store in a new tab">
              Google Authenticator (iOS)
            </a>
            <a href="https://authy.com/download/"
              target="_blank" rel="noopener noreferrer" style={s.appLink}
              aria-label="Authy — opens authy.com in a new tab">
              Authy
            </a>
          </div>
          <button onClick={handleSetup} disabled={loading} style={s.btn}>
            {loading ? 'Setting up…' : 'Enable 2FA'}
          </button>
        </div>
      )}

      {/* ── SETUP: QR code + manual entry ── */}
      {step === 'setup' && setupData && (
        <div style={s.card}>
          <h2 style={s.cardTitle}>Scan QR Code</h2>
          <p style={s.cardText}>
            Open your authenticator app and scan this QR code, or enter the secret manually.
          </p>

          {/* QR code — generated locally. The otpauth URI contains the TOTP
              shared secret, so it must never be sent to a third-party image
              service: anyone able to read those requests can generate the
              user's codes, which defeats the second factor entirely. */}
          <div style={s.qrContainer}>
            <QRCode
              value={setupData.otpauth_uri}
              size={200}
              alt="TOTP QR Code — scan with your authenticator app"
              fallback={
                <div style={{
                  width: 200, height: 200, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                  borderRadius: 8, display: 'flex', flexDirection: 'column',
                  alignItems: 'center', justifyContent: 'center', padding: 12, gap: 8,
                }}>
                  <span style={{ fontSize: 32 }}><Camera size="1em" aria-hidden /></span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textAlign: 'center' }}>
                    QR image unavailable — use manual entry below
                  </div>
                </div>
              }
            />
          </div>

          {/* Manual secret */}
          <div style={s.secretBox}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
              <span style={s.secretLabel}>Manual entry secret</span>
              <button onClick={handleCopySecret} style={s.copyBtn}>
                {copiedSecret ? <><CheckCircle2 size="1em" aria-hidden /> Copied</> : 'Copy'}
              </button>
            </div>
            <code style={s.secretCode}>{setupData.secret}</code>
          </div>

          {/* Issuer info */}
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginBottom: 20 }}>
            Issuer: <strong style={{ color: 'var(--text-muted)' }}>HOPEFX</strong> ·
            Algorithm: SHA1 · Digits: 6 · Period: 30s
          </div>

          <label id="totp-enroll-code-label" style={s.label}>Enter the 6-digit code from your app</label>
          <CodeInput value={code} onChange={setCode} disabled={loading} labelId="totp-enroll-code-label" />
          <button
            onClick={handleVerify}
            disabled={loading || code.length !== 6}
            style={{ ...s.btn, opacity: code.length !== 6 ? 0.5 : 1 }}
          >
            {loading ? 'Verifying…' : 'Verify & Activate'}
          </button>
          <button onClick={() => { setStep('idle'); setSetupData(null); setCode(''); setError(''); }}
            style={{ ...s.btnSecondary, marginTop: 8 }}>
            Cancel
          </button>
        </div>
      )}

      {/* ── ACTIVE: just enabled ── */}
      {step === 'active' && (
        <div style={s.card}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 20 }}>
            <span style={{ fontSize: 'var(--fs-hero)'}}><CheckCircle2 size="1em" aria-hidden /></span>
            <div>
              <div style={{ fontWeight: 700, color: 'var(--gain)', fontSize: 'var(--fs-value)'}}>2FA Activated!</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>Your account is now protected.</div>
            </div>
          </div>
          <p style={s.cardText}>
            Generate backup codes to regain access if you lose your authenticator device.
            Store them somewhere safe — each code can only be used once.
          </p>
          <button onClick={handleGetBackupCodes} disabled={loading}
            style={{ ...s.btn, background: 'var(--accent)' }}>
            {loading ? 'Generating…' : 'Generate Backup Codes'}
          </button>
          <button onClick={() => setStep('idle')} style={{ ...s.btnSecondary, marginTop: 8 }}>
            Skip for now
          </button>
        </div>
      )}

      {/* ── BACKUP CODES ── */}
      {step === 'backup' && backupCodes.length > 0 && (
        <div style={s.card}>
          <h2 style={s.cardTitle}>Backup Codes</h2>
          <div style={{ background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 8,
            padding: '10px 14px', marginBottom: 16, fontSize: 'var(--fs-body)', color: 'var(--warn)' }}>
            <AlertTriangle size="1em" aria-hidden /> Save these codes now. They will not be shown again.
            Each code can only be used once.
          </div>
          <div style={s.codesGrid}>
            {backupCodes.map((c, i) => (
              <code key={i} style={s.backupCode}>{c}</code>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 10, marginTop: 20, flexWrap: 'wrap' }}>
            <button
              onClick={() => downloadBackupCodes(backupCodes, user?.id ?? user?.email ?? 'user')}
              style={{ ...s.btn, flex: 1, background: 'var(--accent)' }}
            >
              <ArrowDownToLine size="1em" aria-hidden /> Download codes
            </button>
            <button
              onClick={handleCopyBackupCodes}
              style={{ ...s.btnSecondary, flex: 1 }}
            >
              {copiedBackupCodes ? 'Copied' : 'Copy all'}
            </button>
          </div>
          <button onClick={() => setStep('idle')} style={{ ...s.btnSecondary, marginTop: 8, width: '100%' }}>
            Done
          </button>
        </div>
      )}

      {/* ── DISABLE 2FA ── */}
      {statusState === 'ready' && statusEnabled && step !== 'active' && step !== 'backup' && (
        <div style={{ ...s.card, border: '1px solid var(--loss)', marginTop: 8 }}>
          <h2 style={{ ...s.cardTitle, color: 'var(--loss)' }}>Disable 2FA</h2>
          <p style={s.cardText}>
            Enter your current authenticator code to disable 2FA. This will remove all
            backup codes and your TOTP secret.
          </p>
          <label id="totp-disable-code-label" style={s.label}>Current TOTP code</label>
          <CodeInput value={disableCode} onChange={setDisableCode} disabled={loading} labelId="totp-disable-code-label" />
          <button
            onClick={handleDisable}
            disabled={loading || disableCode.length !== 6}
            style={{ ...s.btn, background: 'var(--loss)', opacity: disableCode.length !== 6 ? 0.5 : 1 }}
          >
            {loading ? 'Disabling…' : 'Disable 2FA'}
          </button>
          {statusEnabled && (
            <button onClick={handleGetBackupCodes} disabled={loading}
              style={{ ...s.btnSecondary, marginTop: 8 }}>
              {loading ? 'Loading…' : 'View / Regenerate Backup Codes'}
            </button>
          )}
        </div>
      )}

      <CrossLinkBar title="Related" style={{ marginTop: 24 }} links={[
        { label: 'Settings', icon: Settings,  href: '/settings',  color: 'var(--focus)' },
        { label: 'Profile', icon: User,   href: '/profile',   color: 'var(--ai-model)' },
        { label: 'API Keys', icon: Key,  href: '/settings?tab=api-keys', color: 'var(--warn)' },
        { label: 'Dashboard', icon: BarChart3, href: '/dashboard', color: 'var(--gain)' },
      ]}/>
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:         { padding: 24, maxWidth: 640, margin: '0 auto' },
  statusBanner: { display: 'flex', alignItems: 'center', gap: 14, padding: '14px 18px',
    borderRadius: 10, marginBottom: 20 },
  card:         { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
    padding: 24, marginBottom: 16 },
  cardTitle:    { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 10px' },
  cardText:     { fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: '0 0 20px', lineHeight: 1.6 },
  btn:          { display: 'block', width: '100%', background: 'var(--link)', border: 'none',
    borderRadius: 8, color: 'var(--accent-ink)', fontSize: 'var(--fs-value)', fontWeight: 600, cursor: 'pointer',
    padding: '12px 0', transition: 'opacity 0.15s' },
  btnSecondary: { display: 'block', width: '100%', background: 'var(--surface-hover)', border: 'none',
    borderRadius: 8, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', fontWeight: 500, cursor: 'pointer',
    padding: '10px 0' },
  label:        { display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 6, fontWeight: 500 },
  qrContainer:  { display: 'flex', justifyContent: 'center', margin: '16px 0' },
  secretBox:    { background: 'var(--surface)', border: '1px solid var(--accent-edge)', borderRadius: 8,
    padding: '10px 14px', marginBottom: 16 },
  secretLabel:  { fontSize: 'var(--fs-body)', color: 'var(--text-faint)' },
  secretCode:   { fontSize: 'var(--fs-body)', color: 'var(--link)', letterSpacing: 2, wordBreak: 'break-all',
    display: 'block', marginTop: 4 },
  copyBtn:      { background: 'none', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-dim)', fontSize: 'var(--fs-body)', padding: '3px 10px', cursor: 'pointer' },
  codesGrid:    { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, margin: '16px 0' },
  backupCode:   { background: 'var(--surface)', border: '1px solid var(--accent-edge)', borderRadius: 6,
    padding: '10px 12px', fontSize: 'var(--fs-value)', color: 'var(--text-dim)', textAlign: 'center',
    letterSpacing: 3, fontFamily: 'monospace' },
  errorBox:     { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8,
    padding: '10px 14px', color: 'var(--loss)', fontSize: 'var(--fs-body)', marginBottom: 16 },
  retryBtn:     { background: 'var(--surface-hover)', border: '1px solid var(--border-strong)', borderRadius: 7,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 14px' },
  appLink:      { fontSize: 'var(--fs-body)', color: 'var(--link)', textDecoration: 'none',
    padding: '4px 10px', border: '1px solid var(--accent-edge)', borderRadius: 6,
    background: 'var(--surface)' },
  crossLink:    { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textDecoration: 'none' },
};

export default TwoFactorSetup;
