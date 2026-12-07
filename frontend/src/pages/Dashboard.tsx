/**
 * Dashboard — real-time trading dashboard
 *
 * Data sources (in priority order):
 *   1. Live WebSocket feed → Zustand store
 *   2. REST API polling (30 s) for positions / signals / account (via AppShell useBootstrapData)
 *
 * Sections:
 *   - Live price ticker (5 symbols)
 *   - Account metrics bar
 *   - Equity curve (lightweight-charts)
 *   - Open positions table
 *   - Active signals panel
 *   - ML model accuracy card
 */

import { userFacingNote } from '../lib/userFacingNote';
import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useRef, useState } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { Link, useNavigate } from 'react-router-dom';
import type { LucideIcon } from 'lucide-react';
import { AlertTriangle, ArrowRight, BarChart3, BookOpen, Brain, Briefcase, Calculator, Calendar, CheckCircle2, ChevronRight, DollarSign, Eye, Globe, Inbox, LineChart, Link2, Radar, Radiation, Radio, Repeat, Rewind, Shield, TrendingUp, Trophy, Zap } from 'lucide-react';
import { createChart, AreaSeries, type IChartApi, type ISeriesApi, type UTCTimestamp, ColorType } from 'lightweight-charts';
import { EmptyState, CrossLinkBar, Spinner } from '../components';
import { RiskHeadroomPanel } from '../components/system/RiskHeadroomPanel';
import { CommandStrip } from '../components/dashboard/CommandStrip';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { DataAge } from '../components/ui/DataAge';
import { useFlashHighlight, useFlashMap } from '../hooks/useFlashHighlight';
import {
  useStore,
  selectAccount,
  selectPositions,
  selectSignals,
  selectWsStatus,
  selectFeedLive,
  selectEquityCurve,
  selectRiskSnapshot,
  selectMicrostructure,
  selectSentiment,
} from '../store';
import { mlApi, tradingApi } from '../hooks/useApi';
import { extractApiError, fmtDateTime, fmtSpread } from '../lib/utils';
import type { EquityPoint } from '../types';

// ─── Helpers ──────────────────────────────────────────────────────────────────

export const fmt = (n: number, d = 2) =>
  n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });

export const fmtUSD = (n: number) => {
  const value = Object.is(n, -0) ? 0 : n;
  return (value > 0 ? '+' : '') + value.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
};

export const fmtPct = (n: number) => (n >= 0 ? '+' : '') + n.toFixed(2) + '%';

/**
 * Statistical account fields are absent on a new account and before the first
 * evaluation cycle (audit #37/#39). On a trading dashboard "no data yet" and
 * "exactly zero" are very different claims, so render an em-dash rather than a
 * confident 0.00 the user could mistake for a measured result.
 *
 * `??` would be wrong here for the same reason: a fabricated zero Sharpe reads
 * as a real, terrible Sharpe.
 */
export const has = (n: number | undefined): n is number => typeof n === 'number' && Number.isFinite(n);

/**
 * Colour thresholds for the stat row, in the units the API actually sends.
 *
 * `AccountMetrics.win_rate` and `max_drawdown` are percentages 0-100 — both
 * paths of GET /api/trading/account compute them as `x / n * 100`. The tiles
 * multiplied by 100 a second time, so a real 62.5% win rate would have
 * rendered as 6250.0% and a 12.4% drawdown as 1240.00%. Nobody had seen it
 * because both values were pinned at 0 until the endpoint learned to send
 * null instead.
 *
 * The thresholds carried the same mistake in the other direction: `>= 0.55`
 * against a 0-100 value passes any win rate above half a percent, and
 * `< 0.1` fails any drawdown above a tenth of a percent. Named here so the
 * unit is visible at the point of comparison rather than inferred from a bare
 * decimal.
 */
export const WIN_RATE_GOOD_PCT = 55;   // 55% of closed trades profitable
export const SHARPE_GOOD = 1.5;        // unitless ratio, sent as-is
export const DRAWDOWN_WARN_PCT = 10;   // 10% peak-to-trough
export const orDash = (n: number | undefined, render: (v: number) => string) => (has(n) ? render(n) : '—');

// ─── Stat card ────────────────────────────────────────────────────────────────

interface StatCardProps {
  label: string;
  value: string;
  sub?: string;
  positive?: boolean | null;
  highlight?: boolean;
  /**
   * What kind of number this is, which decides its weight in the row.
   *
   *   1  the figure the screen exists to show (equity)
   *   2  money — balance and P&L
   *   3  a statistic derived from closed trades
   *
   * All eight tiles used to carry identical weight, so nothing led the row.
   * Defaults to 2, or 1 when the older `highlight` prop is set.
   */
  tier?: 1 | 2 | 3;
  /** Page that explains this figure. Omit for a non-interactive tile. */
  to?: string;
  /** What the destination answers, used to build the accessible name. */
  toHint?: string;
}

/**
 * A headline figure. Given `to` the whole tile drills into the page that
 * explains it — the trades behind a win rate, the curve behind a drawdown.
 * Without `to` it stays an inert div rather than an empty tab stop. F187.
 */
export const StatCard: React.FC<StatCardProps> = ({
  label, value, sub, positive, highlight, tier, to, toHint,
}) => {
  const tone = positive === true ? 'gain' : positive === false ? 'loss' : undefined;

  const body = (
    <>
      <div className="stat-tile-label flex items-center gap-1">
        {label}
        {to && (
          <ChevronRight
            size={11} strokeWidth={2.5} aria-hidden
            className="ml-auto opacity-40 transition-opacity duration-150
                       group-hover:opacity-100 group-focus-visible:opacity-100"
          />
        )}
      </div>
      <div className="stat-tile-value" data-tone={tone}>{value}</div>
      {sub && <div className="stat-tile-sub">{sub}</div>}
    </>
  );

  // `highlight` is the old single-tile emphasis; tier 1 subsumes it.
  const resolvedTier = tier ?? (highlight ? 1 : 2);

  if (!to) return <div className="stat-tile" data-tier={resolvedTier}>{body}</div>;

  return (
    <Link
      to={to}
      className="stat-tile group min-h-[44px] cursor-pointer no-underline"
      data-tier={resolvedTier}
      aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
      title={`${value}${toHint ? ` — open ${toHint}` : ''}`}
    >
      {body}
    </Link>
  );
};

