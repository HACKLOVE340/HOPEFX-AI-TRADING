/**
 * PnLDashboard — live P&L dashboard.
 *
 * Auditable trade log, equity curve, Sharpe, drawdown.
 * All data sourced from real engine fills via /api/pnl/* endpoints.
 *
 * Routes consumed:
 *   GET /api/pnl/summary         — headline stats
 *   GET /api/pnl/equity-curve    — equity time series
 *   GET /api/pnl/drawdown-curve  — drawdown % time series
 *   GET /api/pnl/trade-log       — auditable fill-level log
 *   GET /api/pnl/open-positions  — current open positions
 */

import { PageShell } from '../components/system/PageShell';
import React, { useCallback, useEffect, useRef, useState } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { Link } from 'react-router-dom';
import { CrossLinkBar } from '../components';
import { useFlashHighlight } from '../hooks/useFlashHighlight';
import { useQuery } from '@tanstack/react-query';
import { Activity, AlertTriangle, BarChart3, Briefcase, ChevronLeft, ChevronRight, ClipboardList, Clock, Download, NotebookPen, RefreshCw, Shield, TrendingDown, TrendingUp, Zap } from 'lucide-react';
import { createChart, AreaSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi, UTCTimestamp } from 'lightweight-charts';
import { pnlApi } from '../hooks/useApi';
import { useStore, useHasHydrated, selectIsAuth } from '../store';
import { equityReading, readingProvenance, type ReadingTone } from '../lib/pnlFreshness';
import { fmtPrice, fmtPctRaw, fmtDateTime, extractApiError, positionSide } from '../lib/utils';

// ── Types ─────────────────────────────────────────────────────────────────────

interface PnLSummary {
  equity:               number;
  starting_equity:      number;
  total_return_pct:     number;
  total_fills:          number;
  open_positions:       number;
  win_rate:             number | null;
  sharpe_ratio:         number | null;
  max_drawdown_pct:     number;
  current_drawdown_pct: number;
  avg_slippage_bps:     number;
  avg_latency_ms:       number;
  last_fill_at:         string | null;
  note?:                string;
}

interface FillEntry {
  fill_id:        string;
  order_id:       string;
  signal_id:      string;
  symbol:         string;
  direction?:     string;
  quantity:       number;
  fill_price:     number;
  expected_price: number;
  slippage_bps:   number;
  broker:         string;
  latency_ms:     number;
  filled_at:      string;
  lineage_id:     string;
}

interface OpenPosition {
  symbol:         string;
  /**
   * Optional: the API omits it on some endpoints, which is what made
   * `pos.direction.toLowerCase()` a crash vector (audit #40). Declaring it
   * required did not make the server send it.
   */
  direction?:     string;
  quantity:       number;
  entry_price:    number;
  current_price:  number | null;
  unrealised_pnl: number | null;
  stop_loss:      number | null;
  take_profit:    number | null;
  opened_at:      string;
}

interface EquityPoint {
  timestamp: string;
  equity:    number;
}

interface DrawdownPoint {
  timestamp:    string;
  drawdown_pct: number;
}

// ── Constants ─────────────────────────────────────────────────────────────────

const PAGE_SIZE = 25;

// ── Helpers ───────────────────────────────────────────────────────────────────

// A summary field can arrive absent (an older server, a partial payload).
// A missing figure renders as a dash rather than throwing the page away.
function fmtUSD(n: number | null | undefined): string {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '—';
  return n.toLocaleString('en-US', {
    style: 'currency', currency: 'USD', minimumFractionDigits: 2,
  });
}

