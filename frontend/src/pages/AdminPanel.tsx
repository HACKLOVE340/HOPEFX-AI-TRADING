/**
 * AdminPanel.tsx
 * Admin landing dashboard — role: admin or superadmin.
 *
 * Sections:
 *   - Platform KPIs (users, trades, revenue, uptime)
 *   - Active system alerts
 *   - Recent audit events
 *   - Quick-action links to sub-sections
 *
 * Backend endpoints:
 *   GET /api/admin/overview
 *   GET /api/admin/audit-log?limit=8
 *   GET /api/admin/alerts
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, superadminApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { Spinner } from '../components/Spinner';
import { AlertTriangle, Check, CircleDot, RadioTower, Search, Settings, Shield, Stethoscope, Tag, Wrench, Zap } from 'lucide-react';
// ── Maintenance / Broadcast types ─────────────────────────────────────────────

interface MaintenanceStatus {
  maintenance_mode: boolean;
  maintenance_message: string;
}

type MaintenanceReadState = 'loading' | 'ready' | 'error';

interface BroadcastForm {
  title: string;
  body: string;
  type: 'info' | 'warning' | 'success' | 'error';
}

// ── Types ─────────────────────────────────────────────────────────────────────

interface AdminOverview {
  total_users: number;
  active_users_24h: number;
  total_trades_today: number;
  open_positions: number;
  revenue_today_usd: number;
  revenue_mtd_usd: number;
  platform_uptime_pct: number;
  active_subscriptions: number;
  pending_withdrawals: number;
  flagged_accounts: number;
  ml_model_accuracy: number;
  ws_connections: number;
}

interface AuditEvent {
  event_id: string;
  user_id: string;
  event_type: string;
  detail: string;
  ip_address: string;
  created_at: string;
}

interface AdminAlert {
  id: string;
  severity: 'critical' | 'warning' | 'info';
  title: string;
  message: string;
  created_at: string;
  resolved: boolean;
}
type AdminSourceKey = 'overview' | 'audit' | 'alerts';
type AdminSourceState = { loading: boolean; loaded: boolean; error: string | null };
const initialAdminSourceStates: Record<AdminSourceKey, AdminSourceState> = {
  overview: { loading: true, loaded: false, error: null },
  audit: { loading: true, loaded: false, error: null },
  alerts: { loading: true, loaded: false, error: null },
};

// ── Helpers ───────────────────────────────────────────────────────────────────

const fmtUSD = (n: number) =>
  !Number.isFinite(n)
    ? '—'
    : n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(2)}M`
    : n >= 1_000
    ? `$${(n / 1_000).toFixed(1)}K`
    : `$${n.toFixed(2)}`;

const fmtDate = (iso: string) => {
  try {
    return new Date(iso).toLocaleString('en-US', {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    });
  } catch {
    return iso;
  }
};

const severityColor = (sev: string) =>
  sev === 'critical' ? 'var(--loss)' : sev === 'warning' ? 'var(--warn)' : 'var(--focus)';

const eventColor = (type: string) => {
  const t = (type ?? '').toLowerCase();
  if (t.includes('fail') || t.includes('ban') || t.includes('block')) return 'var(--loss)';
  if (t.includes('warn') || t.includes('withdraw')) return 'var(--warn)';
  if (t.includes('trade') || t.includes('signal')) return 'var(--focus)';
  return 'var(--text-muted)';
};

const AdminSourceNotice: React.FC<{ label: string; state: AdminSourceState; onRetry: () => void }> = ({ label, state, onRetry }) => {
  if (state.loading && !state.loaded) return <div role="status" style={{ color: 'var(--text-muted)', padding: 16 }}>Loading {label.toLowerCase()}…</div>;
  if (!state.error) return null;
  return (
    <div role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 14px', color: 'var(--loss)', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 7 }}>
      <span>{label} unavailable: {state.error}</span>
      <button onClick={onRetry} style={{ padding: '4px 10px', background: 'transparent', border: '1px solid var(--loss)', borderRadius: 5, color: 'var(--loss)', cursor: 'pointer', fontWeight: 700 }}>Retry {label}</button>
    </div>
  );
};

// ── Sub-components ────────────────────────────────────────────────────────────

const KpiCard: React.FC<{
  label: string; value: string; sub?: React.ReactNode; accent?: string;
}> = ({ label, value, sub, accent }) => (
  <div style={{
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
    padding: '18px 20px', borderTop: accent ? `3px solid ${accent}` : undefined,
  }}>
    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 6 }}>
      {label}
    </div>
    <div style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, color: 'var(--text-strong)', lineHeight: 1 }}>{value}</div>
    {sub && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 4 }}>{sub}</div>}
  </div>
);

const QuickAction: React.FC<{
  icon: React.ReactNode; label: string; desc: string; path: string; onClick: (p: string) => void;
}> = ({ icon, label, desc, path, onClick }) => (
  <button
    onClick={() => onClick(path)}
    style={{
      background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8,
      padding: '14px 16px', cursor: 'pointer', textAlign: 'left', color: 'var(--text-strong)',
      transition: 'border-color 0.15s, background 0.15s',
    }}
    onMouseEnter={e => {
      (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--link)';
      (e.currentTarget as HTMLButtonElement).style.background = 'var(--border-strong)';
    }}
    onMouseLeave={e => {
      (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-strong)';
      (e.currentTarget as HTMLButtonElement).style.background = '#0f172a';
    }}
  >
    <div style={{ fontSize: 'var(--fs-head)', marginBottom: 6 }}>{icon}</div>
    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 2 }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{desc}</div>
  </button>
);

// ── Maintenance + Broadcast Panel ─────────────────────────────────────────────

const MaintenanceBroadcastPanel: React.FC = () => {
  const [maint, setMaint] = useState<MaintenanceStatus>({ maintenance_mode: false, maintenance_message: '' });
  const [maintenanceRead, setMaintenanceRead] = useState<MaintenanceReadState>('loading');
  const [broadcast, setBroadcast] = useState<BroadcastForm>({ title: '', body: '', type: 'info' });
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  const readMaintenance = useCallback(async () => {
    setMaintenanceRead('loading');
    try {
      const response = await api.get<MaintenanceStatus>('/admin/settings/system');
      setMaint({
        maintenance_mode: Boolean(response.data.maintenance_mode),
        maintenance_message: String(response.data.maintenance_message ?? ''),
      });
      setMaintenanceRead('ready');
    } catch {
      setMaintenanceRead('error');
    }
  }, []);

  useEffect(() => {
    void readMaintenance();
  }, [readMaintenance]);

  const flash = (msg: string) => {
    setStatusMsg(msg);
    setTimeout(() => setStatusMsg(''), 4000);
  };

  const toggleMaintenance = async () => {
    setSaving(true);
    try {
      await api.post('/admin/settings/system', {
        maintenance_mode: !maint.maintenance_mode,
        maintenance_message: maint.maintenance_message,
      });
      setMaint(m => ({ ...m, maintenance_mode: !m.maintenance_mode }));
      flash(`Maintenance mode ${!maint.maintenance_mode ? 'enabled' : 'disabled'}`);
    } catch {
      flash('Failed — check superadmin privileges');
    } finally {
      setSaving(false);
    }
  };

  const sendBroadcast = async () => {
    if (!broadcast.title || !broadcast.body) return;
    setSaving(true);
    try {
      await superadminApi.broadcastMessage(broadcast);
      setBroadcast({ title: '', body: '', type: 'info' });
      flash('Broadcast sent to all active users');
    } catch {
      flash('Broadcast failed — check superadmin privileges');
    } finally {
      setSaving(false);
    }
  };

  const inputStyle: React.CSSProperties = {
    width: '100%', padding: '8px 12px', background: 'var(--surface)',
    border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)',
    fontSize: 13, boxSizing: 'border-box', outline: 'none', fontFamily: 'inherit',
  };

  const BROADCAST_COLORS: Record<string, string> = {
    info: 'var(--link)', warning: 'var(--warn)', success: 'var(--gain)', error: 'var(--loss)',
  };

  return (
    <div style={{ margin: '0 24px 24px', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
      {/* Maintenance mode */}
      <div style={{ background: 'var(--raised)', border: `1px solid ${maintenanceRead === 'ready' && maint.maintenance_mode ? 'var(--warn)' : 'var(--border-strong)'}`, borderRadius: 10, padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <div>
            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}><Wrench size="1em" aria-hidden /> Maintenance Mode</div>
            <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>
              {maintenanceRead === 'loading'
                ? 'Loading current platform state…'
                : maintenanceRead === 'error'
                ? 'Current platform state unavailable'
                : maint.maintenance_mode
                ? <><AlertTriangle size="1em" aria-hidden /> ACTIVE — users see downtime page</>
                : 'Platform is live'}
            </div>
          </div>
          <div style={{
            padding: '3px 10px', borderRadius: 20, fontSize: 'var(--fs-label)', fontWeight: 700,
            background: maintenanceRead === 'ready' && maint.maintenance_mode ? 'color-mix(in srgb, var(--warn) 13%, var(--surface))' : 'color-mix(in srgb, var(--text-muted) 13%, var(--surface))',
            color: maintenanceRead === 'ready' && maint.maintenance_mode ? 'var(--warn)' : 'var(--text-muted)',
            border: `1px solid ${maintenanceRead === 'ready' && maint.maintenance_mode ? 'rgb(var(--warn-rgb) / 0.25)' : 'rgb(var(--border-strong) / 0.5)'}`,
          }}>
            {maintenanceRead === 'ready' ? (maint.maintenance_mode ? 'ON' : 'OFF') : '—'}
          </div>
        </div>
        <div style={{ marginBottom: 12 }}>
          <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 5 }}>Message shown to users</label>
          <input aria-label="We're performing scheduled maintenance. Back shortly"
            style={inputStyle}
            value={maint.maintenance_message}
            onChange={e => setMaint(m => ({ ...m, maintenance_message: e.target.value }))}
            placeholder="We're performing scheduled maintenance. Back shortly."
          />
        </div>
        {maintenanceRead === 'loading' && <div role="status" style={{ color: 'var(--text-muted)', marginTop: 10 }}>Reading maintenance state…</div>}
        {maintenanceRead === 'error' && (
          <div role="alert" style={{ color: 'var(--loss)', marginTop: 10 }}>
            Could not read the current maintenance state. Controls are disabled until it is verified.
            <button type="button" onClick={() => void readMaintenance()} style={{ display: 'block', marginTop: 8, padding: '5px 10px', borderRadius: 5, border: '1px solid var(--loss)', background: 'transparent', color: 'var(--loss)', cursor: 'pointer', fontWeight: 700 }}>Retry maintenance read</button>
          </div>
        )}
        {maintenanceRead === 'ready' && <button
          onClick={toggleMaintenance}
          disabled={saving}
          style={{
            width: '100%', padding: '9px 16px', borderRadius: 7, cursor: 'pointer',
            fontSize: 'var(--fs-body)', fontWeight: 700, border: 'none', fontFamily: 'inherit',
            background: maint.maintenance_mode ? 'var(--gain)' : 'var(--warn)',
            // F-122: body ink (#23211c) on --warn measured 2.90:1. A solid
            // fill carries its own on-colour, and the two states differ.
            color: maint.maintenance_mode ? 'var(--on-gain)' : 'var(--on-warn)',
            opacity: saving ? 0.7 : 1,
          }}
        >
          {maint.maintenance_mode
            ? <><Check size="1em" aria-hidden /> Disable Maintenance Mode</>
            : <><Wrench size="1em" aria-hidden /> Enable Maintenance Mode</>}
        </button>}
      </div>

      {/* Broadcast */}
      <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 20 }}>
        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 14 }}><RadioTower size="1em" aria-hidden /> Broadcast Message</div>
        <div style={{ marginBottom: 10 }}>
          <label id="adminpanel-title-label" htmlFor="adminpanel-title" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 5 }}>Title</label>
          <input id="adminpanel-title" aria-labelledby="adminpanel-title-label" style={inputStyle} value={broadcast.title} onChange={e => setBroadcast(b => ({ ...b, title: e.target.value }))} placeholder="Important update" />
        </div>
        <div style={{ marginBottom: 10 }}>
          <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 5 }}>Message</label>
          <textarea aria-label="Message to send to all active users"
            style={{ ...inputStyle, resize: 'vertical' as const }}
            rows={3}
            value={broadcast.body}
            onChange={e => setBroadcast(b => ({ ...b, body: e.target.value }))}
            placeholder="Message to send to all active users…"
          />
        </div>
        <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          {(['info', 'warning', 'success', 'error'] as const).map(t => (
            <button key={t} onClick={() => setBroadcast(b => ({ ...b, type: t }))}
              // The chosen message type was carried by colour alone; pressing the
              // already-chosen one therefore looked like a control that did nothing.
              aria-pressed={broadcast.type === t} style={{
              flex: 1, padding: '5px 0', borderRadius: 5, cursor: 'pointer', fontSize: 'var(--fs-micro)', fontWeight: 700,
              border: `1px solid ${broadcast.type === t ? BROADCAST_COLORS[t] : 'var(--border-strong)'}`,
              background: broadcast.type === t ? `${BROADCAST_COLORS[t]}20` : 'transparent',
              color: broadcast.type === t ? BROADCAST_COLORS[t] : 'var(--text-faint)',
              fontFamily: 'inherit', textTransform: 'uppercase',
            }}>{t}</button>
          ))}
        </div>
        <button
          onClick={sendBroadcast}
          disabled={saving || !broadcast.title || !broadcast.body}
          style={{
            width: '100%', padding: '9px 16px', borderRadius: 7, cursor: 'pointer',
            fontSize: 'var(--fs-body)', fontWeight: 700, border: 'none', fontFamily: 'inherit',
            background: 'var(--accent)', color: 'var(--accent-ink)',
            opacity: (saving || !broadcast.title || !broadcast.body) ? 0.5 : 1,
          }}
        >
          <RadioTower size="1em" aria-hidden /> Send to All Users
        </button>
      </div>

      {statusMsg && (
        <div style={{
          gridColumn: '1 / -1',
          padding: '10px 14px', borderRadius: 7, fontSize: 'var(--fs-body)', fontWeight: 600,
          background: statusMsg.includes('failed') || statusMsg.includes('Failed') ? 'var(--loss)' : 'var(--gain)',
          color: statusMsg.includes('failed') || statusMsg.includes('Failed') ? 'var(--on-danger)' : 'var(--on-gain)',
        }}>
          {statusMsg}
        </div>
      )}
    </div>
  );
};

