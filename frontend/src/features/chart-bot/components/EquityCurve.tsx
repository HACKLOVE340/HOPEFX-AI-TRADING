/**
 * EquityCurve.tsx
 * Advanced equity curve with dynamic drawdown shading, Sharpe/Sortino
 * overlays, zoom/pan, and intelligent annotations.
 * Built on lightweight-charts v5 — imperative DOM API, no recharts.
 */

import React, { useState, useMemo, memo, useCallback, useEffect, useRef } from 'react';
import {
  createChart, createSeriesMarkers, AreaSeries, LineSeries, HistogramSeries,
} from 'lightweight-charts';
import type { IChartApi, ISeriesApi, UTCTimestamp, SeriesMarker } from 'lightweight-charts';
import { useEquityCurve } from '../hooks/useChartData';
import { useChartBotStore } from '../store/chart-bot-store';
import { COLORS, canvasColor, CHART_DIMS } from '../utils/design-tokens';
import { formatPnl, formatPct } from '../utils/formatters';
import { fmtRatio } from '../../../lib/utils';
import type { EquityPoint } from '../types';

// ─── Period selector ──────────────────────────────────────────────────────────

const PERIODS = [
  { label: '1W',  days: 7   },
  { label: '1M',  days: 30  },
  { label: '3M',  days: 90  },
  { label: '6M',  days: 180 },
  { label: '1Y',  days: 365 },
  { label: 'ALL', days: 0   },
];

// ─── Stats Bar ────────────────────────────────────────────────────────────────

interface Stats {
  totalReturn: number;
  totalReturnPct: number;
  maxDrawdown: number;
  avgSharpe: number | null;
  avgSortino: number | null;
  winDays: number;
  lossDays: number;
  currentEquity: number;
  peakEquity: number;
}

const StatPill = memo(({ label, value, color }: { label: string; value: string; color: string }) => (
  <div style={styles.statPill}>
    <span style={styles.statLabel}>{label}</span>
    <span style={{ ...styles.statValue, color }}>{value}</span>
  </div>
));
StatPill.displayName = 'StatPill';

const StatsBar = memo(({ stats }: { stats: Stats }) => (
  <div style={styles.statsBar}>
    <StatPill label="Total Return" value={formatPnl(stats.totalReturn)} color={stats.totalReturn >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base)} />
    <StatPill label="Return %" value={formatPct(stats.totalReturnPct)} color={stats.totalReturnPct >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base)} />
    <StatPill label="Max DD" value={formatPct(stats.maxDrawdown)} color={canvasColor(COLORS.loss.base)} />
    <StatPill label="Sharpe" value={fmtRatio(stats.avgSharpe)} color={(stats.avgSharpe ?? 0) >= 1 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.neon.gold)} />
    <StatPill label="Sortino" value={fmtRatio(stats.avgSortino)} color={(stats.avgSortino ?? 0) >= 1.5 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.neon.gold)} />
    <StatPill label="Win Days" value={`${stats.winDays}`} color={canvasColor(COLORS.profit.base)} />
    <StatPill label="Loss Days" value={`${stats.lossDays}`} color={canvasColor(COLORS.loss.base)} />
  </div>
));
StatsBar.displayName = 'StatsBar';

// ─── Legend ───────────────────────────────────────────────────────────────────