function fmtNum(n: number | null | undefined, decimals = 2): string {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '—';
  return n.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

// ── Stat card ─────────────────────────────────────────────────────────────────

type CardColor = 'amber' | 'green' | 'red' | 'blue' | 'purple';

const COLOR_CLASSES: Record<CardColor, string> = {
  amber:  'bg-[var(--raised)] text-[var(--warn)]',
  green:  'bg-[var(--raised)] text-[var(--gain)]',
  red:    'bg-[var(--raised)] text-[var(--loss)]',
  blue:   'bg-[var(--raised)] text-[var(--link)]',
  purple: 'bg-[var(--raised)] text-[var(--ai-model)]',
};

/**
 * A headline P&L figure. Given `to`, the card drills into the page that
 * explains it; without `to` it stays inert rather than becoming an empty tab
 * stop for keyboard users. See audit F187.
 */
function StatCard({
  label, value, sub, icon: Icon, color = 'amber', warn = false, to, toHint,
}: {
  label: string;
  value: string;
  sub?: React.ReactNode;
  icon: React.ElementType;
  color?: CardColor;
  warn?: boolean;
  to?: string;
  toHint?: string;
}) {
  const cls = `bg-[var(--surface)] rounded-lg border p-5 ${warn ? 'border-amber-500/40' : 'border-[var(--border)]'}`;
  const body = (
    <>
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm text-[var(--text-dim)]">{label}</span>
        <div className={`p-2 rounded-lg ${COLOR_CLASSES[color]}`}>
          <Icon className="w-4 h-4" aria-hidden />
        </div>
      </div>
      <div className="text-2xl font-bold text-[var(--text-strong)]">{value}</div>
      {sub && <div className="text-xs text-[var(--text-muted)] mt-1">{sub}</div>}
    </>
  );

  if (!to) return <div className={cls}>{body}</div>;

  return (
    <Link
      to={to}
      aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
      title={`${value}${toHint ? ` — open ${toHint}` : ''}`}
      className={`${cls} block no-underline cursor-pointer transition-colors duration-150
                  hover:border-[var(--border-strong)] hover:bg-[var(--raised)] focus-visible:outline-none
                  focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2
                  focus-visible:ring-offset-[var(--bg)]`}
    >
      {body}
    </Link>
  );
}

// ── LWC time helper ───────────────────────────────────────────────────────────

function toUT(ts: string | number): UTCTimestamp {
  if (typeof ts === 'number') return Math.floor(ts > 1e12 ? ts / 1000 : ts) as UTCTimestamp;
  return Math.floor(new Date(ts).getTime() / 1000) as UTCTimestamp;
}

// ── Equity sparkline (LWC AreaSeries) ─────────────────────────────────────────

function EquitySparkline({ data }: { data: { ts: string; v: number }[] }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartApiRef  = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Area'> | null>(null);
  const rafRef       = useRef<number>(0);

  // `data.length >= 2` does not narrow data[n] for the compiler (audit #38).
  const sparkLast  = data[data.length - 1];
  const sparkFirst = data[0];
  const up = sparkLast !== undefined && sparkFirst !== undefined && sparkLast.v >= sparkFirst.v;
  const color = up ? tokenColor('--bull') : tokenColor('--bear');

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--surface') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--border') }, horzLines: { color: tokenColor('--border') } },
      rightPriceScale: { borderColor: tokenColor('--border'), visible: false },
      leftPriceScale:  { visible: false },
      timeScale: { borderColor: tokenColor('--border'), visible: false },
      crosshair: { vertLine: { visible: false }, horzLine: { visible: false } },
      handleScroll: false,
      handleScale:  false,
      height: 128,
      width:  containerRef.current.clientWidth,
    });
    const series = chart.addSeries(AreaSeries, {
      lineColor:   color,
      topColor:    `${color}4d`,
      bottomColor: `${color}05`,
      lineWidth:   2,
      lastValueVisible:  false,
      priceLineVisible:  false,
    });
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
  }, [color]);

  useEffect(() => {
    if (!seriesRef.current || data.length < 2) return;
    seriesRef.current.setData(data.map(d => ({ time: toUT(d.ts), value: d.v })));
    chartApiRef.current?.timeScale().fitContent();
  }, [data]);

  if (data.length < 2) return (
    <div className="flex items-center justify-center h-32 text-[var(--text-muted)] text-sm">Not enough data</div>
  );
  return <div ref={containerRef} style={{ width: '100%', height: 128 }} />;
}

// ── Drawdown chart (LWC AreaSeries) ───────────────────────────────────────────

function DrawdownChart({ data }: { data: { ts: string; dd: number }[] }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartApiRef  = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Area'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--surface') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--border') }, horzLines: { color: tokenColor('--border') } },
      rightPriceScale: { borderColor: tokenColor('--border'), visible: false },
      leftPriceScale:  { visible: false },
      timeScale: { borderColor: tokenColor('--border'), visible: false },
      crosshair: { vertLine: { visible: false }, horzLine: { visible: false } },
      handleScroll: false,
      handleScale:  false,
      height: 128,
      width:  containerRef.current.clientWidth,
    });
    const series = chart.addSeries(AreaSeries, {
      lineColor:   tokenColor('--bear'),
      topColor:    'rgba(255,23,68,0.35)',
      bottomColor: 'rgba(255,23,68,0.02)',
      lineWidth:   2,
      lastValueVisible:  false,
      priceLineVisible:  false,
    });
    series.createPriceLine({ price: 0, color: tokenColor('--border-strong'), lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: '' });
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
    if (!seriesRef.current || data.length < 2) return;
    seriesRef.current.setData(data.map(d => ({ time: toUT(d.ts), value: d.dd })));
    chartApiRef.current?.timeScale().fitContent();
  }, [data]);

  if (data.length < 2) return (
    <div className="flex items-center justify-center h-32 text-[var(--text-muted)] text-sm">Not enough data</div>
  );
  return <div ref={containerRef} style={{ width: '100%', height: 128 }} />;
}