// ─── Price ticker ─────────────────────────────────────────────────────────────
// Symbol keys must match the WebSocket price_tick format (slash separator).
const WATCHED_SYMBOLS = ['XAU/USD', 'XAG/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY', 'BTC/USD'];

const TickerItem: React.FC<{ sym: string }> = ({ sym }) => {
  const tick = useStore((st) => st.prices[sym]);
  const flash = useFlashHighlight(tick?.mid);
  const up    = tick ? tick.change_pct >= 0 : null;
  const decimals =
    sym.includes('JPY') ? 3 :
    sym.includes('BTC') ? 0 :
    sym.includes('XAU') ? 2 :
    sym.includes('XAG') ? 3 : 5;

  return (
    <Link
      to={`/ai-chart`}
      state={{ symbol: sym }}
      style={{
        ...s.tickerItem,
        background: flash,
        transition: 'background 0.4s ease',
        textDecoration: 'none',
      }}
    >
      <span style={s.tickerSymbol}>{sym}</span>
      <span style={s.tickerPrice}>
        {tick ? fmt(tick.mid, decimals) : '—'}
      </span>
      <span style={{ ...s.tickerChange, color: up === true ? 'var(--gain)' : up === false ? 'var(--loss)' : 'var(--text-muted)' }}>
        {tick ? fmtPct(tick.change_pct) : '—'}
      </span>
      {tick && (
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', marginTop: 'var(--space-1)' }}>
          {fmt(tick.bid, decimals)} / {fmt(tick.ask, decimals)}
        </span>
      )}
    </Link>
  );
};

export const PriceTicker: React.FC = () => (
  /* Outer div allows horizontal scroll on mobile without affecting the page */
  <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch', marginBottom: 'var(--space-12)' }}>
    <div style={{ ...s.ticker, minWidth: 'max-content' }}>
      {WATCHED_SYMBOLS.map((sym) => <TickerItem key={sym} sym={sym} />)}
    </div>
  </div>
);

// ─── Equity chart (lightweight-charts) ───────────────────────────────────────

// lightweight-charts v5 requires { time: UTCTimestamp | string, value: number }
interface ChartPoint { time: UTCTimestamp; value: number }

// One point per SAMPLE, not per calendar day: the equity curve API answers many
// samples a second apart (2026-10-14: two samples one second apart collapsed
// onto one date key and the panel drew nothing). Zone-less timestamps are UTC —
// the loader indexes UTC CSVs, so a naive Date.parse would shift them by the
// reader's own offset. Axis resolution is one second: the last sample inside a
// second wins. Samples that cannot be placed on a time axis are dropped rather
// than invented. (Contract: src/test/equity_curve_points.test.tsx.)
export function toChartPoints(curve: EquityPoint[] | null | undefined): ChartPoint[] {
  const lastValuePerSecond = new Map<number, number>();
  for (const pt of curve ?? []) {
    if (!pt?.timestamp || !Number.isFinite(pt.equity)) continue;
    const zoned = /[Zz]$|[+-]\d{2}:?\d{2}$/.test(pt.timestamp) ? pt.timestamp : pt.timestamp + 'Z';
    const ms = Date.parse(zoned);
    if (!Number.isFinite(ms)) continue;
    lastValuePerSecond.set(Math.floor(ms / 1000), pt.equity);
  }
  return [...lastValuePerSecond.entries()]
    .sort(([a], [b]) => a - b)
    .map(([time, value]) => ({ time: time as UTCTimestamp, value }));
}

export const EquityChart: React.FC<{ data: EquityPoint[] }> = ({ data }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Area'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: tokenColor('--sunken') },
        textColor: tokenColor('--text-muted'),
      },
      grid: {
        vertLines: { color: tokenColor('--raised') },
        horzLines: { color: tokenColor('--raised') },
      },
      crosshair: { mode: 1 },
      rightPriceScale: { borderColor: tokenColor('--border-strong') },
      timeScale: { borderColor: tokenColor('--border-strong'), timeVisible: true },
      width:  containerRef.current.clientWidth,
      height: 240,
    });

    const series = chart.addSeries(AreaSeries, {
      lineColor:   tokenColor('--link'),
      topColor:    'rgba(59,130,246,0.25)',
      bottomColor: 'rgba(59,130,246,0.0)',
      lineWidth:   2,
    });

    chartRef.current  = chart;
    seriesRef.current = series;

    const points = toChartPoints(data);
    if (points.length > 0) {
      series.setData(points);
      chart.timeScale().fitContent();
      chart.timeScale().scrollToRealTime();
    }

    // rAF-throttled ResizeObserver prevents layout thrashing
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartRef.current) {
          chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    ro.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartRef.current  = null;
      seriesRef.current = null;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!seriesRef.current) return;
    const points = toChartPoints(data);
    if (points.length > 0) {
      seriesRef.current.setData(points);
      chartRef.current?.timeScale().fitContent();
      chartRef.current?.timeScale().scrollToRealTime();
    }
  }, [data]);

  return <div ref={containerRef} style={{ width: '100%', height: 240 }} />;
};

// ─── Positions table with real-time P&L flash highlights ─────────────────────

