// superadmin/OverviewSection.tsx — platform-wide KPI overview
import { useConfirm } from '../../components/ConfirmDialog';
import { CONTROL_CONFIRMS } from '../../lib/controlConfirms';
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  KpiTile, SectionCard, StatusBadge, ActionBtn,
   ErrorState, LoadingRows,
} from './ui';
import type { PlatformOverview } from './types';
import { useSuperAdminNav } from './types';
import { extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { AlertTriangle, Banknote, BarChart3, Brain, CheckCircle2, CircleDot, ClipboardList, Flag, Info, Link2, Monitor, OctagonAlert, Play, Radio, RefreshCw, Shield, Siren, Trash2, TrendingUp, Users, Wrench, Zap } from 'lucide-react';

// ── Infra detail types ────────────────────────────────────────────────────────
interface InfraHealth {
  cpu_pct?: number | null;
  mem_pct?: number | null;
  disk_pct?: number | null;
  network_in_mbps?: number | null;
  network_out_mbps?: number | null;
  load_avg_1m?: number | null;
  load_avg_5m?: number | null;
  load_avg_15m?: number | null;
}

interface CacheStats {
  hit_rate_pct?: number | null;
  total_keys?: number | null;
  memory_used_mb?: number | null;
  evictions?: number | null;
  connected_clients?: number | null;
  ops_per_sec?: number | null;
}

interface DbStats {
  active_connections?: number | null;
  max_connections?: number | null;
  query_time_avg_ms?: number | null;
  size_mb?: number | null;
  slow_queries?: number | null;
  deadlocks?: number | null;
}

interface QueueEntry {
  name: string;
  pending?: number | null;
  processing?: number | null;
  failed?: number | null;
  workers?: number | null;
}

interface InfraData {
  health: InfraHealth | null;
  cache: CacheStats | null;
  db: DbStats | null;
  queues: QueueEntry[];
}

// `null` is not zero: every formatter renders an em dash for a figure no source answered
// for, and the caller shows the server's reason underneath (F-225).
const fmt = (n: number | null | undefined) =>
  n == null || !Number.isFinite(n) ? '—'
  : n >= 1_000_000 ? `${(n / 1_000_000).toFixed(2)}M`
  : n >= 1_000 ? `${(n / 1_000).toFixed(1)}K` : String(n);

// Infrastructure Details: a reading the server did not send is a dash in a
// neutral ink, never 0 in the success colour.
const read = (n: number | null | undefined): n is number => n != null && Number.isFinite(n);
const shown = (n: number | null | undefined, f: (v: number) => string = String) => (read(n) ? f(n) : '—');
const UNREAD = 'var(--text-faint)';

const fmtMoney = (n: number | null | undefined, cur = 'USD') => {
  if (n == null || !Number.isFinite(n)) return '—';
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: cur || 'USD', maximumFractionDigits: 0 }).format(n);
  } catch {
    return `$${n.toFixed(0)}`;
  }
};

const fmtPct = (n: number | null | undefined) =>
  n != null && Number.isFinite(n) ? `${n.toFixed(1)}%` : '—';

interface GaugeBarProps {
  label: string; value: number | null; max?: number; color?: string; unit?: string;
  /** Why there is no value. The bar stays empty and the reason is shown under the dash. */
  reason?: string;
}
const GaugeBar: React.FC<GaugeBarProps> = ({ label, value, max = 100, color = 'var(--link)', unit = '%', reason }) => {
  if (value == null) {
    // No bar, no zero, no colour that reads as "fine": an empty track and the reason.
    return (
      <div style={{ marginBottom: 'var(--space-12)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-4)' }}>
          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{label}</span>
          <span title={reason ?? 'not measured'} style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-faint)' }}>—</span>
        </div>
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{reason ?? 'not measured'}</div>
      </div>
    );
  }
  const pct = Math.min((value / max) * 100, 100);
  const barColor = pct > 85 ? 'var(--loss)' : pct > 65 ? 'var(--warn)' : color;
  return (
    <div style={{ marginBottom: 'var(--space-12)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-4)' }}>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{label}</span>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: barColor }}>{value}{unit}</span>
      </div>
      <div style={{ height: 6, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{
          height: '100%', width: `${pct}%`, background: barColor,
          borderRadius: 3, transition: 'width 0.6s ease',
        }} />
      </div>
    </div>
  );
};

