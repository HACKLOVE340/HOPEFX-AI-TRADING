/**
 * Performance page — personal equity curve, trade breakdown and account stats.
 *
 * Wires to:
 *   GET /api/performance/account        — account summary (auth)
 *   GET /api/performance/account/equity-curve — EquityPoint[] (auth)
 *   GET /api/trading/trades            — trade history (auth)
 *   GET /api/performance/account/weekly — weekly account stats (auth)
 */

import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import React, { useState, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { performanceApi, tradingApi } from '../hooks/useApi';
import { useStore } from '../store';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { EmptyState, CrossLinkBar } from '../components';
import { ArrowDownToLine, Banknote, BarChart3, BookOpen, Bot, Brain, Briefcase, CalendarDays, ChevronRight, LineChart, ListOrdered, NotebookPen, RefreshCw, Shield, Timer, TrendingUp, Trophy, Zap } from 'lucide-react';
import { fmtPrice, fmtPnl, fmtDateTime, computeDrawdown, extractApiError, positionSide } from '../lib/utils';

// ── Types ─────────────────────────────────────────────────────────────────────

interface PublicPerformance {
  // Nullable in practice: the endpoint omits stats until there are enough
  // trades to compute them, which is what the "Need 50+ trades" copy below
  // refers to. Typing them as required is what let F1-03 through tsc.
  total_trades:    number | null;
  win_rate:        number | null;
  avg_return_pct:  number | null;
  sharpe:          number | null;
  max_drawdown_pct: number | null;
  start_date:      string | null;
  note:            string;
}

// Authenticated account curve: timestamps are ISO strings, equity is currency.
interface EquityPoint {
  timestamp: string;
  equity: number;
  drawdown: number;
  balance?: number;
}

interface Trade {
  trade_id:    string;
  symbol:      string;
  side:        string;
  quantity:    number;
  entry_price: number;
  exit_price:  number | null;
  realized_pnl: number;
  commission:  number;
  status:      string;
  strategy:    string;
  entry_time:  string;
  exit_time:   string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function nullableCurrency(value: unknown): string {
  const n = finiteNumber(value);
  return n === null ? '— (unavailable)' : `$${n.toFixed(2)}`;
}

function nullablePercent(value: unknown, digits: number): string {
  const n = finiteNumber(value);
  return n === null ? '— (unavailable)' : `${n.toFixed(digits)}%`;
}

// ── SVG equity curve ──────────────────────────────────────────────────────────

function EquityCurveChart({ points }: { points: { t: number; v: number }[] }) {
  if (points.length < 2) return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: 160, color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>
      Not enough data to render curve
    </div>
  );

  const W = 800; const H = 200;
  const values = points.map((p) => p.v);
  const times  = points.map((p) => p.t);
  const minV = Math.min(...values); const maxV = Math.max(...values);
  const minT = Math.min(...times);  const maxT = Math.max(...times);
  const rangeV = maxV - minV || 1;  const rangeT = maxT - minT || 1;

  const coords = points.map((p) => ({
    x: ((p.t - minT) / rangeT) * W,
    y: H - ((p.v - minV) / rangeV) * H,
  }));

  const lastPoint = points[points.length - 1];
  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const fillPath = `${linePath} L${W},${H} L0,${H} Z`;
  // `points` is guaranteed non-empty by the early return above, but
  // noUncheckedIndexedAccess (audit #38) cannot see that. Bind once rather than
  // asserting, so an empty array degrades to a flat curve instead of throwing.
  const firstV = values[0] ?? 0;
  const lastV  = values[values.length - 1] ?? firstV;
  const up = lastV >= firstV;
  const color = up ? 'var(--gain)' : 'var(--loss)';

  const dd = computeDrawdown(values);
  const ddCoords = dd.map((d, i) => ({ x: coords[i]?.x ?? 0, y: H - Math.abs(d) * H * 0.4 }));
  const ddPath = ddCoords.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');

  return (
    <div style={{ position: 'relative', width: '100%' }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 200 }} preserveAspectRatio="none">
        <defs>
          <linearGradient id="eq-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.25" />
            <stop offset="100%" stopColor={color} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <line key={f} x1={0} y1={H - f * H} x2={W} y2={H - f * H} stroke='var(--border)' strokeWidth={1} />
        ))}
        <path d={fillPath} fill="url(#eq-fill)" />
        <path d={linePath} fill="none" stroke={color} strokeWidth={2} />
        <path d={ddPath} fill="none" stroke='var(--loss)' strokeWidth={1} strokeDasharray="3 3" opacity={0.4} />
      </svg>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4, padding: '0 4px' }}>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          {points[0] ? new Date(points[0].t * 1000).toLocaleDateString() : ''}
        </span>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', fontStyle: 'italic' }}>— — drawdown</span>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          {lastPoint ? new Date(lastPoint.t * 1000).toLocaleDateString() : ''}
        </span>
      </div>
    </div>
  );
}