export const PositionsTable: React.FC = () => {
  const positions = useStore(selectPositions);
  const navigate  = useNavigate();
  const flashColors = useFlashMap(
    positions.map((p) => ({ id: p.id, value: p.unrealized_pnl })),
  );

  if (positions.length === 0) {
    return <EmptyState
        compact
        icon={Inbox}
        title="No open positions"
        description="Positions appear here the moment an order fills. Open the ticket to place one."
        links={[
          { label: 'Open the ticket', href: '/trade' },
          { label: 'Browse signals', href: '/signals' },
        ]}
      />;
  }

  return (
    <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch' }}>
      <table style={{ ...s.table, minWidth: 560 }}>
        <thead>
          <tr>
            {['Symbol', 'Side', 'Size', 'Entry', 'Current', 'Unreal. P&L', 'Opened', ''].map((h, i) => (
              <th key={h || `col-${i}`} style={s.th}>
                {h || <span className="sr-only">Actions</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {positions.map((p) => (
            // The row opens the position, which is what clicking a position
            // means. It used to go straight to the ticket with symbol and side
            // in router state (audit F225) — useful, and one level too early:
            // there was nowhere to go to READ a position, so the row had to
            // double as a shortcut. That mechanism is not lost, it moved to an
            // action on the detail page, where you press it already knowing
            // what you are looking at. Keyboard-operable, not mouse-only.
            <tr
              key={p.id}
              role="link"
              tabIndex={0}
              aria-label={`${p.symbol} ${p.side}, ${fmtUSD(p.unrealized_pnl)} unrealised — open the position`}
              onClick={() => navigate(`/positions/${encodeURIComponent(p.id)}`)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  navigate(`/positions/${encodeURIComponent(p.id)}`);
                }
              }}
              className="cursor-pointer transition-colors duration-150 hover:bg-[var(--surface-hover)]
                         focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset
                         focus-visible:ring-sky-500"
              style={{
                ...s.tr,
                background: flashColors[p.id] ?? 'transparent',
                transition: 'background 0.4s ease',
              }}
            >
              <td style={{ ...s.td, fontWeight: 600, color: 'var(--text)' }}>{p.symbol}</td>
              <td style={{ ...s.td, color: p.side === 'long' ? 'var(--gain)' : 'var(--loss)', fontWeight: 600, textTransform: 'uppercase' }}>
                {p.side}
              </td>
              <td style={s.td}>{fmt(p.size, 2)}</td>
              <td style={s.td}>{fmt(p.entry_price, 4)}</td>
              <td style={s.td}>{fmt(p.current_price, 4)}</td>
              <td style={{ ...s.td, color: p.unrealized_pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
                {fmtUSD(p.unrealized_pnl)}
              </td>
              <td style={{ ...s.td, color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
                {fmtDateTime(p.opened_at)}
              </td>
              {/* A real anchor, not only a click handler. The row already opened
                  the position and stayed keyboard-operable, but `role="link"`
                  with no `href` cannot be opened in a new tab, copied as a link,
                  or seen by any link inventory — the audit's own pass recorded
                  zero record-level links on this page while two rows rendered.
                  The row handler is unchanged; this makes the destination
                  addressable. Same pattern as PositionsTable's "Inspect". */}
              <td style={s.td}>
                <a
                  href={`/positions/${encodeURIComponent(p.id)}`}
                  aria-label={`Inspect position ${p.symbol}`}
                  className="inline-flex items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-body)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
                  onClick={(e) => e.stopPropagation()}
                >
                  Inspect
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

// ─── Signals panel ────────────────────────────────────────────────────────────

export const SignalsPanel: React.FC = () => {
  const signals = useStore(selectSignals);
  const active  = signals.filter((sig) => sig.status === 'active').slice(0, 6);

  if (active.length === 0) {
    return <EmptyState
        compact
        icon={Radio}
        title="No active signals"
        description="The model publishes signals here as it finds them. You can also generate one yourself."
        links={[
          { label: 'Signal feed', href: '/signals' },
          { label: 'Generate a strategy', href: '/ai-strategy' },
        ]}
      />;
  }

  return (
    <div style={s.signalGrid}>
      {active.map((sig) => (
        <div key={sig.id} style={s.signalCard}>
          <div style={s.signalHeader}>
            <span style={s.signalSymbol}>{sig.symbol}</span>
            <span
              style={{
                ...s.signalBadge,
                background: sig.direction === 'long' ? 'rgba(74,222,128,0.15)' : 'rgba(248,113,113,0.15)',
                color:      sig.direction === 'long' ? 'var(--gain)' : 'var(--loss)',
              }}
            >
              {sig.direction.toUpperCase()}
            </span>
          </div>
          <div style={s.signalRow}>
            <span style={s.signalKey}>Confidence</span>
            <span style={{ ...s.signalVal, color: sig.confidence > 0.75 ? 'var(--gain)' : sig.confidence > 0.55 ? 'var(--warn)' : 'var(--loss)' }}>
              {(sig.confidence * 100).toFixed(1)}%
            </span>
          </div>
          <div style={s.signalRow}>
            <span style={s.signalKey}>Entry</span>
            <span style={s.signalVal}>{fmt(sig.entry_price, 4)}</span>
          </div>
          <div style={s.signalRow}>
            <span style={s.signalKey}>SL / TP</span>
            <span style={{ ...s.signalVal, color: 'var(--loss)' }}>{fmt(sig.stop_loss, 4)}</span>
            <span style={{ color: 'var(--text-muted)', margin: '0 4px' }}>/</span>
            <span style={{ ...s.signalVal, color: 'var(--gain)' }}>{fmt(sig.take_profit, 4)}</span>
          </div>
          <div style={s.signalRow}>
            <span style={s.signalKey}>Model</span>
            <span style={{ ...s.signalVal, color: 'var(--text-dim)' }}>{sig.model}</span>
          </div>
          <div style={{ background: 'var(--raised)', borderRadius: 4, height: 4, marginTop: 'var(--space-8)' }}>
            <div style={{ width: `${sig.confidence * 100}%`, height: 4, borderRadius: 4, background: sig.confidence > 0.75 ? 'var(--gain)' : sig.confidence > 0.55 ? 'var(--warn)' : 'var(--loss)', transition: 'width 0.4s ease' }} />
          </div>
        </div>
      ))}
    </div>
  );
};

// ─── ML accuracy card ─────────────────────────────────────────────────────────

interface AccuracyResponse {
  model_id:      string;
  accuracy:      number;
  precision:     number;
  recall:        number;
  f1:            number;
  sharpe:        number;
  // Nullable: the server sends null when the evaluation measured no win rate,
  // rather than substituting accuracy for it. Rendering that as 0.0% would be
  // its own lie, so the card below shows "—".
  win_rate:      number | null;
  total_signals: number;
  evaluated_at:  string;
  note?:         string;
  thresholds?:   Record<string, number>;
}

export const MlAccuracyCard: React.FC = () => {
  const [data, setData]   = useState<AccuracyResponse | null>(null);
  const [mlErr, setMlErr] = useState<string | null>(null);

  useEffect(() => {
    mlApi.accuracy()
      .then((r) => {
        const raw = r.data as AccuracyResponse;
        setData(raw);
      })
      .catch((err: unknown) => {
        setData(null);
        setMlErr(extractApiError(err, 'Failed to load model metrics.'));
      });
  }, []);

  if (mlErr) {
    return <p style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>{mlErr}</p>;
  }
  if (!data) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
        <Spinner size="sm" /> Loading model metrics…
      </div>
    );
  }
  // Guard against partial API responses — all numeric fields may be absent
  // on first evaluation or when the model has not yet accumulated enough signals.
  const safeAccuracy    = data.accuracy      ?? 0;
  const safeWinRate     = data.win_rate      ?? 0;
  const safeF1          = data.f1            ?? 0;
  const safeSharpe      = data.sharpe        ?? 0;
  const safePrecision   = data.precision     ?? 0;
  const safeRecall      = data.recall        ?? 0;
  const safeTotalSigs   = data.total_signals ?? 0;

  if (safeAccuracy === 0 && safeTotalSigs === 0) {
    return (
      <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
        {userFacingNote(data.note, 'No model evaluation yet.')}
      </p>
    );
  }

  const metrics = [
    { key: 'Accuracy',  val: (safeAccuracy  * 100).toFixed(1) + '%', good: safeAccuracy  >= 0.60 },
    { key: 'Win Rate',  val: data.win_rate == null ? '—' : (safeWinRate * 100).toFixed(1) + '%',
      good: data.win_rate == null ? undefined : safeWinRate >= 0.55 },
    { key: 'F1',        val: safeF1.toFixed(3),                       good: safeF1        >= 0.60 },
    { key: 'Sharpe',    val: safeSharpe.toFixed(2),                   good: safeSharpe    >= 1.5  },
    { key: 'Precision', val: (safePrecision * 100).toFixed(1) + '%',  good: safePrecision >= 0.60 },
    { key: 'Recall',    val: (safeRecall    * 100).toFixed(1) + '%',  good: safeRecall    >= 0.55 },
  ];

  const evaluatedLabel = data.evaluated_at
    ? new Date(data.evaluated_at).toLocaleDateString()
    : '—';

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--space-12)' }}>
        <div>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' }}>{data.model_id ?? 'Model'}</div>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
            {safeTotalSigs.toLocaleString()} signals · evaluated {evaluatedLabel}
          </div>
        </div>
        <div style={{
          fontSize: 'var(--fs-label)', fontWeight: 700, padding: '3px 10px', borderRadius: 6,
          background: safeAccuracy >= 0.60 ? 'rgba(74,222,128,0.12)' : 'rgba(251,191,36,0.12)',
          color: safeAccuracy >= 0.60 ? 'var(--gain)' : 'var(--warn)',
          border: `1px solid ${safeAccuracy >= 0.60 ? '#4ade8044' : '#fbbf2444'}`,
        }}>
          {safeAccuracy >= 0.60
            ? <><CheckCircle2 size="1em" aria-hidden /> GATE PASSED</>
            : <><AlertTriangle size="1em" aria-hidden /> BELOW THRESHOLD</>}
        </div>
      </div>
      <div style={s.mlGrid}>
        {metrics.map((m) => (
          <div key={m.key} style={s.mlCard}>
            <div style={s.mlMetric}>
              <span style={s.mlKey}>{m.key}</span>
              <span style={{ ...s.mlVal, color: m.good ? 'var(--gain)' : 'var(--warn)' }}>{m.val}</span>
            </div>
          </div>
        ))}
      </div>
      {data.note && userFacingNote(data.note, '') && (
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-10)', fontStyle: 'italic' }}>{userFacingNote(data.note, '')}</div>
      )}
      <div style={{ background: 'var(--sunken)', borderRadius: 4, height: 6, marginTop: 'var(--space-12)' }}>
        <div style={{
          width: `${Math.min(safeAccuracy * 100, 100)}%`, height: 6, borderRadius: 4,
          background: safeAccuracy >= 0.60 ? 'var(--gain)' : 'var(--warn)',
          transition: 'width 0.6s ease',
        }} />
      </div>
    </div>
  );
};

// ─── Market Regime panel ──────────────────────────────────────────────────────

interface MarketRegime {
  // Nullable in practice, not by design: `/trading/regime` returns a partial
  // object before the classifier has enough bars, and typing these as required
  // is what let the crash through tsc (F1-03).
  regime: string | null;
  confidence: number | null;
  volatility: string | null;
  trend: string | null;
  description?: string;
  /** "fallback" = nothing was measured; the other fields are the server's defaults. */
  data_source?: string;
  /** Bars the classifier saw. Volatility and trend need at least 20. */
  bars_analyzed?: number;
}

/** Bars `api/trading.py::get_regime_status` needs before it measures anything. */
const REGIME_MIN_BARS = 20;

export const MarketRegimePanel: React.FC = () => {
  const [regime, setRegime] = useState<MarketRegime | null>(null);
  const [err, setErr]       = useState(false);
  // Whether the request has come back at all. Without it, a response that
  // arrived but named no regime is indistinguishable from one still in flight,
  // and the panel spins forever instead of admitting it has nothing.
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    tradingApi.regime('XAU/USD')
      .then((r) => { setRegime(r.data as MarketRegime); setLoaded(true); })
      .catch(() => { setErr(true); setLoaded(true); });
  }, []);

  // `!regime` only catches null. An object without a `regime` field passed the
  // guard and then threw on `.replace` of undefined, taking the whole Dashboard
  // route down rather than this panel — the F1-03 class, and the reason the
  // Dashboard row of the F1 matrix could not be scored at all. Treat a payload
  // that does not name a regime as no regime data.
  if (err || !regime?.regime) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
        {err || loaded ? 'Regime data unavailable.' : <><Spinner size="sm" /> Loading…</>}
      </div>
    );
  }

  // T-03: the server starts from defaults (ranging / 0.5 / medium / neutral)
  // and returns them unchanged when it measured nothing. Show only what was
  // measured; everything else is Unavailable, with the server's reason.
  const bars = typeof regime.bars_analyzed === 'number' ? regime.bars_analyzed : null;
  const barsMeasured = bars != null && bars >= REGIME_MIN_BARS;
  const regimeMeasured = regime.data_source === 'regime_router' || (regime.data_source !== 'fallback' && barsMeasured);
  const marketMeasured = barsMeasured && regime.data_source !== 'fallback';
  const reason = regime.description && !regimeMeasured
    ? regime.description
    : !marketMeasured
      ? `Volatility and trend need at least ${REGIME_MIN_BARS} price bars; ${bars == null ? 'none were reported' : `${bars} analysed`}.`
      : null;
  const trendUp   = regime.trend === 'up'   || regime.trend === 'bullish';
  const trendDown = regime.trend === 'down' || regime.trend === 'bearish';
  const unavailable = (
    <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-muted)' }}>Unavailable</div>
  );

  const regimeColor =
    regime.regime === 'trending_up'   ? tokenColor('--gain') :
    regime.regime === 'trending_down' ? tokenColor('--loss') :
    regime.regime === 'ranging'       ? tokenColor('--warn') : tokenColor('--text-dim');

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 'var(--space-16)' }}>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' }}>Regime</div>
        {regimeMeasured ? (
          <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: regimeColor }}>
            {regime.regime.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
          </div>
        ) : unavailable}
        {regimeMeasured && regime.description && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>{regime.description}</div>}
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' }}>Confidence</div>
        {regimeMeasured
          ? <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' }}>{regime.confidence != null ? `${(regime.confidence * 100).toFixed(1)}%` : '—'}</div>
          : unavailable}
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' }}>Volatility</div>
        {marketMeasured ? (
          <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: regime.volatility === 'high' ? 'var(--loss)' : regime.volatility === 'medium' ? 'var(--warn)' : 'var(--gain)' }}>
            {regime.volatility ? regime.volatility.charAt(0).toUpperCase() + regime.volatility.slice(1) : '—'}
          </div>
        ) : unavailable}
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' }}>Trend</div>
        {marketMeasured ? (
          <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: trendUp ? 'var(--gain)' : trendDown ? 'var(--loss)' : 'var(--text-dim)' }}>
            {trendUp ? '↑ Bullish' : trendDown ? '↓ Bearish' : '→ Neutral'}
          </div>
        ) : unavailable}
      </div>
      {reason && (
        <div role="note" style={{ gridColumn: '1 / -1', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{reason}</div>
      )}
    </div>
  );
};

