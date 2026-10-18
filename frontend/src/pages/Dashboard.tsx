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

import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useMemo, useRef, useState } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { Link, useNavigate } from 'react-router-dom';
import type { LucideIcon } from 'lucide-react';
import { ArrowUpRight, AlertTriangle, ArrowRight, BarChart3, BookOpen, Brain, Briefcase, Calculator, Calendar, CheckCircle2, ChevronRight, DollarSign, Eye, Globe, Inbox, LineChart, Link2, Radar, Radiation, Radio, Repeat, Rewind, Shield, TrendingUp, Trophy, Zap } from 'lucide-react';
import { createChart, AreaSeries, type IChartApi, type ISeriesApi, type UTCTimestamp, ColorType } from 'lightweight-charts';
import { EmptyState, CrossLinkBar, Spinner } from '../components';
import { RiskHeadroomPanel } from '../components/system/RiskHeadroomPanel';
import { DeskWorkspace } from '../components/system/DeskWorkspace';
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
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { CommandStrip } from '../components/dashboard/CommandStrip';
import { FigureAnswerPanel, type AnswerRow } from '../components/FigureAnswerPanel';
import {
  accountAnswerRows,
  drawdownAnswerRows,
  pnlAnswerRows,
  ratioAnswerRows,
  winRateAnswerRows,
} from '../components/figureAnswerRows';
import { measuredTotal, sortPositions, type SortKey } from '../components/dashboard/commandStripModel';
import { extractApiError, fmtDateTime, fmtSpread } from '../lib/utils';
import { APP_LOCALE, formatNumber } from '../lib/locale';
import type { EquityPoint } from '../types';

// ─── Helpers ──────────────────────────────────────────────────────────────────

const fmt = (n: number, d = 2) =>
  formatNumber(n, { minimumFractionDigits: d, maximumFractionDigits: d });

/**
 * Money, signed. `-0` is not a loss and not a negative number.
 *
 * `Object.is(n, -0)` is true for the negative zero the account payload carries:
 * `GET /api/trading/account` answers `"unrealized_pnl": -0.0` for a position marked at
 * its own entry price. `-0 >= 0` is true, so the old expression prefixed a `+`, and
 * `(-0).toLocaleString({style:'currency'})` renders `-$0.00` — the page printed the
 * literal `+-$0.00` on the tile every reader looks at first. Measured on the running
 * platform 2026-10-14; a flat P&L must read `$0.00`.
 */
const fmtUSD = (n: number) => {
  const v = Object.is(n, -0) ? 0 : n;
  return (v > 0 ? '+' : '') + formatNumber(v, { style: 'currency', currency: 'USD' });
};

const fmtPct = (n: number) => (n >= 0 ? '+' : '') + n.toFixed(2) + '%';

/**
 * Statistical account fields are absent on a new account and before the first
 * evaluation cycle (audit #37/#39). On a trading dashboard "no data yet" and
 * "exactly zero" are very different claims, so render an em-dash rather than a
 * confident 0.00 the user could mistake for a measured result.
 *
 * `??` would be wrong here for the same reason: a fabricated zero Sharpe reads
 * as a real, terrible Sharpe.
 */
const has = (n: number | undefined): n is number => typeof n === 'number' && Number.isFinite(n);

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
const orDash = (n: number | undefined, render: (v: number) => string) => (has(n) ? render(n) : '—');

/**
 * Windows a reader can put on the equity curve, and what each one means.
 *
 * `days: null` is everything the store holds. The labels are what the button shows; the
 * longer phrase is what the panel says when the window turns out to be empty, because
 * "no snapshot inside the last 1D" and "no snapshot at all" are different facts and the
 * reader needs to know which one they are looking at.
 */
const DASH_RANGES = [
  { key: '1D',  days: 1,    label: 'last day' },
  { key: '7D',  days: 7,    label: 'last 7 days' },
  { key: '30D', days: 30,   label: 'last 30 days' },
  { key: 'ALL', days: null, label: 'whole series' },
] as const;
type DashRange = (typeof DASH_RANGES)[number]['key'];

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
  /**
   * What the tile can say for itself, measured from the account this page already loaded.
   *
   * The operating-page test measured this row sending the reader away on every click: clicking
   * "Sharpe" to ask *which* Sharpe was sent to `/performance` and lost the dashboard. With
   * rows, the tile answers in place and the page that explains it becomes a link inside the
   * answer (F-35).
   */
  answer?: { readonly rows: readonly AnswerRow[]; readonly note?: string };
  open?: boolean;
  onToggle?: () => void;
}

/**
 * A headline figure. Given `answer` the tile opens that answer **on this page** and offers the
 * page that explains it as a link inside the panel; given only `to` it stays the door it was
 * (F187); given neither it is an inert div rather than an empty tab stop.
 */
