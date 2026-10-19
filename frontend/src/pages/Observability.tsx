/**
 * Observability — live platform telemetry (services, metrics, alerts).
 *
 * Wires to the roadmap observability router:
 *   GET /api/observability/metrics
 *   GET /api/observability/services
 *   GET /api/observability/alerts
 * Admin/ops surface — gated at the route level.
 *
 * Every list extends in-app: a service row opens its heartbeat/version
 * detail with a hop to the full status report; an alert opens severity,
 * service and timing; a metric tile links to where that number is acted on.
 */
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { Link } from 'react-router-dom';
import { Activity, ChevronDown, ExternalLink } from 'lucide-react';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { observabilityApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { formatTelemetryMetric, normaliseMetricsPayload, type ObservabilityMetrics } from '../lib/telemetry';
import TradingDashboard from './TradingDashboard';

interface Service {
  name: string; status: string; uptime_seconds?: number; version?: string; last_heartbeat?: string;
}
interface Alert {
  id?: string; severity?: string; message?: string; service?: string; timestamp?: string;
}
type SourceKey = 'metrics' | 'services' | 'alerts';
type SourceState = { loading: boolean; loaded: boolean; error: string | null };
const initialSourceStates: Record<SourceKey, SourceState> = {
  metrics: { loading: true, loaded: false, error: null },
  services: { loading: true, loaded: false, error: null },
  alerts: { loading: true, loaded: false, error: null },
};

const SEV_COLOR: Record<string, string> = {
  critical: 'var(--loss)', warning: 'var(--warn)', info: 'var(--link)',
};

const SEV_FILTERS = ['all', 'critical', 'warning', 'info'] as const;

const SourceNotice: React.FC<{ label: string; state: SourceState; onRetry: () => void }> = ({ label, state, onRetry }) => {
  if (state.loading && !state.loaded) return <div role="status" style={{ color: 'var(--text-muted)', padding: 12 }}>Loading {label.toLowerCase()}…</div>;
  if (!state.error) return null;
  return (
    <div role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 12px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 7, color: 'var(--loss)' }}>
      <span>{label} unavailable: {state.error}</span>
      <button onClick={onRetry} style={{ padding: '4px 10px', background: 'transparent', border: '1px solid var(--loss)', borderRadius: 5, color: 'var(--loss)', cursor: 'pointer', fontWeight: 700 }}>Retry {label}</button>
    </div>
  );
};

function fmtUptime(s?: number): string {
  if (!s || s <= 0) return '—';
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}