// ── Main component ────────────────────────────────────────────────────────────

// ── Equity reading badge (F-222) ──────────────────────────────────────────────
//
// This badge used to print a literal liveness label beside the equity figure.
// react-query keeps the last good payload when a poll fails, so the claim
// survived outages and presented an old reading as the current one. It now
// states which read the figure came from and how old it is
// (lib/pnlFreshness.ts, unit-tested); the flash fires only on a fresh reading.
// Tints use rgb(var(--x-rgb) / a), not color-mix(), which older WebKit
// mis-renders (FRONTEND_AUDIT_2026-10-09 FA-12).

const SUMMARY_POLL_MS = 30_000;

const TONE_COLOR: Record<ReadingTone, string> = {
  ok:     'var(--bull)',
  warn:   'var(--warn)',
  danger: 'var(--loss)',
  muted:  'var(--text-dim)',
};
const TONE_RGB: Record<ReadingTone, string> = {
  ok:     'var(--bull-rgb)',
  warn:   'var(--warn-rgb)',
  danger: 'var(--loss-rgb)',
  muted:  'var(--border-rgb)',
};

/** Ages a reading in the one element that states it; the page is not re-rendered by a clock. */
function useReadingNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 5_000);
    return () => window.clearInterval(t);
  }, []);
  return now;
}

const EquityReadingBadge: React.FC<{
  equity: number | undefined;
  readAt: number;
  failed: boolean;
}> = ({ equity, readAt, failed }) => {
  const flash = useFlashHighlight(equity);
  const now = useReadingNow();
  const reading = equityReading({ value: equity, readAt, now, failed, pollMs: SUMMARY_POLL_MS });
  return (
    <span
      role="status"
      title={reading.title}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)',
        padding: '2px 8px', borderRadius: 6, fontSize: 'var(--fs-label)', fontWeight: 700,
        background: reading.state === 'live' && flash !== 'transparent'
          ? flash
          : `rgb(${TONE_RGB[reading.tone]} / 0.08)`,
        color: TONE_COLOR[reading.tone], border: `1px solid rgb(${TONE_RGB[reading.tone]} / 0.2)`,
        transition: 'background 0.4s ease',
      }}
    >
      {reading.label}
    </span>
  );
};

/** The same poll feeds the position count, so its sub-label is that read's age, not the word `Live`. */
const ReadingProvenance: React.FC<{ readAt: number; failed: boolean }> = ({ readAt, failed }) => {
  const now = useReadingNow();
  return <>{readingProvenance({ readAt, now, failed, pollMs: SUMMARY_POLL_MS })}</>;
};

// ── Trade distribution histogram (SVG) ────────────────────────────────────────

const TradeHistogram: React.FC<{ fills: FillEntry[] }> = ({ fills }) => {
  if (fills.length < 5) return (
    <div className="flex items-center justify-center h-24 text-[var(--text-muted)] text-xs">Need 5+ fills for histogram</div>
  );

  // Bin slippage_bps into buckets
  const values = fills.map((f) => f.slippage_bps);
  const min = Math.min(...values); const max = Math.max(...values);
  const range = max - min || 1;
  const BINS = 12;
  const binSize = range / BINS;
  const bins = Array.from({ length: BINS }, (_, i) => ({
    label: (min + i * binSize).toFixed(1),
    count: 0,
  }));
  for (const v of values) {
    const idx = Math.min(Math.max(Math.floor((v - min) / binSize), 0), BINS - 1);
    // The audit cites this exact line: `bins[idx]!.count` read as safe because
    // noUncheckedIndexedAccess was off, so the assertion passed review (#38).
    const bin = bins[idx];
    if (bin) bin.count++;
  }
  const maxCount = Math.max(...bins.map((b) => b.count), 1);
  const W = 400; const H = 60;

  return (
    <div>
      <div className="text-[10px] text-[var(--text-muted)] mb-1">Slippage Distribution (bps)</div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 60 }}>
        {bins.map((b, i) => {
          const barH = (b.count / maxCount) * (H - 8);
          const x = (i / BINS) * W;
          const w = (W / BINS) - 1;
          const isNeg = parseFloat(b.label) < 0;
          return (
            <g key={i}>
              <rect x={x} y={H - barH - 4} width={w} height={barH} fill={isNeg ? tokenColor('--bull') : tokenColor('--bear')} opacity={0.7} rx={1}>
                <title>{b.label} bps: {b.count} fills</title>
              </rect>
            </g>
          );
        })}
        <line x1={0} y1={H - 4} x2={W} y2={H - 4} stroke={tokenColor('--border')} strokeWidth={1} />
      </svg>
      <div className="flex justify-between text-[9px] text-[var(--text-muted)] mt-0.5">
        <span>{min.toFixed(1)} bps</span>
        <span>0</span>
        <span>{max.toFixed(1)} bps</span>
      </div>
    </div>
  );
};