interface AlertRowProps { level: 'info' | 'warn' | 'critical'; message: string }
const AlertRow: React.FC<AlertRowProps> = ({ level, message }) => {
  const colors = {
    info:     { bg: 'var(--raised)', border: 'var(--accent)', icon: <Info size={16} aria-hidden />, color: 'var(--focus)' },
    warn:     { bg: 'var(--raised)', border: 'var(--warn)', icon: <AlertTriangle size={16} aria-hidden />, color: 'var(--warn)' },
    critical: { bg: 'var(--raised)', border: 'var(--loss)', icon: <Siren size={16} aria-hidden />, color: 'var(--loss)' },
  }[level];
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
      background: colors.bg, border: `1px solid ${colors.border}`,
      borderRadius: 8, padding: '10px 14px', marginBottom: 'var(--space-8)',
    }}>
      <span style={{ fontSize: 'var(--fs-body)'}}>{colors.icon}</span>
      <span style={{ fontSize: 'var(--fs-body)', color: colors.color }}>{message}</span>
    </div>
  );
};

const OverviewSection: React.FC = () => {
  const { navigateTo } = useSuperAdminNav();
  const confirm = useConfirm();
  const [data, setData]         = useState<PlatformOverview | null>(null);
  const [infra, setInfra]       = useState<InfraData>({ health: null, cache: null, db: null, queues: [] });
  const [infraLoading, setInfraLoading] = useState(true);
  const [flushing, setFlushing] = useState(false);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [infraMsg, setInfraMsg] = useState('');
  const [infraMsgOk, setInfraMsgOk] = useState(true);
  const [actionBusy, setActionBusy] = useState<'kill-switch' | 'maintenance' | null>(null);
  const [actionMsg, setActionMsg]   = useState('');
  const [actionMsgOk, setActionMsgOk] = useState(true);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    setError('');
    try {
      const res = await superadminApi.overview();
      if (!mountedRef.current) return;
      setData(res.data);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load overview'));
    } finally {
      if (mountedRef.current) setLoading(false);
      if (mountedRef.current) setRefreshing(false);
    }
  }, []);

  const loadInfra = useCallback(async () => {
    setInfraLoading(true);
    try {
      const [hRes, cRes, dRes, qRes] = await Promise.allSettled([
        superadminApi.infraHealth(),
        superadminApi.cacheStats(),
        superadminApi.dbStats(),
        superadminApi.queueStats(),
      ]);
      if (!mountedRef.current) return;
      setInfra({
        health: hRes.status === 'fulfilled' ? hRes.value.data : null,
        cache:  cRes.status === 'fulfilled' ? cRes.value.data : null,
        db:     dRes.status === 'fulfilled' ? dRes.value.data : null,
        queues: qRes.status === 'fulfilled' ? (qRes.value.data.queues ?? qRes.value.data ?? []) : [],
      });
    } finally {
      if (mountedRef.current) setInfraLoading(false);
    }
  }, []);

  const flushCache = async () => {
    setFlushing(true); setInfraMsg('');
    try {
      await superadminApi.flushCache();
      setInfraMsgOk(true);
      setInfraMsg('Cache flushed successfully');
      setTimeout(loadInfra, 800);
    } catch (e: unknown) {
      setInfraMsgOk(false);
      setInfraMsg(extractApiError(e, 'Cache flush failed'));
    } finally { setFlushing(false); }
  };

  // Toggle kill-switch — calls POST /superadmin/engine/kill-switch
  const toggleKillSwitch = async () => {
    if (!data) return;
    const enabling = !data.kill_switch_active;
    // Stopping is one click; resuming (lifting the switch) confirms first.
    if (!enabling && !(await confirm(CONTROL_CONFIRMS.liftKillSwitch))) return;
    setActionBusy('kill-switch'); setActionMsg('');
    try {
      await superadminApi.killSwitch(enabling);
      setActionMsgOk(true);
      setActionMsg(enabling ? 'Kill switch activated — trading halted' : 'Kill switch deactivated — trading resumed');
      load(true);
    } catch (e: unknown) {
      setActionMsgOk(false);
      setActionMsg(extractApiError(e, 'Kill-switch toggle failed'));
    } finally { if (mountedRef.current) setActionBusy(null); }
  };

  // Toggle maintenance mode — calls POST /superadmin/platform/maintenance
  const toggleMaintenance = async () => {
    if (!data) return;
    const enabling = !data.maintenance_mode;
    if (!(await confirm(enabling ? CONTROL_CONFIRMS.maintenanceOn : CONTROL_CONFIRMS.maintenanceOff))) return;
    setActionBusy('maintenance'); setActionMsg('');
    try {
      await superadminApi.maintenanceMode(enabling, enabling ? 'Maintenance started from Overview' : undefined);
      setActionMsgOk(true);
      setActionMsg(enabling ? 'Maintenance mode enabled' : 'Maintenance mode disabled');
      load(true);
    } catch (e: unknown) {
      setActionMsgOk(false);
      setActionMsg(extractApiError(e, 'Maintenance toggle failed'));
    } finally { if (mountedRef.current) setActionBusy(null); }
  };

  useEffect(() => { load(); loadInfra(); }, [load, loadInfra]);

  // Auto-refresh every 30s — pauses when tab is hidden
  usePolling(() => { load(true); loadInfra(); }, 30_000);

  if (loading) return (
    <div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        {Array.from({ length: 8 }).map((_, i) => (
          <div key={i} style={{ height: 100, borderRadius: 12, background: 'var(--raised)', animation: 'sa-pulse 1.5s ease-in-out infinite' }} />
        ))}
      </div>
      <LoadingRows rows={4} />
    </div>
  );

  if (error) return <ErrorState message={error} onRetry={() => load()} />;
  if (!data) return null;

  const alerts: { level: 'info' | 'warn' | 'critical'; message: string }[] = [];
  if (data.kill_switch_active) alerts.push({ level: 'warn', message: 'Kill switch is ACTIVE — all trading halted (operator control)' });
  if (data.maintenance_mode)   alerts.push({ level: 'warn',     message: 'Platform is in maintenance mode — users see downtime page' });
  // A threshold needs a measurement: an unmeasured reading raises no alert and is not read as 0.
  if (data.error_rate_pct != null && data.error_rate_pct > 5) alerts.push({ level: 'critical', message: `Error rate elevated: ${fmtPct(data.error_rate_pct)} (threshold: 5%)` });
  if (data.cpu_pct != null && data.cpu_pct > 85)       alerts.push({ level: 'warn',     message: `CPU usage high: ${fmtPct(data.cpu_pct)}` });
  if (data.memory_pct != null && data.memory_pct > 85) alerts.push({ level: 'warn',     message: `Memory usage high: ${fmtPct(data.memory_pct)}` });
  if (data.system_health === 'degraded')  alerts.push({ level: 'warn',     message: 'System health is degraded — check service logs' });
  if (data.system_health === 'critical')  alerts.push({ level: 'critical', message: 'System health is CRITICAL — immediate action required' });

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-20)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-12)' }}>
          <StatusBadge status={data.system_health} />
          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
            Uptime {fmtPct(data.uptime_pct)} · Engine: <span style={{ color: data.engine_status === 'running' ? 'var(--gain)' : 'var(--loss)' }}>{data.engine_status}</span>
          </span>
        </div>
        <ActionBtn
          label={refreshing ? 'Refreshing…' : 'Refresh'}
          onClick={() => load(true)}
          loading={refreshing}
          icon={<RefreshCw size={18} aria-hidden />}
          size="sm"
        />
      </div>

      {/* Alerts */}
      {alerts.length > 0 && (
        <div style={{ marginBottom: 'var(--space-20)' }}>
          {alerts.map((a, i) => <AlertRow key={i} level={a.level} message={a.message} />)}
        </div>
      )}

      {/* KPI grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-24)' }}>
        <KpiTile label="Total Users" onClick={() => navigateTo('users')} title="Open Users"        value={fmt(data.total_users)}          icon={<Users size={18} aria-hidden />} accent='var(--link)' sub="all time" />
        {/* trend was hardcoded "up", so a week with no signups still rendered an
            upward arrow next to "+0 this week". */}
        <KpiTile label="Active (24h)" onClick={() => navigateTo('users')} title="Open Users"       value={fmt(data.active_users_24h)}     icon={<CircleDot size={18} aria-hidden />} accent="var(--gain)" trend={data.new_users_7d == null ? undefined : data.new_users_7d > 0 ? "up" : data.new_users_7d < 0 ? "down" : undefined} trendValue={data.new_users_7d == null ? "not measured this week" : `${data.new_users_7d >= 0 ? "+" : ""}${data.new_users_7d} this week`} />
        <KpiTile label="Revenue MTD" onClick={() => navigateTo('financial')} title="Open Financial"        value={fmtMoney(data.revenue_mtd, data.revenue_currency)} icon={<Banknote size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Trades Today" onClick={() => navigateTo('trading-engine')} title="Open Trading engine"       value={fmt(data.total_trades_today)}   icon={<BarChart3 size={18} aria-hidden />} accent='var(--accent)' />
        <KpiTile label="Open Positions" onClick={() => navigateTo('trading-engine')} title="Open Trading engine"     value={fmt(data.open_positions)}          icon={<TrendingUp size={18} aria-hidden />} accent='var(--link)' />
        <KpiTile label="Active Sessions" onClick={() => navigateTo('security')} title="Open Security"    value={fmt(data.active_sessions)}          icon={<Link2 size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="ML Accuracy" onClick={() => navigateTo('ml-ai')} title="Open ML & AI"        value={fmtPct(data.ml_model_accuracy == null ? null : data.ml_model_accuracy * 100)} icon={<Brain size={18} aria-hidden />} accent="var(--ai-model)" sub={data.ml_model_accuracy == null ? data.unmeasured?.ml_model_accuracy : undefined} />
        <KpiTile label="Signals Today" onClick={() => navigateTo('ml-ai')} title="Open ML & AI"      value={fmt(data.signals_generated_today)} icon={<Radio size={18} aria-hidden />} accent="var(--gain)" />
      </div>

      {/* Infrastructure + Response */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-16)', marginBottom: 'var(--space-20)' }}>
        <SectionCard title="Infrastructure" icon={<Monitor size={18} aria-hidden />} accent='var(--link)'>
          <GaugeBar label="CPU Usage"    value={data.cpu_pct}    color='var(--link)' reason={data.unmeasured?.cpu_pct} />
          <GaugeBar label="Memory"       value={data.memory_pct} color='var(--accent)' reason={data.unmeasured?.memory_pct} />
          <GaugeBar label="DB Connections" value={data.db_connections} max={200} color='var(--link)' unit="" reason={data.unmeasured?.db_connections} />
          <GaugeBar label="Redis Memory" value={data.redis_memory_mb} max={2048} color="var(--warn)" unit=" MB" reason={data.unmeasured?.redis_memory_mb} />
        </SectionCard>

        <SectionCard title="API Performance" icon={<Zap size={18} aria-hidden />} accent="var(--warn)">
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-12)' }}>
            {[
              {
                label: 'Avg Response',
                value: data.avg_response_ms == null ? '—' : `${data.avg_response_ms}ms`,
                ok: data.avg_response_ms == null ? null : data.avg_response_ms < 200,
                reason: data.unmeasured?.avg_response_ms,
              },
              {
                label: 'Error Rate',
                value: fmtPct(data.error_rate_pct),
                ok: data.error_rate_pct == null ? null : data.error_rate_pct < 1,
                reason: data.unmeasured?.error_rate_pct,
              },
              {
                label: 'Uptime',
                value: fmtPct(data.uptime_pct),
                ok: data.uptime_pct == null ? null : data.uptime_pct > 99,
                reason: data.unmeasured?.uptime_pct,
              },
              { label: 'Engine', value: data.engine_status, ok: data.engine_status === 'running', reason: undefined },
            ].map(m => (
              // `ok: null` is an absence, not a failure: a neutral border and the reason,
              // where `false` keeps the loss colour a real bad reading earns.
              <div key={m.label} style={{
                background: 'var(--raised)', borderRadius: 8, padding: '12px 14px',
                border: `1px solid ${m.ok == null ? 'rgb(var(--border-rgb) / 0.6)' : m.ok ? 'rgb(var(--gain-rgb) / 0.2)' : 'rgb(var(--loss-rgb) / 0.2)'}`,
              }} title={m.reason}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-4)' }}>{m.label}</div>
                <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: m.ok == null ? 'var(--text-faint)' : m.ok ? 'var(--gain)' : 'var(--loss)' }}>{m.value}</div>
                {m.ok == null && (
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-4)' }}>{m.reason ?? 'not measured'}</div>
                )}
              </div>
            ))}
          </div>
        </SectionCard>
      </div>

      {/* Quick actions */}
      <SectionCard title="Quick Actions" icon={<Zap size={18} aria-hidden />} accent="var(--loss)"
        subtitle="Immediate platform controls — use with caution">
        <ActionBanner message={actionMsg} ok={actionMsgOk} />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-10)' }}>
          <ActionBtn label="View All Users"     onClick={() => navigateTo('users')}           icon={<Users size={18} aria-hidden />} variant="primary" />
          <ActionBtn label="Feature Flags"      onClick={() => navigateTo('feature-flags')}   icon={<Flag size={18} aria-hidden />} variant="primary" />
          <ActionBtn label="System Logs"        onClick={() => navigateTo('logs')}             icon={<ClipboardList size={18} aria-hidden />} variant="ghost" />
          <ActionBtn label="ML Models"          onClick={() => navigateTo('ml-ai')}            icon={<Brain size={18} aria-hidden />} variant="ghost" />
          <ActionBtn label="Security Events"    onClick={() => navigateTo('security')}         icon={<Shield size={18} aria-hidden />} variant="ghost" />
          {data.kill_switch_active
            ? <ActionBtn label="Resume Trading" onClick={toggleKillSwitch} loading={actionBusy === 'kill-switch'} icon={<Play size={18} aria-hidden />} variant="success" />
            : <ActionBtn label="Kill Switch"    onClick={toggleKillSwitch} loading={actionBusy === 'kill-switch'} icon={<OctagonAlert size={18} aria-hidden />} variant="danger" />
          }
          {data.maintenance_mode
            ? <ActionBtn label="Disable Maintenance" onClick={toggleMaintenance} loading={actionBusy === 'maintenance'} icon={<CheckCircle2 size={18} aria-hidden />} variant="success" />
            : <ActionBtn label="Maintenance Mode"    onClick={toggleMaintenance} loading={actionBusy === 'maintenance'} icon={<Wrench size={18} aria-hidden />} variant="warning" />
          }
        </div>
      </SectionCard>

      {/* ── Infrastructure Details ── */}
      <SectionCard title="Infrastructure Details" icon={<Monitor size={18} aria-hidden />} accent='var(--link)'
        subtitle="Live metrics from infraHealth, Redis cache, database, and task queues"
        actions={
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <ActionBtn label="Flush Cache" onClick={flushCache} loading={flushing} icon={<Trash2 size={18} aria-hidden />} size="sm" variant="warning" />
            <ActionBtn label="Refresh"     onClick={loadInfra}  loading={infraLoading} icon={<RefreshCw size={18} aria-hidden />} size="sm" />
          </div>
        }>
        {infraLoading ? <LoadingRows rows={3} /> : (
          <>
            <ActionBanner message={infraMsg} ok={infraMsgOk} />

            {/* Server Resources */}
            {infra.health && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-16)', marginBottom: 'var(--space-20)' }}>
                <div>
                  <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-10)' }}>Server Resources</div>
                  <GaugeBar label="CPU"          value={infra.health.cpu_pct ?? null}         color='var(--link)' />
                  <GaugeBar label="Memory"       value={infra.health.mem_pct ?? null}         color='var(--accent)' />
                  <GaugeBar label="Disk"         value={infra.health.disk_pct ?? null}        color="var(--warn)" />
                  <GaugeBar label="Network In"   value={infra.health.network_in_mbps ?? null}  max={1000} color="var(--gain)" unit=" Mbps" />
                  <GaugeBar label="Network Out"  value={infra.health.network_out_mbps ?? null} max={1000} color='var(--link)' unit=" Mbps" />
                  <div style={{ marginTop: 'var(--space-8)', display: 'flex', gap: 'var(--space-16)' }}>
                    {[
                      { label: 'Load 1m',  v: shown(infra.health.load_avg_1m, (v) => v.toFixed(2)) },
                      { label: 'Load 5m',  v: shown(infra.health.load_avg_5m, (v) => v.toFixed(2)) },
                      { label: 'Load 15m', v: shown(infra.health.load_avg_15m, (v) => v.toFixed(2)) },
                    ].map(l => (
                      <div key={l.label} style={{ background: 'var(--raised)', borderRadius: 6, padding: '6px 10px', flex: 1 }}>
                        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{l.label}</div>
                        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)' }}>{l.v}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Cache + DB */}
                <div>
                  {infra.cache && (
                    <>
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-10)' }}>Redis Cache</div>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 'var(--space-8)', marginBottom: 'var(--space-16)' }}>
                        {[
                          { label: 'Hit Rate',     value: shown(infra.cache.hit_rate_pct, (v) => `${v.toFixed(1)}%`), color: !read(infra.cache.hit_rate_pct) ? UNREAD : infra.cache.hit_rate_pct > 80 ? 'var(--gain)' : 'var(--warn)' },
                          { label: 'Total Keys',   value: shown(infra.cache.total_keys, (v) => v.toLocaleString()), color: 'var(--text-muted)' },
                          { label: 'Memory',       value: shown(infra.cache.memory_used_mb, (v) => `${v} MB`),          color: 'var(--focus)' },
                          { label: 'Evictions',    value: shown(infra.cache.evictions, (v) => v.toLocaleString()), color: !read(infra.cache.evictions) ? UNREAD : infra.cache.evictions > 100 ? 'var(--loss)' : 'var(--gain)' },
                          { label: 'Clients',      value: shown(infra.cache.connected_clients),               color: 'var(--text-muted)' },
                          { label: 'Ops/sec',      value: shown(infra.cache.ops_per_sec, (v) => v.toLocaleString()), color: 'var(--ai-model)' },
                        ].map(m => (
                          <div key={m.label} style={{ background: 'var(--surface)', borderRadius: 6, padding: '8px 10px' }}>
                            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{m.label}</div>
                            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: m.color }}>{m.value}</div>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                  {infra.db && (
                    <>
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-10)' }}>Database</div>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 'var(--space-8)' }}>
                        {[
                          { label: 'Connections',  value: `${shown(infra.db.active_connections)}/${shown(infra.db.max_connections)}`, color: !(read(infra.db.active_connections) && read(infra.db.max_connections) && infra.db.max_connections > 0) ? UNREAD : infra.db.active_connections / infra.db.max_connections > 0.8 ? 'var(--loss)' : 'var(--gain)' },
                          { label: 'Avg Query',    value: shown(infra.db.query_time_avg_ms, (v) => `${v.toFixed(1)}ms`), color: !read(infra.db.query_time_avg_ms) ? UNREAD : infra.db.query_time_avg_ms > 100 ? 'var(--warn)' : 'var(--gain)' },
                          { label: 'DB Size',      value: shown(infra.db.size_mb, (v) => `${v.toFixed(0)} MB`),                        color: 'var(--focus)' },
                          { label: 'Slow Queries', value: shown(infra.db.slow_queries), color: !read(infra.db.slow_queries) ? UNREAD : infra.db.slow_queries > 0 ? 'var(--loss)' : 'var(--gain)' },
                          { label: 'Deadlocks',    value: shown(infra.db.deadlocks), color: !read(infra.db.deadlocks) ? UNREAD : infra.db.deadlocks > 0 ? 'var(--loss)' : 'var(--gain)' },
                        ].map(m => (
                          <div key={m.label} style={{ background: 'var(--surface)', borderRadius: 6, padding: '8px 10px' }}>
                            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{m.label}</div>
                            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: m.color }}>{m.value}</div>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              </div>
            )}

            {/* Task Queues */}
            {infra.queues.length > 0 && (
              <>
                <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-10)' }}>Task Queues</div>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border)' }}>
                        {['Queue', 'Pending', 'Processing', 'Failed', 'Workers'].map(h => (
                          <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {infra.queues.map((q) => (
                        <tr key={q.name} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                          <td style={{ padding: '8px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{q.name}</td>
                          <td style={{ padding: '8px 12px', color: !read(q.pending) ? UNREAD : q.pending > 100 ? 'var(--warn)' : 'var(--text-dim)', fontWeight: read(q.pending) && q.pending > 100 ? 700 : 400 }}>{shown(q.pending, (v) => v.toLocaleString())}</td>
                          <td style={{ padding: '8px 12px', color: read(q.processing) ? 'var(--link)' : UNREAD }}>{shown(q.processing, (v) => v.toLocaleString())}</td>
                          <td style={{ padding: '8px 12px', color: !read(q.failed) ? UNREAD : q.failed > 0 ? 'var(--loss)' : 'var(--gain)', fontWeight: read(q.failed) && q.failed > 0 ? 700 : 400 }}>{shown(q.failed, (v) => v.toLocaleString())}</td>
                          <td style={{ padding: '8px 12px', color: 'var(--text-dim)' }}>{shown(q.workers)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </>
        )}
      </SectionCard>
    </div>
  );
};

export default OverviewSection;