const StatCard: React.FC<StatCardProps> = ({
  label, value, sub, positive, highlight, tier, to, toHint, answer, open = false, onToggle,
}) => {
  const tone = positive === true ? 'gain' : positive === false ? 'loss' : undefined;

  const body = (
    <>
      <div className="stat-tile-label flex items-center gap-1">
        {label}
        {(to || answer) && (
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

  if (answer) {
    const panelId = `tile-answer-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;
    // The tile answers in place; the page that explains it in full stays a real link in the
    // corner, with the accessible name this row has always carried (F187), so nothing that was
    // reachable before is further away than it was — it is joined by a faster answer (F-35).
    return (
      <div style={{ display: 'flex', minWidth: 0, position: 'relative' }}>
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={panelId}
          className="stat-tile group min-h-[44px] cursor-pointer no-underline"
          data-tier={resolvedTier}
          aria-label={`${label}: ${value} — explain this figure here`}
          title={`${value} — explain this figure on this page`}
          style={{ flex: 1, textAlign: 'left' }}
        >
          {body}
        </button>
        {to ? (
          <Link
            to={to}
            className="figure-door-link"
            aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
            title={toHint ? `open ${toHint}` : undefined}
          >
            <ArrowUpRight size={12} strokeWidth={2.5} aria-hidden />
          </Link>
        ) : null}
      </div>
    );
  }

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
// The market-feed strip used to watch six hardcoded symbols while the platform
// trades seventeen, and the line under it counted "6 of 6" as if that were the
// market. The strip is the whole traded catalogue now, and the count beside it is
// how many of THOSE are quoted.

const TickerItem: React.FC<{ sym: string }> = ({ sym }) => {
  const tick = useStore((st) => st.prices[sym]);
  const flash = useFlashHighlight(tick?.mid);
  const up    = tick ? tick.change_pct >= 0 : null;
  const decimals =
    sym.includes('JPY') ? 3 :
    sym.includes('BTC') ? 0 :
    sym.includes('XAU') ? 2 :
    sym.includes('XAG') ? 3 : 5;

  // No tick: one line, one em-dash, no empty change row and no dead price scale.
  // Six three-line cells holding nothing made the first thing on the page an empty
  // box (measured on the running platform 2026-10-14, 1440×900, light theme). There
  // is nothing to open either, so this is not a link — no empty tab stop.
  if (!tick) {
    return (
      <div style={s.tickerItem} title={`${sym} — no quote received`}>
        <span style={s.tickerSymbol}>{sym}</span>
        <span style={{ ...s.tickerPrice, color: 'var(--text-faint)' }}>—</span>
      </div>
    );
  }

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
      <span style={s.tickerPrice}>{fmt(tick.mid, decimals)}</span>
      <span style={{ ...s.tickerChange, color: up === true ? 'var(--gain)' : up === false ? 'var(--loss)' : 'var(--text-muted)' }}>
        {fmtPct(tick.change_pct)}
      </span>
      <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', marginTop: 1 }}>
        {fmt(tick.bid, decimals)} / {fmt(tick.ask, decimals)}
      </span>
    </Link>
  );
};

const PriceTicker: React.FC = () => {
  // How much of the strip is real, counted rather than assumed: a symbol with no tick
  // renders an em-dash, and six of them in a row is what the page used to show with no
  // explanation anywhere. The line below says why.
  const prices = useStore((st) => st.prices);
  const tradeable = useTradeableSymbols();
  const WATCHED_SYMBOLS = tradeable.pairs;
  const quoted = WATCHED_SYMBOLS.filter((sym) => prices[sym]).length;

  return (
    <div style={{ marginBottom: 12 }}>
      {/* Outer div allows horizontal scroll on mobile without affecting the page */}
      <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch' }}>
        <div style={{ ...s.ticker, minWidth: 'max-content' }}>
          {WATCHED_SYMBOLS.map((sym) => <TickerItem key={sym} sym={sym} />)}
        </div>
      </div>
      <div
        data-testid="market-feed-status"
        style={{ display: 'flex', gap: 8, alignItems: 'baseline', marginTop: 5, fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}
      >
        <span style={{ color: quoted > 0 ? 'var(--ok)' : 'var(--degraded)', fontWeight: 700, letterSpacing: 0.4 }}>
          MARKET FEED
        </span>
        {quoted > 0 ? (
          <span>{quoted} of {WATCHED_SYMBOLS.length} symbols quoted from the live tick stream.</span>
        ) : (
          <span>
            offline — no tick has reached this deployment. The strip carries live quotes only;
            nothing is synthesised, and a paper fill uses the broker&rsquo;s last known price.
            Attach a market-data source to populate it.
          </span>
        )}
      </div>
    </div>
  );
};

// ─── Equity chart (lightweight-charts) ───────────────────────────────────────

// lightweight-charts v5 requires { time: UTCTimestamp | string, value: number }
interface ChartPoint { time: number; value: number }

/**
 * Seconds since the epoch for a sample's timestamp, or null if it is not a time.
 *
 * Two things matter here and both were wrong:
 *
 *  1. **A date is not a sample.** The old key was `pt.timestamp.slice(0, 10)` — the
 *     calendar date — and the dedupe below keeps one point per key. `GET
 *     /api/performance/equity-curve` samples the account intraday, so every sample of
 *     a day collapsed onto one date key and the panel was handed **a single point**:
 *     measured on the running platform 2026-10-14, two samples one second apart
 *     (`17:40:45.657645` and `17:40:46.657645`) both became `2026-10-14`. A series of
 *     one draws nothing in lightweight-charts, so the flagship panel was a blank
 *     340-pixel box with a TradingView watermark on it — at every resolution, on every
 *     deployment, for as long as the samples share a day. The key is now the second.
 *  2. **A naive timestamp is UTC.** The API sends `2026-10-14T17:40:45.657645` with no
 *     zone, and `Date.parse` reads a bare ISO string as *local* time. The rest of this
 *     codebase treats those strings as UTC (the loader indexes the CSVs in UTC), so a
 *     reader west of Greenwich would have seen the whole curve shifted by their offset.
 *     A trailing `Z` is added when the string carries no zone; one that does is left
 *     alone.
 *
 * Samples inside the same second still collapse — the resolution of the axis is a
 * second, and keeping the last is what the dedupe was for (duplicate keys make
 * lightweight-charts throw).
 */
function timeKey(ts: string): number | null {
  if (!ts) return null;
  const iso = ts.length <= 10
    ? `${ts}T00:00:00Z`
    : /([zZ]|[+-]\d{2}:?\d{2})$/.test(ts) ? ts : `${ts}Z`;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

export function toChartPoints(curve: EquityPoint[]): ChartPoint[] {
  const bySecond = new Map<number, number>();
  for (const pt of curve ?? []) {
    if (!pt || typeof pt.timestamp !== 'string' || !isFinite(pt.equity)) continue;
    const t = timeKey(pt.timestamp);
    if (t === null) continue;
    bySecond.set(t, pt.equity);   // last sample of a second wins
  }
  return [...bySecond.entries()]
    .sort((a, b) => a[0] - b[0])  // ascending, whatever order the API used
    .map(([time, value]) => ({ time, value }));
}

const EquityChart: React.FC<{ data: EquityPoint[] }> = ({ data }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Area'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      // `lightweight-charts` defaults this to `navigator.language` and builds `Intl` formatters
      // for every axis label. A browser whose language tag is not well-formed BCP-47
      // (the audit's own headless Chromium reports `en-US@posix`) makes that constructor
      // throw inside the library's animation frame: the paint pass aborts and the panel
      // stays an empty canvas with nothing logged on the page. See `lib/locale.ts`.
      localization: { locale: APP_LOCALE },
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
      series.setData(points as { time: UTCTimestamp; value: number }[]);
      // `fitContent()` ONLY. `scrollToRealTime()` was called here and it is the second
      // half of the blank-panel defect: it scrolls the x-axis so the right edge is
      // "now", and this series' last sample is the last time the account was revalued —
      // on the running platform, hours old. The chart then showed an empty window a few
      // hours to the right of its own data, which is what the 340-pixel white panel with
      // a TradingView watermark on it actually was. An equity curve is history: fit it.
      chart.timeScale().fitContent();
      if (points.length < 3) {
        // Fit leaves a tiny series floating in a wide panel (or off it), so pin the
        // window to the samples themselves.
        chart.timeScale().setVisibleLogicalRange({ from: -0.5, to: points.length - 0.5 });
      }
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
      seriesRef.current.setData(points as { time: UTCTimestamp; value: number }[]);
      chartRef.current?.timeScale().fitContent();
      if (points.length < 3) {
        chartRef.current?.timeScale().setVisibleLogicalRange({ from: -0.5, to: points.length - 0.5 });
      }
    }
  }, [data]);

  // What the chart was handed, readable from the DOM. The panel above it decides
  // whether to mount this at all, so during a dump of the page the two are checked
  // against each other rather than eyeballed: `data-points="0"` on a mounted chart is
  // the defect this instrument exists to catch.
  return (
    <div
      ref={containerRef}
      data-testid="equity-chart"
      data-points={toChartPoints(data).length}
      style={{ width: '100%', height: 240 }}
    />
  );
};

// ─── Positions table with real-time P&L flash highlights ─────────────────────

const PositionsTable: React.FC = () => {
  const positions = useStore(selectPositions);
  const navigate  = useNavigate();
  const flashColors = useFlashMap(
    positions.map((p) => ({ id: p.id, value: p.unrealized_pnl })),
  );

  /**
   * Sorting, in the page. The institutional benchmark carries it on every blotter and this
   * audit counted it in 6 of 82 components (7 %, F-40/B2.3); a position list you cannot
   * order by P&L is a list you read top to bottom and hope. Direction opens descending on
   * the two columns a trader reaches for, ascending on the label.
   */
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'pnl', dir: -1 });
  const rows = useMemo(() => sortPositions(positions, sort.key, sort.dir), [positions, sort]);
  const totals = measuredTotal(positions.map((p) => p.unrealized_pnl));

  const toggle = (key: SortKey) =>
    setSort((cur) =>
      cur.key === key ? { key, dir: cur.dir === 1 ? -1 : 1 } : { key, dir: key === 'symbol' ? 1 : -1 },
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
            {([
              { key: 'symbol' as SortKey,  label: 'Symbol',       align: 'left'  as const },
              { key: null,                 label: 'Side',         align: 'left'  as const },
              { key: 'size' as SortKey,    label: 'Size',         align: 'right' as const },
              { key: 'entry' as SortKey,   label: 'Entry',        align: 'right' as const },
              { key: 'mark' as SortKey,    label: 'Current',      align: 'right' as const },
              { key: 'pnl' as SortKey,     label: 'Unreal. P&L',  align: 'right' as const },
              { key: 'opened' as SortKey,  label: 'Opened',       align: 'left'  as const },
              { key: null,                 label: '',             align: 'left'  as const },
            ]).map((col, i) => {
              const active = col.key !== null && sort.key === col.key;
              return (
                <th
                  key={col.label || `col-${i}`}
                  style={{ ...s.th, textAlign: col.align }}
                  aria-sort={active ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}
                >
                  {col.key === null ? (
                    col.label || <span className="sr-only">Actions</span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => toggle(col.key as SortKey)}
                      title={`Sort by ${col.label}${active ? (sort.dir === 1 ? ' — descending next' : ' — ascending next') : ''}`}
                      style={{
                        background: 'transparent', border: 'none', cursor: 'pointer',
                        color: active ? 'var(--text)' : 'inherit', font: 'inherit',
                        letterSpacing: 'inherit', padding: 0, textTransform: 'inherit',
                      }}
                    >
                      {col.label}
                      <span aria-hidden style={{ marginLeft: 3, opacity: active ? 1 : 0.35 }}>
                        {active ? (sort.dir === 1 ? '▲' : '▼') : '↕'}
                      </span>
                    </button>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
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
                <Link
                  to={`/positions/${encodeURIComponent(p.id)}`}
                  aria-label={`Inspect position ${p.symbol}`}
                  className="inline-flex items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-body)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
                  onClick={(e) => e.stopPropagation()}
                >
                  Inspect
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr style={{ borderTop: '1px solid var(--border-strong)' }}>
            <td style={{ ...s.td, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }} colSpan={5}>
              {/* A total built from some of the rows states how many it covers; one built
                  from none of them is an em dash, not 0.00. */}
              {totals.sum === null
                ? `${positions.length} position${positions.length === 1 ? '' : 's'} · unrealised P&L unmeasured`
                : totals.complete
                  ? `${positions.length} position${positions.length === 1 ? '' : 's'} · every row measured`
                  : `${totals.measured} of ${totals.total} positions measured`}
            </td>
            <td
              style={{
                ...s.td,
                color: totals.sum === null ? 'var(--text-dim)' : totals.sum >= 0 ? 'var(--gain)' : 'var(--loss)',
                fontVariantNumeric: 'tabular-nums',
                fontWeight: 700,
                textAlign: 'right',
              }}
            >
              {totals.sum === null ? '—' : fmtUSD(totals.sum)}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
};

// ─── Signals panel ────────────────────────────────────────────────────────────

const SignalsPanel: React.FC = () => {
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
                background: sig.direction === 'long' ? 'color-mix(in srgb, var(--gain) 14%, var(--surface))' : 'color-mix(in srgb, var(--loss) 11%, var(--surface))',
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
          <div style={{ background: 'var(--raised)', borderRadius: 4, height: 4, marginTop: 8 }}>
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

const MlAccuracyCard: React.FC = () => {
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
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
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
        {data.note || 'No model metrics available yet.'}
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
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 12 }}>
        <div>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' }}>{data.model_id ?? 'Model'}</div>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>
            {safeTotalSigs.toLocaleString()} signals · evaluated {evaluatedLabel}
          </div>
        </div>
        <div style={{
          fontSize: 'var(--fs-label)', fontWeight: 700, padding: '3px 10px', borderRadius: 6,
          background: safeAccuracy >= 0.60 ? 'color-mix(in srgb, var(--gain) 12%, var(--surface))' : 'color-mix(in srgb, var(--warn) 12%, var(--surface))',
          color: safeAccuracy >= 0.60 ? 'var(--gain)' : 'var(--warn)',
          border: `1px solid ${safeAccuracy >= 0.60 ? 'rgb(var(--gain-rgb) / 0.27)' : 'rgb(var(--warn-rgb) / 0.27)'}`,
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
      {data.note && (
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 10, fontStyle: 'italic' }}>{data.note}</div>
      )}
      <div style={{ background: 'var(--sunken)', borderRadius: 4, height: 6, marginTop: 12 }}>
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
}

const MarketRegimePanel: React.FC = () => {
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
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
        {err || loaded ? 'Regime data unavailable.' : <><Spinner size="sm" /> Loading…</>}
      </div>
    );
  }

  const regimeColor =
    regime.regime === 'trending_up'   ? tokenColor('--gain') :
    regime.regime === 'trending_down' ? tokenColor('--loss') :
    regime.regime === 'ranging'       ? tokenColor('--warn') : tokenColor('--text-dim');

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 16 }}>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>Regime</div>
        <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: regimeColor }}>
          {regime.regime.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
        </div>
        {regime.description && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>{regime.description}</div>}
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>Confidence</div>
        <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' }}>{regime.confidence != null ? `${(regime.confidence * 100).toFixed(1)}%` : '—'}</div>
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>Volatility</div>
        <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: regime.volatility === 'high' ? 'var(--loss)' : regime.volatility === 'medium' ? 'var(--warn)' : 'var(--gain)' }}>
          {regime.volatility ? regime.volatility.charAt(0).toUpperCase() + regime.volatility.slice(1) : '—'}
        </div>
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>Trend</div>
        <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: regime.trend === 'up' ? 'var(--gain)' : regime.trend === 'down' ? 'var(--loss)' : 'var(--text-dim)' }}>
          {regime.trend === 'up' ? '↑ Bullish' : regime.trend === 'down' ? '↓ Bearish' : '→ Neutral'}
        </div>
      </div>
    </div>
  );
};

// ─── Risk snapshot panel ──────────────────────────────────────────────────────

const RiskSnapshotPanel: React.FC = () => {
  const risk = useStore(selectRiskSnapshot);
  const micro = useStore(selectMicrostructure);
  const sentiment = useStore(selectSentiment);

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 12 }}>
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
          background: warn ? 'rgb(var(--loss-rgb) / 0.08)' : 'var(--sunken)',
          border: `1px solid ${warn ? 'var(--loss)' : 'var(--raised)'}`,
          borderRadius: 8, padding: '10px 14px',
        }}>
          <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>{label}</div>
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

const QuickNav: React.FC = () => (
  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
    {QUICK_LINKS.map(({ icon, label, path }) => (
      <Link
        key={path}
        to={path}
        className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                   focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]"
        style={{
          background: 'var(--sunken)', border: '1px solid var(--border-strong)', borderRadius: 8,
          minHeight: 44, padding: '0 14px', color: 'var(--text-dim)',
          fontSize: 'var(--fs-body)', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6,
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

const WsBadge: React.FC = () => {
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
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
      <span style={{
        width: 8, height: 8, borderRadius: '50%',
        background: dot,
        display: 'inline-block',
        boxShadow: feedLive ? `0 0 6px ${colors.connected}` : 'none',
      }} />
      {stalled
        ? 'Stalled'
        : status === 'connected' ? 'Live' : status.charAt(0).toUpperCase() + status.slice(1)}
      {/* The badge says whether the socket is open; this says whether anything
          came through it. A page that only shows figures cannot tell a reader
          (or the page audit) that one of its reads never answered. */}
      <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>
        {stalled
          ? '· no tick yet'
          : status === 'connected' && feedLive
            ? '· feed answered'
            : status === 'error'
              ? '· the feed failed'
              : '· not read yet'}
      </span>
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

  /**
   * The stat row's in-place answers, in one place so the panel and the tile cannot disagree
   * about what was measured. Each door is the page the tile used to send the reader to: the
   * link still exists, it is simply offered after the answer instead of instead of one.
   */
  const [openTile, setOpenTile] = useState<string | null>(null);
  const toggleTile = (label: string) => setOpenTile((current) => (current === label ? null : label));
  const tileAnswers = useMemo<Record<string, { rows: AnswerRow[]; door: { href: string; answers: string } }>>(
    () => ({
      Balance: { rows: accountAnswerRows(acc), door: { href: '/wallet', answers: 'Wallet' } },
      'Total P&L': { rows: pnlAnswerRows(acc), door: { href: '/pnl', answers: 'the P&L breakdown' } },
      'Win Rate': { rows: winRateAnswerRows(acc), door: { href: '/journal', answers: 'the trades behind it' } },
      Sharpe: { rows: ratioAnswerRows(acc), door: { href: '/performance', answers: 'risk-adjusted performance' } },
      'Account DD': { rows: drawdownAnswerRows(acc), door: { href: '/performance', answers: 'the drawdown curve' } },
    }),
    [acc],
  );

  // The window the reader set on the curve. `ALL` is the default because a fresh
  // deployment usually holds a handful of samples, and hiding them behind a default of
  // "today" would empty the panel on a page that just learned to say why it is empty.
  const [range, setRange] = useState<DashRange>('ALL');
  const rangeLabel = DASH_RANGES.find((r) => r.key === range)?.label ?? 'range';
  // The samples inside the window the reader chose, then the points the CHART can
  // actually place on its axis. A sample with no usable time is not a point on the
  // curve, and the panel says what it has rather than mounting an empty canvas — the
  // defect this replaced.
  const shownCurve = React.useMemo(() => {
    const days = DASH_RANGES.find((r) => r.key === range)?.days ?? null;
    if (days === null) return equityHistory;
    const cutoff = Date.now() - days * 86_400_000;
    return equityHistory.filter((pt) => {
      const t = timeKey(pt.timestamp);
      return t !== null && t * 1000 >= cutoff;
    });
  }, [equityHistory, range]);
  const chartPoints = React.useMemo(() => toChartPoints(shownCurve), [shownCurve]);

  return (
    <PageShell reads={false}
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
              textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 6,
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

      {/* The desk as records, before the summary strip: figures, the limits that guard them, and
          the gate runs behind them — one surface that opens in place instead of linking away. */}
      <section aria-label="Desk — account, limits and decisions" className="mb-block rounded-md2 border border-edge bg-surface">
        <header className="flex flex-wrap items-baseline justify-between gap-s1 border-b border-hairline px-card py-row">
          <h2 className="text-title font-bold text-strong">The desk — account, limits, decisions</h2>
          <span className="text-label text-dim">usage against each cap · a record ends in the payload</span>
        </header>
        <div className="p-card">
          <DeskWorkspace height={480} />
        </div>
      </section>

      {/* The five figures this account lives by, pinned above everything else, with the
          window control that decides what "over the period" means. The research set this
          audit measured against opens the institutional dashboards this way — AUM, daily
          P&L, VaR, open-order count on a strip that survives the scroll — and the depth
          instrument recorded this page as 2/4 with 0 buttons, 0 inputs, 0 forms (F-41).
          The window is the page's own `range`, so the strip and the curve cannot disagree
          about which period is being shown. */}
      <CommandStrip
        ranges={DASH_RANGES}
        activeRange={range}
        onRange={(k) => setRange(k as DashRange)}
        windowed={shownCurve}
        heldCount={equityHistory.length}
        positions={positions}
      />

      <PriceTicker />

      {!acc ? (
        <PanelSkeleton rows={3} />
      ) : (
        <div className="stat-row-scope">
          {/* One row of tiles, not two rows of the same figures. Equity, daily P&L, open
              positions and unrealised used to appear here AND on the strip above, at
              different sizes, so the reader had to work out which was authoritative. The
              strip owns the live book; this row owns what the account has *done* —
              money at rest (balance, total P&L) and the trade statistics behind it (win
              rate, Sharpe, drawdown). Every figure removed from this row is still on the
              page, once, in the strip. */}
          <div className="stat-row">
            <StatCard
              label="Balance" to="/wallet" toHint="Wallet"
              value={orDash(acc.balance, v => '$' + fmt(v))} tier={2}
              answer={tileAnswers.Balance}
              open={openTile === 'Balance'} onToggle={() => toggleTile('Balance')}
            />
            <StatCard
              label="Total P&L" to="/pnl" toHint="the P&L breakdown"
              value={orDash(acc.total_pnl, fmtUSD)} tier={2}
              positive={has(acc.total_pnl) ? acc.total_pnl >= 0 : undefined}
              answer={tileAnswers['Total P&L']}
              open={openTile === 'Total P&L'} onToggle={() => toggleTile('Total P&L')}
            />
            <StatCard
              label="Win Rate" to="/journal" toHint="the trades behind it"
              value={orDash(acc.win_rate, v => v.toFixed(1) + '%')} tier={3}
              positive={has(acc.win_rate) ? acc.win_rate >= WIN_RATE_GOOD_PCT : undefined}
              answer={tileAnswers['Win Rate']}
              open={openTile === 'Win Rate'} onToggle={() => toggleTile('Win Rate')}
            />
            <StatCard
              label="Sharpe" to="/performance" toHint="risk-adjusted performance"
              value={orDash(acc.sharpe_ratio, v => v.toFixed(2))} tier={3}
              positive={has(acc.sharpe_ratio) ? acc.sharpe_ratio >= SHARPE_GOOD : undefined}
              answer={tileAnswers.Sharpe}
              open={openTile === 'Sharpe'} onToggle={() => toggleTile('Sharpe')}
            />
            <StatCard
              label="Account DD" to="/performance" toHint="the drawdown curve"
              value={orDash(acc.max_drawdown, v => v.toFixed(2) + '%')} tier={3}
              positive={has(acc.max_drawdown) ? acc.max_drawdown < DRAWDOWN_WARN_PCT : undefined}
              answer={tileAnswers['Account DD']}
              open={openTile === 'Account DD'} onToggle={() => toggleTile('Account DD')}
            />
          </div>

          {/* The answer, under the row that asked for it. */}
          {openTile && tileAnswers[openTile] ? (
            <div style={{ ...s.card, marginTop: 8, padding: '10px 14px' }}>
              <FigureAnswerPanel
                id={`tile-answer-${openTile.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                title={openTile}
                rows={tileAnswers[openTile].rows}
                door={tileAnswers[openTile].door}
              />
            </div>
          ) : null}
        </div>
      )}

      <div style={s.card}>
        <div style={s.cardHeader}>
          <h2 style={s.cardTitle}>Live Equity Curve</h2>
          <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
            {has(acc?.total_pnl) && (
              <span style={{ fontSize: 'var(--fs-body)', color: acc.total_pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
                {fmtUSD(acc.total_pnl)}
              </span>
            )}
            {/* The window control lives in the command strip above, because it scopes the
                strip's figures AND this curve — two identical groups would have been one
                piece of state wearing two faces. Stated here as the window's name, so the
                panel says which slice of the series it is drawing. */}
            <span
              data-testid="curve-window"
              style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}
              title={`The curve is drawn from the samples inside ${DASH_RANGES.find((r) => r.key === range)?.label ?? 'the selected window'}; set the window on the strip above.`}
            >
              {DASH_RANGES.find((r) => r.key === range)?.label ?? 'window'}
            </span>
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
        {chartPoints.length < 2 ? (
          // A chart needs two points. The panel used to render the full-height chart for
          // ONE sample: lightweight-charts has nothing to draw, so the reader got a
          // 340-pixel empty white panel — the largest element on the landing page and it
          // said nothing. Below two points, state the sample instead of drawing it.
          <div data-testid="equity-not-yet" style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
            {chartPoints.length === 1 && chartPoints[0] ? (
              <>
                <span style={{ color: 'var(--text-strong)', fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                  {fmtUSD(chartPoints[0].value)}
                </span>
                <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)' }}>
                  one snapshot, taken {fmtDateTime(new Date(chartPoints[0].time * 1000).toISOString())}
                </span>
              </>
            ) : (
              <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)' }}>
                {equityHistory.length === 0
                  ? 'No equity snapshot has been taken yet. Equity is sampled from the account as it is revalued.'
                  : `No snapshot inside the last ${rangeLabel.toLowerCase()}. The curve is drawn from account samples.`}
              </span>
            )}
            <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>
              The curve starts drawing at the second sample.
            </span>
            <Link to="/trade" className="inline-flex min-h-[24px] items-center gap-1 text-[12px] text-accent no-underline">
              <Zap size={12} strokeWidth={2} aria-hidden /> Open the ticket
            </Link>
          </div>
        ) : (
          <EquityChart data={shownCurve} />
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
          <div style={{ ...s.cardHeader, marginBottom: 10 }}>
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
          <div style={{ ...s.cardHeader, marginBottom: 10 }}>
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
          <div style={{ ...s.cardHeader, marginBottom: 12 }}>
            <h2 style={s.cardTitle}>Market Regime — XAU/USD</h2>
            <Link to="/ai-chart" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              AI Chart <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <MarketRegimePanel />
        </div>
        <div style={s.card}>
          <div style={{ ...s.cardHeader, marginBottom: 12 }}>
            <h2 style={s.cardTitle}>Risk Snapshot</h2>
            <Link to="/risk-calculator" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              Calculator <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
          </div>
          <RiskSnapshotPanel />
        </div>
      </div>

      <div style={s.card}>
        <div style={{ ...s.cardHeader, marginBottom: 12 }}>
          <h2 style={s.cardTitle}>ML Model Accuracy</h2>
          <Link to="/performance" className="inline-flex min-h-[44px] items-center gap-1 text-[12px] text-accent no-underline cursor-pointer transition-colors duration-150 hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
              Performance <ArrowRight size={12} strokeWidth={2} aria-hidden />
            </Link>
        </div>
        <MlAccuracyCard />
      </div>

      <div style={s.card}>
        <h2 style={{ ...s.cardTitle, marginBottom: 12 }}>Quick Navigation</h2>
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
  header:     { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16 },
  heading:    { fontSize: 22, fontWeight: 700, color: 'var(--text-strong)', margin: 0 },
  subheading: { fontSize: 13, color: 'var(--text-muted)', margin: '2px 0 0' },

  // Ticker: no overflow here — wrapper div handles scroll
  ticker:       { display: 'flex', gap: 0, background: 'var(--sunken)', borderRadius: 10, border: '1px solid var(--border)' },
  tickerItem:   { display: 'flex', flexDirection: 'column', alignItems: 'center', minWidth: 110, padding: '10px 14px', borderRight: '1px solid var(--border)' },
  tickerSymbol: { fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', fontWeight: 700, letterSpacing: 0.8, textTransform: 'uppercase' },
  tickerPrice:  { fontSize: 16, fontWeight: 700, color: 'var(--text-strong)', margin: '3px 0' },
  tickerChange: { fontSize: 'var(--fs-body)', fontWeight: 600 },

  // Stats row: see `.stat-row` in index.css. It is a class, not a style here,
  // because the column count has to follow the width of the row's own
  // container, and an inline style cannot carry a container query.
  statCard:          { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '10px 12px' },
  statCardHighlight: { border: '1px solid var(--link)', boxShadow: '0 0 12px rgb(var(--link-rgb) / 0.15)' },
  statLabel:         { fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 },
  statValue:         { fontSize: 18, fontWeight: 700, color: 'var(--text-strong)' },
  statSub:           { fontSize: 'var(--fs-label)', color: 'var(--text-dim)', marginTop: 2 },

  card:       { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 14px', marginBottom: 12 },
  cardHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 },
  // Rendered as <h2>. Every section title used to be a <span>, so the page
  // offered one landmark — the <h1> from PageHeader — and no way for a screen
  // reader to move between its seven regions (F173). `margin: 0` and the
  // explicit size neutralise the h2 defaults, so this is a semantic change with
  // no visual one.
  cardTitle:  { fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, margin: 0 },

  // twoCol: single column on mobile, 2 cols on sm+ — achieved via className
  twoCol: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 340px), 1fr))', gap: 12, marginBottom: 12 },

  table: { width: '100%', borderCollapse: 'collapse' },
  // 4px of vertical padding on a 12.5px row puts the blotter at ~28px, the dense end of the
  // three-mode scale this audit recorded from the institutional design system (HD 28px/12px,
  // MD 40/14, LD 52/16). A blotter is read in columns; the tighter the row, the more of the
  // book is on one screen, and the rules do the separating that whitespace was doing badly.
  th:    { textAlign: 'left', fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, padding: '4px 8px', borderBottom: '1px solid var(--border-strong)', whiteSpace: 'nowrap' },
  tr:    { borderBottom: '1px solid var(--border)' },
  td:    { padding: '4px 8px', fontSize: 12.5, color: 'var(--text)', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' },
  empty: { color: 'var(--text-muted)', fontSize: 13, margin: '8px 0' },

  // signalGrid: single col on mobile, 2 cols on sm+
  signalGrid:   { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 260px), 1fr))', gap: 10 },
  signalCard:   { background: 'var(--sunken)', border: '1px solid var(--border)', borderRadius: 8, padding: '12px 14px' },
  signalHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  signalSymbol: { fontSize: 14, fontWeight: 700, color: 'var(--text)' },
  signalBadge:  { fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 8px', borderRadius: 4, letterSpacing: 0.5 },
  signalRow:    { display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 },
  signalKey:    { fontSize: 'var(--fs-label)', color: 'var(--text-muted)', minWidth: 72 },
  signalVal:    { fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' },

  mlGrid:    { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(160px, 100%), 1fr))', gap: 10 },
  mlCard:    { background: 'var(--sunken)', border: '1px solid var(--border)', borderRadius: 8, padding: '12px 14px' },
  mlName:    { fontSize: 13, fontWeight: 600, color: 'var(--text)', marginBottom: 10 },
  mlMetrics: { display: 'flex', gap: 16 },
  mlMetric:  { display: 'flex', flexDirection: 'column', gap: 2 },
  mlKey:     { fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5 },
  mlVal:     { fontSize: 16, fontWeight: 700, color: 'var(--text-strong)' },
};

export default Dashboard;
