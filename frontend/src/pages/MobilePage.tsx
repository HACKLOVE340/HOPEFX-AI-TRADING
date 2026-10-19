/**
 * Mobile App — download links, QR codes, push-token registration, and active sessions.
 *
 * Wires to:
 *   GET    /api/mobile/config         — mobile app config (version, links, features)
 *   POST   /api/mobile/push-token     — register push notification token
 *   GET    /api/mobile/sessions       — active mobile sessions
 *   DELETE /api/mobile/sessions/:id   — revoke mobile session
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../hooks/useApi';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { Badge } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';
import { EmptyState } from '../components/EmptyState';
import { extractApiError } from '../lib/utils';
import { BarChart3, Bell, Check, Download, Settings, ShieldCheck, Smartphone, User, Zap } from 'lucide-react';
interface MobileConfig {
  ios_version: string;
  android_version: string;
  ios_url: string;
  android_url: string;
  qr_ios: string;
  qr_android: string;
  features: string[];
}

interface MobileSession {
  session_id: string;
  device_name: string;
  device_os: string;
  last_active: string;
  ip_address: string;
  is_current?: boolean;
}

type MobileReadState = 'loading' | 'ready' | 'empty' | 'error' | 'refused' | 'not-found';

function responseStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } })?.response?.status;
}

function failedReadState(error: unknown): Exclude<MobileReadState, 'loading' | 'ready' | 'empty'> {
  const status = responseStatus(error);
  if (status === 401 || status === 403) return 'refused';
  if (status === 404) return 'not-found';
  return 'error';
}

function failedReadMessage(error: unknown, resource: string): string {
  const state = failedReadState(error);
  if (state === 'refused') return `You are not allowed to read ${resource}.`;
  if (state === 'not-found') return `${resource} is not available on this instance.`;
  return extractApiError(error, `Unable to read ${resource}.`);
}


// ── Platform download card ────────────────────────────────────────────────────

interface PlatformCardProps {
  platform: 'ios' | 'android';
  version: string;
  url: string;
  qr: string;
  loading: boolean;
}

const PlatformCard: React.FC<PlatformCardProps> = ({ platform, version, url, qr, loading }) => {
  const isIos = platform === 'ios';
  return (
    <div style={{
      background: 'var(--surface)', border: '1px solid var(--border)',
      borderRadius: 14, padding: '28px 24px', textAlign: 'center',
      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0,
    }}>
      <div style={{ fontSize: 52, marginBottom: 12 }}><Smartphone size="1em" aria-hidden /></div>
      <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 4 }}>
        {isIos ? 'iOS App' : 'Android App'}
      </div>
      <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 18 }}>
        {loading ? '…' : `v${version || 'N/A'}`} · {isIos ? 'iPhone & iPad' : 'Android 8+'}
      </div>

      {/* QR code */}
      <div style={{
        width: 128, height: 128, borderRadius: 10, marginBottom: 18,
        background: qr ? '#fff' : 'var(--raised)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        overflow: 'hidden', padding: qr ? 4 : 0,
      }}>
        {qr
          ? <img src={qr} alt={`${platform} QR`} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
          : <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', textAlign: 'center', padding: 8 }}>QR code<br />available<br />after login</span>
        }
      </div>

      <a
        href={url || '#'}
        target="_blank"
        rel="noopener noreferrer"
        onClick={e => { if (!url) e.preventDefault(); }}
        style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
          width: '100%', background: isIos ? '#1c1c1e' : '#0f3460',
          border: `1px solid ${isIos ? '#3a3a3c' : '#1a5276'}`,
          borderRadius: 10,
          // F-122: the disabled state was `opacity: .5` on the whole control,
          // which dragged the label to 2.47:1 and 2.60:1 — an alpha does not
          // know what it is dimming. The badge ground is a fixed dark brand
          // surface, so the ink comes from --on-solid; the DISABLED state
          // keeps a legible ink of its own (5.48:1) instead of a wash.
          color: url ? 'var(--on-solid)' : 'var(--on-solid-dim)',
          fontSize: 'var(--fs-body)', fontWeight: 600,
          padding: '11px 0', textDecoration: 'none',
          cursor: url ? 'pointer' : 'not-allowed',
        }}
        aria-disabled={url ? undefined : true}
        tabIndex={url ? undefined : -1}
      >
        <Download size="1em" aria-hidden />
        {isIos ? 'Download on App Store' : 'Get it on Google Play'}
      </a>
    </div>
  );
};