// ── Stat card ─────────────────────────────────────────────────────────────────

/**
 * A performance figure. Given `to`, the whole card drills into the page that
 * explains it — the trades behind a win rate, the curve behind a drawdown.
 * Without `to` it stays inert rather than becoming an empty tab stop. F187.
 */
function StatCard({
  label, value, sub, color, to, toHint,
}: {
  label: string; value: string; sub?: string; color?: string;
  to?: string; toHint?: string;
}) {
  const body = (
    <>
      <div style={s.statLabel} className="flex items-center gap-1">
        {label}
        {to && (
          <ChevronRight
            size={11} strokeWidth={2.5} aria-hidden
            className="ml-auto text-slate-700 transition-colors duration-150
                       group-hover:text-slate-300 group-focus-visible:text-slate-300"
          />
        )}
      </div>
      <div style={{ ...s.statValue, color: color ?? 'var(--text-strong)' }}>{value}</div>
      {sub && <div style={s.statSub}>{sub}</div>}
    </>
  );

  if (!to) return <div style={s.statCard}>{body}</div>;

  return (
    <Link
      to={to}
      style={s.statCard}
      aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
      title={`${value}${toHint ? ` — open ${toHint}` : ''}`}
      className="group block min-h-[44px] cursor-pointer no-underline transition-colors duration-150
                 hover:bg-[var(--surface-hover)] focus-visible:outline-none focus-visible:ring-2
                 focus-visible:ring-sky-500 focus-visible:ring-offset-2
                 focus-visible:ring-offset-[var(--bg)]"
    >
      {body}
    </Link>
  );
}

// ── Trade row ─────────────────────────────────────────────────────────────────

