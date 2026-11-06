import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, Circle, HelpCircle, LayoutDashboard, RefreshCw, ShieldAlert, XCircle } from 'lucide-react';
import { Activity } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { api } from '../hooks/useApi';
import { useStore, selectWsStatus } from '../store';
import { extractApiError } from '../lib/utils';
import type { LucideIcon } from 'lucide-react';

// ── Types ─────────────────────────────────────────────────────────────────────

interface ComponentStatus {
  status: 'healthy' | 'degraded' | 'unhealthy' | 'unknown';
  message: string;
  response_time_ms?: number | null;
}

interface StatusData {
  status: 'healthy' | 'degraded' | 'unhealthy';
  uptime_seconds: number;
  uptime_human: string;
  checked_at: string;
  components: Record<string, ComponentStatus>;
}

interface HistoryDay {
  date: string;
  uptime_pct: number;
}

interface FeedOutageStatus {
  health: {
    state: 'healthy' | 'degraded' | 'outage';
    is_live: boolean;
    age_s: number | null;
    sources_up: number;
    sources_total: number;
    observed_at: string;
  };
  queue: {
    pending: number;
    dropped: number;
    maxlen: number;
    max_replay_age_s: number;
  };
  outage_since: string | null;
  provider_configuration?: Record<string, { configured: boolean; status: string }>;
  paper_reference_active?: boolean;
}

/** GET /status/live-trading/gate — may the engine trade live right now. */
interface LiveGate {
  allowed: boolean;
  reason?: string;
  checked_at?: string;
  checks?: Record<string, { passed: boolean; message?: string }>;
}

/** GET /status/paper-trading/gate — progress through the validation phases. */
interface PaperGate {
  elapsed_days?: number;
  fill_count?: number;
  phase2_ready?: boolean;
  phase2_reason?: string;
  phase3_ready?: boolean;
  phase3_reason?: string;
}

/** GET /status/sharpe-progress — trades collected toward a stable Sharpe. */
interface SharpeProgress {
  trade_count?: number;
  n_needed?: number;
  pct_complete?: number;
  sharpe?: number;
}