// ── Execution quality ─────────────────────────────────────────────────────────

/**
 * Fill-quality statistics.
 *
 * Sign convention, from execution/hopefx_engine.py: a long fill is
 * `(fill - ask) / ask` and a short is `(bid - fill) / bid`, so in both
 * directions POSITIVE slippage means a worse fill and NEGATIVE means price
 * improvement.
 *
 * This panel had it backwards. `Math.min(...)` — the most negative value, i.e.
 * the BEST fill of the set — was labelled "MAE (worst slippage)" and warned when
 * it dropped below -5, so the page raised a warning on the best execution it had
 * achieved while calling the worst one favourable. The stat card and the
 * histogram elsewhere on this page already used the correct convention, so the
 * two halves contradicted each other on the same screen.
 *
 * Renamed as well: MAE/MFE conventionally mean Maximum Adverse/Favourable
 * Excursion of an open position, which is a different measurement entirely.
 * These are fill-quality extremes.
 */
const ExecutionQualityPanel: React.FC<{ fills: FillEntry[] }> = ({ fills }) => {
  if (fills.length === 0) return null;

  const slippages = fills.map((f) => f.slippage_bps);
  const latencies = fills.map((f) => f.latency_ms);

  const worstSlip = Math.max(...slippages);  // most positive = most adverse
  const bestSlip  = Math.min(...slippages);  // most negative = best improvement
  const avgSlip = slippages.reduce((a, b) => a + b, 0) / slippages.length;
  const avgLat  = latencies.reduce((a, b) => a + b, 0) / latencies.length;
  const p95Lat  = [...latencies].sort((a, b) => a - b)[Math.floor(latencies.length * 0.95)] ?? 0;

  const metrics = [
    { label: 'Worst fill',           value: `${worstSlip.toFixed(2)} bps`, warn: worstSlip > 5 },
    { label: 'Best fill',            value: `${bestSlip.toFixed(2)} bps`,  warn: false },
    { label: 'Avg Slippage',         value: `${avgSlip.toFixed(2)} bps`, warn: avgSlip > 3 },
    { label: 'Avg Latency',          value: `${avgLat.toFixed(1)} ms`, warn: avgLat > 100 },
    { label: 'P95 Latency',          value: `${p95Lat.toFixed(1)} ms`, warn: p95Lat > 200 },
    { label: 'Total Fills',          value: String(fills.length), warn: false },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
      {metrics.map(({ label, value, warn }) => (
        <div key={label} className="flex flex-col gap-1 px-3 py-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
          <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">{label}</span>
          <span className={`text-[14px] font-bold tabular-nums ${warn ? 'text-[var(--bear)]' : 'text-[var(--text-strong)]'}`}>{value}</span>
        </div>
      ))}
    </div>
  );
};

