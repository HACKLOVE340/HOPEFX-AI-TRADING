/**
 * pages/SecurityDashboard.tsx
 * Route: /security
 *
 * Full security operations centre:
 *   - KPI strip: total attacks, active lockdown, blocked IPs, pending fixes
 *   - GlobalAttackMap: world map with live attack pins
 *   - FixApprovalQueue: LLM-generated code fix review
 *   - Blocked IPs table
 *   - Critical alerts feed
 *
 * All data polled from /api/security/* (HOPEFXBrain sub-router).
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { GlobalAttackMap, type AttackLog, type AttackRecord } from '../components/GlobalAttackMap';
import { FixApprovalQueue } from '../components/FixApprovalQueue';
import { MetricCard } from '../components/MetricCard';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { extractApiError } from '../lib/utils';
import { AlertTriangle, Ban, BarChart3, ClipboardList, Globe, Lock, LockOpen, Siren } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

interface LockdownStatus {
  lockdown_active: boolean;
}

interface Alert {
  type: string;
  ip: string;
  ts: string;
}

type AttackFeedStatus = 'active' | 'unwired' | 'unknown';
type AttackFeed = { log: AttackLog; total: number | null; status: AttackFeedStatus };
type SecuritySourceKey = 'attacks' | 'lockdown' | 'blocked' | 'alerts';
type SecuritySourceState = { loading: boolean; loaded: boolean; error: string | null };
const initialSecuritySourceStates: Record<SecuritySourceKey, SecuritySourceState> = {
  attacks: { loading: true, loaded: false, error: null },
  lockdown: { loading: true, loaded: false, error: null },
  blocked: { loading: true, loaded: false, error: null },
  alerts: { loading: true, loaded: false, error: null },
};

const SecuritySourceNotice: React.FC<{ label: string; state: SecuritySourceState; onRetry: () => void }> = ({ label, state, onRetry }) => {
  if (state.loading && !state.loaded) return <div role="status" style={{ color: 'var(--text-muted)', padding: 16 }}>Loading {label.toLowerCase()}…</div>;
  if (!state.error) return null;
  return (
    <div role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 12px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 7, color: 'var(--loss)' }}>
      <span>{label} unavailable: {state.error}</span>
      <button onClick={onRetry} style={{ padding: '4px 10px', background: 'transparent', border: '1px solid var(--loss)', borderRadius: 5, color: 'var(--loss)', cursor: 'pointer', fontWeight: 700 }}>Retry {label}</button>
    </div>
  );
};

// ── API helpers ───────────────────────────────────────────────────────────────

async function fetchAttacks(): Promise<AttackFeed> {
  const { data } = await api.get<
    // A legacy map has no trustworthy total or recorder status.
    AttackLog | { events: Array<{ ip?: string; event_type?: string; timestamp?: string; details?: Record<string, unknown> }>; total?: number; feed_status?: string }
  >('/security/attacks');
  if (!data) return { log: {}, total: null, status: 'unknown' };
  if (!('events' in data)) {
    // Retain well-shaped legacy pins without treating other response fields as IPs.
    const entries = Object.entries(data).filter(([, row]) => row && typeof row === 'object' &&
      'geo' in row && 'intent' in row && 'severity' in row && 'time' in row);
    return { log: Object.fromEntries(entries) as AttackLog, total: null, status: 'unknown' };
  }
  const response = data as { events: Array<{ ip?: string; event_type?: string; timestamp?: string; details?: Record<string, unknown> }>; total?: number; feed_status?: string };
  if (!Array.isArray(response.events)) return { log: {}, total: null, status: 'unknown' };
  // Convert array format → map keyed by IP
  const map: AttackLog = {};
  for (const ev of response.events) {
    const ip = ev.ip ?? 'unknown';
    map[ip] = {
      geo:      (ev.details?.geo as AttackRecord['geo']) ?? {},
      intent:   (ev.details?.intent as AttackRecord['intent']) ?? 'unknown',
      severity: (ev.details?.severity as number) ?? 0.5,
      time:     ev.timestamp ?? new Date().toISOString(),
      raw:      ev.event_type,
    };
  }
  const status: AttackFeedStatus = response.feed_status === 'active' || response.feed_status === 'unwired'
    ? response.feed_status : 'unknown';
  const total = typeof response.total === 'number' && Number.isSafeInteger(response.total) && response.total >= 0
    ? response.total : null;
  return { log: map, total, status };
}

async function fetchLockdown(): Promise<LockdownStatus> {
  const { data } = await api.get<LockdownStatus>('/security/lockdown');
  // A 200 with an empty/null body would otherwise set `lockdown` undefined and
  // crash the later `lockdown.lockdown_active` reads. Mirror the state default.
  if (!data) return { lockdown_active: false };
  return data;
}

async function fetchBlockedIPs(): Promise<string[]> {
  const { data } = await api.get<string[] | { blocked_ips?: string[] }>('/security/blocked-ips');
  if (!data) return [];
  // Handle both plain array and { blocked_ips: [...] } shapes
  if (Array.isArray(data)) return data;
  return (data as { blocked_ips?: string[] }).blocked_ips ?? [];
}

async function fetchAlerts(): Promise<Alert[]> {
  const { data } = await api.get<Alert[] | { alerts?: Alert[] }>('/security/alerts');
  if (!data) return [];
  if (Array.isArray(data)) return data;
  return (data as { alerts?: Alert[] }).alerts ?? [];
}

async function clearLockdown(): Promise<void> {
  await api.post('/security/lockdown/clear');
}

// ── Component ─────────────────────────────────────────────────────────────────

const SecurityDashboard: React.FC = () => {
  const navigate = useNavigate();
  const [attacks, setAttacks] = useState<AttackLog>({});
  const [attackFeedStatus, setAttackFeedStatus] = useState<AttackFeedStatus>('unknown');
  const [attackTotal, setAttackTotal] = useState<number | null>(null);
  const [lockdown, setLockdown] = useState<LockdownStatus>({ lockdown_active: false });
  const [blockedIPs, setBlockedIPs] = useState<string[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [sourceStates, setSourceStates] = useState(initialSecuritySourceStates);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [clearingLockdown, setClearingLockdown] = useState(false);
  const [togglingLockdown, setTogglingLockdown] = useState(false);
  const [unblockingIp, setUnblockingIp]         = useState<string | null>(null);
  const [unblockErr, setUnblockErr]             = useState<string | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const readSource = useCallback(async <T,>(key: SecuritySourceKey, request: () => Promise<T>, onSuccess: (value: T) => void) => {
    setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: true, error: null } }));
    try {
      const value = await request();
      if (!mountedRef.current) return;
      onSuccess(value);
      setSourceStates((current) => ({ ...current, [key]: { loading: false, loaded: true, error: null } }));
    } catch (err) {
      if (!mountedRef.current) return;
      setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: false, loaded: true, error: extractApiError(err, 'request failed') } }));
    }
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    await Promise.all([
      readSource('attacks', fetchAttacks, (value) => { setAttacks(value.log); setAttackFeedStatus(value.status); setAttackTotal(value.total); }),
      readSource('lockdown', fetchLockdown, setLockdown),
      readSource('blocked', fetchBlockedIPs, setBlockedIPs),
      readSource('alerts', fetchAlerts, setAlerts),
    ]);
    if (mountedRef.current) setLoading(false);
  }, [readSource]);

  useEffect(() => {
    loadAll();
    const id = setInterval(loadAll, 15_000); // refresh every 15 s
    return () => clearInterval(id);
  }, [loadAll]);

  const handleClearLockdown = async () => {
    setClearingLockdown(true);
    try {
      await clearLockdown();
      setLockdown({ lockdown_active: false });
      setActionMessage('Lockdown cleared successfully.');
    } catch (err) {
      setActionMessage(`Clear lockdown refused or failed: ${extractApiError(err, 'request failed')}`);
    } finally {
      setClearingLockdown(false);
    }
  };

  const handleToggleLockdown = async () => {
    setTogglingLockdown(true);
    try {
      const { adminApi } = await import('../hooks/useApi');
      await adminApi.lockdown(!lockdown.lockdown_active);
      setLockdown({ lockdown_active: !lockdown.lockdown_active });
      setActionMessage(`Lockdown ${lockdown.lockdown_active ? 'disabled' : 'enabled'} successfully.`);
    } catch (err) {
      setActionMessage(`Lockdown change refused or failed: ${extractApiError(err, 'request failed')}`);
    } finally {
      setTogglingLockdown(false);
    }
  };

  const handleUnblockIp = async (ip: string) => {
    setUnblockingIp(ip);
    setUnblockErr(null);
    try {
      const { adminApi } = await import('../hooks/useApi');
      await adminApi.unblockIp(ip);
      setBlockedIPs(prev => prev.filter(b => b !== ip));
      setActionMessage(`${ip} unblocked successfully.`);
    } catch (err) {
      const message = `Unblock ${ip} refused or failed: ${extractApiError(err, 'request failed')}`;
      setUnblockErr(message);
      setActionMessage(message);
    } finally {
      setUnblockingIp(null);
    }
  };

  // Derived stats
  const observedAttackIPs = Object.keys(attacks).length;
  const highSeverity = Object.values(attacks).filter(a => a.severity >= 0.7).length;
  const attackCountKnown = !sourceStates.attacks.error && sourceStates.attacks.loaded && attackFeedStatus === 'active' && attackTotal !== null;
  const attackCountDetail = sourceStates.attacks.error ? 'Data unavailable'
    : attackFeedStatus === 'unwired' ? 'Feed not connected'
    : !attackCountKnown ? 'Count unavailable'
    : highSeverity > 0 ? `${highSeverity} high severity` : undefined;
  const intentCounts = Object.values(attacks).reduce<Record<string, number>>((acc, a) => {
    acc[a.intent] = (acc[a.intent] ?? 0) + 1;
    return acc;
  }, {});

  // The four reads this page already makes, as records: the request that produced each figure,
  // the body as it arrived, then the fields. `useLiveBoard` opens the bodies the page has already
  // received — it makes no second request, so the numbers here cannot disagree with the panels.
  const board = useLiveBoard({
    id: 'security',
    title: 'Security board',
    subtitle: 'the four reads behind these panels',
    sources: [
      { id: 'attacks', label: 'Attack feed', endpoint: '/api/security/attacks' },
      { id: 'lockdown', label: 'Lockdown state', endpoint: '/api/security/lockdown' },
      { id: 'blocked', label: 'Blocked addresses', endpoint: '/api/security/blocked-ips' },
      { id: 'alerts', label: 'Critical alerts', endpoint: '/api/security/alerts',
        note: 'the alerts panel keeps the promise to retry; this record keeps what the server said' },
    ],
  });

  return (
    <PageShell reads={false} width="wide"
        title="Security Operations"
        subtitle="HOPEFXBrain — 24/7 autonomous threat monitoring"
        actions={
          <div style={{ display: 'flex', gap: 8 }}>
            {/* F-35: the label said Dashboard and the click went to the landing page.
                The label was right; the destination was wrong. */}
            <button onClick={() => navigate('/dashboard')}
              style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--info) 12%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <BarChart3 size="1em" aria-hidden /> Dashboard
            </button>
            <button onClick={() => navigate('/audit-log')}
              style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius: 7, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <ClipboardList size="1em" aria-hidden /> Audit Log
            </button>
          </div>
        }
    >

      <div style={{ marginBottom: 20 }}>
        <PayloadWorkspace config={board} testId="security-workspace" height={240} />
      </div>

      {/* Lockdown banner + toggle */}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        {sourceStates.lockdown.loaded && !sourceStates.lockdown.error && lockdown.lockdown_active && (
          <div style={{ ...lockdownBannerStyle, flex: 1 }}>
            <span style={{ fontWeight: 700, fontSize: 'var(--fs-body)'}}>
              <AlertTriangle size="1em" aria-hidden /> FULL LOCKDOWN ACTIVE — Trading paused, IPs blocked
            </span>
            <button style={clearBtnStyle} onClick={handleClearLockdown} disabled={clearingLockdown}>
              {clearingLockdown ? 'Clearing…' : 'Clear Lockdown'}
            </button>
          </div>
        )}
        <button
          onClick={handleToggleLockdown}
          disabled={togglingLockdown || !sourceStates.lockdown.loaded || Boolean(sourceStates.lockdown.error)}
          style={{
            background: lockdown.lockdown_active ? 'var(--gain)' : 'var(--loss)',
            border: `1px solid ${lockdown.lockdown_active ? 'rgb(var(--gain-rgb) / .12)' : 'var(--loss)'}`,
            borderRadius: 8, color: lockdown.lockdown_active ? 'var(--on-gain)' : 'var(--on-danger)',
            cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '8px 18px',
            flexShrink: 0,
          }}
        >
          {togglingLockdown ? '…' : lockdown.lockdown_active ? <><LockOpen size="1em" aria-hidden="true" /> Disable Lockdown</> : <><Lock size="1em" aria-hidden="true" /> Enable Lockdown</>}
        </button>
      </div>

      {/* Error banner */}
      {actionMessage && <div role="status" style={errorBannerStyle}>{actionMessage}</div>}

      {/* KPI strip
          When the fetch failed these counters hold their initial values, which
          are zeros — and a security panel rendering "0 threats · All systems go"
          on data it never received is worse than rendering an error, because it
          reads as an all-clear. Zero is a claim; unknown is the truth. While
          `error` is set every tile shows an em dash and no reassuring subtitle. */}
      <div style={kpiGridStyle}>
        <MetricCard
          label="Total Threats"
          value={attackCountKnown && attackTotal !== null ? attackTotal : '—'}
          delta={attackCountDetail}
          deltaPositive={false}
          icon={<Globe size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Lockdown"
          value={!sourceStates.lockdown.loaded || sourceStates.lockdown.error ? '—' : lockdown.lockdown_active ? 'ACTIVE' : 'Clear'}
          delta={sourceStates.lockdown.error ? 'Data unavailable' : !sourceStates.lockdown.loaded ? 'Status pending' : lockdown.lockdown_active ? 'Trading paused' : 'All systems go'}
          deltaPositive={sourceStates.lockdown.loaded && !sourceStates.lockdown.error && !lockdown.lockdown_active}
          icon={<Lock size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Blocked IPs"
          value={!sourceStates.blocked.loaded || sourceStates.blocked.error ? '—' : blockedIPs.length}
          delta={sourceStates.blocked.error ? 'Data unavailable' : undefined}
          icon={<Ban size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Critical Alerts"
          value={!sourceStates.alerts.loaded || sourceStates.alerts.error ? '—' : alerts.length}
          delta={sourceStates.alerts.error ? 'Data unavailable' : alerts.length > 0 ? 'Requires review' : undefined}
          deltaPositive={sourceStates.alerts.loaded && !sourceStates.alerts.error && alerts.length === 0}
          icon={<Siren size={18} aria-hidden />}
          loading={loading}
        />
      </div>

      {/* Intent breakdown */}
      {observedAttackIPs > 0 && (
        <div style={intentRowStyle}>
          {Object.entries(intentCounts).map(([intent, count]) => (
            <span key={intent} style={intentChipStyle(intent)}>
              {intent}: {count}
            </span>
          ))}
        </div>
      )}

      {/* Main grid: map + fix queue */}
      <div style={mainGridStyle}>
        <div style={{ gridColumn: 'span 2' }}>
          <SecuritySourceNotice label="Attack feed" state={sourceStates.attacks} onRetry={() => void loadAll()} />
          {sourceStates.attacks.loaded && !sourceStates.attacks.error && <GlobalAttackMap attacks={attacks} loading={sourceStates.attacks.loading} height={400} />}
        </div>
        <div style={{ gridColumn: 'span 2' }}>
          <FixApprovalQueue />
        </div>
      </div>

      {/* Bottom row: blocked IPs + alerts */}
      <div style={bottomGridStyle}>
        {/* Blocked IPs */}
        <div style={panelStyle}>
          <div style={panelHeaderStyle}>
            <span style={panelTitleStyle}>Blocked IPs</span>
            <span style={panelCountStyle}>{sourceStates.blocked.loaded && !sourceStates.blocked.error ? blockedIPs.length : '—'}</span>
          </div>
          <SecuritySourceNotice label="Blocked addresses" state={sourceStates.blocked} onRetry={() => void loadAll()} />
          {unblockErr && (
            <div style={{ background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 6, color: 'var(--loss)', fontSize: 'var(--fs-body)', padding: '6px 10px', margin: '0 0 8px' }}>
              {unblockErr}
            </div>
          )}
          {sourceStates.blocked.loaded && !sourceStates.blocked.error && blockedIPs.length === 0 ? (
            <div style={emptyStyle}>No IPs currently blocked</div>
          ) : sourceStates.blocked.loaded && !sourceStates.blocked.error ? (
            <div style={ipListStyle}>
              {blockedIPs.map(ip => (
                <div key={ip} style={{ ...ipRowStyle, justifyContent: 'space-between' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span style={ipTextStyle}>{ip}</span>
                    <span style={blockedBadgeStyle}>blocked</span>
                  </div>
                  <button
                    onClick={() => handleUnblockIp(ip)}
                    disabled={unblockingIp === ip}
                    style={{
                      background: 'transparent', border: '1px solid var(--border-strong)',
                      borderRadius: 5, color: 'var(--text-dim)', cursor: 'pointer',
                      fontSize: 'var(--fs-label)', padding: '2px 8px',
                    }}
                  >
                    {unblockingIp === ip ? '…' : 'Unblock'}
                  </button>
                </div>
              ))}
            </div>
          ) : null}
        </div>

        {/* Critical alerts */}
        <div style={panelStyle}>
          <div style={panelHeaderStyle}>
            <span style={panelTitleStyle}>Critical Alerts</span>
            <span style={panelCountStyle}>{sourceStates.alerts.loaded && !sourceStates.alerts.error ? alerts.length : '—'}</span>
          </div>
          <SecuritySourceNotice label="Critical alerts" state={sourceStates.alerts} onRetry={() => void loadAll()} />
          {sourceStates.alerts.loaded && !sourceStates.alerts.error && alerts.length === 0 ? (
            <div style={emptyStyle}>No critical alerts</div>
          ) : sourceStates.alerts.loaded && !sourceStates.alerts.error ? (
            <div style={ipListStyle}>
              {alerts.slice(0, 20).map((alert, i) => (
                <div key={i} style={alertRowStyle}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span style={{ color: 'var(--loss)', fontSize: 'var(--fs-micro)'}}>⬤</span>
                    <span style={ipTextStyle}>{(alert.type ?? 'unknown').toUpperCase()}</span>
                    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)'}}>{alert.ip}</span>
                  </div>
                  <span style={timeStyle}>
                    {alert.ts ? new Date(alert.ts).toLocaleTimeString() : '—'}
                  </span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </PageShell>
  );
};

// ── Intent chip colour ────────────────────────────────────────────────────────

const INTENT_COLOUR: Record<string, string> = {
  probe: 'var(--warn)',
  bruteforce: 'var(--warn)',
  unknown: 'var(--text-dim)',
  exfil: 'var(--loss)',
  ddos: 'var(--loss)',
};

function intentChipStyle(intent: string): React.CSSProperties {
  const colour = INTENT_COLOUR[intent] ?? 'var(--text-faint)';
  return {
    background: colour + '22',
    border: `1px solid ${colour}`,
    borderRadius: 12,
    color: colour,
    fontSize: 11,
    fontWeight: 700,
    padding: '3px 10px',
    textTransform: 'capitalize',
  };
}

// ── Styles ────────────────────────────────────────────────────────────────────

const lockdownBannerStyle: React.CSSProperties = {
  alignItems: 'center',
  background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))',
  border: '1px solid var(--loss)',
  borderRadius: 8,
  color: 'var(--loss)',
  display: 'flex',
  gap: 16,
  justifyContent: 'space-between',
  padding: '12px 16px',
};

const clearBtnStyle: React.CSSProperties = {
  background: 'var(--loss)',
  border: 'none',
  borderRadius: 6,
  color: 'var(--on-danger)',
  cursor: 'pointer',
  fontSize: 'var(--fs-body)',
  fontWeight: 700,
  padding: '6px 14px',
  flexShrink: 0,
};

const errorBannerStyle: React.CSSProperties = {
  background: 'var(--raised)',
  border: '1px solid var(--warn)',
  borderRadius: 8,
  color: 'var(--warn)',
  fontSize: 'var(--fs-body)',
  padding: '10px 16px',
};

const kpiGridStyle: React.CSSProperties = {
  display: 'grid',
  gap: 12,
  gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
};

const intentRowStyle: React.CSSProperties = {
  display: 'flex',
  flexWrap: 'wrap',
  gap: 8,
};

const mainGridStyle: React.CSSProperties = {
  display: 'grid',
  gap: 16,
  gridTemplateColumns: 'repeat(2, 1fr)',
};

const bottomGridStyle: React.CSSProperties = {
  display: 'grid',
  gap: 16,
  gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))',
};

const panelStyle: React.CSSProperties = {
  background: 'var(--surface, var(--raised))',
  border: '1px solid var(--border, var(--border-strong))',
  borderRadius: 10,
  display: 'flex',
  flexDirection: 'column',
  overflow: 'hidden',
};

const panelHeaderStyle: React.CSSProperties = {
  alignItems: 'center',
  borderBottom: '1px solid var(--border, var(--border-strong))',
  display: 'flex',
  justifyContent: 'space-between',
  padding: '12px 16px',
};

const panelTitleStyle: React.CSSProperties = {
  color: 'var(--text, var(--text-strong))',
  fontSize: 'var(--fs-body)',
  fontWeight: 700,
};

const panelCountStyle: React.CSSProperties = {
  background: 'var(--surface-hover)',
  borderRadius: 10,
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  fontWeight: 700,
  padding: '2px 8px',
};

const emptyStyle: React.CSSProperties = {
  color: 'var(--text-muted)',
  fontSize: 'var(--fs-body)',
  padding: '20px 16px',
  textAlign: 'center',
};

const ipListStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  maxHeight: 280,
  overflowY: 'auto',
};

const ipRowStyle: React.CSSProperties = {
  alignItems: 'center',
  borderBottom: '1px solid var(--border)',
  display: 'flex',
  justifyContent: 'space-between',
  padding: '8px 16px',
};

const alertRowStyle: React.CSSProperties = {
  alignItems: 'center',
  borderBottom: '1px solid var(--border)',
  display: 'flex',
  justifyContent: 'space-between',
  padding: '8px 16px',
};

const ipTextStyle: React.CSSProperties = {
  color: 'var(--text, var(--text-strong))',
  fontFamily: 'monospace',
  fontSize: 'var(--fs-body)',
};

const blockedBadgeStyle: React.CSSProperties = {
  background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))',
  border: '1px solid var(--loss)',
  borderRadius: 10,
  color: 'var(--loss)',
  fontSize: 'var(--fs-micro)',
  fontWeight: 700,
  padding: '2px 7px',
};

const timeStyle: React.CSSProperties = {
  color: 'var(--text-muted)',
  fontSize: 'var(--fs-label)',
  flexShrink: 0,
};

export default SecurityDashboard;