const Observability: React.FC = () => {
  const [metrics, setMetrics] = useState<ObservabilityMetrics | null>(null);
  const [services, setServices] = useState<Service[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [sourceStates, setSourceStates] = useState(initialSourceStates);
  const [allSourcesFailed, setAllSourcesFailed] = useState(false);
  const [sevFilter, setSevFilter] = useState<(typeof SEV_FILTERS)[number]>('all');
  const [openService, setOpenService] = useState<string | null>(null);
  const [openAlert, setOpenAlert] = useState<string | null>(null);
  const mountedRef = useRef(true);

  const readSource = useCallback(async <T,>(key: SourceKey, request: () => Promise<{ data: T }>, onSuccess: (data: T) => void): Promise<boolean> => {
    setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: true, error: null } }));
    try {
      const response = await request();
      if (!mountedRef.current) return false;
      onSuccess(response.data);
      setSourceStates((current) => ({ ...current, [key]: { loading: false, loaded: true, error: null } }));
      return true;
    } catch (error) {
      if (!mountedRef.current) return false;
      setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: false, loaded: true, error: extractApiError(error, 'request failed') } }));
      return false;
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    const results = await Promise.all([
      readSource('metrics', observabilityApi.metrics, (data) => setMetrics(normaliseMetricsPayload(data))),
      readSource('services', observabilityApi.services, (data) => setServices(data?.services ?? [])),
      readSource('alerts', observabilityApi.alerts, (data) => setAlerts(data?.alerts ?? [])),
    ]);
    if (mountedRef.current) {
      setAllSourcesFailed(results.every((result) => !result));
      setLoading(false);
    }
  }, [readSource]);

  useEffect(() => {
    mountedRef.current = true;
    load();
    const id = window.setInterval(load, 15000);
    return () => { mountedRef.current = false; window.clearInterval(id); };
  }, [load]);

  const shownAlerts = sevFilter === 'all'
    ? alerts
    : alerts.filter((a) => (a.severity ?? 'info').toLowerCase() === sevFilter);

  const tiles: { label: string; value: string; to: string; hint: string }[] = [
    { label: 'CPU', value: formatTelemetryMetric(metrics, 'cpu_percent', (value) => `${value.toFixed(1)}%`), to: '/system-status', hint: 'component health' },
    { label: 'Memory', value: formatTelemetryMetric(metrics, 'memory_percent', (value) => `${value.toFixed(1)}%`), to: '/system-status', hint: 'component health' },
    { label: 'Req/s', value: formatTelemetryMetric(metrics, 'request_rate', (value) => value.toFixed(1)), to: '/system-status', hint: 'API health' },
    { label: 'Error rate', value: formatTelemetryMetric(metrics, 'error_rate', (value) => `${(value * 100).toFixed(2)}%`), to: '/system-status', hint: 'API health' },
    { label: 'Connections', value: formatTelemetryMetric(metrics, 'active_connections'), to: '/system-status', hint: 'live sockets' },
  ];

  // The three telemetry reads behind the panels, openable where they are. The board holds the
  // answers the page received; it never asks a second time.
  const board = useLiveBoard({
    id: 'observability',
    title: 'Telemetry board',
    sources: [
      { id: 'metrics', label: 'Metrics', endpoint: '/api/observability/metrics' },
      { id: 'services', label: 'Services', endpoint: '/api/observability/services' },
      { id: 'alerts', label: 'Alerts', endpoint: '/api/observability/alerts' },
    ],
  });

  return (
    <PageShell reads={false}
      title="Observability"
      subtitle="Live telemetry: services, load and alerts — with the engine grid beneath."
      icon={Activity}
      width="standard"
      actions={
        <button onClick={load} style={{ padding: '6px 14px', background: 'var(--accent-soft)', border: '1px solid var(--accent-edge)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
          ↻ Refresh
        </button>
      }
      related={[
        { to: '/system-status', label: 'System Status', hint: 'The operator-facing health report', icon: Activity },
        { to: '/transparency', label: 'Transparency', hint: 'Decision-level audit behind the numbers', icon: Activity },
      ]}
    >
      <div style={{ marginBottom: 18 }}><PayloadWorkspace config={board} testId="observability-workspace" height={210} /></div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 16 }}>
        <div role="group" aria-label="Filter alerts by severity" style={{ display: 'flex', gap: 6 }}>
          {SEV_FILTERS.map((f) => (
            <button
              key={f}
              onClick={() => setSevFilter(f)}
              aria-pressed={sevFilter === f}
              style={{
                padding: '3px 10px', borderRadius: 999, cursor: 'pointer',
                fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'capitalize',
                background: sevFilter === f ? 'var(--accent)' : 'var(--surface)',
                color: sevFilter === f ? 'var(--accent-ink)' : 'var(--text-dim)',
                border: `1px solid ${sevFilter === f ? 'var(--accent-edge)' : 'var(--border-strong)'}`,
              }}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {loading && <div style={{ color: 'var(--text-muted)', padding: 20 }}>Loading telemetry…</div>}
      {!loading && (
        <>
          {allSourcesFailed && (
            <div role="alert" style={{ padding: '10px 12px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 16 }}>
              <div>Failed to load observability data.</div>
              <div style={{ marginTop: 4, fontSize: 'var(--fs-label)' }}>Use the source-specific retry controls below.</div>
            </div>
          )}
          {metrics && metrics.availability === 'unavailable' && (
            <div role="status" style={{ padding: '10px 12px', background: 'var(--surface)', border: '1px solid var(--warn)', borderRadius: 8, color: 'var(--text-dim)', marginBottom: 16 }}>
              Telemetry is unavailable{metrics.unavailable_reason ? `: ${metrics.unavailable_reason.split('_').join(' ')}` : ''}. Values are not shown as zero.
            </div>
          )}
          {/* Metrics strip — each tile links to where the number is acted on */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 20 }}>
            {tiles.map((t) => (
              <Link
                key={t.label}
                to={t.to}
                title={t.hint}
                style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px', textDecoration: 'none', color: 'inherit', display: 'block' }}
              >
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>{t.label}</div>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700 }}>{t.value}</div>
              </Link>
            ))}
          </div>

          {/* Services */}
          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Services</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12, marginBottom: 20 }}>
            <SourceNotice label="Services" state={sourceStates.services} onRetry={() => void load()} />
            {sourceStates.services.loaded && !sourceStates.services.error && services.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>No service data.</div>
            ) : sourceStates.services.loaded && !sourceStates.services.error ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {services.map((s) => {
                  const open = openService === s.name;
                  const healthy = s.status === 'active' || s.status === 'healthy' || s.status === 'ok';
                  return (
                    <div key={s.name} style={{ background: 'var(--surface)', borderRadius: 8, border: open ? '1px solid var(--accent-edge)' : '1px solid transparent' }}>
                      <button
                        onClick={() => setOpenService(open ? null : s.name)}
                        aria-expanded={open}
                        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, padding: '8px 10px', background: 'transparent', border: 'none', width: '100%', textAlign: 'left', cursor: 'pointer', color: 'inherit', font: 'inherit' }}
                      >
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                          <ChevronDown size={13} aria-hidden style={{ transform: open ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 120ms', color: 'var(--text-muted)' }} />
                          {s.name}
                        </span>
                        <span style={{ display: 'flex', gap: 14, alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                          <span>up {fmtUptime(s.uptime_seconds)}</span>
                          <span>v{s.version ?? '—'}</span>
                          <span style={{ color: healthy ? 'var(--gain)' : 'var(--warn)', fontWeight: 700, textTransform: 'uppercase', fontSize: 'var(--fs-label)' }}>{s.status}</span>
                        </span>
                      </button>
                      {open && (
                        <div style={{ padding: '0 10px 10px 31px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
                          <div><span style={{ color: 'var(--text-muted)' }}>Status</span><br />{s.status}</div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Uptime</span><br />{fmtUptime(s.uptime_seconds)}</div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Version</span><br />v{s.version ?? '—'}</div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Last heartbeat</span><br />{s.last_heartbeat ?? '—'}</div>
                          <div style={{ gridColumn: '1 / -1' }}>
                            <Link to="/system-status" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--link)', fontWeight: 600 }}>
                              <ExternalLink size={13} aria-hidden /> Full status report
                            </Link>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : null}
          </div>

          {/* Alerts */}
          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Recent Alerts</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12 }}>
            <SourceNotice label="Alerts" state={sourceStates.alerts} onRetry={() => void load()} />
            {sourceStates.alerts.loaded && !sourceStates.alerts.error && shownAlerts.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>
                {alerts.length === 0 ? 'No active alerts.' : 'No alerts at this severity.'}
              </div>
            ) : sourceStates.alerts.loaded && !sourceStates.alerts.error ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {shownAlerts.map((a, i) => {
                  const id = a.id ?? String(i);
                  const open = openAlert === id;
                  return (
                    <div key={id} style={{ background: 'var(--surface)', borderRadius: 8, border: open ? '1px solid var(--accent-edge)' : '1px solid transparent' }}>
                      <button
                        onClick={() => setOpenAlert(open ? null : id)}
                        aria-expanded={open}
                        aria-label={`Toggle alert ${a.message ?? id}`}
                        style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '8px 10px', background: 'transparent', border: 'none', width: '100%', textAlign: 'left', cursor: 'pointer', color: 'inherit', font: 'inherit' }}
                      >
                        <span style={{ width: 8, height: 8, borderRadius: '50%', marginTop: 6, flexShrink: 0, background: SEV_COLOR[(a.severity ?? 'info').toLowerCase()] ?? 'var(--link)' }} />
                        <span style={{ flex: 1, minWidth: 0 }}>
                          <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 'var(--fs-body)' }}>
                            <ChevronDown size={13} aria-hidden style={{ transform: open ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 120ms', color: 'var(--text-muted)', flexShrink: 0 }} />
                            {a.message ?? '(no message)'}
                          </span>
                          <span style={{ display: 'block', fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>{a.service ?? ''}{a.timestamp ? ` · ${a.timestamp}` : ''}</span>
                        </span>
                      </button>
                      {open && (
                        <div style={{ padding: '0 10px 10px 31px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
                          <div><span style={{ color: 'var(--text-muted)' }}>Severity</span><br /><span style={{ color: SEV_COLOR[(a.severity ?? 'info').toLowerCase()] ?? 'var(--link)', fontWeight: 700, textTransform: 'uppercase' }}>{a.severity ?? 'info'}</span></div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Service</span><br />{a.service ?? '—'}</div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Raised</span><br />{a.timestamp ?? '—'}</div>
                          <div><span style={{ color: 'var(--text-muted)' }}>Alert id</span><br />{a.id ?? '—'}</div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : null}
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