// ── Main ──────────────────────────────────────────────────────────────────────

const AdminPanel: React.FC = () => {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [alerts, setAlerts] = useState<AdminAlert[]>([]);
  const [loading, setLoading] = useState(true);
  const [sourceStates, setSourceStates] = useState(initialAdminSourceStates);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const [readStamp, setReadStamp] = useState({ n: 0, at: '' });
  const readSource = useCallback(async <T,>(key: AdminSourceKey, request: () => Promise<{ data: T }>, onSuccess: (data: T) => void) => {
    setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: true, error: null } }));
    try {
      const response = await request();
      if (!mountedRef.current) return;
      onSuccess(response.data);
      setSourceStates((current) => ({ ...current, [key]: { loading: false, loaded: true, error: null } }));
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: false, loaded: true, error: extractApiError(err, 'request failed') } }));
    }
  }, []);
  const load = useCallback(async () => {
    setLoading(true);
    await Promise.all([
      readSource('overview', () => api.get<AdminOverview>('/admin/overview'), setOverview),
      readSource('audit', () => api.get<{ events: AuditEvent[] }>('/admin/audit-log?limit=8'), (data) => setAuditEvents(data.events ?? [])),
      readSource('alerts', () => api.get<{ alerts: AdminAlert[] }>('/admin/alerts'), (data) => setAlerts(data.alerts ?? [])),
    ]);
    if (mountedRef.current) setLoading(false);
  }, [readSource]);

  useEffect(() => {
    load();
    const id = setInterval(load, 30_000);
    return () => clearInterval(id);
  }, [load]);

  const go = (path: string) => navigate(path);
  const activeAlerts = alerts.filter(a => !a.resolved);

  const sectionStyle: React.CSSProperties = {
    margin: '0 24px 24px',
    background: 'var(--raised)',
    border: '1px solid var(--border-strong)',
    borderRadius: 10,
    overflow: 'hidden',
  };
  const sectionHeader: React.CSSProperties = {
    padding: '14px 20px',
    borderBottom: '1px solid var(--border-strong)',
    fontSize: 13, fontWeight: 700, color: 'var(--text-dim)',
    textTransform: 'uppercase', letterSpacing: '0.06em',
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
  };
  const rowStyle: React.CSSProperties = {
    display: 'flex', alignItems: 'center', gap: 12,
    padding: '12px 20px', borderBottom: '1px solid var(--hairline)', fontSize: 13,
  };

  // What this console read, as records: the overview, the last eight audit events, the alerts and
  // the maintenance state. A refused read here is the difference between "no alerts" and "the
  // alerts endpoint did not answer".
  const board = useLiveBoard({
    id: 'admin',
    title: 'Admin board',
    sources: [
      { id: 'overview', label: 'Platform overview', endpoint: '/api/admin/overview' },
      { id: 'audit', label: 'Audit events', endpoint: '/api/admin/audit-log' },
      { id: 'alerts', label: 'Admin alerts', endpoint: '/api/admin/alerts' },
      { id: 'system', label: 'Maintenance state', endpoint: '/api/admin/settings/system' },
    ],
  });

  return (
    <PageShell reads={false} width="wide"
        title="Admin Panel"
        subtitle="Platform operations, user management, and system health"
        actions={
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <button
            onClick={() => {
              // The fetch may return the same records; the read still happened.
              setReadStamp((s) => ({ n: s.n + 1, at: new Date().toLocaleTimeString() }));
              void load();
            }}
            style={{ background: 'var(--accent-soft)', border: '1px solid var(--focus)', borderRadius: 6, color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer', padding: '6px 14px', fontWeight: 600 }}
          >
            ↻ Refresh
          </button>
          <span data-testid="admin-read-stamp" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', whiteSpace: 'nowrap' }}>
            {readStamp.n ? `read ${readStamp.n} · last at ${readStamp.at}` : 'not re-read yet'}
          </span>
          </span>
        }
    >

      <div style={{ marginBottom: 18 }}><PayloadWorkspace config={board} testId="admin-workspace" height={210} /></div>
      {loading && !overview ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}><Spinner /></div>
      ) : (
        <>
          {/* KPI Grid */}
          <div style={{ padding: '0 24px 16px' }}><AdminSourceNotice label="Platform overview" state={sourceStates.overview} onRetry={() => void load()} /></div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 16, padding: '0 24px 24px' }}>
            <KpiCard label="Total Users"      value={overview ? overview.total_users.toLocaleString() : '—'}          sub={overview ? `${overview.active_users_24h} active (24h)` : undefined}                                accent='var(--link)' />
            <KpiCard label="Trades Today"     value={overview ? overview.total_trades_today.toLocaleString() : '—'}    sub={overview ? `${overview.open_positions} open positions` : undefined}                              accent="var(--gain)" />
            <KpiCard label="Revenue Today"    value={overview ? fmtUSD(overview.revenue_today_usd) : '—'}              sub={overview ? `MTD: ${fmtUSD(overview.revenue_mtd_usd)}` : undefined}                               accent="var(--warn)" />
            <KpiCard label="Active Subs"      value={overview ? overview.active_subscriptions.toLocaleString() : '—'}  sub={overview ? `${overview.pending_withdrawals} pending withdrawals` : undefined}                    accent='var(--accent)' />
            <KpiCard label="Platform Uptime"  value={overview && Number.isFinite(overview.platform_uptime_pct) ? `${overview.platform_uptime_pct.toFixed(2)}%` : '—'}   sub={overview ? `${overview.ws_connections} WS connections` : undefined}                              accent='var(--link)' />
            <KpiCard label="ML Accuracy"      value={overview && Number.isFinite(overview.ml_model_accuracy) ? `${(overview.ml_model_accuracy * 100).toFixed(1)}%` : '—'} sub={overview && overview.flagged_accounts > 0 ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><AlertTriangle size="1em" aria-hidden="true" />{`${overview.flagged_accounts} flagged`}</span> : 'No flagged accounts'} accent={overview && overview.flagged_accounts > 0 ? 'var(--loss)' : 'var(--gain)'} />
          </div>

          {/* Active Alerts */}
          <div style={{ padding: '0 24px 16px' }}><AdminSourceNotice label="Admin alerts" state={sourceStates.alerts} onRetry={() => void load()} /></div>
          {sourceStates.alerts.loaded && !sourceStates.alerts.error && activeAlerts.length > 0 && (
            <div style={sectionStyle}>
              <div style={sectionHeader}>
                <span><AlertTriangle size="1em" aria-hidden /> Active Alerts</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)' }}>{activeAlerts.length} unresolved</span>
              </div>
              {activeAlerts.map(alert => (
                <div key={alert.id} style={{ ...rowStyle, borderLeft: `3px solid ${severityColor(alert.severity)}`, background: `${severityColor(alert.severity)}08` }}>
                  <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 6px', borderRadius: 4, background: `${severityColor(alert.severity)}20`, color: severityColor(alert.severity), textTransform: 'uppercase', flexShrink: 0 }}>
                    {alert.severity}
                  </span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{alert.title}</div>
                    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 2 }}>{alert.message}</div>
                  </div>
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{fmtDate(alert.created_at)}</span>
                </div>
              ))}
            </div>
          )}

          {/* Recent Audit Events */}
          <div style={sectionStyle}>
            <div style={sectionHeader}>
              <span><Search size="1em" aria-hidden /> Recent Audit Events</span>
              {/* The label named an action, not the page it opens (F-35's rule). */}
              <button
                onClick={() => go('/audit')}
                aria-label="View all — opens the Audit Log"
                style={{ background: 'transparent', border: 'none', color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer', fontWeight: 600 }}
              >
                View all →
              </button>
            </div>
            <AdminSourceNotice label="Audit events" state={sourceStates.audit} onRetry={() => void load()} />
            {sourceStates.audit.loaded && !sourceStates.audit.error && auditEvents.length === 0 ? (
              <div style={{ padding: '24px 20px', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No recent audit events.</div>
            ) : sourceStates.audit.loaded && !sourceStates.audit.error ? auditEvents.map(ev => (
              <div key={ev.event_id} style={rowStyle}>
                <span style={{ width: 8, height: 8, borderRadius: '50%', background: eventColor(ev.event_type), flexShrink: 0 }} />
                <span style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: eventColor(ev.event_type), minWidth: 160, flexShrink: 0 }}>{ev.event_type}</span>
                <span style={{ flex: 1, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{ev.detail}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{ev.ip_address}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{fmtDate(ev.created_at)}</span>
              </div>
            )) : null}
          </div>

          {/* Maintenance Mode + Broadcast */}
          <div style={{ margin: '0 24px', marginBottom: 8 }}>
            <div style={{ ...sectionHeader, background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: '10px 10px 0 0', padding: '14px 20px' }}>
              <span><Settings size="1em" aria-hidden /> Platform Controls</span>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Maintenance mode & user broadcasts</span>
            </div>
          </div>
          <MaintenanceBroadcastPanel />

          {/* Quick Actions */}
          <div style={sectionStyle}>
            <div style={sectionHeader}>Quick Actions</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 12, padding: '16px 20px' }}>
              <QuickAction icon={<Search size={18} aria-hidden />} label="Audit Log"      desc="Browse all platform events"       path="/audit"      onClick={go} />
              <QuickAction icon={<Shield size={18} aria-hidden />} label="Security Ops"   desc="Threats, IPs, sessions"           path="/security"   onClick={go} />
              <QuickAction icon={<Stethoscope size={18} aria-hidden />} label="Auto-Heal"      desc="Self-healing & circuit breakers"  path="/auto-heal"  onClick={go} />
              <QuickAction icon={<Tag size={18} aria-hidden />} label="Whitelabel"     desc="Branding & tenant config"         path="/whitelabel" onClick={go} />
              <QuickAction icon={<CircleDot size={18} aria-hidden />} label="System Status"  desc="Health & uptime"                  path="/status"     onClick={go} />
              <QuickAction icon={<Zap size={18} aria-hidden />} label="Super Admin"    desc="Master control panel"             path="/superadmin" onClick={go} />
            </div>
          </div>
        </>
      )}
    </PageShell>
  );
};

export default AdminPanel;