// ─── Risk snapshot panel ──────────────────────────────────────────────────────

export const RiskSnapshotPanel: React.FC = () => {
  const risk = useStore(selectRiskSnapshot);
  const micro = useStore(selectMicrostructure);
  const sentiment = useStore(selectSentiment);

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)' }}>
      {[
        {
          label: 'Daily Loss',
          value: risk?.daily_loss_pct != null ? `${risk.daily_loss_pct.toFixed(2)}%` : '—',
          warn: risk?.daily_loss_pct != null && risk.daily_loss_pct > 3,
        },
        {
          label: 'Max Drawdown',
          value: risk?.max_drawdown_pct != null ? `${risk.max_drawdown_pct.toFixed(2)}%` : '—',
          warn: risk?.max_drawdown_pct != null && risk.max_drawdown_pct > 8,
        },
        {
          label: 'Open Risk',
          value: risk?.open_risk_pct != null ? `${risk.open_risk_pct.toFixed(2)}%` : '—',
          warn: risk?.open_risk_pct != null && risk.open_risk_pct > 5,
        },
        {
          label: 'Kill Switch',
          value: risk?.kill_switch_active ? 'ACTIVE' : 'Off',
          warn: !!risk?.kill_switch_active,
        },
        {
          label: 'Spread (XAU)',
          // fmtSpread, not a dollar figure: the terminal renders the same
          // quantity as points, and two units for one number on two screens is
          // not a comparison a trader should have to do in their head.
          value: fmtSpread(micro?.spread),
          warn: micro?.spread != null && micro.spread > 0.5,
        },
        {
          label: 'Sentiment',
          value: sentiment?.signal?.news_sentiment_score != null
            ? `${(sentiment.signal.news_sentiment_score * 100).toFixed(0)}%`
            : '—',
          warn: false,
        },
      ].map(({ label, value, warn }) => (
        <div key={label} style={{
          background: warn ? 'rgba(248,113,113,0.08)' : 'var(--sunken)',
          border: `1px solid ${warn ? 'var(--loss)' : 'var(--raised)'}`,
          borderRadius: 8, padding: '10px 14px',
        }}>
          <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' }}>{label}</div>
          <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: warn ? 'var(--loss)' : 'var(--text-strong)' }}>{value}</div>
        </div>
      ))}
    </div>
  );
};