interface Incident {
  date: string;
  uptime_pct: number;
  severity: 'major' | 'minor';
  title: string;
  resolved: boolean;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const STATUS_COLOR: Record<string, string> = {
  healthy:   'var(--ok)',
  degraded:  'var(--warn)',
  unhealthy: 'var(--failed)',
  unknown:   'var(--text-muted)',
};

const STATUS_BG: Record<string, string> = {
  healthy:   'var(--gain)',
  degraded:  'var(--warn)',
  unhealthy: 'var(--loss)',
  unknown:   'var(--raised)',
};

/** F-115: the banner's ground is a solid semantic fill, so its ink must be that
 *  fill's on-colour. `--text-strong` on `--warn` measured 1.92:1 and
 *  `--text-dim` on it 1.11:1 in the dark theme (the light theme passes by
 *  accident, because there the fills are dark). */
const STATUS_ON: Record<string, string> = {
  healthy:   'var(--on-gain)',
  degraded:  'var(--on-warn)',
  unhealthy: 'var(--on-danger)',
  unknown:   'var(--text-strong)',
};

const STATUS_BORDER: Record<string, string> = {
  healthy:   'var(--gain)',
  degraded:  'var(--warn)',
  unhealthy: 'var(--loss)',
  unknown:   'var(--text-muted)',
};

const STATUS_ICON: Record<string, LucideIcon> = {
  healthy:   CheckCircle2,
  degraded:  AlertTriangle,
  unhealthy: XCircle,
  unknown:   HelpCircle,
};

const STATUS_TEXT: Record<string, string> = {
  healthy:   'All systems operational',
  degraded:  'Partial degradation — some services affected',
  unhealthy: 'Service disruption — investigating',
  unknown:   'Status unknown',
};

const fmtTime = (iso: string) =>
  new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short' });

// ── Sub-components ────────────────────────────────────────────────────────────

const Dot: React.FC<{ status: string }> = ({ status }) => (
  <span style={{
    display: 'inline-block',
    width: 9, height: 9,
    borderRadius: '50%',
    background: STATUS_COLOR[status] ?? 'var(--text-muted)',
    flexShrink: 0,
  }} />
);

const UptimeBar: React.FC<{ history: HistoryDay[] }> = ({ history }) => (
  <div style={{ display: 'flex', gap: 2, alignItems: 'flex-end', height: 32, marginTop: 12 }}>
    {history.map((day) => {
      const pct = day.uptime_pct;
      const h = Math.max(4, Math.round(32 * pct / 100));
      const bg = pct >= 99 ? 'var(--ok)' : pct >= 90 ? 'var(--warn)' : 'var(--failed)';
      return (
        <div
          key={day.date}
          title={`${day.date}: ${pct.toFixed(1)}%`}
          style={{ flex: 1, height: h, background: bg, borderRadius: 2, minWidth: 2 }}
        />
      );
    })}
  </div>
);

// ── Main component ────────────────────────────────────────────────────────────

const StatusPage: React.FC = () => {
  const navigate = useNavigate();
  const wsStatus = useStore(selectWsStatus);
  const [data, setData] = useState<StatusData | null>(null);
  const [history, setHistory] = useState<HistoryDay[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date());
  // `/status/live-trading/gate`, `/status/paper-trading/gate` and
  // `/status/sharpe-progress` are served by the backend and had no caller
  // anywhere in the SPA (audit F185/F230). They answer the question a
  // subscriber actually has on a status page: is the system allowed to trade
  // live right now, and if not, how far off is it.
  const [liveGate, setLiveGate]   = useState<LiveGate | null>(null);
  const [paperGate, setPaperGate] = useState<PaperGate | null>(null);
  const [sharpe, setSharpe]       = useState<SharpeProgress | null>(null);
  const [feedOutage, setFeedOutage] = useState<FeedOutageStatus | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [statusRes, histRes, incidentRes, liveRes, paperRes, sharpeRes, feedOutageRes] =
        await Promise.allSettled([
          api.get<StatusData>('/status/json'),
          api.get<{ history?: HistoryDay[] }>('/status/history'),
          api.get<{ incidents: Incident[] }>('/status/incidents'),
          api.get<LiveGate>('/status/live-trading/gate'),
          api.get<PaperGate>('/status/paper-trading/gate'),
          api.get<SharpeProgress>('/status/sharpe-progress'),
          api.get<FeedOutageStatus>('/data-layer/feed-status'),
        ]);
      if (!mountedRef.current) return;
      // Each is independent: a readiness endpoint being down must not blank
      // the whole status page.
      setLiveGate(liveRes.status === 'fulfilled' ? liveRes.value.data : null);
      setPaperGate(paperRes.status === 'fulfilled' ? paperRes.value.data : null);
      setSharpe(sharpeRes.status === 'fulfilled' ? sharpeRes.value.data : null);
      setFeedOutage(feedOutageRes.status === 'fulfilled' ? feedOutageRes.value.data : null);
      if (statusRes.status === 'fulfilled') {
        setData(statusRes.value.data);
      } else {
        setError('Unable to reach the status API. Check your connection.');
        setData(null);
      }
      setHistory(
        histRes.status === 'fulfilled'
          ? (histRes.value.data.history ?? [])
          : []
      );
      setIncidents(
        incidentRes.status === 'fulfilled'
          ? (incidentRes.value.data.incidents ?? [])
          : []
      );
    } catch (err) {
      if (!mountedRef.current) return;
      setError(extractApiError(err, 'Status API unavailable.'));
    }
    if (mountedRef.current) { setLoading(false); setLastRefresh(new Date()); }
  }, []);

  useEffect(() => {
    load();
    const interval = setInterval(load, 60_000);
    return () => clearInterval(interval);
  }, [load]);

  /*
   * One shell, outliving the branches.
   *
   * This page had no h1 in ANY of its three states — not while loading, not on
   * error, not on success. It is the page a user opens when they suspect the
   * platform is broken, and it did not say what it was or offer a way onward.
   * The identity is declared once here and spread into every branch, so the
   * heading is a property of the page rather than of its request having
   * succeeded.
   */
  const shell = {
    title: 'System Status',
    icon: Activity,
    width: 'standard' as const,
    subtitle: 'Live component health, incidents and 30-day uptime',
  };

  if (loading) {
    return (
      <PageShell {...shell}>
        <p style={{ color: 'var(--text-muted)' }}>Checking system status…</p>
      </PageShell>
    );
  }

  if (error || !data) {
    return (
      <PageShell {...shell}>
        <div style={{ ...styles.banner, background: 'var(--loss)', border: '1px solid var(--loss)' }}>
          {/* the on-loss ink, not the theme's reading ink: the fill is solid */}
          <span style={{ fontSize: 32 }}><XCircle size="1em" aria-hidden /></span>
          <div>
            <div style={{ ...styles.bannerTitle, color: STATUS_ON.unhealthy }}>Status unavailable</div>
            <div style={{ ...styles.bannerSub, color: STATUS_ON.unhealthy }}>{error ?? 'No data received from the API.'}</div>
          </div>
          <button onClick={load} style={styles.refreshBtn} title="Retry">↻</button>
        </div>
      </PageShell>
    );
  }

  const status = data?.status ?? 'unknown';
  const components = data?.components ?? {};

  // Compute 30-day uptime from history
  const last30 = history.slice(-30);
  const avg30 = last30.length
    ? last30.reduce((s, d) => s + d.uptime_pct, 0) / last30.length
    : 100;

  return (
    <PageShell {...shell}>
      {/* Banner */}
      <div style={{
        ...styles.banner,
        background: STATUS_BG[status],
        border: `1px solid ${STATUS_BORDER[status]}`,
      }}>
        <span style={{ fontSize: 32 }}>{(() => { const I = STATUS_ICON[status] ?? HelpCircle; return <I size="1em" aria-hidden />; })()}</span>
        <div>
          <div style={{ ...styles.bannerTitle, color: STATUS_ON[status] ?? 'var(--text-strong)' }}>{STATUS_TEXT[status]}</div>
          <div style={{ ...styles.bannerSub, color: STATUS_ON[status] ?? 'var(--text-strong)' }}>
            Uptime: {data?.uptime_human ?? '—'} &nbsp;·&nbsp; Checked: {data ? fmtTime(data.checked_at) : '—'}
          </div>
        </div>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
          <button
            onClick={() => navigate('/dashboard')}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-xs font-bold
                       cursor-pointer transition-opacity duration-150 hover:opacity-90 focus-visible:outline-none
                       focus-visible:ring-2 focus-visible:ring-sky-500"
            style={{
              // NOT a veil of the on-colour: over a solid semantic fill it lightens
              // the ground the ink sits on (measured 3.94:1 on the warning banner,
              // from 5.20:1 without it). The pill is drawn with a border instead, so
              // the text stays on the banner's own fill.
              background: 'transparent',
              border: `1px solid color-mix(in srgb, ${STATUS_ON[status] ?? 'var(--text-strong)'} 40%, transparent)`,
              color: STATUS_ON[status] ?? 'var(--text-strong)',
            }}
          >
            <LayoutDashboard size={14} strokeWidth={1.75} aria-hidden /> Dashboard
          </button>
          <button
            onClick={load}
            title="Refresh now"
            aria-label="Refresh status now"
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg
                       cursor-pointer transition-opacity duration-150 hover:opacity-80 focus-visible:outline-none
                       focus-visible:ring-2 focus-visible:ring-sky-500"
            style={{ color: STATUS_ON[status] ?? 'var(--text-strong)' }}
          >
            <RefreshCw size={15} strokeWidth={2} aria-hidden />
          </button>
        </div>
      </div>

      {/* ── Trading readiness — surfaces /status/live-trading/gate,
             /status/paper-trading/gate and /status/sharpe-progress, none of
             which had a caller anywhere in the SPA (F185/F230). ── */}
      {(liveGate || paperGate || sharpe) && (
        <section aria-labelledby="readiness-h" style={{ marginBottom: 16 }}>
          <h2 id="readiness-h" style={{
            fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase',
            letterSpacing: '0.08em', color: 'var(--text-faint)', margin: '0 0 8px 2px',
          }}>
            Trading readiness
          </h2>

          {liveGate && (
            <div style={{
              display: 'flex', alignItems: 'flex-start', gap: 12,
              background: liveGate.allowed ? 'color-mix(in srgb, var(--gain) 8%, var(--surface))' : 'color-mix(in srgb, var(--warn) 8%, var(--surface))',
              border: `1px solid ${liveGate.allowed ? 'rgb(var(--gain-rgb) / 0.3)' : 'rgb(var(--warn-rgb) / 0.3)'}`,
              borderRadius: 10, padding: '12px 16px', marginBottom: 10,
            }}>
              {liveGate.allowed
                ? <CheckCircle2 size={18} strokeWidth={2} aria-hidden style={{ color: 'var(--ok)', flexShrink: 0, marginTop: 1 }} />
                : <ShieldAlert size={18} strokeWidth={2} aria-hidden style={{ color: 'var(--warn)', flexShrink: 0, marginTop: 1 }} />}
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: liveGate.allowed ? 'var(--ok)' : 'var(--warn)' }}>
                  {liveGate.allowed
                    ? 'Live trading is permitted'
                    : 'Live trading is blocked'}
                </div>
                {liveGate.reason && (
                  <p style={{ margin: '4px 0 0', fontSize: 12.5, lineHeight: 1.55, color: 'var(--text-dim)' }}>
                    {liveGate.reason}
                  </p>
                )}
              </div>
            </div>
          )}

          <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
            {sharpe && (
              <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, padding: '12px 14px' }}>
                <div style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-faint)' }}>
                  Statistical confidence
                </div>
                <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text)', fontFamily: 'ui-monospace, monospace', marginTop: 4 }}>
                  {sharpe.trade_count ?? 0} / {sharpe.n_needed ?? '—'} trades
                </div>
                {/* Progress toward a Sharpe the platform will trust. */}
                <div
                  role="progressbar"
                  aria-valuenow={Math.round(sharpe.pct_complete ?? 0)}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Progress toward a statistically stable Sharpe ratio"
                  style={{ height: 6, borderRadius: 3, background: 'var(--border)', marginTop: 8, overflow: 'hidden' }}
                >
                  <div style={{
                    width: `${Math.min(100, Math.max(0, sharpe.pct_complete ?? 0))}%`,
                    height: '100%', background: 'var(--accent)', transition: 'width 0.3s',
                  }} />
                </div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 6 }}>
                  {(sharpe.pct_complete ?? 0).toFixed(1)}% of the sample needed for a stable Sharpe
                </div>
              </div>
            )}

            {paperGate && (
              <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, padding: '12px 14px' }}>
                <div style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-faint)' }}>
                  Validation phases
                </div>
                <ul style={{ listStyle: 'none', margin: '8px 0 0', padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {[
                    { n: 'Phase 2 — anomaly weighting', ok: paperGate.phase2_ready, why: paperGate.phase2_reason },
                    { n: 'Phase 3 — online learning',   ok: paperGate.phase3_ready, why: paperGate.phase3_reason },
                  ].map((ph) => (
                    <li key={ph.n} style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                      {ph.ok
                        ? <CheckCircle2 size={13} strokeWidth={2.5} aria-hidden style={{ color: 'var(--ok)', flexShrink: 0, marginTop: 2 }} />
                        : <Circle size={13} strokeWidth={2} aria-hidden style={{ color: 'var(--text-faint)', flexShrink: 0, marginTop: 2 }} />}
                      <span style={{ minWidth: 0 }}>
                        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: ph.ok ? 'var(--ok)' : 'var(--text-dim)' }}>{ph.n}</span>
                        {ph.why && <span style={{ display: 'block', fontSize: 'var(--fs-label)', color: 'var(--text-muted)', lineHeight: 1.5 }}>{ph.why}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 8 }}>
                  {paperGate.fill_count ?? 0} fills over {paperGate.elapsed_days ?? 0} days
                </div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* WebSocket live status */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10,
        background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
        padding: '10px 16px', marginBottom: 16,
      }}>
        <span style={{
          width: 9, height: 9, borderRadius: '50%', flexShrink: 0,
          background: wsStatus === 'connected' ? 'var(--ok)' : wsStatus === 'connecting' ? 'var(--warn)' : 'var(--failed)',
          boxShadow: wsStatus === 'connected' ? '0 0 6px var(--ok)' : 'none',
        }} />
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
          WebSocket feed: <strong style={{ color: wsStatus === 'connected' ? 'var(--ok)' : wsStatus === 'connecting' ? 'var(--warn)' : 'var(--failed)' }}>
            {wsStatus.charAt(0).toUpperCase() + wsStatus.slice(1)}
          </strong>
        </span>
        <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
          Live market data stream
        </span>
      </div>

      {/* Server-side market-feed truth. Kept separate from WebSocket transport:
          a socket can be connected while every price provider is down, and a
          healthy provider can exist while the browser's socket is stalled. */}
      {feedOutage && (
        <div style={{
          display: 'flex', alignItems: 'flex-start', gap: 10,
          background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
          padding: '10px 16px', marginBottom: 16,
        }}>
          <span style={{
            width: 9, height: 9, borderRadius: '50%', flexShrink: 0, marginTop: 5,
            background:
              feedOutage.health.state === 'healthy'
                ? 'var(--ok)'
                : feedOutage.health.state === 'degraded'
                  ? 'var(--warn)'
                  : 'var(--failed)',
          }} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Price-provider health:{' '}
              <strong style={{
                color:
                  feedOutage.health.state === 'healthy'
                    ? 'var(--ok)'
                    : feedOutage.health.state === 'degraded'
                      ? 'var(--warn)'
                      : 'var(--failed)',
                textTransform: 'capitalize',
              }}>
                {feedOutage.health.state}
              </strong>
              {' · '}
              {feedOutage.health.sources_up}/{feedOutage.health.sources_total} sources up
              {' · '}
              {feedOutage.health.age_s == null
                ? 'no valid tick observed'
                : `last valid tick ${Math.max(0, Math.round(feedOutage.health.age_s))}s ago`}
            </div>
            {feedOutage.provider_configuration && (
              <div style={{ marginTop: 3, fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
                {Object.entries(feedOutage.provider_configuration)
                  .filter(([, provider]) => !provider.configured)
                  .map(([name, provider]) => `${name.replace(/_/g, ' ')}: ${provider.status}`)
                  .join(' · ')}
                {feedOutage.paper_reference_active ? ' · Gold display: paper reference, not live spot' : ''}
              </div>
            )}
            {(feedOutage.queue.pending > 0 || feedOutage.queue.dropped > 0 || feedOutage.outage_since) && (
              <div style={{ marginTop: 3, fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                {feedOutage.outage_since ? `Outage since ${fmtTime(feedOutage.outage_since)} · ` : ''}
                {feedOutage.queue.pending} deferred evaluation{feedOutage.queue.pending === 1 ? '' : 's'}
                {feedOutage.queue.dropped > 0 ? ` · ${feedOutage.queue.dropped} dropped by queue bound` : ''}
              </div>
            )}
          </div>
          <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-label)', color: 'var(--text-faint)', whiteSpace: 'nowrap' }}>
            Server feed supervisor
          </span>
        </div>
      )}

      {/* Components */}
      <div style={styles.sectionTitle}>Components</div>
      <div style={styles.componentsCard}>
        {Object.entries(components).map(([name, info], i, arr) => (
          <div
            key={name}
            style={{
              ...styles.componentRow,
              borderBottom: i < arr.length - 1 ? '1px solid var(--border)' : 'none',
            }}
          >
            <div style={styles.componentName}>{name.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}</div>
            <div style={styles.componentStatus}>
              <Dot status={info.status} />
              <span style={{ color: STATUS_COLOR[info.status], fontWeight: 600, textTransform: 'capitalize', fontSize: 'var(--fs-body)'}}>
                {info.status}
              </span>
            </div>
            <div style={styles.componentMsg}>
              {info.message}
              {info.response_time_ms != null && (
                <span style={{ color: 'var(--text-faint)', marginLeft: 6 }}>{info.response_time_ms}ms</span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Uptime */}
      <div style={styles.sectionTitle}>Uptime</div>
      <div style={styles.uptimeCard}>
        <div style={{ display: 'flex', gap: 32, marginBottom: 16 }}>
          <div>
            <div style={styles.uptimeValue}>{avg30.toFixed(2)}%</div>
            <div style={styles.uptimeLabel}>30-day uptime</div>
          </div>
          <div>
            <div style={{ ...styles.uptimeValue, fontSize: 'var(--fs-head)'}}>{data?.uptime_human ?? '—'}</div>
            <div style={styles.uptimeLabel}>Current uptime</div>
          </div>
        </div>
        <UptimeBar history={history} />
        <div style={styles.historyLabels}>
          <span>90 days ago</span>
          <span>Today</span>
        </div>
      </div>

      {/* Incident history */}
      <div style={styles.sectionTitle}>Recent incidents</div>
      <div style={styles.incidentCard}>
        {incidents.length === 0 ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>No incidents in the last 90 days.</p>
        ) : (
          incidents.slice(0, 10).map(inc => (
            <div key={inc.date} style={styles.incidentRow}>
              <span style={{ color: inc.severity === 'major' ? 'var(--failed)' : 'var(--warn)' }}>
                {inc.severity === 'major' ? <XCircle size="1em" aria-hidden /> : <AlertTriangle size="1em" aria-hidden />}
              </span>
              <span style={{ color: 'var(--text)', fontWeight: 500 }}>{inc.date}</span>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', flex: 1 }}>{inc.title}</span>
              <span style={{ fontSize: 'var(--fs-label)', color: inc.resolved ? 'var(--gain)' : 'var(--warn)' }}>
                {inc.resolved ? 'Resolved' : 'Ongoing'}
              </span>
            </div>
          ))
        )}
      </div>

      <div style={styles.footer}>
        Last refreshed: {lastRefresh.toLocaleTimeString()} &nbsp;·&nbsp;
        Auto-refreshes every 60s &nbsp;·&nbsp;
        <a href="/api/status/json" style={{ color: 'var(--link)' }}>JSON API</a>
      </div>
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const styles: Record<string, React.CSSProperties> = {
  page: {
    maxWidth: 760,
    margin: '0 auto',
    padding: '32px 16px',
    fontFamily: 'system-ui, -apple-system, sans-serif',
    color: 'var(--text-strong)',
    background: 'var(--surface)',
    minHeight: '100vh',
  },
  banner: {
    border: '1px solid var(--border-strong)',
    borderRadius: 12,
    padding: '20px 24px',
    marginBottom: 32,
    display: 'flex',
    alignItems: 'center',
    gap: 16,
  },
  bannerTitle: { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' },
  bannerSub: { fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 4 },
  refreshBtn: {
    marginLeft: 'auto',
    background: 'transparent',
    border: '1px solid var(--border-strong)',
    color: 'var(--text-dim)',
    borderRadius: 6,
    padding: '6px 12px',
    fontSize: 'var(--fs-title)',
    cursor: 'pointer',
    flexShrink: 0,
  },
  sectionTitle: {
    fontSize: 'var(--fs-body)',
    fontWeight: 600,
    color: 'var(--text-muted)',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    marginBottom: 10,
  },
  componentsCard: {
    background: 'var(--raised)',
    border: '1px solid var(--border-strong)',
    borderRadius: 12,
    overflow: 'hidden',
    marginBottom: 28,
  },
  componentRow: {
    display: 'grid',
    gridTemplateColumns: '1fr auto 1fr',
    alignItems: 'center',
    padding: '13px 20px',
    gap: 12,
  },
  componentName: { fontSize: 'var(--fs-body)', fontWeight: 500, color: 'var(--text)' },
  componentStatus: { display: 'flex', alignItems: 'center', gap: 7, whiteSpace: 'nowrap' },
  componentMsg: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'right' },
  uptimeCard: {
    background: 'var(--raised)',
    border: '1px solid var(--border-strong)',
    borderRadius: 12,
    padding: '20px 24px',
    marginBottom: 28,
  },
  uptimeValue: { fontSize: 'var(--fs-display)', fontWeight: 800, color: 'var(--gain)' },
  uptimeLabel: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2 },
  historyLabels: {
    display: 'flex',
    justifyContent: 'space-between',
    fontSize: 'var(--fs-label)',
    color: 'var(--text-faint)',
    marginTop: 6,
  },
  incidentCard: {
    background: 'var(--raised)',
    border: '1px solid var(--border-strong)',
    borderRadius: 12,
    padding: '16px 20px',
    marginBottom: 28,
  },
  incidentRow: {
    display: 'flex',
    alignItems: 'center',
    gap: 12,
    padding: '8px 0',
    borderBottom: '1px solid var(--border)',
    fontSize: 'var(--fs-body)',
  },
  footer: {
    textAlign: 'center',
    fontSize: 'var(--fs-body)',
    color: 'var(--text-faint)',
    paddingTop: 8,
  },
};

export default StatusPage;
