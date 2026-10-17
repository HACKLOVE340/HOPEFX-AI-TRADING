/**
 * pages/TCADashboard.tsx
 * Route: /tca
 *
 * Production Transaction Cost Analysis dashboard.
 * Connects to /api/tca/* endpoints — no mocks, no stubs.
 *
 * Panels:
 *   - KPI strip (7 metrics)
 *   - Slippage trend chart (Recharts AreaChart, last 50 fills)
 *   - Latency trend chart (Recharts LineChart, last 50 fills)
 *   - Per-broker table with alert badges
 *   - Session breakdown
 *   - Recent fills table (paginated, filterable)
 *   - Active alerts panel
 *   - Admin: flush records
 */

import React, { useCallback, useMemo, useState, useEffect, useRef } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { useNavigate } from 'react-router-dom';
import { RelatedPages } from '../components';
import { AlertTriangle, BarChart3, BookOpen, CheckCircle2, ClipboardList, LineChart, Repeat, Target, TrendingDown, TrendingUp, Trophy, Zap } from 'lucide-react';
import { api as sharedApi } from '../hooks/useApi';
import {
  useQuery,
  useMutation,
  useQueryClient,
} from '@tanstack/react-query';
import { createChart, AreaSeries, LineSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi, UTCTimestamp } from 'lightweight-charts';
import { MetricCard } from '../components/MetricCard';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { useStore, selectUser } from '../store';

// ── Types ─────────────────────────────────────────────────────────────────────

interface TCAReport {
  broker: string;
  symbol: string | null;
  session: string | null;
  n_trades: number;
  mean_slippage_bps: number;
  median_slippage_bps: number;
  p95_slippage_bps: number;
  p99_slippage_bps: number;
  std_slippage_bps: number;
  total_slippage_usd: number;
  mean_latency_ms: number;
  p95_latency_ms: number;
  mean_signal_to_fill_ms: number;
  adverse_fill_rate: number;
  price_improvement_rate: number;
  alert_triggered: boolean;
  generated_at: string;
}

interface TCARecord {
  request_id: string;
  symbol: string;
  side: string;
  signal_price: number;
  fill_price: number;
  filled_quantity: number;
  slippage_bps: number;
  slippage_usd: number;
  broker: string;
  latency_ms: number;
  signal_to_fill_ms: number;
  model_version: string;
  session: string;
  signal_time: string;
  fill_time: string;
}

interface TCAAlert {
  broker: string;
  symbol: string | null;
  mean_slippage_bps: number;
  p95_slippage_bps: number;
  threshold_bps: number;
  n_trades: number;
  generated_at: string;
}

interface TCAStats {
  n_trades: number;
  mean_slippage_bps: number;
  median_slippage_bps: number;
  p95_slippage_bps: number;
  p99_slippage_bps: number;
  adverse_fill_rate: number;
  price_improvement_rate: number;
  mean_latency_ms: number;
  p95_latency_ms: number;
  mean_signal_to_fill_ms: number;
  by_session: Record<string, { n_trades: number; mean_slippage_bps: number; adverse_rate: number }>;
  by_broker: Record<string, { n_trades: number; mean_slippage_bps: number; p95_slippage_bps: number }>;
  message?: string;
}

// ── API ───────────────────────────────────────────────────────────────────────
// Uses the shared axios instance — JWT injected automatically via interceptor.

const tcaApi = {
  reports: (lastN = 500) =>
    sharedApi.get<TCAReport[]>('/tca/report', { params: { last_n: lastN } })
      .then(r => r.data ?? []),

  records: (n = 100) =>
    sharedApi.get<TCARecord[]>('/tca/records', { params: { n } })
      .then(r => r.data ?? []),

  alerts: () =>
    sharedApi.get<TCAAlert[]>('/tca/alerts')
      .then(r => r.data ?? []),

  stats: (n = 500) =>
    sharedApi.get<TCAStats>('/tca/stats', { params: { n } })
      .then(r => r.data),

  flush: () =>
    sharedApi.delete('/tca/records')
      .then(r => r.data),
};

// ── Query keys ────────────────────────────────────────────────────────────────