// ─── Quick-nav shortcuts ──────────────────────────────────────────────────────

const QUICK_LINKS: { icon: LucideIcon; label: string; path: string }[] = [
  { icon: Zap,        label: 'Trade',        path: '/trade'        },
  { icon: Brain,      label: 'AI Chart Bot', path: '/ai-chart'     },
  { icon: Radiation,  label: 'Nuclear AI',   path: '/nuclear'      },
  { icon: BookOpen,   label: 'Journal',      path: '/journal'      },
  { icon: Trophy,     label: 'Performance',  path: '/performance'  },
  { icon: DollarSign, label: 'P&L',          path: '/pnl'          },
  { icon: Globe,      label: 'Geopolitical', path: '/geopolitical' },
  { icon: Radar,      label: 'Signal Feed',  path: '/signals'      },
  { icon: Eye,        label: 'Watchlist',    path: '/watchlist'    },
  { icon: Link2,      label: 'Correlation',  path: '/correlation'  },
  { icon: Repeat,     label: 'Copy Trading', path: '/copy-trading' },
  { icon: Rewind,     label: 'Replay',       path: '/replay'       },
];

export const QuickNav: React.FC = () => (
  <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
    {QUICK_LINKS.map(({ icon, label, path }) => (
      <Link
        key={path}
        to={path}
        className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                   focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]"
        style={{
          background: 'var(--sunken)', border: '1px solid var(--border-strong)', borderRadius: 8,
          minHeight: 44, padding: '0 14px', color: 'var(--text-dim)',
          fontSize: 'var(--fs-body)', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
          textDecoration: 'none', cursor: 'pointer',
          transition: 'border-color 0.15s, color 0.15s',
        }}
        onMouseEnter={e => {
          (e.currentTarget as HTMLAnchorElement).style.borderColor = tokenColor('--link');
          (e.currentTarget as HTMLAnchorElement).style.color = tokenColor('--link');
        }}
        onMouseLeave={e => {
          (e.currentTarget as HTMLAnchorElement).style.borderColor = tokenColor('--border-strong');
          (e.currentTarget as HTMLAnchorElement).style.color = tokenColor('--text-dim');
        }}
      >
        {React.createElement(icon, { size: 14, strokeWidth: 1.75, 'aria-hidden': true })} {label}
      </Link>
    ))}
  </div>
);

