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

import { useConfirm } from '../components/ConfirmDialog';
import { CONTROL_CONFIRMS } from '../lib/controlConfirms';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, superadminApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { Spinner } from '../components/Spinner';
import { ErrorBanner } from '../components/ErrorBanner';
import { AlertTriangle, Check, CircleDot, RadioTower, Search, Settings, Shield, Stethoscope, Tag, Wrench, Zap } from 'lucide-react';
// ── Maintenance / Broadcast types ─────────────────────────────────────────────

interface MaintenanceStatus {
  maintenance_mode: boolean;
  maintenance_message: string;
}

interface BroadcastForm {
  title: string;
  body: string;
  type: 'info' | 'warning' | 'success' | 'error';
}

// ── Types ─────────────────────────────────────────────────────────────────────

// Every figure is null when the server did not measure it (pull request 428); then
// `unmeasured` names it and `unmeasured_reasons[field]` says why.
interface AdminOverview {
  total_users: number | null;
  active_users_24h: number | null;
  total_trades_today: number | null;
  open_positions: number | null;
  revenue_today_usd: number | null;
  revenue_mtd_usd: number | null;
  /** null: the API has no availability probe, so uptime is not reported. */
  platform_uptime_pct: number | null;
  active_subscriptions: number | null;
  pending_withdrawals: number | null;
  flagged_accounts: number | null;
  ml_model_accuracy: number | null;
  ws_connections: number | null;
  /** Fields the API could not measure; never show them as real counts. */
  unmeasured?: string[];
  unmeasured_reasons?: Record<string, string>;
}

type OverviewField = Exclude<keyof AdminOverview, 'unmeasured' | 'unmeasured_reasons'>;

/** The figure, or null when the server did not measure it (null, non-finite, or listed in `unmeasured`). */
export function measuredFigure(ov: AdminOverview | null, field: OverviewField): number | null {
  if (!ov) return null;
  const v = ov[field];
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  if (ov.unmeasured?.includes(field)) return null;
  return v;
}

/** Why the server did not measure `field`, in its own words when it gave them. */
export function unmeasuredReason(ov: AdminOverview | null, field: OverviewField, fallback = 'not measured by the server'): string {
  return ov?.unmeasured_reasons?.[field] || fallback;
}

/** Shape sent by `api/admin.py::_normalise_audit_row` / `_normalise_audit_dict`. */
interface AuditEvent {
  id?: string;
  /** Legacy name; the serializer sends `id`. */
  event_id?: string;
  user_id: string | null;
  event_type: string;
  /** Usually a JSON string (`data_json`), sometimes plain text, sometimes null. */
  detail: string | Record<string, unknown> | null;
  ip_address: string | null;
  timestamp?: string | null;
  /** Legacy name; the serializer sends `timestamp`. */
  created_at?: string | null;
}

/** One line from an audit `detail`: `key: value · key: value`, never raw JSON. */
export function summariseAuditDetail(detail: AuditEvent['detail']): string {
  if (detail == null || detail === '') return '';
  let obj: unknown = detail;
  if (typeof detail === 'string') {
    const t = detail.trim();
    if (!(t.startsWith('{') || t.startsWith('['))) return detail;
    try { obj = JSON.parse(t); } catch { return detail; }
  }
  if (Array.isArray(obj)) return `${obj.length} item${obj.length === 1 ? '' : 's'}`;
  if (obj && typeof obj === 'object') {
    const parts = Object.entries(obj as Record<string, unknown>)
      .filter(([, v]) => v !== null && v !== undefined && typeof v !== 'object')
      .slice(0, 4)
      .map(([k, v]) => `${k}: ${String(v)}`);
    return parts.join(' · ');
  }
  return String(obj);
}

