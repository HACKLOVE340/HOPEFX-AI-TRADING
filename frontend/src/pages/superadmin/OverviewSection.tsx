// superadmin/OverviewSection.tsx — platform-wide KPI overview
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
  cpu_pct: number;
  mem_pct: number;
  disk_pct: number;
  network_in_mbps: number;
  network_out_mbps: number;
  load_avg_1m: number;
  load_avg_5m: number;
  load_avg_15m: number;
}

interface CacheStats {
  hit_rate_pct: number | null;
  total_keys: number | null;
  memory_used_mb: number | null;
  evictions: number | null;
  connected_clients: number | null;
  ops_per_sec: number | null;
  redis_version?: string | null;
  error?: string;
  unmeasured?: Record<string, string>;
}

// The shape `/infra/db` actually returns. `max_connections`, `query_time_avg_ms` and `deadlocks`
// used to be declared here and are returned by nothing — the panel zero-filled them and printed
// `0/0` and `0.0ms` for figures no source ever produced (F-225).
interface DbStats {
  active_connections: number | null;
  pool_size: number | null;
  pool_checked_out: number | null;
  pool_overflow: number | null;
  size_mb: number | null;
  slow_queries: number | null;
  dialect: string | null;
  error?: string;
  unmeasured?: Record<string, string>;
}

interface QueueEntry {
  name: string;
  pending: number;
  processing: number;
  failed: number;
  workers: number | null;
}

interface InfraData {
  health: InfraHealth | null;
  cache: CacheStats | null;
  db: DbStats | null;
  queues: QueueEntry[];
}

// `null` is not zero. Every formatter renders an em dash for a figure no source answered
// for, and the caller supplies the reason underneath (F-225).
const fmt = (n: number | null | undefined) =>
  n == null || !Number.isFinite(n) ? '—'
  : n >= 1_000_000 ? `${(n / 1_000_000).toFixed(2)}M`
  : n >= 1_000 ? `${(n / 1_000).toFixed(1)}K` : String(n);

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
  /** Why there is no value. Shown on hover and to a screen reader; the bar stays empty. */
  reason?: string;
}
const GaugeBar: React.FC<GaugeBarProps> = ({ label, value, max = 100, color = 'var(--link)', unit = '%', reason }) => {
  if (value == null) {
    // No bar, no zero, no colour that reads as "fine": an empty track and the reason.
    return (
      <div style={{ marginBottom: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{label}</span>
          <span
            role="status"
            title={reason ?? 'not measured'}
            style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-faint)' }}
          >
            —
          </span>
        </div>
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{reason ?? 'not measured'}</div>
      </div>
    );
  }
  const pct = Math.min((value / max) * 100, 100);
  const barColor = pct > 85 ? 'var(--loss)' : pct > 65 ? 'var(--warn)' : color;
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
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
      display: 'flex', alignItems: 'center', gap: 10,
      background: colors.bg, border: `1px solid ${colors.border}`,
      borderRadius: 8, padding: '10px 14px', marginBottom: 8,
    }}>
      <span style={{ fontSize: 'var(--fs-body)'}}>{colors.icon}</span>
      <span style={{ fontSize: 'var(--fs-body)', color: colors.color }}>{message}</span>
    </div>
  );
};