// ─── WS status badge ──────────────────────────────────────────────────────────

export const WsBadge: React.FC = () => {
  const status = useStore(selectWsStatus);
  // F1-02 / S9-01: this badge said "Live", in glowing green, for as long as the
  // socket was open — including while the server's broadcast loop was stalled
  // and nothing had arrived for minutes. It is the one cue a trader glances at
  // to decide whether the prices beside it can be trusted, so it must describe
  // the *feed*, not the connection.
  const feedLive   = useStore(selectFeedLive);
  const lastDataAt = useStore((st) => st.lastDataAt);
  const stalled    = status === 'connected' && !feedLive;

  const colors: Record<string, string> = {
    connected:    tokenColor('--gain'),
    connecting:   tokenColor('--warn'),
    disconnected: tokenColor('--text-muted'),
    error:        tokenColor('--loss'),
  };
  const dot = stalled ? '#ffb800' : (colors[status] ?? tokenColor('--text-muted'));

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
      <span style={{
        width: 8, height: 8, borderRadius: '50%',
        background: dot,
        display: 'inline-block',
        boxShadow: feedLive ? `0 0 6px ${colors.connected}` : 'none',
      }} />
      {stalled
        ? 'Stalled'
        : status === 'connected' ? 'Live' : status.charAt(0).toUpperCase() + status.slice(1)}
      {stalled && <DataAge at={lastDataAt} />}
    </div>
  );
};



// ─── Main ─────────────────────────────────────────────────────────────────────

