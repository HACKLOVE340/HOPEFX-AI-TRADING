/**
 * Observability — live platform telemetry (services, metrics, alerts).
 *
 * Wires to the roadmap observability router:
 *   GET /api/observability/metrics
 *   GET /api/observability/services
 *   GET /api/observability/alerts
 * Admin/ops surface — gated at the route level.
 */
import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { observabilityApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import TradingDashboard from './TradingDashboard';

interface Metrics {
  cpu_percent?: number; memory_percent?: number; request_rate?: number;
  error_rate?: number; active_connections?: number; timestamp?: string;
}
interface Service {
  name: string; status: string; uptime_seconds?: number; version?: string; last_heartbeat?: string;
}
interface Alert {
  id?: string; severity?: string; message?: string; service?: string; timestamp?: string;
}

const SEV_COLOR: Record<string, string> = {
  critical: 'var(--loss)', warning: 'var(--warn)', info: 'var(--link)',
};

function fmtUptime(s?: number): string {
  if (!s || s <= 0) return '—';
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}

const Observability: React.FC = () => {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [services, setServices] = useState<Service[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    const [m, s, a] = await Promise.allSettled([
      observabilityApi.metrics(),
      observabilityApi.services(),
      observabilityApi.alerts(),
    ]);
    if (!mountedRef.current) return;
    if (m.status === 'fulfilled') setMetrics(m.value.data ?? null);
    if (s.status === 'fulfilled') setServices(s.value.data?.services ?? []);
    if (a.status === 'fulfilled') setAlerts(a.value.data?.alerts ?? []);
    if (m.status === 'rejected' && s.status === 'rejected' && a.status === 'rejected') {
      setErr(extractApiError(m.reason, 'Failed to load observability data.'));
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    load();
    const id = window.setInterval(load, 15000);
    return () => { mountedRef.current = false; window.clearInterval(id); };
  }, [load]);

  const tiles: { label: string; value: string }[] = [
    { label: 'CPU', value: Number.isFinite(metrics?.cpu_percent) ? `${(metrics!.cpu_percent as number).toFixed(1)}%` : '—' },
    { label: 'Memory', value: Number.isFinite(metrics?.memory_percent) ? `${(metrics!.memory_percent as number).toFixed(1)}%` : '—' },
    { label: 'Req/s', value: Number.isFinite(metrics?.request_rate) ? (metrics!.request_rate as number).toFixed(1) : '—' },
    { label: 'Error rate', value: Number.isFinite(metrics?.error_rate) ? `${((metrics!.error_rate as number) * 100).toFixed(2)}%` : '—' },
    { label: 'Connections', value: metrics?.active_connections != null ? String(metrics.active_connections) : '—' },
  ];

  return (
    <PageShell title="Observability" width="standard">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 16 }}>

        <button onClick={load} style={{ padding: '6px 14px', background: 'rgba(59,130,246,0.15)', border: '1px solid rgba(59,130,246,0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
          ↻ Refresh
        </button>
      </div>

      {loading && <div style={{ color: 'var(--text-muted)', padding: 20 }}>Loading telemetry…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: '#2a1215', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 16 }}>{err}</div>
      )}

      {!loading && (
        <>
          {/* Metrics strip */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 20 }}>
            {tiles.map((t) => (
              <div key={t.label} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' }}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>{t.label}</div>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700 }}>{t.value}</div>
              </div>
            ))}
          </div>

          {/* Services */}
          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Services</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12, marginBottom: 20 }}>
            {services.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>No service data.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {services.map((s) => (
                  <div key={s.name} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, padding: '8px 10px', background: 'var(--surface)', borderRadius: 8 }}>
                    <span style={{ fontWeight: 600 }}>{s.name}</span>
                    <span style={{ display: 'flex', gap: 14, alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                      <span>up {fmtUptime(s.uptime_seconds)}</span>
                      <span>v{s.version ?? '—'}</span>
                      <span style={{ color: (s.status === 'active' || s.status === 'healthy' || s.status === 'ok') ? 'var(--gain)' : 'var(--warn)', fontWeight: 700, textTransform: 'uppercase', fontSize: 'var(--fs-label)'}}>{s.status}</span>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Alerts */}
          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Recent Alerts</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12 }}>
            {alerts.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>No active alerts.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {alerts.map((a, i) => (
                  <div key={a.id ?? i} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '8px 10px', background: 'var(--surface)', borderRadius: 8 }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', marginTop: 6, flexShrink: 0, background: SEV_COLOR[(a.severity ?? 'info').toLowerCase()] ?? 'var(--link)' }} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 'var(--fs-body)'}}>{a.message ?? '(no message)'}</div>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{a.service ?? ''}{a.timestamp ? ` · ${a.timestamp}` : ''}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}

      {/*
       * The engine grid, INSIDE this page's shell.
       *
       * `/observability` used to render `<><Observability /><TradingDashboard /></>`
       * as siblings, so this shell closed — header, body and the "Where to
       * next" footer — and several hundred pixels of microstructure then
       * rendered after it. The footer sat in the middle of the page.
       *
       * It also made `TradingDashboard` unmigratable: giving it its own
       * `PageShell` would have put two h1s and two footers on this route, which
       * is what the shell ratchet was asking for — it counts any component
       * named in a `<Route element=…>` and cannot see that this one holds two.
       *
       * The grid is a SECTION of observability, not a page, so this page
       * renders it.
       */}
      <TradingDashboard />
    </PageShell>
  );
};

export default Observability;