// ── Session row ───────────────────────────────────────────────────────────────

const SessionRow: React.FC<{
  session: MobileSession;
  revoking: boolean;
  onRevoke: () => void;
}> = ({ session, revoking, onRevoke }) => (
  <div style={{
    display: 'flex', alignItems: 'center', gap: 14,
    padding: '12px 0', borderBottom: '1px solid var(--border)',
  }}>
    <div style={{
      width: 38, height: 38, borderRadius: 10,
      background: 'var(--raised)', border: '1px solid var(--border-strong)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      fontSize: 'var(--fs-title)', flexShrink: 0,
    }}>
      <Smartphone size="1em" aria-hidden />
    </div>
    <div style={{ flex: 1, minWidth: 0 }}>
      <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)', display: 'flex', alignItems: 'center', gap: 8 }}>
        {session.device_name || 'Unknown Device'}
        {session.is_current && (
          <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--gain)', background: 'var(--raised)', border: '1px solid var(--gain)', borderRadius: 4, padding: '1px 6px', fontWeight: 700 }}>
            Current
          </span>
        )}
      </div>
      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <span>{session.device_os}</span>
        <span>IP: {session.ip_address}</span>
        <span>Last active: {new Date(session.last_active).toLocaleString()}</span>
      </div>
    </div>
    <button
      onClick={onRevoke}
      disabled={revoking || session.is_current}
      title={session.is_current ? 'Cannot revoke current session' : 'Revoke this session'}
      style={{
        background: 'transparent',
        border: `1px solid ${session.is_current ? 'var(--raised)' : 'var(--loss)'}`,
        borderRadius: 7, color: session.is_current ? 'var(--text-faint)' : 'var(--loss)',
        cursor: session.is_current ? 'not-allowed' : 'pointer',
        fontSize: 'var(--fs-body)', padding: '5px 12px', flexShrink: 0,
        display: 'flex', alignItems: 'center', gap: 5,
      }}
    >
      {revoking ? <Spinner size="sm" /> : 'Revoke'}
    </button>
  </div>
);



// ── Main component ────────────────────────────────────────────────────────────

/** The mobile board: the pairing configuration and the devices actually paired to this account. */
export function mobileBoardConfig({ config, sessions, sessionsFailed, loading, configState, sessionsState, configError, sessionsError, reload }: {
  config: unknown;
  sessions: unknown;
  sessionsFailed?: boolean;
  loading?: boolean;
  configState?: MobileReadState;
  sessionsState?: MobileReadState;
  configError?: string;
  sessionsError?: string;
  reload: () => void;
}): AutoBoardConfig {
  const configReadState = loading ? 'loading' : configState ?? (config ? 'ready' : 'error');
  const sessionsReadState = loading ? 'loading' : sessionsState ?? (sessionsFailed ? 'error' : 'ready');
  return {
    id: 'mobile',
    title: 'Mobile board',
    sources: [
      {
        id: 'config',
        label: 'Pairing config',
        endpoint: '/api/mobile/config',
        state: configReadState === 'loading' ? 'loading' : configReadState === 'refused' ? 'refused' : configReadState === 'ready' ? 'ready' : 'error',
        error: configReadState === 'ready' ? null : configError || 'the pairing configuration did not answer',
        payload: configReadState === 'ready' ? config : undefined,
      },
      {
        id: 'sessions',
        label: 'Paired devices',
        endpoint: '/api/mobile/sessions',
        state: sessionsReadState === 'loading' ? 'loading' : sessionsReadState === 'refused' ? 'refused' : sessionsReadState === 'ready' || sessionsReadState === 'empty' ? 'ready' : 'error',
        error: sessionsReadState === 'ready' || sessionsReadState === 'empty' ? null : sessionsError || 'the paired-device list did not answer — an unknown list is not an empty one',
        payload: sessionsReadState === 'ready' || sessionsReadState === 'empty' ? sessions : undefined,
      },
    ],
    reload,
  };
}