const Dashboard: React.FC = () => {
  const account       = useStore(selectAccount);
  const equityHistory = useStore(selectEquityCurve);
  const positions     = useStore(selectPositions);
  const acc = account;

  // The strip's window vocabulary. The window re-scopes the strip's own period
  // figures (and its note) in place; the curve below stays the full series.
  const [range, setRange] = useState('1W');
  const RANGES = [
    { key: '1D', label: '1D' },
    { key: '1W', label: '1W' },
    { key: '1M', label: '1M' },
    { key: '3M', label: '3M' },
  ] as const;

  // The samples inside the selected window, measured from the NEWEST sample
  // rather than wall-clock now: this deployment's curve can legitimately end
  // at the last bundled export, and a wall-clock window would say "no samples"
  // about history it actually holds.
  const windowed = React.useMemo(() => {
    if (equityHistory.length === 0) return [] as EquityPoint[];
    const times = equityHistory.map((p) => Date.parse(p.timestamp)).filter(Number.isFinite);
    if (times.length === 0) return [] as EquityPoint[];
    const newest = Math.max(...times);
    const span = { '1D': 86_400_000, '1W': 7 * 86_400_000, '1M': 30 * 86_400_000, '3M': 90 * 86_400_000 }[range] ?? 7 * 86_400_000;
    return equityHistory.filter((p) => {
      const t = Date.parse(p.timestamp);
      return Number.isFinite(t) && newest - t <= span;
    });
  }, [equityHistory, range]);

  return (
    <PageShell
      title="Dashboard"
      subtitle="Real-time trading overview"
      icon={BarChart3}
      breadcrumbs={[{ label: "Dashboard" }]}
      badge={<WsBadge />}
      actions={
          <Link
            to="/trade"
            className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus
                       focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]"
            style={{
              background: 'var(--accent)', border: '1px solid var(--accent-edge)', borderRadius: 8,
              color: 'var(--accent-ink)', fontSize: 'var(--fs-body)', fontWeight: 700,
              minHeight: 44, padding: '0 18px', cursor: 'pointer',
              textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)',
            }}
          >
            <Zap size={15} strokeWidth={2} aria-hidden /> New trade
          </Link>
        }
      width="standard" related={[
          { to: '/trade',           label: 'Trading ticket',  hint: 'Place or close an order',            icon: Zap },
          { to: '/portfolio',       label: 'Portfolio',       hint: 'Every position and its allocation',  icon: Briefcase },
          { to: '/pnl',             label: 'P&L breakdown',   hint: 'Where the money came from',          icon: LineChart },
          { to: '/journal',         label: 'Trade journal',   hint: 'The trades behind these numbers',    icon: BookOpen },
          { to: '/risk-calculator', label: 'Risk calculator', hint: 'Size the next trade',                icon: Shield },
          { to: '/signals',         label: 'Signal feed',     hint: 'What the model sees right now',      icon: Radar },
        ]}
    >


      <PriceTicker />

      {/* The six figures the account lives by (F187): equity, daily P&L, max DD,
          open trades, net exposure, unrealised — each a door to the page that
          explains it. The three that used to sit in the stat row below moved
          here, so no figure renders twice with two different weights. */}
      <CommandStrip
        ranges={RANGES}
        activeRange={range}
        onRange={setRange}
        windowed={windowed}
        heldCount={equityHistory.length}
        positions={positions}
      />

      {!acc ? (
        <PanelSkeleton rows={3} />
      ) : (
        <div className="stat-row-scope">
          <div className="stat-row">
            {/* Five standing tiles: the two money figures (balance, total P&L)
                and the three derived statistics. Equity, daily P&L and open
                trades live in the CommandStrip above — one figure, one home,
                one weight (dashboard_stat_row_fits_its_numbers). */}
            <StatCard label="Balance" to="/wallet" toHint="Wallet"     value={orDash(acc.balance, v => '$' + fmt(v))} tier={2} />
            <StatCard label="Total P&L" to="/pnl" toHint="the P&L breakdown"   value={orDash(acc.total_pnl, fmtUSD)} tier={2}
              positive={has(acc.total_pnl) ? acc.total_pnl >= 0 : undefined} />
            <StatCard label="Win Rate" to="/journal" toHint="the trades behind it"    value={orDash(acc.win_rate, v => v.toFixed(1) + '%')} tier={3}
              positive={has(acc.win_rate) ? acc.win_rate >= WIN_RATE_GOOD_PCT : undefined} />
            <StatCard label="Sharpe" to="/performance" toHint="risk-adjusted performance"      value={orDash(acc.sharpe_ratio, v => v.toFixed(2))} tier={3}
              positive={has(acc.sharpe_ratio) ? acc.sharpe_ratio >= SHARPE_GOOD : undefined} />
            <StatCard label="Account DD" to="/performance" toHint="the drawdown curve"  value={orDash(acc.max_drawdown, v => v.toFixed(2) + '%')} tier={3}
              positive={has(acc.max_drawdown) ? acc.max_drawdown < DRAWDOWN_WARN_PCT : undefined} />
          </div>
        </div>
      )}

      <div style={s.card}>
        <div style={s.cardHeader}>
          <h2 style={s.cardTitle}>Live Equity Curve</h2>
          <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'center' }}>
            {has(acc?.total_pnl) && (
              <span style={{ fontSize: 'var(--fs-body)', color: acc.total_pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
                {fmtUSD(acc.total_pnl)}
              </span>
            )}
            <Link
              to="/performance"
              className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent
                         no-underline cursor-pointer transition-colors duration-150
                         hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-sky-500"
            >
              Full report <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
        </div>
        {equityHistory.length === 0 ? (
          <EmptyState
            icon={TrendingUp}
            title="No equity history yet"
            description="Start trading to see your equity curve grow here."
            links={[{ icon: <Zap size="1em" aria-hidden />, label: 'Start Trading', href: '/trade' }]}
            compact
          />
        ) : (
          <EquityChart data={equityHistory} />
        )}
      </div>

      {/* How close is this account to being stopped out by a rule?
          prop_firm_mode.json ships enabled with the FTMO ruleset, so a daily
          loss limit and a maximum drawdown are live constraints on a fresh
          deployment, and the margin call is a third. None of them appeared
          anywhere in the UI: "margin level 1116.6%" is not what a trader is
          afraid of. Renders nothing at all when nothing is measured. */}
      <RiskHeadroomPanel />

      <div style={s.twoCol}>
        <div style={s.card}>
          <div style={{ ...s.cardHeader, marginBottom: 'var(--space-10)' }}>
            <h2 style={s.cardTitle}>Open Positions</h2>
            <Link
              to="/portfolio"
              className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent
                         no-underline cursor-pointer transition-colors duration-150
                         hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-sky-500"
            >
              View all <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <PositionsTable />
        </div>
        <div style={s.card}>
          <div style={{ ...s.cardHeader, marginBottom: 'var(--space-10)' }}>
            <h2 style={s.cardTitle}>Active Signals</h2>
            <Link
              to="/ai-strategy"
              className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent
                         no-underline cursor-pointer transition-colors duration-150
                         hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-sky-500"
            >
              Strategy gen <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <SignalsPanel />
        </div>
      </div>

      <div style={s.twoCol}>
        <div style={s.card}>
          <div style={{ ...s.cardHeader, marginBottom: 'var(--space-12)' }}>
            <h2 style={s.cardTitle}>Market Regime — XAU/USD</h2>
            <Link to="/ai-chart" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              AI Chart <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <MarketRegimePanel />
        </div>
        <div style={s.card}>
          <div style={{ ...s.cardHeader, marginBottom: 'var(--space-12)' }}>
            <h2 style={s.cardTitle}>Risk Snapshot</h2>
            <Link to="/risk-calculator" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              Calculator <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <RiskSnapshotPanel />
        </div>
      </div>

      <div style={s.card}>
        <div style={{ ...s.cardHeader, marginBottom: 'var(--space-12)' }}>
          <h2 style={s.cardTitle}>ML Model Accuracy</h2>
          <Link to="/performance" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              Performance <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
        </div>
        <MlAccuracyCard />
      </div>

      <div style={s.card}>
        <h2 style={{ ...s.cardTitle, marginBottom: 'var(--space-12)' }}>Quick Navigation</h2>
        <QuickNav />
      </div>

      <CrossLinkBar title="Explore" links={[
        { label: 'Trade',           href: '/trade',            icon: Zap, color: tokenColor('--link') },
        { label: 'Portfolio',       href: '/portfolio',        icon: Briefcase, color: tokenColor('--gain') },
        { label: 'AI Charts',       href: '/ai-chart',         icon: TrendingUp, color: 'var(--info)' },
        { label: 'Signals',         href: '/signals',          icon: Radio, color: tokenColor('--ai-model') },
        { label: 'Risk Calculator', href: '/risk-calculator',  icon: Calculator, color: tokenColor('--warn') },
        { label: 'Economic Calendar',href: '/calendar',        icon: Calendar, color: tokenColor('--warn') },
        { label: 'Leaderboard',     href: '/leaderboard',      icon: Trophy, color: tokenColor('--warn') },
        { label: 'Performance',     href: '/performance',      icon: BarChart3, color: tokenColor('--gain') },
      ]} />

    </PageShell>
  );
};

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  // Responsive page padding — overridden by media queries via className below
  page:       { padding: '12px', maxWidth: 1280, margin: '0 auto', width: '100%' },
  header:     { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--space-16)' },
  heading:    { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 },
  subheading: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '2px 0 0' },

  // Ticker: no overflow here — wrapper div handles scroll
  ticker:       { display: 'flex', gap: 0, background: 'var(--sunken)', borderRadius: 10, border: '1px solid #1e293b' },
  tickerItem:   { display: 'flex', flexDirection: 'column', alignItems: 'center', minWidth: 110, padding: '10px 14px', borderRight: '1px solid #1e293b' },
  tickerSymbol: { fontSize: 'var(--fs-nano)', color: 'var(--text-muted)', fontWeight: 700, letterSpacing: 0.8, textTransform: 'uppercase' },
  tickerPrice:  { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '3px 0' },
  tickerChange: { fontSize: 'var(--fs-small)', fontWeight: 600 },

  // Stats row: see `.stat-row` in index.css. It is a class, not a style here,
  // because the column count has to follow the width of the row's own
  // container, and an inline style cannot carry a container query.
  statCard:          { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '10px 12px' },
  statCardHighlight: { border: '1px solid #3b82f6', boxShadow: '0 0 12px rgba(59,130,246,0.15)' },
  statLabel:         { fontSize: 'var(--fs-nano)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 'var(--space-4)' },
  statValue:         { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' },
  statSub:           { fontSize: 'var(--fs-tiny)', color: 'var(--text-dim)', marginTop: 'var(--space-2)' },

  card:       { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 14px', marginBottom: 'var(--space-12)' },
  cardHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-12)' },
  // Rendered as <h2>. Every section title used to be a <span>, so the page
  // offered one landmark — the <h1> from PageHeader — and no way for a screen
  // reader to move between its seven regions (F173). `margin: 0` and the
  // explicit size neutralise the h2 defaults, so this is a semantic change with
  // no visual one.
  cardTitle:  { fontSize: 'var(--fs-tiny)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, margin: 0 },

  // twoCol: single column on mobile, 2 cols on sm+ — achieved via className
  twoCol: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 340px), 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-12)' },

  table: { width: '100%', borderCollapse: 'collapse' },
  th:    { textAlign: 'left', fontSize: 'var(--fs-nano)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, padding: '6px 8px', borderBottom: '1px solid var(--border-strong)', whiteSpace: 'nowrap' },
  tr:    { borderBottom: '1px solid #0f172a' },
  td:    { padding: '9px 8px', fontSize: 'var(--fs-body)', color: 'var(--text)', whiteSpace: 'nowrap' },
  empty: { color: 'var(--text-muted)', fontSize: 'var(--fs-body)', margin: '8px 0' },

  // signalGrid: single col on mobile, 2 cols on sm+
  signalGrid:   { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 260px), 1fr))', gap: 'var(--space-10)' },
  signalCard:   { background: 'var(--sunken)', border: '1px solid #1e293b', borderRadius: 8, padding: '12px 14px' },
  signalHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-8)' },
  signalSymbol: { fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' },
  signalBadge:  { fontSize: 'var(--fs-nano)', fontWeight: 700, padding: '2px 8px', borderRadius: 4, letterSpacing: 0.5 },
  signalRow:    { display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginBottom: 'var(--space-4)' },
  signalKey:    { fontSize: 'var(--fs-tiny)', color: 'var(--text-muted)', minWidth: 72 },
  signalVal:    { fontSize: 'var(--fs-small)', fontWeight: 600, color: 'var(--text)' },

  mlGrid:    { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(160px, 100%), 1fr))', gap: 'var(--space-10)' },
  mlCard:    { background: 'var(--sunken)', border: '1px solid #1e293b', borderRadius: 8, padding: '12px 14px' },
  mlName:    { fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)', marginBottom: 'var(--space-10)' },
  mlMetrics: { display: 'flex', gap: 'var(--space-16)' },
  mlMetric:  { display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' },
  mlKey:     { fontSize: 'var(--fs-nano)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5 },
  mlVal:     { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' },
};

export default Dashboard;