const PnLDashboard: React.FC = () => {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const enabled  = hydrated && isAuth;

  const [page, setPage]         = useState(0);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [exporting, setExporting]     = useState(false);
  const [exportErr, setExportErr]     = useState<string | null>(null);

  // ── Summary ────────────────────────────────────────────────────────────────
  const summaryQ = useQuery<PnLSummary>({
    queryKey:        ['pnl', 'summary'],
    queryFn:         async () => (await pnlApi.summary()).data as PnLSummary,
    enabled,
    refetchInterval: SUMMARY_POLL_MS,
    staleTime:       15_000,
  });

  // ── Equity curve ───────────────────────────────────────────────────────────
  const equityQ = useQuery<EquityPoint[]>({
    queryKey:        ['pnl', 'equity-curve'],
    queryFn:         async () => {
      const d = (await pnlApi.equityCurve()).data;
      return (Array.isArray(d) ? d : []) as EquityPoint[];
    },
    enabled,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });

  // ── Drawdown curve ─────────────────────────────────────────────────────────
  const drawdownQ = useQuery<DrawdownPoint[]>({
    queryKey:        ['pnl', 'drawdown-curve'],
    // A wrapped or empty payload must not reach the chart as a non-array: the
    // render calls .filter on it, and one bad response blanked the whole page.
    queryFn:         async () => {
      const d = (await pnlApi.drawdownCurve()).data as unknown;
      return Array.isArray(d) ? (d as DrawdownPoint[]) : [];
    },
    enabled,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });

  // ── Trade log (paginated) ──────────────────────────────────────────────────
  const fillsQ = useQuery<FillEntry[]>({
    queryKey:        ['pnl', 'trade-log', page],
    queryFn:         async () =>
      // A paged endpoint can answer {items: [...]} or an empty body; the
      // render calls .map on this, so a non-array answer must not reach it.
      (await (async () => {
        const d = (await pnlApi.tradeLog({ limit: PAGE_SIZE, offset: page * PAGE_SIZE })).data as unknown;
        if (Array.isArray(d)) return d as FillEntry[];
        const items = (d as { items?: unknown })?.items;
        return Array.isArray(items) ? (items as FillEntry[]) : [];
      })()),
    enabled,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  // ── Open positions ─────────────────────────────────────────────────────────
  const positionsQ = useQuery<OpenPosition[]>({
    queryKey:        ['pnl', 'open-positions'],
    queryFn:         async () => {
      const d = (await pnlApi.openPositions()).data as unknown;
      return Array.isArray(d) ? (d as OpenPosition[]) : [];
    },
    enabled,
    refetchInterval: 10_000,
    staleTime:       5_000,
  });

  // Track last successful refresh time
  useEffect(() => {
    if (summaryQ.dataUpdatedAt) {
      setLastUpdated(new Date(summaryQ.dataUpdatedAt).toLocaleTimeString());
    }
  }, [summaryQ.dataUpdatedAt]);

  const handleRefresh = useCallback(() => {
    summaryQ.refetch();
    equityQ.refetch();
    drawdownQ.refetch();
    fillsQ.refetch();
    positionsQ.refetch();
  }, [summaryQ, equityQ, drawdownQ, fillsQ, positionsQ]);

  const summary   = summaryQ.data ?? null;
  const fills     = fillsQ.data ?? [];
  const positions = positionsQ.data ?? [];
  // Pass the raw ISO timestamp straight through (audit #50).
  //
  // These used to be formatted with toLocaleDateString() and then immediately
  // re-parsed by toUT() via new Date(). Two losses, both silent:
  //
  //  1. Time-of-day was discarded, so every intraday equity point collapsed
  //     onto the same x-value and the curve lost all intraday shape.
  //  2. It was locale-dependent. In en-GB and most of Europe and Africa —
  //     which this platform serves — toLocaleDateString() yields "31/07/2026",
  //     and new Date() returns Invalid Date for that. NaN timestamps render a
  //     blank chart.
  //
  // toUT() already accepts ISO strings and unix numbers, so the round-trip was
  // pure loss. Points with no timestamp are dropped rather than mapped to '',
  // which produced NaN times that lightweight-charts silently misplaces.
  const equityData = (equityQ.data ?? [])
    .filter((p) => p.timestamp)
    .map((p) => ({ ts: p.timestamp, v: p.equity }));
  const ddData = (drawdownQ.data ?? [])
    .filter((p) => p.timestamp)
    .map((p) => ({ ts: p.timestamp, dd: p.drawdown_pct }));
  const totalFills = summary?.total_fills ?? 0;
  const totalPages = Math.ceil(totalFills / PAGE_SIZE);
  const isLoading  = summaryQ.isLoading || fillsQ.isLoading;
  const error      = summaryQ.error ?? fillsQ.error ?? positionsQ.error;

  const handleExport = async (format: 'csv' | 'json') => {
    setExporting(true);
    setExportErr(null);
    try {
      const res = await pnlApi.export(format);
      const blob = new Blob([res.data as BlobPart], {
        type: format === 'csv' ? 'text/csv' : 'application/json',
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `pnl-export.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      setExportErr(extractApiError(e, 'Export failed.'));
    }
    setExporting(false);
  };

  return (
    <PageShell
      title="P&L breakdown"
      icon={TrendingUp}
      subtitle="Real fills from the live engine — no synthetic data"
      breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Analytics', href: '/performance' },
          { label: 'P&L Dashboard' },
        ]}
      actions={
          <div className="flex items-center gap-2 flex-wrap">
            <EquityReadingBadge equity={summary?.equity} readAt={summaryQ.dataUpdatedAt} failed={summaryQ.isError} />
            {/* /pnl/export is served by the backend and had no caller
                anywhere in the SPA (audit F185). */}
            <button
              onClick={() => void handleExport('csv')}
              disabled={exporting}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-xs
                         font-semibold text-[var(--text)] ring-1 ring-inset ring-[var(--border)] cursor-pointer
                         transition-colors duration-150 hover:bg-raised
                         disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none
                         focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              <Download className="w-3.5 h-3.5" aria-hidden />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
            <button
              onClick={handleRefresh}
              disabled={isLoading}
              aria-label={lastUpdated ? `Refresh — last updated ${lastUpdated}` : 'Refresh P&L data'}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-[var(--border)] px-3.5
                         text-xs text-[var(--text)] cursor-pointer transition-colors duration-150
                         hover:bg-raised disabled:cursor-not-allowed disabled:opacity-50
                         focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              <RefreshCw className={`w-3 h-3 ${isLoading ? 'animate-spin' : ''}`} aria-hidden />
              {lastUpdated ? `Updated ${lastUpdated}` : 'Refresh'}
            </button>
          </div>
        }
      width="standard"
    >



      {exportErr && (
        <p role="alert" className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300
                                   ring-1 ring-inset ring-red-500/30">{exportErr}</p>
      )}

      {/* Error */}
      {error && (
        <div className="flex items-center gap-3 p-4 bg-[var(--raised)] border border-[var(--loss)] rounded-lg text-[var(--loss)] text-sm">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          {extractApiError(error, 'Failed to load P&L data')}
        </div>
      )}

      {/* Backend note (e.g. "insufficient fills for Sharpe") */}
      {summary?.note && (
        <div className="flex items-center gap-3 p-3 bg-[var(--raised)] border border-[var(--warn)] rounded-lg text-[var(--warn)] text-xs">
          <AlertTriangle className="w-3 h-3 flex-shrink-0" />
          {summary.note}
        </div>
      )}

      {/* Headline stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard
          label="Equity"
          to="/portfolio"
          toHint="Portfolio"
          value={summary ? fmtUSD(summary.equity) : '—'}
          sub={summary ? `Started ${fmtUSD(summary.starting_equity)}` : undefined}
          icon={TrendingUp}
          color={summary && summary.total_return_pct >= 0 ? 'green' : 'red'}
        />
        <StatCard
          label="Total Return"
          to="/performance"
          toHint="performance detail"
          value={summary ? fmtPctRaw(summary.total_return_pct) : '—'}
          sub={summary ? `${summary.total_fills} fills` : undefined}
          icon={Activity}
          color={summary && summary.total_return_pct >= 0 ? 'green' : 'red'}
        />
        <StatCard
          label="Sharpe Ratio"
          to="/performance"
          toHint="risk-adjusted performance"
          value={summary?.sharpe_ratio != null ? fmtNum(summary.sharpe_ratio, 3) : '—'}
          sub={
            summary?.sharpe_ratio == null
              ? `Need ${Math.max(0, 30 - (summary?.total_fills ?? 0))} more fills`
              : 'Annualised'
          }
          icon={TrendingUp}
          color={
            summary?.sharpe_ratio == null ? 'amber'
            : summary.sharpe_ratio >= 1.5  ? 'green'
            : summary.sharpe_ratio >= 0.5  ? 'amber'
            : 'red'
          }
        />
        <StatCard
          label="Max Drawdown"
          to="/performance"
          toHint="the drawdown curve"
          value={summary ? `${fmtNum(summary.max_drawdown_pct, 2)}%` : '—'}
          sub={summary ? `Current: ${fmtNum(summary.current_drawdown_pct, 2)}%` : undefined}
          icon={TrendingDown}
          color={summary && summary.max_drawdown_pct > 10 ? 'red' : 'amber'}
          warn={summary != null && summary.max_drawdown_pct > 10}
        />
        <StatCard
          label="Win Rate"
          to="/journal"
          toHint="the trades behind it"
          value={summary?.win_rate != null ? `${fmtNum(summary.win_rate, 1)}%` : '—'}
          sub={summary?.win_rate == null ? 'Need 30+ fills' : `${summary.total_fills} fills`}
          icon={Shield}
          color={summary?.win_rate != null && summary.win_rate >= 55 ? 'green' : 'amber'}
        />
        <StatCard
          label="Open Positions"
          to="/portfolio"
          toHint="your positions"
          value={summary ? String(summary.open_positions) : '—'}
          sub={<ReadingProvenance readAt={summaryQ.dataUpdatedAt} failed={summaryQ.isError} />}
          icon={Activity}
          color="blue"
        />
        <StatCard
          label="Avg Slippage"
          value={summary && summary.total_fills > 0 ? `${fmtNum(summary.avg_slippage_bps, 2)} bps` : '—'}
          sub={summary && summary.total_fills > 0 ? 'Per fill' : 'No fills yet'}
          icon={TrendingDown}
          color={summary && summary.total_fills > 0 && summary.avg_slippage_bps > 5 ? 'red' : 'green'}
        />
        <StatCard
          label="Avg Latency"
          value={summary && summary.total_fills > 0 ? `${fmtNum(summary.avg_latency_ms, 1)} ms` : '—'}
          sub={summary && summary.total_fills > 0 ? 'Order → fill' : 'No fills yet'}
          icon={Clock}
          color="purple"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-[var(--surface)] rounded-lg border border-[var(--border)] p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-[var(--text-strong)]">Equity Curve</h3>
            <span className="text-xs text-[var(--text-muted)]">Account currency</span>
          </div>
          {equityQ.isLoading && (
            <div className="flex items-center justify-center h-32 text-[var(--text-muted)] text-sm">Loading…</div>
          )}
          {equityQ.isError && (
            <div className="flex items-center justify-center h-32 text-red-400 text-sm">
              {extractApiError(equityQ.error, 'Failed to load equity curve')}
            </div>
          )}
          {!equityQ.isLoading && !equityQ.isError && <EquitySparkline data={equityData} />}
        </div>
        <div className="bg-[var(--surface)] rounded-lg border border-[var(--border)] p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-[var(--text-strong)]">Drawdown Curve</h3>
            <span className="text-xs text-[var(--text-muted)]">% from peak equity</span>
          </div>
          {drawdownQ.isLoading && (
            <div className="flex items-center justify-center h-32 text-[var(--text-muted)] text-sm">Loading…</div>
          )}
          {drawdownQ.isError && (
            <div className="flex items-center justify-center h-32 text-red-400 text-sm">
              {extractApiError(drawdownQ.error, 'Failed to load drawdown curve')}
            </div>
          )}
          {!drawdownQ.isLoading && !drawdownQ.isError && <DrawdownChart data={ddData} />}
        </div>
      </div>

      {/* Open positions */}
      {positions.length > 0 && (
        <div className="bg-[var(--surface)] rounded-lg border border-[var(--border)] overflow-hidden">
          <div className="px-5 py-4 border-b border-[var(--border)]">
            <h3 className="font-semibold text-[var(--text-strong)]">Open Positions ({positions.length})</h3>
          </div>
          <div className="overflow-x-auto" style={{ WebkitOverflowScrolling: 'touch' }}>
            <table className="w-full text-sm min-w-[640px]">
              <thead>
                <tr className="text-xs text-[var(--text-muted)] uppercase border-b border-[var(--border)]">
                  {['Symbol', 'Direction', 'Qty', 'Entry', 'Current', 'Unrealised P&L', 'SL', 'TP', 'Opened'].map((h) => (
                    <th key={h} className="px-3 py-2.5 text-left font-medium whitespace-nowrap">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {positions.map((pos, i) => {
                  const side = positionSide(pos);
                  return (
                    <tr key={i} className="border-b border-[var(--border)]/50 hover:bg-[var(--border)]/30">
                      <td className="px-4 py-3 font-mono text-amber-400">{pos.symbol}</td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded text-xs font-medium ${
                          side === null ? 'bg-[var(--text-muted)]/20 text-[var(--text-dim)]'
                            : side === 'long' ? 'bg-[var(--raised)] text-[var(--gain)]'
                            : 'bg-[var(--raised)] text-[var(--loss)]'
                        }`}>
                          {side ? side.toUpperCase() : '—'}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono">{fmtNum(pos.quantity, 4)}</td>
                      <td className="px-4 py-3 font-mono">{fmtPrice(pos.entry_price, 4)}</td>
                      <td className="px-4 py-3 font-mono">{pos.current_price != null ? fmtPrice(pos.current_price, 4) : '—'}</td>
                      <td className={`px-4 py-3 font-mono font-semibold ${
                        pos.unrealised_pnl == null ? 'text-[var(--text-muted)]'
                        : pos.unrealised_pnl >= 0  ? 'text-emerald-400'
                        : 'text-red-400'
                      }`}>
                        {pos.unrealised_pnl != null ? fmtUSD(pos.unrealised_pnl) : '—'}
                      </td>
                      <td className="px-4 py-3 font-mono text-[var(--text-dim)]">{pos.stop_loss != null ? fmtPrice(pos.stop_loss, 4) : '—'}</td>
                      <td className="px-4 py-3 font-mono text-[var(--text-dim)]">{pos.take_profit != null ? fmtPrice(pos.take_profit, 4) : '—'}</td>
                      <td className="px-4 py-3 text-[var(--text-muted)] text-xs">{fmtDateTime(pos.opened_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Auditable trade log */}
      <div className="bg-[var(--surface)] rounded-lg border border-[var(--border)] overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between">
          <div>
            <h3 className="font-semibold text-[var(--text-strong)]">Auditable Trade Log</h3>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              Every fill linked to lineage store — fill_id → signal → model version
            </p>
          </div>
          <span className="text-xs text-[var(--text-muted)]">{totalFills} total fills</span>
        </div>

        {fills.length === 0 ? (
          <div className="px-5 py-12 text-center">
            {isLoading ? (
              <span className="text-[var(--text-muted)] text-sm">Loading trade log…</span>
            ) : (
              <div className="flex flex-col items-center gap-3">
                <span className="text-3xl opacity-30"><ClipboardList size="1em" aria-hidden /></span>
                <p className="text-[var(--text-dim)] text-sm font-medium">No fills yet</p>
                <p className="text-[var(--text-muted)] text-xs max-w-xs">The trade log populates after your first executed order.</p>
                <Link to="/trade" className="mt-1 px-4 py-2 bg-[var(--raised)] border border-[var(--link)] text-[var(--link)] rounded-lg text-xs font-semibold hover:bg-[var(--raised)] transition-colors" style={{ textDecoration: 'none' }}>
                  <Zap size="1em" aria-hidden /> Place First Trade
                </Link>
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="overflow-x-auto" style={{ WebkitOverflowScrolling: 'touch' }}>
              <table className="w-full text-sm min-w-[700px]">
                <thead>
                  <tr className="text-xs text-[var(--text-muted)] uppercase border-b border-[var(--border)]">
                    {['Time', 'Symbol', 'Dir', 'Qty', 'Fill Price', 'Expected', 'Slippage', 'Latency', 'Broker', 'Fill ID'].map((h) => (
                      <th key={h} className="px-3 py-2.5 text-left font-medium whitespace-nowrap">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {fills.map((f) => (
                    <tr key={f.fill_id} className="border-b border-[var(--border)]/50 hover:bg-[var(--border)]/30">
                      <td className="px-4 py-3 text-[var(--text-dim)] text-xs whitespace-nowrap">
                        {fmtDateTime(f.filled_at)}
                      </td>
                      <td className="px-4 py-3 font-mono text-amber-400">{f.symbol}</td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded text-xs font-medium ${
                          positionSide(f) === null ? 'bg-[var(--text-muted)]/20 text-[var(--text-dim)]'
                            : positionSide(f) === 'long' ? 'bg-[var(--raised)] text-[var(--gain)]'
                            : 'bg-[var(--raised)] text-[var(--loss)]'
                        }`}>
                          {positionSide(f)?.toUpperCase() ?? '—'}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono">{fmtNum(f.quantity, 4)}</td>
                      <td className="px-4 py-3 font-mono">{fmtPrice(f.fill_price, 4)}</td>
                      <td className="px-4 py-3 font-mono text-[var(--text-dim)]">{fmtPrice(f.expected_price, 4)}</td>
                      <td className={`px-4 py-3 font-mono text-xs ${
                        Math.abs(f.slippage_bps) > 5 ? 'text-amber-400' : 'text-[var(--text-dim)]'
                      }`}>
                        {fmtNum(f.slippage_bps, 2)} bps
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-[var(--text-dim)]">
                        {fmtNum(f.latency_ms, 1)} ms
                      </td>
                      <td className="px-4 py-3 text-[var(--text-dim)] text-xs">{f.broker}</td>
                      <td
                        className="px-4 py-3 font-mono text-xs text-[var(--text-muted)] truncate max-w-[120px]"
                        title={f.fill_id}
                      >
                        {f.fill_id.slice(0, 12)}…
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="px-5 py-3 border-t border-[var(--border)] flex items-center justify-between text-sm text-[var(--text-dim)]">
                <span>Page {page + 1} of {totalPages}</span>
                <div className="flex gap-2">
                  <button
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                    disabled={page === 0}
                    className="p-1.5 rounded hover:bg-[var(--border)] disabled:opacity-30"
                    aria-label="Previous page"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                    disabled={page >= totalPages - 1}
                    className="p-1.5 rounded hover:bg-[var(--border)] disabled:opacity-30"
                    aria-label="Next page"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {/* MAE/MFE analysis */}
        {fills.length > 0 && (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
            <h3 className="text-[13px] font-semibold text-[var(--text-strong)] mb-3">MAE / MFE Analysis</h3>
            <ExecutionQualityPanel fills={fills} />
          </div>
        )}

        {/* Trade distribution histogram */}
        {fills.length >= 5 && (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
            <h3 className="text-[13px] font-semibold text-[var(--text-strong)] mb-3">Trade Distribution</h3>
            <TradeHistogram fills={fills} />
          </div>
        )}

        <CrossLinkBar title="Related" style={{ marginTop: 'var(--space-8)' }} links={[
          { label: 'Performance', icon: BarChart3,    href: '/performance',     color: tokenColor('--gain') },
          { label: 'Portfolio', icon: Briefcase,       href: '/portfolio',       color: tokenColor('--link') },
          { label: 'TCA', icon: BarChart3,            href: '/tca',             color: tokenColor('--ai-model') },
          { label: 'Trade Journal', icon: NotebookPen,  href: '/journal',         color: tokenColor('--warn') },
          { label: 'Trade', icon: Zap,          href: '/trade',           color: tokenColor('--gain') },
          { label: 'Prop Tracker', icon: Shield,  href: '/prop-firm',       color: tokenColor('--warn') },
        ]}/>
      </div>
    </PageShell>
  );
};

export default PnLDashboard;