const MobilePage: React.FC = () => {
  const [config, setConfig]       = useState<MobileConfig | null>(null);
  const [sessions, setSessions]   = useState<MobileSession[]>([]);
  const [configState, setConfigState] = useState<MobileReadState>('loading');
  const [sessionsState, setSessionsState] = useState<MobileReadState>('loading');
  const [configError, setConfigError] = useState('');
  const [sessionsError, setSessionsError] = useState('');
  const [loading, setLoading]     = useState(true);
  // A refresh that re-reads the same records changes nothing on screen, which
  // made it indistinguishable from a dead button. The stamp is the read itself.
  const [readStamp, setReadStamp] = useState({ n: 0, at: '' });
  const [revoking, setRevoking]   = useState<string | null>(null);
  const [pushToken, setPushToken] = useState('');
  const [tokenMsg, setTokenMsg]   = useState('');
  const [tokenOk, setTokenOk]     = useState(false);
  const [registering, setRegistering] = useState(false);
  const [revokeMessage, setRevokeMessage] = useState<{ level: 'success' | 'error'; message: string } | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setConfigState('loading');
    setSessionsState('loading');
    setConfigError('');
    setSessionsError('');
    const [cfgRes, sessRes] = await Promise.allSettled([
      api.get<MobileConfig>('/mobile/config'),
      api.get<MobileSession[] | { sessions?: MobileSession[] }>('/mobile/sessions'),
    ]);
    if (!mountedRef.current) return;
    if (cfgRes.status === 'fulfilled') {
      setConfig(cfgRes.value.data);
      setConfigState('ready');
    } else {
      setConfigState(failedReadState(cfgRes.reason));
      setConfigError(failedReadMessage(cfgRes.reason, 'mobile app configuration'));
    }
    if (sessRes.status === 'fulfilled') {
      const d = sessRes.value.data;
      setSessions(Array.isArray(d) ? d : (d.sessions ?? []));
      setSessionsState('ready');
    } else {
      setSessionsState(failedReadState(sessRes.reason));
      setSessionsError(failedReadMessage(sessRes.reason, 'active mobile sessions'));
    }
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleRevoke = async (sessionId: string) => {
    setRevoking(sessionId);
    setRevokeMessage(null);
    try {
      await api.delete(`/mobile/sessions/${sessionId}`);
      setSessions(prev => prev.filter(s => s.session_id !== sessionId));
      setRevokeMessage({ level: 'success', message: 'Mobile session revoked.' });
    } catch (err: unknown) {
      setRevokeMessage({ level: 'error', message: failedReadMessage(err, 'this mobile session') });
    }
    finally { setRevoking(null); }
  };

  const handleRegisterPushToken = async () => {
    if (!pushToken.trim()) {
      setTokenMsg('Enter a push token before registering.');
      setTokenOk(false);
      return;
    }
    setRegistering(true);
    setTokenMsg('');
    setTokenOk(false);
    try {
      await api.post('/mobile/push-token', { token: pushToken.trim(), platform: 'web' });
      setTokenMsg('Push token registered successfully.');
      setTokenOk(true);
      setPushToken('');
    } catch (err: unknown) {
      setTokenMsg(failedReadMessage(err, 'push-token registration'));
      setTokenOk(false);
    } finally { setRegistering(false); }
  };

  const features: string[] = configState === 'ready' && Array.isArray(config?.features)
    ? config.features
    : [];

  const board = useMemo<AutoBoardConfig>(
    () => mobileBoardConfig({ config, sessions, configState, sessionsState, configError, sessionsError, reload: () => { void load(); } }),
    [config, sessions, configState, sessionsState, configError, sessionsError, load],
  );

  return (
    <PageShell reads={false} width="wide"
        title="Mobile App"
        subtitle="Trade on the go with the HOPEFX mobile app for iOS and Android."
        breadcrumbs={[
          { label: 'Home',    href: '/home' },
          { label: 'Account', href: '/profile' },
          { label: 'Mobile App' },
        ]}
        badge={<Badge variant="info" style={{ fontSize: 'var(--fs-label)'}}><Smartphone size="1em" aria-hidden /> Available Now</Badge>}
        actions={
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <button
            onClick={() => {
              // Stamped at the request: the response may carry the same records,
              // but the read was issued and the person pressed a working control.
              setReadStamp((s) => ({ n: s.n + 1, at: new Date().toLocaleTimeString() }));
              void load();
            }}
            disabled={loading}
            style={{
              background: 'transparent', border: '1px solid var(--border-strong)',
              borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer',
              fontSize: 'var(--fs-body)', padding: '6px 14px', display: 'flex', alignItems: 'center', gap: 6,
            }}
          >
            {loading ? <Spinner size="sm" /> : '↻'} Refresh
          </button>
          <span data-testid="mobile-read-stamp" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', whiteSpace: 'nowrap' }}>
            {readStamp.n ? `read ${readStamp.n} · last at ${readStamp.at}` : 'not re-read yet'}
          </span>
          </span>
        }
    >

      <PayloadWorkspace config={board} testId="mobile-workspace" height={240} />

      {/* Pairing configuration: failed config must not become N/A download cards. */}
      {configState === 'loading' && (
        <div style={styles.readState} role="status"><Spinner size="sm" /> Reading mobile app configuration…</div>
      )}
      {configState !== 'loading' && configState !== 'ready' && (
        <div style={styles.readStateError} role="alert">
          <ErrorBanner message={configError} style={{ flex: 1 }} />
          <button type="button" onClick={() => { void load(); }} disabled={loading} style={styles.retryButton}>Retry</button>
        </div>
      )}
      {configState === 'ready' && config && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16, marginBottom: 28 }}>
          <PlatformCard platform="ios" version={config.ios_version ?? ''} url={config.ios_url ?? ''} qr={config.qr_ios ?? ''} loading={false} />
          <PlatformCard platform="android" version={config.android_version ?? ''} url={config.android_url ?? ''} qr={config.qr_android ?? ''} loading={false} />
        </div>
      )}

      {/* Features */}
      {configState === 'ready' && <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, padding: '20px 24px', marginBottom: 24 }}>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 16px', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span><Zap size="1em" aria-hidden /></span> Mobile Features
        </h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
          {features.length === 0 ? (
            <EmptyState icon={Smartphone} title="No feature metadata returned" description="The app configuration answered, but it did not include feature details." compact />
          ) : features.map(f => (
            <div key={f} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span style={{
                width: 20, height: 20, borderRadius: '50%',
                background: 'var(--raised)', border: '1px solid var(--gain)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 'var(--fs-micro)', color: 'var(--gain)', flexShrink: 0, fontWeight: 700,
              }}><Check size="1em" aria-hidden /></span>
              {f}
            </div>
          ))}
        </div>
      </div>}

      {/* Push token registration */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, padding: '20px 24px', marginBottom: 24 }}>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span><Bell size="1em" aria-hidden /></span> Push Notifications
        </h3>
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '0 0 16px', lineHeight: 1.5 }}>
          Register a device push token to receive trade alerts, signal notifications, and account updates on your mobile device.
        </p>
        <div style={{ display: 'flex', gap: 10 }}>
          <input aria-label="Paste device push token"
            type="text"
            value={pushToken}
            onChange={e => setPushToken(e.target.value)}
            placeholder="Paste device push token…"
            style={{
              flex: 1, background: 'var(--raised)', border: '1px solid var(--border-strong)',
              borderRadius: 8, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '9px 14px',
              outline: 'none', fontFamily: 'JetBrains Mono, monospace',
            }}
            onKeyDown={e => { if (e.key === 'Enter') handleRegisterPushToken(); }}
          />
          <button
            onClick={handleRegisterPushToken}
            disabled={registering || !pushToken.trim()}
            style={{
              background: pushToken.trim() ? 'var(--accent)' : 'var(--raised)',
              border: `1px solid ${pushToken.trim() ? 'var(--link)' : 'var(--border-strong)'}`,
              borderRadius: 8, color: pushToken.trim() ? 'var(--focus)' : 'var(--text-faint)',
              cursor: pushToken.trim() ? 'pointer' : 'not-allowed',
              fontSize: 'var(--fs-body)', fontWeight: 600, padding: '9px 18px',
              display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
            }}
          >
            {registering ? <Spinner size="sm" /> : 'Register'}
          </button>
        </div>
        {tokenMsg && (
          <div style={{
            marginTop: 10, fontSize: 'var(--fs-body)', padding: '8px 12px', borderRadius: 7,
            background: tokenOk ? 'var(--gain)' : 'var(--loss)',
            border: `1px solid ${tokenOk ? 'rgb(var(--gain-rgb) / .12)' : 'var(--loss)'}`,
            color: tokenOk ? 'var(--on-gain)' : 'var(--on-danger)',
          }}>
            {tokenMsg}
          </div>
        )}
      </div>

      {/* Active sessions */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, padding: '20px 24px', marginBottom: 28 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
          <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <span><Smartphone size="1em" aria-hidden /></span> Active Mobile Sessions
          </h3>
          {sessions.length > 0 && (
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{sessions.length} device{sessions.length !== 1 ? 's' : ''}</span>
          )}
        </div>

        {loading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: '24px 0', color: 'var(--text-muted)', gap: 10 }}>
            <Spinner size="sm" /> Loading sessions…
          </div>
        ) : sessionsState !== 'ready' && sessionsState !== 'empty' ? (
          <div style={styles.readStateError} role="alert">
            <ErrorBanner message={sessionsError} style={{ flex: 1 }} />
            <button type="button" onClick={() => { void load(); }} disabled={loading} style={styles.retryButton}>Retry</button>
          </div>
        ) : sessions.length === 0 ? (
          <EmptyState
            icon={Smartphone}
            title="No active mobile sessions"
            description="Download the app and sign in to see your active mobile sessions here."
          />
        ) : (
          <div>
            {sessions.map(sess => (
              <SessionRow
                key={sess.session_id}
                session={sess}
                revoking={revoking === sess.session_id}
                onRevoke={() => handleRevoke(sess.session_id)}
              />
            ))}
          </div>
        )}
        {revokeMessage && <ErrorBanner level={revokeMessage.level} message={revokeMessage.message} style={{ marginTop: 12 }} />}
      </div>

      <CrossLinkBar title="Related" links={[
        { label: 'Settings — Security', href: '/settings?tab=security', icon: ShieldCheck, color: 'var(--loss)' },
        { label: 'Notifications', href: '/notifications',         icon: Bell, color: 'var(--warn)' },
        { label: 'Profile',       href: '/profile',               icon: User, color: 'var(--focus)' },
        { label: 'Settings',      href: '/settings',              icon: Settings, color: 'var(--text-muted)' },
        { label: 'Dashboard',     href: '/dashboard',             icon: BarChart3, color: 'var(--gain)' },
      ]} />
    </PageShell>
  );
};

const styles: Record<string, React.CSSProperties> = {
  readState: {
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10,
    padding: '20px 16px', marginBottom: 24, color: 'var(--text-muted)',
    background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10,
  },
  readStateError: {
    display: 'flex', alignItems: 'stretch', gap: 10, marginBottom: 24,
  },
  retryButton: {
    alignSelf: 'center', minHeight: 44, padding: '0 16px', flexShrink: 0,
    background: 'var(--surface-hover)', border: '1px solid var(--border-strong)',
    borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer',
    fontSize: 'var(--fs-body)', fontWeight: 600,
  },
};

export default MobilePage;