function TradeRow({ trade }: { trade: Trade }) {
  const won = trade.realized_pnl > 0;
  const isLong = positionSide(trade) === 'long';  // F5-02
  return (
    <tr style={{ borderBottom: '1px solid var(--border)' }}>
      <td style={s.td}><strong style={{ color: 'var(--text-strong)' }}>{trade.symbol}</strong></td>
      <td style={s.td}>
        <span style={{ color: isLong ? 'var(--bull)' : 'var(--bear)', fontWeight: 700, fontSize: 'var(--fs-label)'}}>
          {isLong ? '▲' : '▼'} {trade.side.toUpperCase()}
        </span>
      </td>
      <td style={{ ...s.td, fontFamily: 'monospace' }}>{trade.quantity}</td>
      <td style={{ ...s.td, fontFamily: 'monospace' }}>{fmtPrice(trade.entry_price)}</td>
      <td style={{ ...s.td, fontFamily: 'monospace' }}>{trade.exit_price ? fmtPrice(trade.exit_price) : '—'}</td>
      <td style={s.td}>
        <span style={{ color: won ? 'var(--bull)' : 'var(--bear)', fontWeight: 600, fontFamily: 'monospace' }}>
          {fmtPnl(trade.realized_pnl)}
        </span>
      </td>
      <td style={{ ...s.td, color: 'var(--text-muted)' }}>{trade.strategy || '—'}</td>
      <td style={{ ...s.td, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>{fmtDateTime(trade.entry_time)}</td>
    </tr>
  );
}

// ── Trade breakdown ───────────────────────────────────────────────────────────

function TradeBreakdown({ trades }: { trades: Trade[] }) {
  const closed = trades.filter((t) => t.status === 'closed' || t.exit_price != null);
  if (closed.length === 0) return null;

  const wins   = closed.filter((t) => t.realized_pnl > 0);
  const losses = closed.filter((t) => t.realized_pnl <= 0);
  const totalPnl = closed.reduce((sum, t) => sum + t.realized_pnl, 0);
  const avgWin  = wins.length   ? wins.reduce((s, t) => s + t.realized_pnl, 0) / wins.length   : 0;
  const avgLoss = losses.length ? losses.reduce((s, t) => s + t.realized_pnl, 0) / losses.length : 0;
  const profitFactor = avgLoss !== 0 ? Math.abs(avgWin / avgLoss) : null;

  const bySymbol: Record<string, { count: number; pnl: number }> = {};
  for (const t of closed) {
    // Bind the row rather than re-indexing three times: the compiler cannot
    // carry the "just inserted it" knowledge across statements, and this reads
    // better anyway.
    const row = bySymbol[t.symbol] ?? { count: 0, pnl: 0 };
    row.count++;
    row.pnl += t.realized_pnl;
    bySymbol[t.symbol] = row;
  }
  const symbolRows = Object.entries(bySymbol).sort((a, b) => b[1].pnl - a[1].pnl);
  const maxAbsPnl = Math.max(...symbolRows.map(([, d]) => Math.abs(d.pnl ?? 0)), 1);

  const rows = [
    { label: 'Closed trades',  value: closed.length.toString(),                                    color: 'var(--text)' },
    { label: 'Wins',           value: wins.length.toString(),                                       color: 'var(--gain)' },
    { label: 'Losses',         value: losses.length.toString(),                                     color: 'var(--loss)' },
    { label: 'Total P&L',      value: fmtPnl(totalPnl),                                            color: totalPnl >= 0 ? 'var(--gain)' : 'var(--loss)' },
    { label: 'Avg win',        value: fmtPnl(avgWin),                                              color: 'var(--gain)' },
    { label: 'Avg loss',       value: fmtPnl(avgLoss),                                             color: 'var(--loss)' },
    { label: 'Profit factor',  value: profitFactor ? profitFactor.toFixed(2) : '—',               color: profitFactor && profitFactor >= 1.5 ? 'var(--gain)' : 'var(--warn)' },
  ];

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 260px), 1fr))', gap: 14, marginTop: 16 }}>
      <div style={s.card}>
        <h3 style={s.cardTitle}>Trade Breakdown</h3>
        {rows.map(({ label, value, color }) => (
          <div key={label} style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{label}</span>
            <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color, fontFamily: 'monospace' }}>{value}</span>
          </div>
        ))}
      </div>
      <div style={s.card}>
        <h3 style={s.cardTitle}>By Symbol</h3>
        {symbolRows.map(([sym, { count, pnl }]) => (
          <div key={sym} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
            <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)', width: 72 }}>{sym}</span>
            <div style={{ flex: 1, height: 6, background: 'var(--surface)', borderRadius: 3, overflow: 'hidden' }}>
              <div style={{ height: '100%', borderRadius: 3, background: pnl >= 0 ? 'var(--bull)' : 'var(--bear)', width: `${Math.min(100, Math.abs(pnl) / maxAbsPnl * 100)}%` }} />
            </div>
            <span style={{ fontSize: 'var(--fs-label)', fontFamily: 'monospace', color: pnl >= 0 ? 'var(--bull)' : 'var(--bear)', width: 72, textAlign: 'right' }}>{fmtPnl(pnl)}</span>
            <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', width: 24, textAlign: 'right' }}>{count}x</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

type Tab = 'overview' | 'trades' | 'weekly';
type Period = 'weekly' | 'monthly' | 'yearly' | 'all';

// Benchmark returns (annualised %) for comparison
const BENCHMARKS: Record<string, number> = {
  'S&P 500': 10.5,
  'Gold':     8.2,
  'BTC':     42.0,
};

/** One query, as the board reads it — the four TanStack results the page already owns. */
export interface BoardQuery<T> {
  data: T | undefined;
  isLoading: boolean;
  isError: boolean;
}

function boardState<T>(q: BoardQuery<T>): AutoBoardConfig['sources'][number]['state'] {
  if (q.data !== undefined) return 'ready';
  if (q.isLoading) return 'loading';
  if (q.isError) return 'error';
  // A read this tab has not made yet: no answer, and the board says so instead of inventing one.
  return 'loading';
}

/** The performance board. A read the page defers to another tab carries a note explaining the gap. */
export function performanceBoardConfig({ summary, equity, trades, weekly }: {
  summary: BoardQuery<unknown>;
  equity: BoardQuery<unknown>;
  trades: BoardQuery<unknown>;
  weekly: BoardQuery<unknown>;
}): AutoBoardConfig {
  return {
    id: 'performance',
    title: 'Performance board',
    sources: [
      {
        id: 'summary',
        label: 'Summary',
        endpoint: '/api/performance/summary',
        state: boardState(summary),
        error: summary.isError ? 'the summary read did not answer' : null,
        payload: summary.data,
      },
      {
        id: 'equity',
        label: 'Equity curve',
        endpoint: '/api/performance/equity-curve',
        state: boardState(equity),
        error: equity.isError ? 'the equity-curve read did not answer' : null,
        payload: equity.data,
      },
      {
        id: 'trades',
        label: 'Trades',
        endpoint: '/api/trading/trades',
        params: { limit: 200 },
        state: boardState(trades),
        error: trades.isError ? 'the trade list did not answer' : null,
        payload: trades.data,
        note: trades.data !== undefined || trades.isError ? null : 'read when the overview or trades tab opens',
      },
      {
        id: 'weekly',
        label: 'This week',
        endpoint: '/api/performance/account/weekly',
        state: boardState(weekly),
        error: weekly.isError ? 'the weekly read did not answer' : null,
        payload: weekly.data,
        note: weekly.data !== undefined || weekly.isError ? null : 'read when the weekly tab opens',
      },
    ],
  };
}

const Performance: React.FC = () => {
  const userId = useStore((state) => state.user?.id);
  const [tab, setTab]       = useState<Tab>('overview');
  const [period, setPeriod] = useState<Period>('all');
  const [tradeSymbol, setTradeSymbol] = useState('');

  const publicQ = useQuery<PublicPerformance>({
    queryKey: ['performance', 'public', userId],
    queryFn:  async () => { const r = await performanceApi.summary(); return r.data; },
    refetchInterval: 10_000,
    staleTime:       5_000,
  });

  const equityQ = useQuery<EquityPoint[]>({
    queryKey: ['performance', 'equity-curve', userId],
    queryFn:  async () => {
      const r = await performanceApi.equityCurve();
      const raw = Array.isArray(r.data) ? r.data : [];
      return raw.filter(
        (p): p is EquityPoint =>
          p != null && typeof p.timestamp === 'string' &&
          Number.isFinite(p.equity) && Number.isFinite(p.drawdown),
      );
    },
    refetchInterval: 10_000,
    staleTime:       5_000,
  });

  const tradesQ = useQuery<{ trades: Trade[]; count: number }>({
    queryKey: ['performance', 'trades', userId],
    queryFn:  async () => {
      const r = await tradingApi.trades(200);
      const raw = r.data as Trade[] | { trades: Trade[]; count: number };
      return Array.isArray(raw) ? { trades: raw, count: raw.length } : raw;
    },
    refetchInterval: 60_000,
    staleTime:       30_000,
    enabled: tab === 'trades' || tab === 'overview',
  });

  const weeklyQ = useQuery({
    queryKey: ['performance', 'weekly', userId],
    queryFn:  async () => { const r = await performanceApi.weekly(); return r.data; },
    staleTime: 10 * 60_000,
    enabled: tab === 'weekly',
  });

  const board = useMemo<AutoBoardConfig>(
    () => performanceBoardConfig({ summary: publicQ, equity: equityQ, trades: tradesQ, weekly: weeklyQ }),
    [publicQ, equityQ, tradesQ, weeklyQ],
  );

  const [tradeSide, setTradeSide]   = useState('');
  const [tradeFrom, setTradeFrom]   = useState('');
  const [tradeTo,   setTradeTo]     = useState('');
  const [exporting, setExporting]   = useState(false);

  const handleExport = useCallback(async (format: 'csv' | 'pdf') => {
    setExporting(true);
    try {
      const { performanceExtApi } = await import('../hooks/useApi');
      const res = await performanceExtApi.export(format);
      const url = URL.createObjectURL(new Blob([res.data as BlobPart]));
      const a = document.createElement('a');
      a.href = url; a.download = `performance.${format}`; a.click();
      URL.revokeObjectURL(url);
    } catch { /* non-fatal */ } finally { setExporting(false); }
  }, []);

  const pub    = publicQ.data;
  // The personal curve returns timestamp/equity; keep only valid points, then
  // apply the selected period window so the period toggle actually affects the
  // chart (weekly=7d, monthly=30d, yearly=365d, all=no limit).
  const _nowSec = Date.now() / 1000;
  const _periodWindowSec: Record<Period, number> = {
    weekly: 7 * 86400,
    monthly: 30 * 86400,
    yearly: 365 * 86400,
    all: Number.POSITIVE_INFINITY,
  };
  const _cutoff = _nowSec - _periodWindowSec[period];
  const equity = (equityQ.data ?? [])
    .map((p) => ({ t: Date.parse(p.timestamp) / 1000, v: p.equity }))
    .filter((p) => Number.isFinite(p.t) && Number.isFinite(p.v) && p.t >= _cutoff);
  // Period change over the equity curve. Computed once rather than indexing
  // equity[0] and equity[length-1] five times inside JSX, where the
  // `equity.length > 1` guard could not be carried through (audit #38).
  const equityChange = (() => {
    const first = equity[0];
    const last  = equity[equity.length - 1];
    if (!first || !last || !Number.isFinite(first.v) || first.v === 0) return null;
    return { pct: ((last.v - first.v) / first.v) * 100 };
  })();

  const trades = tradesQ.data?.trades ?? [];
  const filteredTrades = trades.filter((t) => {
    if (tradeSymbol && !t.symbol.includes(tradeSymbol.toUpperCase())) return false;
    if (tradeSide && t.side !== tradeSide) return false;
    if (tradeFrom && new Date(t.entry_time) < new Date(tradeFrom)) return false;
    if (tradeTo   && new Date(t.entry_time) > new Date(tradeTo))   return false;
    return true;
  });

  // A refresh that returns the same numbers is still a refresh, and the reader
  // is entitled to know when it last happened. The counter changes on every
  // press, so the control never looks inert (the census recorded it as dead).
  const [readStamp, setReadStamp] = useState<{ n: number; at: string } | null>(null);
  const refresh = useCallback(() => {
    void Promise.allSettled([publicQ.refetch(), equityQ.refetch()]).then(() => {
      setReadStamp((prev) => ({
        n: (prev?.n ?? 0) + 1,
        at: new Date().toLocaleTimeString([], { hour12: false }),
      }));
    });
  }, [publicQ, equityQ]);

  return (
    <PageShell reads={false}
      title="Performance"
      icon={Trophy}
      subtitle="Live trading results — equity curve, drawdown, trade stats"
      breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Analytics', href: '/pnl' },
          { label: 'Performance' },
        ]}
      activeTab={tab}
      onTabChange={(k) => setTab(k as Tab)}
      tabs={[
          { key: 'overview', label: 'Overview', icon: BarChart3 },
          { key: 'trades',   label: 'Trades',   icon: ListOrdered },
          { key: 'weekly',   label: 'Weekly',   icon: CalendarDays },
        ]}
      actions={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {/* Period toggle */}
            <div style={{ display: 'flex', gap: 2, background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6, padding: 2 }}>
              {(['weekly', 'monthly', 'yearly', 'all'] as Period[]).map((p) => (
                <button
                  key={p}
                  onClick={() => setPeriod(p)}
                  aria-pressed={period === p}
                  className={`inline-flex min-h-[44px] items-center rounded px-3 text-[11px] font-semibold
                              cursor-pointer transition-colors duration-150 focus-visible:outline-none
                              focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-inset
                              ${period === p ? 'bg-accent-soft text-[var(--link)]' : 'text-slate-600 hover:text-slate-300'}`}
                >

                  {p.charAt(0).toUpperCase() + p.slice(1)}
                </button>
              ))}
            </div>
            {/* Cross-links move to the related-pages footer; the header keeps
                only the controls that act on THIS page. */}
            <button
              onClick={refresh}
              disabled={publicQ.isFetching}
              aria-label="Refresh performance data"
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-xs
                         font-semibold text-slate-300 ring-1 ring-inset ring-[var(--border)] cursor-pointer
                         transition-colors duration-150 hover:bg-raised
                         disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none
                         focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${publicQ.isFetching ? 'animate-spin' : ''}`} aria-hidden />
              Refresh
            </button>
            <span className="text-micro text-faint" data-testid="performance-read-stamp" aria-live="polite">
              {readStamp ? `read ${readStamp.n} · last at ${readStamp.at}` : 'not re-read yet'}
            </span>
          </div>
        }
      width="standard" related={[
          { to: '/pnl',             label: 'P&L breakdown',   hint: 'Where the money came from',              icon: LineChart },
          { to: '/portfolio',       label: 'Portfolio',       hint: 'Open positions and allocation',          icon: Briefcase },
          { to: '/tca',             label: 'Execution costs', hint: 'Slippage between signal and fill',       icon: BarChart3 },
          { to: '/journal',         label: 'Trade journal',   hint: 'The trades behind these numbers',        icon: BookOpen },
          { to: '/risk-calculator', label: 'Risk calculator', hint: 'Size the next trade',                    icon: Shield },
        ]}
    >

      <PayloadWorkspace config={board} testId="performance-workspace" height={280} />


      {/* ── Overview ──────────────────────────────────────────────────────── */}
      {tab === 'overview' && (
        <>
          {publicQ.isLoading && <div style={{ padding: 24 }}><PanelSkeleton rows={4} /></div>}
          {publicQ.isError && (
            <div style={s.errorBox}>
              {extractApiError(publicQ.error, 'Failed to load performance data')}
            </div>
          )}
          {!publicQ.isLoading && !publicQ.isError && !pub && (
            <EmptyState
              icon={BarChart3}
              title="No performance data yet"
              description="Make your first trade to start tracking equity curve, Sharpe ratio, win rate, and drawdown metrics."
              action={
                <div style={{ display: 'flex', gap: 8 }}>
                  <Link to="/trade" style={{ padding: '8px 18px', background: 'var(--link)', border: 'none', borderRadius: 8, color: 'var(--accent-ink)', fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none', display: 'inline-block' }}>
                    <Zap size="1em" aria-hidden /> Start Trading
                  </Link>
                  <Link to="/ai-strategy" style={{ padding: '8px 18px', background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-block' }}>
                    <Brain size="1em" aria-hidden /> AI Strategy
                  </Link>
                </div>
              }
            />
          )}
          {pub && (
            <>
              <div style={s.statsGrid}>
                {/* F1-03: `.toString()` on a missing field throws inside render,
                    and a throw in render takes the whole route down rather than
                    the tile. The four stats beside this one were already
                    guarded — and this page's own strategy table guards
                    `total_trades` correctly — so the payload was known to
                    arrive partially populated. */}
                <StatCard label="Total Trades"  value={pub.total_trades != null ? String(pub.total_trades) : '—'} sub="Paper trading" color='var(--focus)' to="/journal" toHint="the trade journal" />
                <StatCard label="Win Rate"      value={pub.win_rate != null ? `${pub.win_rate}%` : '—'} sub={pub.win_rate == null ? 'Need 50+ trades' : 'Winning trades'} color={pub.win_rate != null && pub.win_rate >= 50 ? 'var(--gain)' : 'var(--loss)'} to="/journal" toHint="the trades behind it" />
                <StatCard label="Avg Return"    value={pub.avg_return_pct != null ? `${pub.avg_return_pct > 0 ? '+' : ''}${pub.avg_return_pct}%` : '—'} sub="Per trade" color={pub.avg_return_pct != null && pub.avg_return_pct >= 0 ? 'var(--gain)' : 'var(--loss)'} to="/pnl" toHint="the P&L breakdown" />
                <StatCard label="Sharpe"        value={pub.sharpe != null ? pub.sharpe.toString() : '—'} sub={pub.sharpe == null ? 'Need 50+ trades' : 'Annualised'} color="var(--ai-model)" to="/pnl" toHint="the return series" />
                <StatCard label="Max Drawdown"  value={pub.max_drawdown_pct != null ? `${pub.max_drawdown_pct}%` : '—'} sub="Peak-to-trough" color='var(--loss)' to="/pnl" toHint="the drawdown curve" />
              </div>
              <div style={s.noteBox}>
                <span style={{ color: 'var(--warn)', marginRight: 8 }}><Timer size="1em" aria-hidden /></span>
                <strong style={{ color: 'var(--text-strong)' }}>Transparency: </strong>
                {pub.note}
                {/* Guarded against the '—' sentinel but not against the field
                    being absent, so a partial payload printed "Paper trading
                    started: undefined." (F1-03). */}
                {pub.start_date && pub.start_date !== '—' && ` Paper trading started: ${pub.start_date}.`}
              </div>
            </>
          )}

          {/* Equity curve */}
          <div style={s.card}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <h3 style={s.cardTitle}>Equity Curve</h3>
              {equityChange && (
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: equityChange.pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>
                  {equityChange.pct >= 0 ? '+' : ''}{equityChange.pct.toFixed(2)}%
                </span>
              )}
            </div>
            {equityQ.isLoading && <PanelSkeleton rows={3} />}
            {equityQ.isError && (
              <div style={{ textAlign: 'center', color: 'var(--loss)', padding: 40, fontSize: 'var(--fs-body)'}}>
                Failed to load equity curve — {extractApiError(equityQ.error, 'check your connection')}
              </div>
            )}
            {!equityQ.isLoading && !equityQ.isError && (equity.length > 1
              ? <EquityCurveChart points={equity} />
              : <div style={{ textAlign: 'center', color: 'var(--text-faint)', padding: 40, fontSize: 'var(--fs-body)'}}>No equity data yet</div>
            )}
          </div>

          {/* Benchmark comparison */}
          {pub && pub.avg_return_pct != null && (
            <div style={s.card}>
              <h3 style={{ ...s.cardTitle, marginBottom: 16 }}>Benchmark Comparison — Annualised Return</h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {/* Strategy row */}
                {(() => {
                  const stratReturn = pub.avg_return_pct ?? 0;
                  const allReturns  = [stratReturn, ...Object.values(BENCHMARKS)];
                  const maxReturn   = Math.max(...allReturns.map(Math.abs), 1);
                  return (
                    <>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--link)', width: 80, flexShrink: 0 }}>HOPEFX</span>
                        <div style={{ flex: 1, height: 8, background: 'var(--surface)', borderRadius: 4, overflow: 'hidden' }}>
                          <div style={{ height: '100%', borderRadius: 4, background: stratReturn >= 0 ? 'var(--bull)' : 'var(--bear)', width: `${Math.abs(stratReturn) / maxReturn * 100}%`, transition: 'width 0.6s ease' }} />
                        </div>
                        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: stratReturn >= 0 ? 'var(--bull)' : 'var(--bear)', width: 60, textAlign: 'right', fontFamily: 'monospace' }}>
                          {stratReturn >= 0 ? '+' : ''}{stratReturn.toFixed(2)}%
                        </span>
                      </div>
                      {Object.entries(BENCHMARKS).map(([name, ret]) => (
                        <div key={name} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', width: 80, flexShrink: 0 }}>{name}</span>
                          <div style={{ flex: 1, height: 6, background: 'var(--surface)', borderRadius: 4, overflow: 'hidden' }}>
                            <div style={{ height: '100%', borderRadius: 4, background: 'var(--text-muted)', width: `${Math.abs(ret) / maxReturn * 100}%` }} />
                          </div>
                          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', width: 60, textAlign: 'right', fontFamily: 'monospace' }}>+{ret.toFixed(1)}%</span>
                        </div>
                      ))}
                    </>
                  );
                })()}
              </div>
            </div>
          )}

          {/* Trade breakdown */}
          {tradesQ.data && <TradeBreakdown trades={tradesQ.data.trades} />}
        </>
      )}

      {/* ── Trades ────────────────────────────────────────────────────────── */}
      {tab === 'trades' && (
        <div style={s.card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
            <h3 style={s.cardTitle}>Trade History {tradesQ.data ? `(${filteredTrades.length})` : ''}</h3>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <input aria-label="Filter by symbol" type="text" placeholder="Filter by symbol…" value={tradeSymbol} onChange={(e) => setTradeSymbol(e.target.value)} style={s.filterInput} />
              <select value={tradeSide} onChange={(e) => setTradeSide(e.target.value)} style={s.filterInput}>
                <option value="">All sides</option>
                <option value="buy">Buy / Long</option>
                <option value="sell">Sell / Short</option>
              </select>
              <input type="date" value={tradeFrom} onChange={(e) => setTradeFrom(e.target.value)} style={s.filterInput}
                     title="From date" aria-label="Trades from date" />
              <input type="date" value={tradeTo}   onChange={(e) => setTradeTo(e.target.value)}   style={s.filterInput}
                     title="To date" aria-label="Trades to date" />
              <button onClick={() => handleExport('csv')} disabled={exporting} style={{ ...s.refreshBtn, fontSize: 'var(--fs-body)'}}><ArrowDownToLine size="1em" aria-hidden /> CSV</button>
              <button onClick={() => handleExport('pdf')} disabled={exporting} style={{ ...s.refreshBtn, fontSize: 'var(--fs-body)'}}><ArrowDownToLine size="1em" aria-hidden /> PDF</button>
            </div>
          </div>
          {tradesQ.isLoading && <PanelSkeleton rows={6} />}
          {tradesQ.isError && (
            <div style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)'}}>
              Failed to load trades — {extractApiError(tradesQ.error, 'authentication required')}
            </div>
          )}
          {filteredTrades.length > 0 && (
            <div style={{ overflowX: 'auto' }}>
              <table style={s.table}>
                <thead>
                  <tr>
                    {['Symbol', 'Side', 'Qty', 'Entry', 'Exit', 'P&L', 'Strategy', 'Time'].map((h) => (
                      <th key={h} style={s.th}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredTrades.map((t) => <TradeRow key={t.trade_id} trade={t} />)}
                </tbody>
              </table>
            </div>
          )}
          {!tradesQ.isLoading && filteredTrades.length === 0 && (
            <div style={{ textAlign: 'center', color: 'var(--text-faint)', padding: 40, fontSize: 'var(--fs-body)'}}>No trades found</div>
          )}
        </div>
      )}

      {/* ── Weekly ────────────────────────────────────────────────────────── */}
      {tab === 'weekly' && (
        <div style={s.card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <h3 style={s.cardTitle}>Weekly Performance Report</h3>
            <div style={{ display: 'flex', gap: 8 }}>
              <button onClick={() => handleExport('csv')} disabled={exporting} style={s.refreshBtn}><ArrowDownToLine size="1em" aria-hidden /> Export CSV</button>
              <button onClick={() => handleExport('pdf')} disabled={exporting} style={s.refreshBtn}><ArrowDownToLine size="1em" aria-hidden /> Export PDF</button>
            </div>
          </div>
          {weeklyQ.isLoading && <PanelSkeleton rows={4} />}
          {weeklyQ.isError && (
            <div style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)', padding: '12px 0' }}>
              Could not load the weekly report. Check the connection and try again.
            </div>
          )}
          {!weeklyQ.isLoading && !weeklyQ.isError && !weeklyQ.data && (
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '12px 0' }}>
              No weekly report is available yet. Reports are generated automatically each Sunday.
            </div>
          )}
          {weeklyQ.data && (() => {
            const wr = weeklyQ.data as Record<string, unknown>;
            const netPnl = finiteNumber(wr.net_pnl);
            const winRate = finiteNumber(wr.win_rate);
            const maxDrawdown = finiteNumber(wr.max_drawdown_pct);
            const bestTrade = finiteNumber(wr.best_trade_pnl);
            const worstTrade = finiteNumber(wr.worst_trade_pnl);
            const sharpe = finiteNumber(wr.sharpe_ratio ?? wr.sharpe);
            const rows: { label: string; value: string; positive?: boolean }[] = [
              { label: 'Period',         value: String(wr.period ?? wr.week ?? '—') },
              { label: 'Net P&L',        value: nullableCurrency(wr.net_pnl),                    positive: netPnl === null ? undefined : netPnl >= 0 },
              { label: 'Total Trades',   value: wr.total_trades == null ? '— (unavailable)' : String(wr.total_trades) },
              { label: 'Win Rate',       value: nullablePercent(wr.win_rate, 1),                  positive: winRate === null ? undefined : winRate >= 50 },
              { label: 'Sharpe',         value: sharpe === null ? '— (unavailable)' : sharpe.toFixed(2) },
              { label: 'Max Drawdown',   value: nullablePercent(wr.max_drawdown_pct, 2),          positive: maxDrawdown === null ? undefined : false },
              { label: 'Best Trade',     value: nullableCurrency(wr.best_trade_pnl),              positive: bestTrade === null ? undefined : true },
              { label: 'Worst Trade',    value: nullableCurrency(wr.worst_trade_pnl),             positive: worstTrade === null ? undefined : false },
            ];
            return (
              <>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(160px,1fr))', gap: 12, marginBottom: 20 }}>
                  {rows.map(({ label, value, positive }) => (
                    <div key={label} style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 14px' }}>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 4 }}>{label}</div>
                      <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: positive === undefined ? 'var(--text-strong)' : positive ? 'var(--gain)' : 'var(--loss)' }}>{value}</div>
                    </div>
                  ))}
                </div>
                {wr.ai_commentary && (
                  <div style={{ background: 'var(--surface)', border: '1px solid var(--accent-edge)', borderRadius: 8, padding: '12px 16px' }}>
                    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--link)', marginBottom: 6, fontWeight: 600 }}><Bot size="1em" aria-hidden /> AI Commentary</div>
                    <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: 0, lineHeight: 1.6 }}>{String(wr.ai_commentary)}</p>
                  </div>
                )}
              </>
            );
          })()}
        </div>
      )}

      <div style={s.apiNote}>
        Raw data: <a href="/api/performance/public" target="_blank" rel="noopener noreferrer" style={{ color: 'var(--warn)', fontFamily: 'monospace' }}>/api/performance/public</a> — no authentication required.
      </div>

      <CrossLinkBar title="Related" style={{ marginTop: 24 }} links={[
        { label: 'P&L Dashboard', icon: Banknote,  href: '/pnl',           color: 'var(--focus)' },
        { label: 'Portfolio', icon: Briefcase,       href: '/portfolio',     color: 'var(--ai-model)' },
        { label: 'Trade Journal', icon: NotebookPen,   href: '/journal',       color: 'var(--warn)' },
        { label: 'TCA', icon: BarChart3,             href: '/tca',           color: 'var(--gain)' },
        { label: 'AI Strategy', icon: Bot,     href: '/ai-strategy',   color: 'var(--warn)' },
        { label: 'Walk-Forward', icon: TrendingUp,    href: '/walk-forward',  color: 'var(--gain)' },
      ]}/>

    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:        { padding: 'clamp(12px,4vw,24px)', maxWidth: 1100, margin: '0 auto' },
  header:      { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 24, flexWrap: 'wrap', gap: 12 },
  title:       { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px' },
  subtitle:    { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  tabBtn:      { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 12px' },
  tabBtnActive:{ background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  refreshBtn:  { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 12px' },
  errorBox:    { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', fontSize: 'var(--fs-body)', padding: '12px 16px', marginBottom: 16 },
  statsGrid:   { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 12, marginBottom: 20 },
  statCard:    { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' },
  statLabel:   { fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 6, textTransform: 'uppercase', letterSpacing: '0.08em' },
  statValue:   { fontSize: 'var(--fs-head)', fontWeight: 700 },
  statSub:     { fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 4 },
  noteBox:     { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '12px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 20 },
  card:        { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 16, marginBottom: 16 },
  cardTitle:   { fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 12px' },
  table:       { width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'},
  th:          { textAlign: 'left', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 600, textTransform: 'uppercase', padding: '6px 10px', borderBottom: '1px solid var(--border-strong)' },
  td:          { padding: '8px 10px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'},
  filterInput: { background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', padding: '8px 10px', fontSize: 'var(--fs-value)', outline: 'none', width: '100%', maxWidth: 160, WebkitAppearance: 'none' },
  apiNote:     { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '12px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 16 },
};

export default Performance;