const QK = {
  reports: ['tca', 'reports'] as const,
  records: ['tca', 'records'] as const,
  alerts:  ['tca', 'alerts']  as const,
  stats:   ['tca', 'stats']   as const,
};

// ── Colour helpers ────────────────────────────────────────────────────────────

/* F-122: these are CSS text colours, so they resolve in the cascade — no
   tokenColor() and no hex. (The lightweight-charts option objects further
   down DO keep tokenColor: the library paints them into a canvas.) */
function slippageColor(bps: number): string {
  if (bps > 10) return 'var(--loss)';
  if (bps > 5)  return 'var(--warn)';
  if (bps > 2)  return 'var(--warn)';
  if (bps < 0)  return 'var(--gain)';
  return 'var(--text-dim)';
}

const SESSION_COLOURS: Record<string, string> = {
  london:    'var(--link)',
  new_york:  'var(--accent)',
  asia:      'var(--warn)',
  off_hours: 'var(--text-muted)',
};

function sessionDot(session: string): React.CSSProperties {
  return {
    width: 8, height: 8, borderRadius: '50%',
    background: SESSION_COLOURS[session] ?? 'var(--text-muted)',
    flexShrink: 0, display: 'inline-block',
  };
}

function sessionChip(session: string): React.CSSProperties {
  const c = SESSION_COLOURS[session] ?? 'var(--text-muted)';
  return {
    // Was `c + '22'`: a hex-alpha suffix only works while the colour is a
    // literal, and it caps the colour at whatever the string happens to be.
    // color-mix resolves in the cascade for a token ink — and the tint sits
    // under its own role ink inside the derived cap.
    background: `color-mix(in srgb, ${c} 13%, var(--surface))`, border: `1px solid ${c}`, borderRadius: 10,
    color: c, fontSize: 10, fontWeight: 700, padding: '2px 7px',
    textTransform: 'capitalize', whiteSpace: 'nowrap',
  };
}

// ── CSV export ────────────────────────────────────────────────────────────────