const OverviewSection: React.FC = () => {
  const { navigateTo } = useSuperAdminNav();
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

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 14, marginBottom: 20 }}>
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
  if (data.error_rate_pct != null && data.error_rate_pct > 5) {
    alerts.push({ level: 'critical', message: `Error rate elevated: ${fmtPct(data.error_rate_pct)} (threshold: 5%)` });
  }
  // A threshold test needs a measurement. An unmeasured CPU reading cannot be "high", and it
  // cannot be reported as 0% either — the alert simply does not exist for a value nobody took.
  if (data.cpu_pct != null && data.cpu_pct > 85)      alerts.push({ level: 'warn', message: `CPU usage high: ${fmtPct(data.cpu_pct)}` });
  if (data.memory_pct != null && data.memory_pct > 85) alerts.push({ level: 'warn', message: `Memory usage high: ${fmtPct(data.memory_pct)}` });
  if (data.system_health === 'degraded')  alerts.push({ level: 'warn',     message: 'System health is degraded — check service logs' });
  if (data.system_health === 'critical')  alerts.push({ level: 'critical', message: 'System health is CRITICAL — immediate action required' });

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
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
        <div style={{ marginBottom: 20 }}>
          {alerts.map((a, i) => <AlertRow key={i} level={a.level} message={a.message} />)}
        </div>
      )}

      {/* KPI grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))', gap: 14, marginBottom: 24 }}>
        <KpiTile label="Total Users" onClick={() => navigateTo('users')} title="Open Users"        value={fmt(data.total_users)}          icon={<Users size={18} aria-hidden />} accent='var(--link)' sub={data.total_users == null ? data.unmeasured?.total_users : "all time"} />
        {/* trend was hardcoded "up", so a week with no signups still rendered an
            upward arrow next to "+0 this week". */}
        <KpiTile label="Active (24h)" onClick={() => navigateTo('users')} title="Open Users"       value={fmt(data.active_users_24h)}     icon={<CircleDot size={18} aria-hidden />} accent="var(--gain)" trend={data.new_users_7d == null ? undefined : data.new_users_7d > 0 ? "up" : data.new_users_7d < 0 ? "down" : undefined} trendValue={data.new_users_7d == null ? "not measured this week" : `${data.new_users_7d >= 0 ? "+" : ""}${data.new_users_7d} this week`} />
        <KpiTile label="Revenue MTD" onClick={() => navigateTo('financial')} title="Open Financial"        value={fmtMoney(data.revenue_mtd, data.revenue_currency)} icon={<Banknote size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Trades Today" onClick={() => navigateTo('trading-engine')} title="Open Trading engine"       value={fmt(data.total_trades_today)}   icon={<BarChart3 size={18} aria-hidden />} accent='var(--accent)' />
        <KpiTile label="Open Positions" onClick={() => navigateTo('trading-engine')} title="Open Trading engine"     value={fmt(data.open_positions)}      icon={<TrendingUp size={18} aria-hidden />} accent='var(--link)' />
        <KpiTile label="Active Sessions" onClick={() => navigateTo('security')} title="Open Security"    value={fmt(data.active_sessions)}      icon={<Link2 size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="ML Accuracy" onClick={() => navigateTo('ml-ai')} title="Open ML & AI"        value={fmtPct(data.ml_model_accuracy == null ? null : data.ml_model_accuracy * 100)} icon={<Brain size={18} aria-hidden />} accent="var(--ai-model)" sub={data.ml_model_accuracy == null ? data.unmeasured?.ml_model_accuracy : undefined} />
        <KpiTile label="Signals Today" onClick={() => navigateTo('ml-ai')} title="Open ML & AI"      value={fmt(data.signals_generated_today)} icon={<Radio size={18} aria-hidden />} accent="var(--gain)" sub={data.signals_generated_today == null ? data.unmeasured?.signals_generated_today : undefined} />
      </div>

      {/* Infrastructure + Response */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 20 }}>
        <SectionCard title="Infrastructure" icon={<Monitor size={18} aria-hidden />} accent='var(--link)'>
          <GaugeBar label="CPU Usage"    value={data.cpu_pct}    color='var(--link)' reason={data.unmeasured?.cpu_pct} />
          <GaugeBar label="Memory"       value={data.memory_pct} color='var(--accent)' />
          <GaugeBar label="DB Connections" value={data.db_connections} max={200} color='var(--link)' unit="" reason={data.unmeasured?.db_connections} />
          <GaugeBar label="Redis Memory" value={data.redis_memory_mb} max={2048} color="var(--warn)" unit=" MB" reason={data.unmeasured?.redis_memory_mb} />
        </SectionCard>

        <SectionCard title="API Performance" icon={<Zap size={18} aria-hidden />} accent="var(--warn)">
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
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
              // `ok: null` is an absence, not a failure: it gets a neutral border and the
              // reason, where `false` keeps the loss colour a real bad reading earns.
              <div key={m.label} style={{
                background: 'var(--raised)', borderRadius: 8, padding: '12px 14px',
                border: `1px solid ${m.ok == null ? 'rgb(var(--border-rgb) / 0.6)'
                  : m.ok ? 'rgb(var(--gain-rgb) / 0.2)' : 'rgb(var(--loss-rgb) / 0.2)'}`,
              }} title={m.reason}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 4 }}>{m.label}</div>
                <div style={{
                  fontSize: 'var(--fs-title)', fontWeight: 700,
                  color: m.ok == null ? 'var(--text-faint)' : m.ok ? 'var(--gain)' : 'var(--loss)',
                }}>{m.value}</div>
                {m.ok == null && m.reason && (
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 4 }}>{m.reason}</div>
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
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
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
          <div style={{ display: 'flex', gap: 8 }}>
            <ActionBtn label="Flush Cache" onClick={flushCache} loading={flushing} icon={<Trash2 size={18} aria-hidden />} size="sm" variant="warning" />
            <ActionBtn label="Refresh"     onClick={loadInfra}  loading={infraLoading} icon={<RefreshCw size={18} aria-hidden />} size="sm" />
          </div>
        }>
        {infraLoading ? <LoadingRows rows={3} /> : (
          <>
            <ActionBanner message={infraMsg} ok={infraMsgOk} />

            {/* Server Resources */}
            {infra.health && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 20 }}>
                <div>
                  <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Server Resources</div>
                  <GaugeBar label="CPU"          value={infra.health.cpu_pct}         color='var(--link)' />
                  <GaugeBar label="Memory"       value={infra.health.mem_pct}         color='var(--accent)' />
                  <GaugeBar label="Disk"         value={infra.health.disk_pct}        color="var(--warn)" />
                  <GaugeBar label="Network In"   value={infra.health.network_in_mbps}  max={1000} color="var(--gain)" unit=" Mbps" />
                  <GaugeBar label="Network Out"  value={infra.health.network_out_mbps} max={1000} color='var(--link)' unit=" Mbps" />
                  <div style={{ marginTop: 8, display: 'flex', gap: 16 }}>
                    {[
                      { label: 'Load 1m',  v: infra.health.load_avg_1m  == null ? '—' : infra.health.load_avg_1m.toFixed(2) },
                      { label: 'Load 5m',  v: infra.health.load_avg_5m  == null ? '—' : infra.health.load_avg_5m.toFixed(2) },
                      { label: 'Load 15m', v: infra.health.load_avg_15m == null ? '—' : infra.health.load_avg_15m.toFixed(2) },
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
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Redis Cache</div>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8, marginBottom: 16 }}>
                        {[
                          { label: 'Hit Rate',     key: 'hit_rate_pct',     value: infra.cache.hit_rate_pct == null ? '—' : `${infra.cache.hit_rate_pct.toFixed(1)}%`, color: infra.cache.hit_rate_pct == null ? 'var(--text-faint)' : infra.cache.hit_rate_pct > 80 ? 'var(--gain)' : 'var(--warn)' },
                          { label: 'Total Keys',   key: 'total_keys',       value: infra.cache.total_keys == null ? '—' : infra.cache.total_keys.toLocaleString(), color: infra.cache.total_keys == null ? 'var(--text-faint)' : 'var(--text-muted)' },
                          { label: 'Memory',       key: 'memory_used_mb',   value: infra.cache.memory_used_mb == null ? '—' : `${infra.cache.memory_used_mb} MB`, color: infra.cache.memory_used_mb == null ? 'var(--text-faint)' : 'var(--focus)' },
                          { label: 'Evictions',    key: 'evictions',        value: infra.cache.evictions == null ? '—' : infra.cache.evictions.toLocaleString(), color: infra.cache.evictions == null ? 'var(--text-faint)' : infra.cache.evictions > 100 ? 'var(--loss)' : 'var(--gain)' },
                          { label: 'Clients',      key: 'connected_clients',value: infra.cache.connected_clients == null ? '—' : String(infra.cache.connected_clients), color: infra.cache.connected_clients == null ? 'var(--text-faint)' : 'var(--text-muted)' },
                          { label: 'Ops/sec',      key: 'ops_per_sec',     value: infra.cache.ops_per_sec == null ? '—' : infra.cache.ops_per_sec.toLocaleString(), color: infra.cache.ops_per_sec == null ? 'var(--text-faint)' : 'var(--ai-model)' },
                        ].map(m => {
                          const reason = infra.cache?.unmeasured?.[m.key];
                          return (
                            <div key={m.label} style={{ background: 'var(--surface)', borderRadius: 6, padding: '8px 10px' }} title={reason || undefined}>
                              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{m.label}</div>
                              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: m.color }}>{m.value}</div>
                              {reason && <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 2 }}>{reason}</div>}
                            </div>
                          );
                        })}
                      </div>
                    </>
                  )}
                  {infra.db && (
                    <>
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Database</div>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
                        {[
                          { label: `Active (${infra.db.dialect ?? 'db'})`, key: 'active_connections', value: infra.db.active_connections == null ? '—' : String(infra.db.active_connections), color: infra.db.active_connections == null ? 'var(--text-faint)' : 'var(--gain)' },
                          { label: 'Pool Size',    key: 'pool_size',    value: infra.db.pool_size == null ? '—' : String(infra.db.pool_size),        color: infra.db.pool_size == null ? 'var(--text-faint)' : 'var(--text-muted)' },
                          { label: 'Checked Out',  key: 'pool_checked_out', value: infra.db.pool_checked_out == null ? '—' : String(infra.db.pool_checked_out), color: infra.db.pool_checked_out == null ? 'var(--text-faint)' : 'var(--text-muted)' },
                          { label: 'DB Size',      key: 'size_mb',      value: infra.db.size_mb == null ? '—' : `${infra.db.size_mb.toFixed(1)} MB`,   color: infra.db.size_mb == null ? 'var(--text-faint)' : 'var(--focus)' },
                          { label: 'Slow Queries', key: 'slow_queries', value: infra.db.slow_queries == null ? '—' : String(infra.db.slow_queries),  color: infra.db.slow_queries == null ? 'var(--text-faint)' : infra.db.slow_queries > 0 ? 'var(--loss)' : 'var(--gain)' },
                        ].map(m => {
                          const reason = infra.db?.unmeasured?.[m.key];
                          return (
                            <div key={m.label} style={{ background: 'var(--surface)', borderRadius: 6, padding: '8px 10px' }} title={reason || undefined}>
                              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{m.label}</div>
                              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: m.color }}>{m.value}</div>
                              {reason && <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 2 }}>{reason}</div>}
                            </div>
                          );
                        })}
                      </div>
                    </>
                  )}
                </div>
              </div>
            )}

            {/* Task Queues */}
            {infra.queues.length > 0 && (
              <>
                <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Task Queues</div>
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
                          <td style={{ padding: '8px 12px', color: q.pending > 100 ? 'var(--warn)' : 'var(--text-dim)', fontWeight: q.pending > 100 ? 700 : 400 }}>{q.pending.toLocaleString()}</td>
                          <td style={{ padding: '8px 12px', color: 'var(--link)' }}>{q.processing.toLocaleString()}</td>
                          <td style={{ padding: '8px 12px', color: q.failed > 0 ? 'var(--loss)' : 'var(--gain)', fontWeight: q.failed > 0 ? 700 : 400 }}>{q.failed.toLocaleString()}</td>
                          <td style={{ padding: '8px 12px', color: 'var(--text-dim)' }}>{q.workers == null ? '—' : q.workers}</td>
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