interface AdminAlert {
  id: string;
  severity: 'critical' | 'warning' | 'info';
  title: string;
  message: string;
  created_at: string;
  resolved: boolean;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const fmtUSD = (n: number | null) =>
  n == null || !Number.isFinite(n)
    ? '—'
    : n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(2)}M`
    : n >= 1_000
    ? `$${(n / 1_000).toFixed(1)}K`
    : `$${n.toFixed(2)}`;

const fmtDate = (iso: string | null | undefined) => {
  // `new Date(undefined)` does not throw — it prints "Invalid Date" (A-01).
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('en-US', {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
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

// ── Sub-components ────────────────────────────────────────────────────────────

const KpiCard: React.FC<{
  /** valueTitle: why the value is "—" (the server's reason), shown on hover. */
  label: string; value: string; sub?: React.ReactNode; accent?: string; valueTitle?: string;
}> = ({ label, value, sub, accent, valueTitle }) => (
  <div style={{
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
    padding: '18px 20px', borderTop: accent ? `3px solid ${accent}` : undefined,
  }}>
    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 'var(--space-6)' }}>
      {label}
    </div>
    <div title={valueTitle} style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, color: 'var(--text-strong)', lineHeight: 1 }}>{value}</div>
    {sub && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-4)' }}>{sub}</div>}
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
      (e.currentTarget as HTMLButtonElement).style.background = 'var(--raised)';
    }}
  >
    <div style={{ fontSize: 'var(--fs-head)', marginBottom: 'var(--space-6)' }}>{icon}</div>
    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-2)' }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{desc}</div>
  </button>
);

// ── Maintenance + Broadcast Panel ─────────────────────────────────────────────

const MaintenanceBroadcastPanel: React.FC = () => {
  const confirm = useConfirm();
  const [maint, setMaint] = useState<MaintenanceStatus>({ maintenance_mode: false, maintenance_message: '' });
  const [broadcast, setBroadcast] = useState<BroadcastForm>({ title: '', body: '', type: 'info' });
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  useEffect(() => {
    api.get<MaintenanceStatus>('/admin/settings/system')
      .then(r => setMaint({
        maintenance_mode: Boolean(r.data.maintenance_mode),
        maintenance_message: String(r.data.maintenance_message ?? ''),
      }))
      .catch(() => {/* non-fatal */});
  }, []);

  const flash = (msg: string) => {
    setStatusMsg(msg);
    setTimeout(() => setStatusMsg(''), 4000);
  };

  const toggleMaintenance = async () => {
    if (!(await confirm(maint.maintenance_mode ? CONTROL_CONFIRMS.maintenanceOff : CONTROL_CONFIRMS.maintenanceOn))) return;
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
    fontSize: 'var(--fs-body)', boxSizing: 'border-box', outline: 'none', fontFamily: 'inherit',
  };

  const BROADCAST_COLORS: Record<string, string> = {
    info: 'var(--link)', warning: 'var(--warn)', success: 'var(--gain)', error: 'var(--loss)',
  };

  return (
    <div style={{ margin: '0 24px 24px', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-16)' }}>
      {/* Maintenance mode */}
      <div style={{ background: 'var(--raised)', border: `1px solid ${maint.maintenance_mode ? 'var(--warn)' : 'var(--border-strong)'}`, borderRadius: 10, padding: 'var(--space-20)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-14)' }}>
          <div>
            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}><Wrench size="1em" aria-hidden /> Maintenance Mode</div>
            <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
              {maint.maintenance_mode
                ? <><AlertTriangle size="1em" aria-hidden /> ACTIVE — users see downtime page</>
                : 'Platform is live'}
            </div>
          </div>
          <div style={{
            padding: '3px 10px', borderRadius: 20, fontSize: 'var(--fs-label)', fontWeight: 700,
            background: maint.maintenance_mode ? 'color-mix(in srgb, var(--warn) 13%, var(--surface))' : 'color-mix(in srgb, var(--gain) 13%, var(--surface))',
            color: maint.maintenance_mode ? 'var(--warn)' : 'var(--gain)',
            border: `1px solid ${maint.maintenance_mode ? 'rgb(var(--warn-rgb) / 0.25)' : 'rgb(var(--gain-rgb) / 0.25)'}`,
          }}>
            {maint.maintenance_mode ? 'ON' : 'OFF'}
          </div>
        </div>
        <div style={{ marginBottom: 'var(--space-12)' }}>
          <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 'var(--space-5)' }}>Message shown to users</label>
          <input aria-label="We're performing scheduled maintenance. Back shortly"
            style={inputStyle}
            value={maint.maintenance_message}
            onChange={e => setMaint(m => ({ ...m, maintenance_message: e.target.value }))}
            placeholder="We're performing scheduled maintenance. Back shortly."
          />
        </div>
        <button
          onClick={toggleMaintenance}
          disabled={saving}
          style={{
            width: '100%', padding: '9px 16px', borderRadius: 7, cursor: 'pointer',
            fontSize: 'var(--fs-body)', fontWeight: 700, border: 'none', fontFamily: 'inherit',
            background: maint.maintenance_mode ? 'var(--gain)' : 'var(--warn)',
            color: 'var(--text)', opacity: saving ? 0.7 : 1,
          }}
        >
          {maint.maintenance_mode
            ? <><Check size="1em" aria-hidden /> Disable Maintenance Mode</>
            : <><Wrench size="1em" aria-hidden /> Enable Maintenance Mode</>}
        </button>
      </div>

      {/* Broadcast */}
      <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 'var(--space-20)' }}>
        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-14)' }}><RadioTower size="1em" aria-hidden /> Broadcast Message</div>
        <div style={{ marginBottom: 'var(--space-10)' }}>
          <label id="adminpanel-title-label" htmlFor="adminpanel-title" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 'var(--space-5)' }}>Title</label>
          <input id="adminpanel-title" aria-labelledby="adminpanel-title-label" style={inputStyle} value={broadcast.title} onChange={e => setBroadcast(b => ({ ...b, title: e.target.value }))} placeholder="Important update" />
        </div>
        <div style={{ marginBottom: 'var(--space-10)' }}>
          <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'block', marginBottom: 'var(--space-5)' }}>Message</label>
          <textarea aria-label="Message to send to all active users"
            style={{ ...inputStyle, resize: 'vertical' as const }}
            rows={3}
            value={broadcast.body}
            onChange={e => setBroadcast(b => ({ ...b, body: e.target.value }))}
            placeholder="Message to send to all active users…"
          />
        </div>
        <div style={{ display: 'flex', gap: 'var(--space-8)', marginBottom: 'var(--space-12)' }}>
          {(['info', 'warning', 'success', 'error'] as const).map(t => (
            <button key={t} onClick={() => setBroadcast(b => ({ ...b, type: t }))} style={{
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
          color: statusMsg.includes('failed') || statusMsg.includes('Failed') ? 'var(--loss)' : 'var(--gain)',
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
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  // `/admin/overview` defaults ml_model_accuracy to 0.0 and keeps it when no
  // evaluation exists, so 0 cannot be told from "never measured" (A-01).
  const fig = (f: OverviewField) => measuredFigure(overview, f);
  const why = (f: OverviewField, fallback?: string) => unmeasuredReason(overview, f, fallback);
  /** A sub-label: the measured text, or "Unavailable — <reason>". */
  const subOf = (f: OverviewField, text: (n: number) => string, fallback?: string) => {
    if (!overview) return undefined;
    const n = fig(f);
    return n == null ? `Unavailable — ${why(f, fallback)}` : text(n);
  };
  /** A main value: the measured text, or "—" whose title is the reason. */
  const valueOf = (f: OverviewField, text: (n: number) => string) => {
    const n = fig(f);
    return n == null
      ? { value: '—', valueTitle: overview ? why(f) : undefined }
      : { value: text(n), valueTitle: undefined };
  };
  // An accuracy of exactly 0 is the old "no evaluation" default, not a reading.
  const mlAccuracy = fig('ml_model_accuracy');
  const mlAccuracyMeasured = mlAccuracy != null && mlAccuracy > 0;
  const flagged = fig('flagged_accounts');
  const flaggedMeasured = flagged != null;

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [ovRes, auditRes, alertsRes] = await Promise.allSettled([
        api.get<AdminOverview>('/admin/overview'),
        api.get<{ events: AuditEvent[] }>('/admin/audit-log?limit=8'),
        api.get<{ alerts: AdminAlert[] }>('/admin/alerts'),
      ]);
      if (!mountedRef.current) return;
      if (ovRes.status === 'fulfilled') setOverview(ovRes.value.data);
      if (auditRes.status === 'fulfilled') setAuditEvents(auditRes.value.data.events ?? []);
      if (alertsRes.status === 'fulfilled') setAlerts(alertsRes.value.data.alerts ?? []);
      if (ovRes.status === 'rejected') setError('Failed to load admin overview.');
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(err, 'Unknown error'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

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
    fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)',
    textTransform: 'uppercase', letterSpacing: '0.06em',
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
  };
  const rowStyle: React.CSSProperties = {
    display: 'flex', alignItems: 'center', gap: 'var(--space-12)',
    padding: '12px 20px', borderBottom: '1px solid var(--hairline)', fontSize: 'var(--fs-body)',
  };

  return (
    <PageShell width="wide"
        title="Admin Panel"
        subtitle="Platform operations, user management, and system health"
        actions={
          <button
            onClick={load}
            style={{ background: 'var(--accent-soft)', border: '1px solid var(--focus)', borderRadius: 6, color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer', padding: '6px 14px', fontWeight: 600 }}
          >
            ↻ Refresh
          </button>
        }
    >

      {error && <div style={{ padding: '0 24px 16px' }}><ErrorBanner message={error} /></div>}

      {loading && !overview ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 'var(--space-48)' }}><Spinner /></div>
      ) : (
        <>
          {/* KPI Grid */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-16)', padding: '0 24px 24px' }}>
            <KpiCard label="Total Users"      {...valueOf('total_users', (n) => n.toLocaleString())}          sub={subOf('active_users_24h', (n) => `${n.toLocaleString()} active (24h)`)}  accent='var(--link)' />
            <KpiCard label="Trades Today"     {...valueOf('total_trades_today', (n) => n.toLocaleString())}   sub={subOf('open_positions', (n) => `${n.toLocaleString()} open positions`)}  accent="var(--gain)" />
            <KpiCard label="Revenue Today"    {...valueOf('revenue_today_usd', (n) => fmtUSD(n))}             sub={subOf('revenue_mtd_usd', (n) => `MTD: ${fmtUSD(n)}`)}                   accent="var(--warn)" />
            <KpiCard label="Active Subs"      {...valueOf('active_subscriptions', (n) => n.toLocaleString())} sub={subOf('pending_withdrawals', (n) => `${n} pending withdrawals`)}          accent='var(--accent)' />
            <KpiCard label="Platform Uptime"  {...valueOf('platform_uptime_pct', (n) => `${n.toFixed(2)}%`)}  sub={subOf('ws_connections', (n) => `${n} WS connections`)}                    accent='var(--link)' />
            <KpiCard label="ML Accuracy"      value={mlAccuracyMeasured ? `${(mlAccuracy! * 100).toFixed(1)}%` : 'Unavailable'} sub={!overview ? undefined : !mlAccuracyMeasured ? why('ml_model_accuracy', 'no evaluation recorded') : undefined} accent="var(--link)" />
            <KpiCard label="Flagged Accounts" value={flaggedMeasured ? flagged!.toLocaleString() : 'Unavailable'} sub={overview && !flaggedMeasured ? why('flagged_accounts') : undefined} accent={flaggedMeasured && flagged! > 0 ? 'var(--loss)' : 'var(--text-dim)'} />
          </div>

          {/* Active Alerts */}
          {activeAlerts.length > 0 && (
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
                    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-2)' }}>{alert.message}</div>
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
              <button onClick={() => go('/audit')} style={{ background: 'transparent', border: 'none', color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer', fontWeight: 600 }}>
                View all →
              </button>
            </div>
            {auditEvents.length === 0 ? (
              <div style={{ padding: '24px 20px', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No recent audit events.</div>
            ) : auditEvents.map((ev, i) => (
              <div key={ev.id ?? ev.event_id ?? `${ev.event_type}-${i}`} style={rowStyle}>
                <span style={{ width: 8, height: 8, borderRadius: '50%', background: eventColor(ev.event_type), flexShrink: 0 }} />
                <span style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: eventColor(ev.event_type), minWidth: 160, flexShrink: 0 }}>{ev.event_type}</span>
                <span style={{ flex: 1, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{summariseAuditDetail(ev.detail)}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{ev.ip_address}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{fmtDate(ev.timestamp ?? ev.created_at)}</span>
              </div>
            ))}
          </div>

          {/* Maintenance Mode + Broadcast */}
          <div style={{ margin: '0 24px', marginBottom: 'var(--space-8)' }}>
            <div style={{ ...sectionHeader, background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: '10px 10px 0 0', padding: '14px 20px' }}>
              <span><Settings size="1em" aria-hidden /> Platform Controls</span>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Maintenance mode & user broadcasts</span>
            </div>
          </div>
          <MaintenanceBroadcastPanel />

          {/* Quick Actions */}
          <div style={sectionStyle}>
            <div style={sectionHeader}>Quick Actions</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', padding: '16px 20px' }}>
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