function exportCSV(records: TCARecord[]): void {
  const headers = [
    'fill_time','symbol','side','signal_price','fill_price',
    'slippage_bps','slippage_usd','latency_ms','signal_to_fill_ms',
    'broker','session','model_version','request_id',
  ];
  const rows = records.map(r =>
    headers.map(h => {
      const v = (r as unknown as Record<string, unknown>)[h];
      return typeof v === 'string' && v.includes(',') ? `"${v}"` : String(v ?? '');
    }).join(',')
  );
  const csv = [headers.join(','), ...rows].join('\n');
  const blob = new Blob([csv], { type: 'text/csv' });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href     = url;
  a.download = `tca_fills_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// ── Slippage trend chart ──────────────────────────────────────────────────────

interface TrendPoint { t: string; slippage: number; latency: number; rawMs: number }

function buildTrendPoints(records: TCARecord[]): TrendPoint[] {
  return [...records]
    .sort((a, b) => new Date(a.fill_time).getTime() - new Date(b.fill_time).getTime())
    .slice(-50)
    .map(r => ({
      t:        new Date(r.fill_time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      slippage: parseFloat(r.slippage_bps.toFixed(2)),
      latency:  parseFloat(r.latency_ms.toFixed(1)),
      rawMs:    new Date(r.fill_time).getTime(),
    }));
}

// ── LWC helper ────────────────────────────────────────────────────────────────

function toUT(ms: number): UTCTimestamp {
  return Math.floor(ms / 1000) as UTCTimestamp;
}

// ── Slippage trend chart (AreaSeries) ─────────────────────────────────────────

const SlippageTrendChart: React.FC<{ points: TrendPoint[] }> = ({ points }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartApiRef  = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Area'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--sunken') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--raised') }, horzLines: { color: tokenColor('--raised') } },
      rightPriceScale: { borderColor: tokenColor('--raised') },
      timeScale: { borderColor: tokenColor('--raised'), timeVisible: true, secondsVisible: false },
      height: 140,
      width:  containerRef.current.clientWidth,
    });
    const series = chart.addSeries(AreaSeries, {
      lineColor:    tokenColor('--warn'),
      topColor:     'rgba(249,115,22,0.35)',
      bottomColor:  'rgba(249,115,22,0)',
      lineWidth:    2,
      priceFormat:  { type: 'price', precision: 2 },
    });
    // Reference line at 5 bps
    series.createPriceLine({ price: 5, color: tokenColor('--loss'), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '5 bps' });
    chartApiRef.current = chart;
    seriesRef.current   = series;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartApiRef.current) {
          chartApiRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    ro.observe(containerRef.current);
    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartApiRef.current = null;
      seriesRef.current   = null;
    };
  }, []);

  useEffect(() => {
    if (!seriesRef.current || !points.length) return;
    seriesRef.current.setData(
      points.map(p => ({ time: toUT(p.rawMs), value: p.slippage })),
    );
    chartApiRef.current?.timeScale().fitContent();
  }, [points]);

  return <div ref={containerRef} style={{ width: '100%', height: 140 }} />;
};

// ── Latency trend chart (LineSeries) ──────────────────────────────────────────

const LatencyTrendChart: React.FC<{ points: TrendPoint[] }> = ({ points }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartApiRef  = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Line'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--sunken') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--raised') }, horzLines: { color: tokenColor('--raised') } },
      rightPriceScale: { borderColor: tokenColor('--raised') },
      timeScale: { borderColor: tokenColor('--raised'), timeVisible: true, secondsVisible: false },
      height: 140,
      width:  containerRef.current.clientWidth,
    });
    const series = chart.addSeries(LineSeries, {
      color:    tokenColor('--link'),
      lineWidth: 2,
      priceFormat: { type: 'price', precision: 1 },
    });
    // Reference line at 100 ms
    series.createPriceLine({ price: 100, color: tokenColor('--warn'), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '100ms' });
    chartApiRef.current = chart;
    seriesRef.current   = series;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartApiRef.current) {
          chartApiRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    ro.observe(containerRef.current);
    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartApiRef.current = null;
      seriesRef.current   = null;
    };
  }, []);

  useEffect(() => {
    if (!seriesRef.current || !points.length) return;
    seriesRef.current.setData(
      points.map(p => ({ time: toUT(p.rawMs), value: p.latency })),
    );
    chartApiRef.current?.timeScale().fitContent();
  }, [points]);

  return <div ref={containerRef} style={{ width: '100%', height: 140 }} />;
};

// ── Main component ────────────────────────────────────────────────────────────

const RECORDS_PER_PAGE = 20;

const TCADashboard: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore(selectUser);
  const isAdmin = user?.role === 'admin' || user?.role === 'superadmin';
  const qc = useQueryClient();

  // ── Filters ──────────────────────────────────────────────────────────────
  const [brokerFilter,  setBrokerFilter]  = useState('');
  const [symbolFilter,  setSymbolFilter]  = useState('');
  const [sessionFilter, setSessionFilter] = useState('');
  const [recordsPage,   setRecordsPage]   = useState(0);
  const [flushConfirm,  setFlushConfirm]  = useState(false);

  // ── Queries ───────────────────────────────────────────────────────────────
  const { data: reports = [], isLoading: loadingReports } = useQuery({
    queryKey: QK.reports,
    queryFn:  () => tcaApi.reports(500),
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const { data: records = [], isLoading: loadingRecords } = useQuery({
    queryKey: QK.records,
    queryFn:  () => tcaApi.records(200),
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const { data: alerts = [], isLoading: loadingAlerts } = useQuery({
    queryKey: QK.alerts,
    queryFn:  tcaApi.alerts,
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const { data: stats, isLoading: loadingStats } = useQuery({
    queryKey: QK.stats,
    queryFn:  () => tcaApi.stats(500),
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const loading = loadingReports || loadingRecords || loadingAlerts || loadingStats;

  // ── Flush mutation (admin only) ───────────────────────────────────────────
  const flushMutation = useMutation({
    mutationFn: tcaApi.flush,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['tca'] });
      setFlushConfirm(false);
    },
  });

  // ── Manual refresh ────────────────────────────────────────────────────────
  const refresh = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['tca'] });
  }, [qc]);

  // ── Derived: filter options ───────────────────────────────────────────────
  const brokerOptions  = useMemo(() => [...new Set(records.map(r => r.broker))].sort(),  [records]);
  const symbolOptions  = useMemo(() => [...new Set(records.map(r => r.symbol))].sort(),  [records]);
  const sessionOptions = useMemo(() => [...new Set(records.map(r => r.session))].sort(), [records]);

  // ── Derived: filtered records ─────────────────────────────────────────────
  const filteredRecords = useMemo(() => {
    let rs = records;
    if (brokerFilter)  rs = rs.filter(r => r.broker  === brokerFilter);
    if (symbolFilter)  rs = rs.filter(r => r.symbol  === symbolFilter);
    if (sessionFilter) rs = rs.filter(r => r.session === sessionFilter);
    return rs;
  }, [records, brokerFilter, symbolFilter, sessionFilter]);

  const totalPages   = Math.max(1, Math.ceil(filteredRecords.length / RECORDS_PER_PAGE));
  const pagedRecords = filteredRecords.slice(
    recordsPage * RECORDS_PER_PAGE,
    (recordsPage + 1) * RECORDS_PER_PAGE,
  );

  // Reset page when filters change
  const handleBrokerFilter = (v: string)  => { setBrokerFilter(v);  setRecordsPage(0); };
  const handleSymbolFilter = (v: string)  => { setSymbolFilter(v);  setRecordsPage(0); };
  const handleSessionFilter = (v: string) => { setSessionFilter(v); setRecordsPage(0); };

  // ── Derived: trend points ─────────────────────────────────────────────────
  const trendPoints = useMemo(() => buildTrendPoints(filteredRecords), [filteredRecords]);

  // ── KPIs ──────────────────────────────────────────────────────────────────
  const meanSlippage  = stats?.mean_slippage_bps       ?? 0;
  const p95Slippage   = stats?.p95_slippage_bps        ?? 0;
  const adverseRate   = stats?.adverse_fill_rate        ?? 0;
  const improvRate    = stats?.price_improvement_rate   ?? 0;
  const meanLatency   = stats?.mean_latency_ms          ?? 0;
  const meanS2F       = stats?.mean_signal_to_fill_ms   ?? 0;
  const totalTrades   = stats?.n_trades                 ?? 0;

  // ── Render ────────────────────────────────────────────────────────────────
  // The three reads behind the cost analysis: the report, the raw records and the statistics.
  // Opening them here is the difference between a number and the transaction it came from.
  const board = useLiveBoard({
    id: 'tca',
    title: 'Cost analysis board',
    sources: [
      { id: 'report', label: 'Report', endpoint: '/api/tca/report' },
      { id: 'records', label: 'Records', endpoint: '/api/tca/records' },
      { id: 'stats', label: 'Statistics', endpoint: '/api/tca/stats' },
    ],
  });

  return (
    <PageShell reads={false} width="wide"
        title="Transaction Cost Analysis"
        subtitle="Signal-price vs fill-price slippage across all brokers and sessions"
        actions={
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {loading && <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}>Updating…</span>}
            <button
              onClick={() => navigate('/pnl')}
              style={{ ...pg.btn, background: 'rgb(var(--ai-model-rgb) / 0.1)', borderColor: 'rgb(var(--ai-model-rgb) / 0.3)', color: 'var(--ai-model)' }}
            >
              <TrendingUp size="1em" aria-hidden /> View P&L Impact
            </button>
            <button style={pg.btn} onClick={refresh} disabled={loading}>Refresh</button>
            <button style={pg.btnCsv} onClick={() => exportCSV(filteredRecords)} disabled={filteredRecords.length === 0}>
              ↓ CSV
            </button>
            {isAdmin && !flushConfirm && (
              <button style={pg.btnDanger} onClick={() => setFlushConfirm(true)}>Flush Records</button>
            )}
            {isAdmin && flushConfirm && (
              <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <span style={{ color: 'var(--loss)', fontSize: 'var(--fs-label)'}}>Confirm flush?</span>
                <button
                  style={{ ...pg.btnDanger, opacity: flushMutation.isPending ? 0.6 : 1 }}
                  onClick={() => flushMutation.mutate()}
                  disabled={flushMutation.isPending}
                >
                  {flushMutation.isPending ? 'Flushing…' : 'Yes, flush'}
                </button>
                <button style={pg.btn} onClick={() => setFlushConfirm(false)}>Cancel</button>
              </div>
            )}
          </div>
        }
    >

      <div style={{ marginBottom: 18 }}><PayloadWorkspace config={board} testId="tca-workspace" height={210} /></div>
      {/* Alert banner */}
      {alerts.length > 0 && (
        <div style={pg.alertBanner}>
          <span style={{ fontWeight: 700 }}>
            <AlertTriangle size="1em" aria-hidden /> {alerts.length} broker{alerts.length > 1 ? 's' : ''} above slippage threshold
          </span>
          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>
            {alerts.map(a => a.broker).join(', ')}
          </span>
        </div>
      )}

      {flushMutation.isError && (
        <div style={pg.errorBanner}>
          Flush failed — {(flushMutation.error as Error)?.message ?? 'unknown error'}
        </div>
      )}

      {/* KPI strip */}
      <div style={pg.kpiGrid}>
        <MetricCard label="Mean Slippage"    value={`${meanSlippage.toFixed(2)} bps`}
          delta={meanSlippage > 5 ? 'Above 5 bps' : 'Within threshold'}
          deltaPositive={meanSlippage <= 5} icon={<TrendingDown size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="P95 Slippage"     value={`${p95Slippage.toFixed(2)} bps`}
          icon={<BarChart3 size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="Adverse Fill Rate" value={`${(adverseRate * 100).toFixed(1)}%`}
          delta={adverseRate > 0.6 ? 'High' : 'Normal'}
          deltaPositive={adverseRate <= 0.6} icon={<Target size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="Price Improvement" value={`${(improvRate * 100).toFixed(1)}%`}
          delta={improvRate > 0.2 ? 'Good' : undefined}
          deltaPositive={improvRate > 0.2} icon={<CheckCircle2 size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="Mean Latency"     value={`${meanLatency.toFixed(1)} ms`}
          delta={meanLatency > 100 ? '>100ms' : '<100ms'}
          deltaPositive={meanLatency <= 100} icon={<Zap size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="Signal→Fill"      value={`${meanS2F.toFixed(1)} ms`}
          icon={<Repeat size={14} strokeWidth={2} aria-hidden />} loading={loading} />
        <MetricCard label="Total Trades"     value={totalTrades.toLocaleString()}
          icon={<ClipboardList size={14} strokeWidth={2} aria-hidden />} loading={loading} />
      </div>

      {/* Trend charts */}
      {trendPoints.length > 1 && (
        <div style={pg.twoCol}>
          <div style={pg.panel}>
            <div style={pg.panelHdr}>
              <span style={pg.panelTitle}>Slippage Trend (last {trendPoints.length} fills)</span>
              <span style={{ ...pg.badge, color: slippageColor(meanSlippage) }}>
                avg {meanSlippage.toFixed(2)} bps
              </span>
            </div>
            <div style={{ padding: '8px 8px 4px' }}>
              <SlippageTrendChart points={trendPoints} />
            </div>
          </div>
          <div style={pg.panel}>
            <div style={pg.panelHdr}>
              <span style={pg.panelTitle}>Latency Trend (last {trendPoints.length} fills)</span>
              <span style={{ ...pg.badge, color: meanLatency > 100 ? 'var(--warn)' : 'var(--gain)' }}>
                avg {meanLatency.toFixed(1)} ms
              </span>
            </div>
            <div style={{ padding: '8px 8px 4px' }}>
              <LatencyTrendChart points={trendPoints} />
            </div>
          </div>
        </div>
      )}

      {/* Broker table + Session breakdown */}
      <div style={pg.twoCol}>
        {/* Per-broker table */}
        <div style={pg.panel}>
          <div style={pg.panelHdr}>
            <span style={pg.panelTitle}>Broker Performance</span>
            <span style={pg.badge}>{reports.length} brokers</span>
          </div>
          {reports.length === 0 ? (
            <div style={pg.empty}>No broker data yet — fills will appear here.</div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={pg.table}>
                <thead>
                  <tr>
                    {['Broker','Trades','Mean bps','P95 bps','P99 bps','Adverse%','Latency ms','Slip $','Status'].map(h => (
                      <th key={h} style={pg.th}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {reports.map((r, i) => (
                    <tr key={`${r.broker}-${i}`} style={i % 2 === 0 ? pg.rowEven : pg.rowOdd}>
                      <td style={pg.td}><span style={pg.brokerBadge}>{r.broker}</span></td>
                      <td style={pg.tdNum}>{r.n_trades.toLocaleString()}</td>
                      <td style={{ ...pg.tdNum, color: slippageColor(r.mean_slippage_bps) }}>
                        {r.mean_slippage_bps.toFixed(2)}
                      </td>
                      <td style={{ ...pg.tdNum, color: slippageColor(r.p95_slippage_bps) }}>
                        {r.p95_slippage_bps.toFixed(2)}
                      </td>
                      <td style={pg.tdNum}>{r.p99_slippage_bps.toFixed(2)}</td>
                      <td style={pg.tdNum}>{(r.adverse_fill_rate * 100).toFixed(1)}%</td>
                      <td style={{ ...pg.tdNum, color: r.mean_latency_ms > 100 ? 'var(--warn)' : 'var(--text-dim)' }}>
                        {r.mean_latency_ms.toFixed(1)}
                      </td>
                      <td style={pg.tdNum}>${r.total_slippage_usd.toFixed(2)}</td>
                      <td style={pg.td}>
                        {r.alert_triggered
                          ? <span style={pg.alertPill}>ALERT</span>
                          : <span style={pg.okPill}>OK</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Session breakdown + active alerts */}
        <div style={pg.panel}>
          <div style={pg.panelHdr}>
            <span style={pg.panelTitle}>Session Breakdown</span>
          </div>
          {!stats?.by_session || Object.keys(stats.by_session).length === 0 ? (
            <div style={pg.empty}>No session data yet.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              {Object.entries(stats.by_session).map(([session, s]) => (
                <div key={session} style={pg.sessionRow}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={sessionDot(session)} />
                    <span style={{ color: 'var(--text-strong)', fontSize: 'var(--fs-body)', fontWeight: 600, textTransform: 'capitalize' }}>
                      {session.replace('_', ' ')}
                    </span>
                    <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}>{s.n_trades} trades</span>
                  </div>
                  <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
                    <span style={{ color: slippageColor(s.mean_slippage_bps), fontSize: 'var(--fs-body)', fontWeight: 600 }}>
                      {Number.isFinite(s.mean_slippage_bps) ? s.mean_slippage_bps.toFixed(2) : '—'} bps
                    </span>
                    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>
                      {Number.isFinite(s.adverse_rate) ? (s.adverse_rate * 100).toFixed(0) : '—'}% adverse
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {alerts.length > 0 && (
            <>
              <div style={{ ...pg.panelHdr, borderTop: '1px solid var(--border)', marginTop: 8 }}>
                <span style={pg.panelTitle}>Active Alerts</span>
                <span style={{ ...pg.badge, background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', color: 'var(--loss)' }}>
                  {alerts.length}
                </span>
              </div>
              {alerts.map((a, i) => (
                <div key={i} style={pg.alertRow}>
                  <div>
                    <span style={pg.brokerBadge}>{a.broker}</span>
                    {a.symbol && <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginLeft: 6 }}>{a.symbol}</span>}
                    <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 2 }}>
                      {new Date(a.generated_at).toLocaleTimeString()} · {a.n_trades} trades
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700 }}>
                      {a.mean_slippage_bps.toFixed(2)} bps
                    </div>
                    <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}>
                      threshold: {a.threshold_bps} bps
                    </div>
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Recent fills — filters + paginated table */}
      <div style={pg.panel}>
        <div style={pg.panelHdr}>
          <span style={pg.panelTitle}>Recent Fills</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {/* Filters */}
            <select style={pg.select} value={brokerFilter}  onChange={e => handleBrokerFilter(e.target.value)}>
              <option value="">All Brokers</option>
              {brokerOptions.map(b => <option key={b} value={b}>{b}</option>)}
            </select>
            <select style={pg.select} value={symbolFilter}  onChange={e => handleSymbolFilter(e.target.value)}>
              <option value="">All Symbols</option>
              {symbolOptions.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
            <select style={pg.select} value={sessionFilter} onChange={e => handleSessionFilter(e.target.value)}>
              <option value="">All Sessions</option>
              {sessionOptions.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
            <span style={pg.badge}>{filteredRecords.length} records</span>
            {/* Pagination */}
            <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
              <button style={pg.pageBtn} onClick={() => setRecordsPage(p => Math.max(0, p - 1))} disabled={recordsPage === 0}>‹</button>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', padding: '0 4px' }}>
                {recordsPage + 1}/{totalPages}
              </span>
              <button style={pg.pageBtn} onClick={() => setRecordsPage(p => Math.min(totalPages - 1, p + 1))} disabled={recordsPage >= totalPages - 1}>›</button>
            </div>
          </div>
        </div>

        {filteredRecords.length === 0 ? (
          <div style={{ ...pg.empty, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
            <div style={{ fontSize: 36 }}><BarChart3 size="1em" aria-hidden /></div>
            <div style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--text-dim)' }}>
              {records.length === 0 ? 'No fill records yet' : 'No records match the current filters'}
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', maxWidth: 360 }}>
              {records.length === 0
                ? 'Trades will appear here once the execution engine records fills.'
                : 'Try clearing your filters to see all records.'}
            </div>
            {records.length === 0 && (
              <button onClick={() => navigate('/trade')}
                style={{ padding: '7px 18px', background: 'rgb(var(--link-rgb) / 0.15)', border: '1px solid rgb(var(--link-rgb) / 0.4)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
                <Zap size="1em" aria-hidden /> Start Trading
              </button>
            )}
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={pg.table}>
              <thead>
                <tr>
                  {['Time','Symbol','Side','Signal','Fill','Slip bps','Slip $','Latency ms','S→F ms','Broker','Session','Model'].map(h => (
                    <th key={h} style={pg.th}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {pagedRecords.map((r, i) => (
                  <tr key={r.request_id} style={i % 2 === 0 ? pg.rowEven : pg.rowOdd}>
                    <td style={pg.td}>
                      <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)'}}>
                        {new Date(r.fill_time).toLocaleTimeString()}
                      </span>
                    </td>
                    <td style={pg.td}>
                      <span style={{ color: 'var(--text-strong)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>{r.symbol}</span>
                    </td>
                    <td style={pg.td}>
                      <span style={{ color: r.side === 'BUY' ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700 }}>
                        {r.side}
                      </span>
                    </td>
                    <td style={pg.tdNum}>{r.signal_price.toFixed(4)}</td>
                    <td style={pg.tdNum}>{r.fill_price.toFixed(4)}</td>
                    <td style={{ ...pg.tdNum, color: slippageColor(r.slippage_bps) }}>
                      {r.slippage_bps.toFixed(2)}
                    </td>
                    <td style={pg.tdNum}>${r.slippage_usd.toFixed(2)}</td>
                    <td style={{ ...pg.tdNum, color: r.latency_ms > 100 ? 'var(--warn)' : 'var(--text-dim)' }}>
                      {r.latency_ms.toFixed(1)}
                    </td>
                    <td style={pg.tdNum}>{r.signal_to_fill_ms.toFixed(1)}</td>
                    <td style={pg.td}><span style={pg.brokerBadge}>{r.broker}</span></td>
                    <td style={pg.td}><span style={sessionChip(r.session)}>{r.session}</span></td>
                    <td style={pg.td}>
                      <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontFamily: 'monospace' }}>
                        {r.model_version}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <RelatedPages
        links={[
          { to: '/pnl',        label: 'P&L breakdown', hint: 'What the fills produced',          icon: LineChart },
          { to: '/trade',      label: 'Trading ticket', hint: 'Place the next order',            icon: Zap },
          { to: '/journal',    label: 'Trade journal',  hint: 'Notes against each fill',         icon: BookOpen },
          { to: '/performance', label: 'Performance',   hint: 'Cost impact on returns',          icon: Trophy },
        ]}
      />
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const pg: Record<string, React.CSSProperties> = {
  page: {
    display: 'flex', flexDirection: 'column', gap: 16,
    padding: '20px 24px', maxWidth: 1600, margin: '0 auto',
  },
  btn: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 12, padding: '6px 14px',
  },
  btnCsv: {
    background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', border: '1px solid color-mix(in srgb, var(--gain) 14%, var(--surface))', borderRadius: 6,
    color: 'var(--gain)', cursor: 'pointer', fontSize: 12, padding: '6px 14px',
  },
  btnDanger: {
    background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid color-mix(in srgb, var(--loss) 11%, var(--surface))', borderRadius: 6,
    color: 'var(--loss)', cursor: 'pointer', fontSize: 12, padding: '6px 14px',
  },
  alertBanner: {
    alignItems: 'center', background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', border: '1px solid color-mix(in srgb, var(--loss) 11%, var(--surface))',
    borderRadius: 8, color: 'var(--loss)', display: 'flex', gap: 12,
    justifyContent: 'space-between', padding: '10px 16px',
  },
  errorBanner: {
    background: 'var(--raised)', border: '1px solid var(--warn)', borderRadius: 8,
    color: 'var(--warn)', fontSize: 12, padding: '10px 16px',
  },
  kpiGrid: {
    display: 'grid', gap: 12,
    gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
  },
  twoCol: {
    display: 'grid', gap: 16,
    gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))',
  },
  panel: {
    background: 'var(--surface, #1e293b)',
    border: '1px solid var(--border)',
    borderRadius: 10, display: 'flex', flexDirection: 'column', overflow: 'hidden',
  },
  panelHdr: {
    alignItems: 'center', borderBottom: '1px solid var(--border)',
    display: 'flex', justifyContent: 'space-between',
    flexWrap: 'wrap', gap: 8, padding: '12px 16px',
  },
  panelTitle: { color: 'var(--text, #f1f5f9)', fontSize: 13, fontWeight: 700 },
  badge: {
    background: 'var(--sunken)', borderRadius: 10, color: 'var(--text-dim)',
    fontSize: 11, fontWeight: 700, padding: '2px 8px',
  },
  empty: { color: 'var(--text-muted)', fontSize: 12, padding: '24px 16px', textAlign: 'center' },
  sessionRow: {
    alignItems: 'center', borderBottom: '1px solid #0f172a',
    display: 'flex', justifyContent: 'space-between', padding: '10px 16px',
  },
  alertRow: {
    borderBottom: '1px solid var(--border)', display: 'flex',
    justifyContent: 'space-between', padding: '10px 16px',
  },
  table: { borderCollapse: 'collapse', fontSize: 12, width: '100%' },
  th: {
    background: 'var(--sunken)', color: 'var(--text-muted)', fontSize: 10, fontWeight: 700,
    letterSpacing: 0.5, padding: '8px 12px', textAlign: 'left',
    textTransform: 'uppercase', whiteSpace: 'nowrap',
  },
  td: { color: 'var(--text, #f1f5f9)', padding: '8px 12px', whiteSpace: 'nowrap' },
  tdNum: {
    color: 'var(--text, #f1f5f9)', fontFamily: 'monospace',
    padding: '8px 12px', textAlign: 'right', whiteSpace: 'nowrap',
  },
  rowEven: { background: 'transparent' },
  rowOdd:  { background: 'rgb(var(--slate-900-rgb) / 0.33)' },
  brokerBadge: {
    background: 'var(--accent-edge)', border: '1px solid var(--focus)', borderRadius: 4,
    color: 'var(--info)', fontSize: 11, fontWeight: 700, padding: '2px 7px',
  },
  alertPill: {
    background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', border: '1px solid rgb(var(--loss-rgb) / 0.35)', borderRadius: 10,
    color: 'var(--loss)', fontSize: 10, fontWeight: 700, padding: '2px 8px',
  },
  okPill: {
    background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.35)', borderRadius: 10,
    color: 'var(--gain)', fontSize: 10, fontWeight: 700, padding: '2px 8px',
  },
  select: {
    background: 'var(--sunken)', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 12, padding: '4px 8px',
  },
  pageBtn: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 4,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 14, lineHeight: 1,
    padding: '2px 8px',
  },
};

export default TCADashboard;