const LegendItem = memo(({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) => (
  <div style={styles.legendItem}>
    <div style={{ ...styles.legendLine, background: dashed ? 'transparent' : color, borderTop: dashed ? `1px dashed ${color}` : 'none', width: 20 }} />
    <span style={{ ...styles.legendLabel, color: canvasColor(COLORS.text.muted) }}>{label}</span>
  </div>
));
LegendItem.displayName = 'LegendItem';

// ─── Main Component ───────────────────────────────────────────────────────────

const EquityCurve: React.FC = () => {
  const [period, setPeriod] = useState(90);
  const { data: rawPoints, isLoading } = useEquityCurve(period || 365);
  const livePoints = useChartBotStore((s) => s.equityCurve);

  // Chart refs
  const mainContainerRef = useRef<HTMLDivElement>(null);
  const ddContainerRef   = useRef<HTMLDivElement>(null);
  const mainChartRef     = useRef<IChartApi | null>(null);
  const ddChartRef       = useRef<IChartApi | null>(null);
  const equitySerRef     = useRef<ISeriesApi<'Area'> | null>(null);
  const sharpeSerRef     = useRef<ISeriesApi<'Line'> | null>(null);
  const sortinoSerRef    = useRef<ISeriesApi<'Line'> | null>(null);
  const ddSerRef         = useRef<ISeriesApi<'Histogram'> | null>(null);
  const rafRef           = useRef<number>(0);

  // Merge fetched + live streaming points
  const points: EquityPoint[] = useMemo(() => {
    const base = rawPoints ?? [];
    if (!livePoints.length) return base;
    const lastFetched = base[base.length - 1]?.time ?? 0;
    const newLive = livePoints.filter((p) => p.time > lastFetched);
    return [...base, ...newLive];
  }, [rawPoints, livePoints]);

  // Compute stats
  const stats = useMemo<Stats>(() => {
    if (!points.length) return {
      totalReturn: 0, totalReturnPct: 0, maxDrawdown: 0,
      avgSharpe: null, avgSortino: null, winDays: 0, lossDays: 0,
      currentEquity: 0, peakEquity: 0,
    };
    // `points.length` being non-zero does not narrow points[n] (audit #38).
    const first = points[0]?.equity ?? 0;
    const last  = points[points.length - 1]?.equity ?? first;
    const peak  = Math.max(...points.map((p) => p.equity));
    const maxDD = Math.min(...points.map((p) => p.drawdown));
    // Average only over points that actually carry a finite ratio. A fresh
    // account has no closed trades, so the backend cannot compute Sharpe or
    // Sortino and omits them — and `undefined + 0` is NaN, which poisons the
    // whole reduce and renders literally as "NaN" in the stats bar.
    const finiteAvg = (pick: (p: EquityPoint) => number | null | undefined): number | null => {
      const vals = points.map(pick).filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
      return vals.length ? vals.reduce((a, v) => a + v, 0) / vals.length : null;
    };
    const avgSharpe  = finiteAvg((p) => p.sharpe);
    const avgSortino = finiteAvg((p) => p.sortino);
    const winDays  = points.filter((p, i) => i > 0 && p.equity > (points[i - 1]?.equity ?? p.equity)).length;
    const lossDays = points.filter((p, i) => i > 0 && p.equity < (points[i - 1]?.equity ?? p.equity)).length;
    return {
      totalReturn:    last - first,
      // first === 0 would give Infinity/NaN — a zero starting equity has no
      // meaningful percentage return.
      totalReturnPct: first !== 0 ? ((last - first) / first) * 100 : 0,
      maxDrawdown:    maxDD,
      avgSharpe, avgSortino, winDays, lossDays,
      currentEquity: last, peakEquity: peak,
    };
  }, [points]);

  // ── Main chart init ────────────────────────────────────────────────────────
  useEffect(() => {
    if (!mainContainerRef.current) return;
    const chart = createChart(mainContainerRef.current, {
      layout:    { background: { color: 'transparent' }, textColor: canvasColor(COLORS.text.muted) },
      grid:      { vertLines: { color: canvasColor(COLORS.bg.surface) }, horzLines: { color: canvasColor(COLORS.bg.surface) } },
      rightPriceScale: { borderColor: canvasColor(COLORS.bg.border) },
      leftPriceScale:  { borderColor: canvasColor(COLORS.bg.border), visible: true, scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: canvasColor(COLORS.bg.border), timeVisible: true, secondsVisible: false },
      height: CHART_DIMS.equityCurveHeight,
      width:  mainContainerRef.current.clientWidth,
    });

    const equitySeries = chart.addSeries(AreaSeries, {
      lineColor:   canvasColor(COLORS.neon.cyan),
      topColor:    `${canvasColor(COLORS.neon.cyan)}40`,
      bottomColor: `${canvasColor(COLORS.neon.cyan)}03`,
      lineWidth:   2,
      priceScaleId: 'right',
      lastValueVisible: true,
      priceLineVisible: false,
    });
    const sharpeSeries = chart.addSeries(LineSeries, {
      color:    canvasColor(COLORS.neon.gold),
      lineWidth: 1,
      lineStyle: 2, // dashed
      priceScaleId: 'left',
      lastValueVisible: false,
      priceLineVisible: false,
    });
    const sortinoSeries = chart.addSeries(LineSeries, {
      color:    canvasColor(COLORS.neon.purple),
      lineWidth: 1,
      lineStyle: 3, // dotted
      priceScaleId: 'left',
      lastValueVisible: false,
      priceLineVisible: false,
    });
    // Zero and Sharpe=1 reference lines
    sharpeSeries.createPriceLine({ price: 0, color: canvasColor(COLORS.bg.divider),   lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: '' });
    sharpeSeries.createPriceLine({ price: 1, color: `${canvasColor(COLORS.neon.gold)}66`, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: 'SR=1' });

    mainChartRef.current    = chart;
    equitySerRef.current    = equitySeries;
    sharpeSerRef.current    = sharpeSeries;
    sortinoSerRef.current   = sortinoSeries;

    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (mainContainerRef.current && mainChartRef.current) {
          mainChartRef.current.applyOptions({ width: mainContainerRef.current.clientWidth });
        }
      });
    });
    ro.observe(mainContainerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      mainChartRef.current  = null;
      equitySerRef.current  = null;
      sharpeSerRef.current  = null;
      sortinoSerRef.current = null;
    };
  }, []);

  // ── Drawdown sub-chart init ────────────────────────────────────────────────
  useEffect(() => {
    if (!ddContainerRef.current) return;
    const chart = createChart(ddContainerRef.current, {
      layout:    { background: { color: 'transparent' }, textColor: canvasColor(COLORS.text.muted) },
      grid:      { vertLines: { color: canvasColor(COLORS.bg.surface) }, horzLines: { color: canvasColor(COLORS.bg.surface) } },
      rightPriceScale: { borderColor: canvasColor(COLORS.bg.border) },
      timeScale: { borderColor: canvasColor(COLORS.bg.border), visible: false },
      height: 60,
      width:  ddContainerRef.current.clientWidth,
    });
    const ddSeries = chart.addSeries(HistogramSeries, {
      color:    `${canvasColor(COLORS.loss.base)}80`,
      priceScaleId: 'right',
      lastValueVisible: false,
      priceLineVisible: false,
    });
    ddChartRef.current = chart;
    ddSerRef.current   = ddSeries;

    const ro = new ResizeObserver(() => {
      if (ddContainerRef.current && ddChartRef.current) {
        ddChartRef.current.applyOptions({ width: ddContainerRef.current.clientWidth });
      }
    });
    ro.observe(ddContainerRef.current);

    return () => {
      ro.disconnect();
      chart.remove();
      ddChartRef.current = null;
      ddSerRef.current   = null;
    };
  }, []);

  // ── Data update ────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!equitySerRef.current || !sharpeSerRef.current || !sortinoSerRef.current || !ddSerRef.current) return;
    if (!points.length) return;

    // Deduplicate by time
    const seen = new Set<number>();
    const sorted: EquityPoint[] = [...points]
      .sort((a, b) => a.time - b.time)
      .filter((p) => { if (seen.has(p.time)) return false; seen.add(p.time); return true; });

    equitySerRef.current.setData(
      sorted.map(p => ({ time: p.time as UTCTimestamp, value: p.equity })),
    );
    sharpeSerRef.current.setData(
      sorted.map(p => ({ time: p.time as UTCTimestamp, value: p.sharpe })),
    );
    sortinoSerRef.current.setData(
      sorted.map(p => ({ time: p.time as UTCTimestamp, value: p.sortino })),
    );
    ddSerRef.current.setData(
      sorted.map(p => ({
        time:  p.time as UTCTimestamp,
        value: p.drawdown,
        color: p.drawdown < -5 ? `${canvasColor(COLORS.loss.base)}cc` : `${canvasColor(COLORS.loss.base)}66`,
      })),
    );

    // Annotation markers on equity series
    const markers: SeriesMarker<UTCTimestamp>[] = sorted
      .filter(p => p.annotation)
      .map(p => ({
        time:     p.time as UTCTimestamp,
        position: 'aboveBar' as const,
        color:    canvasColor(COLORS.neon.amber),
        shape:    'circle' as const,
        text:     p.annotation!.slice(0, 24),
      }));
    createSeriesMarkers(equitySerRef.current, markers);

    mainChartRef.current?.timeScale().fitContent();
    ddChartRef.current?.timeScale().fitContent();
  }, [points]);

  const handlePeriod = useCallback((days: number) => setPeriod(days), []);

  if (isLoading && !points.length) {
    return (
      <div style={styles.wrapper}>
        <div style={styles.loading}>Loading equity curve…</div>
      </div>
    );
  }

  return (
    <div style={styles.wrapper}>
      {/* Header */}
      <div style={styles.header}>
        <div style={styles.headerLeft}>
          <span style={styles.title}>EQUITY CURVE</span>
          <span style={{ ...styles.equityVal, color: stats.totalReturn >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base) }}>
            {formatPnl(stats.currentEquity)}
          </span>
        </div>
        <div style={styles.periodRow}>
          {PERIODS.map((p) => (
            <button
              key={p.label}
              onClick={() => handlePeriod(p.days)}
              style={{ ...styles.periodBtn, ...(period === p.days ? styles.periodBtnActive : {}) }}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {/* Stats */}
      <StatsBar stats={stats} />

      {/* Main equity chart */}
      <div style={{ padding: '0 4px' }}>
        <div ref={mainContainerRef} style={{ width: '100%', height: CHART_DIMS.equityCurveHeight }} />
      </div>

      {/* Drawdown sub-chart */}
      <div style={{ padding: '0 4px', marginTop: 'var(--space-2)' }}>
        <div style={styles.ddLabel}>DRAWDOWN</div>
        <div ref={ddContainerRef} style={{ width: '100%', height: 60 }} />
      </div>

      {/* Legend */}
      <div style={styles.legend}>
        <LegendItem color={canvasColor(COLORS.neon.cyan)}   label="Equity" />
        <LegendItem color={canvasColor(COLORS.neon.gold)}   label="Sharpe" dashed />
        <LegendItem color={canvasColor(COLORS.neon.purple)} label="Sortino" dashed />
        <LegendItem color={canvasColor(COLORS.loss.base)}   label="Drawdown" />
      </div>
    </div>
  );
};

// ─── Styles ───────────────────────────────────────────────────────────────────
const styles: Record<string, React.CSSProperties> = {
  wrapper: {
    background: canvasColor(COLORS.bg.surface),
    border: `1px solid ${canvasColor(COLORS.bg.border)}`,
    borderRadius: 8,
    overflow: 'hidden',
  },
  header: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '10px 14px 8px',
    borderBottom: `1px solid ${canvasColor(COLORS.bg.border)}`,
    flexWrap: 'wrap',
    gap: 'var(--space-8)',
  },
  headerLeft: {
    display: 'flex',
    alignItems: 'center',
    gap: 'var(--space-12)',
  },
  title: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    fontWeight: 700,
    color: canvasColor(COLORS.text.muted),
    letterSpacing: '0.12em',
  },
  equityVal: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-title)',
    fontWeight: 700,
    letterSpacing: '-0.02em',
  },
  periodRow: {
    display: 'flex',
    gap: 'var(--space-3)',
  },
  periodBtn: {
    background: 'transparent',
    border: `1px solid ${canvasColor(COLORS.bg.border)}`,
    borderRadius: 4,
    color: canvasColor(COLORS.text.muted),
    cursor: 'pointer',
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    fontWeight: 600,
    padding: '3px 7px',
    letterSpacing: '0.06em',
  },
  periodBtnActive: {
    background: canvasColor(COLORS.bg.elevated),
    borderColor: canvasColor(COLORS.neon.cyan),
    color: canvasColor(COLORS.neon.cyan),
  },
  statsBar: {
    display: 'flex',
    gap: 0,
    borderBottom: `1px solid ${canvasColor(COLORS.bg.border)}`,
    overflowX: 'auto',
  },
  statPill: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    padding: '6px 12px',
    borderRight: `1px solid ${canvasColor(COLORS.bg.border)}`,
    minWidth: 72,
    flexShrink: 0,
  },
  statLabel: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    color: canvasColor(COLORS.text.muted),
    letterSpacing: '0.08em',
    textTransform: 'uppercase' as const,
    marginBottom: 'var(--space-2)',
  },
  statValue: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    fontWeight: 700,
    letterSpacing: '-0.01em',
  },
  ddLabel: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    color: canvasColor(COLORS.loss.base),
    letterSpacing: '0.1em',
    padding: '4px 8px 0',
    opacity: 0.7,
  },
  legend: {
    display: 'flex',
    gap: 'var(--space-16)',
    padding: '6px 14px 8px',
    borderTop: `1px solid ${canvasColor(COLORS.bg.border)}`,
  },
  legendItem: {
    display: 'flex',
    alignItems: 'center',
    gap: 'var(--space-6)',
  },
  legendLine: {
    height: 2,
  },
  legendLabel: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    letterSpacing: '0.06em',
  },
  tooltip: {
    background: canvasColor(COLORS.bg.elevated),
    border: `1px solid ${canvasColor(COLORS.bg.divider)}`,
    borderRadius: 6,
    padding: '8px 12px',
    minWidth: 160,
  },
  ttDate: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    color: canvasColor(COLORS.text.muted),
    marginBottom: 'var(--space-6)',
    letterSpacing: '0.04em',
  },
  ttRow: {
    display: 'flex',
    justifyContent: 'space-between',
    gap: 'var(--space-16)',
    marginBottom: 'var(--space-3)',
  },
  ttLabel: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    color: canvasColor(COLORS.text.muted),
  },
  ttVal: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-micro)',
    fontWeight: 700,
  },
  ttAnnotation: {
    fontFamily: '"Inter", sans-serif',
    fontSize: 'var(--fs-micro)',
    color: canvasColor(COLORS.neon.amber),
    marginTop: 'var(--space-6)',
    borderTop: `1px solid ${canvasColor(COLORS.bg.border)}`,
    paddingTop: 'var(--space-4)',
  },
  loading: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    height: 200,
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    color: canvasColor(COLORS.text.muted),
    letterSpacing: '0.08em',
  },
};

export default memo(EquityCurve);
