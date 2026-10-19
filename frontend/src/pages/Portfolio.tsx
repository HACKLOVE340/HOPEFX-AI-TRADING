/**
 * Portfolio page — account balances, equity curve, performance summary,
 * open positions, and closed trade history.
 *
 * Data sources:
 *   1. Zustand store (equity curve, performance summary, positions, account)
 *      populated by useBootstrapData / WebSocket feed
 *   2. REST polling via useEquityCurve, usePerformanceSummary, useAccount,
 *      usePositions, and a direct trades query
 *
 * Wires to:
 *   GET /performance/equity-curve
 *   GET /performance/summary
 *   GET /trading/account
 *   GET /trading/positions
 *   GET /trading/trades
 */

import { PageShell } from '../components/system/PageShell';
import React, { useState, useMemo } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CrossLinkBar } from '../components';
import { Banknote, BarChart3, BookOpen, Briefcase, Check, ChevronRight, Download, Eye, Inbox, LineChart, NotebookPen, Radar, Shield, TrendingUp, Trophy, X, Zap } from 'lucide-react';
import { EmptyState } from '../components/EmptyState';
import { useToast } from '../components/Toast';
import { useQuery } from '@tanstack/react-query';
import {
  useStore,
  selectAccount,
  selectPositions,
  selectEquityCurve,
  selectPerformanceSummary,
  selectFeedLive,
} from '../store';
import { LiveFeedNotice } from '../components/ui/LiveFeedNotice';
import { DataAge } from '../components/ui/DataAge';
import {
  useEquityCurve,
  usePerformanceSummary,
  useAccount,
  usePositions,
} from '../hooks/useOrchestratorData';
import { EquityCurveChart } from '../components/charts/EquityCurveChart';
import { PositionsTable } from '../components/panels/PositionsTable';
import { PositionsWorkspace } from '../components/trading/PositionsWorkspace';
import { Panel } from '../components/ui/Panel';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { tradingApi } from '../hooks/useApi';
import { cn, fmtPrice, fmtPnl, fmtDateTime, extractApiError, positionSide } from '../lib/utils';

// ── Helpers ───────────────────────────────────────────────────────────────────

/**
 * A measured number, or `null`. `0` is a measurement; `null`, `undefined` and
 * NaN are not, and the difference has to survive to the screen.
 *
 * Rule 2 of AGENTS.md: "An unmeasured value is absent, never zero." The twelve
 * performance tiles on this page used to apply `?? 0` to every field, so an
 * account with no closed trades rendered a Sharpe of `0.00`, a CVaR of
 * `+$0.00` and a Win Rate of `+0.00%` — indistinguishable from twelve real,
 * bad readings, each with a green/red direction claim attached. The API had
 * been sending `null` for exactly those fields (`api/trading.py` performance
 * summary); the page threw the distinction away. (Finding: research packet
 * 2026-10-12 §10A, "unavailable performance becomes zero".)
 */
function measured(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

type QueryState = {
  isLoading: boolean;
  isFetching?: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => Promise<unknown>;
};

function queryFailureMessage(label: string, error: unknown): string {
  const status = (error as { response?: { status?: number } })?.response?.status;
  if (status === 401 || status === 403) return `${label} access was denied.`;
  if (status === 404) return `${label} was not found.`;
  return `${label} unavailable — ${extractApiError(error, 'check your connection')}`;
}

/** A failed read is not an empty portfolio. Keep the last successful panel
 * visible, but put the read's state and its retry beside the panel it owns. */
const QueryStateNotice: React.FC<{ label: string; query: QueryState; empty?: React.ReactNode }> = ({ label, query, empty }) => {
  if (query.isLoading) {
    return <div role="status" className="flex items-center justify-between gap-3 px-4 py-3 text-[12px] text-slate-400 bg-[var(--raised)] border border-[var(--border)] rounded-lg">
      <span>Loading {label}…</span>
    </div>;
  }
  if (query.isError) {
    return <div role="alert" className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-[12px] text-[var(--bear)] bg-[var(--raised)] border border-[var(--bear)]/30 rounded-lg">
      <span>{queryFailureMessage(label, query.error)}</span>
      <button type="button" onClick={() => { void query.refetch(); }} className="min-h-touch rounded border border-[var(--bear)]/50 px-3 py-1.5 font-semibold hover:bg-[var(--surface)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">Retry {label}</button>
    </div>;
  }
  if (query.isFetching) {
    return <div role="status" className="text-[11px] text-slate-500">Refreshing {label}…</div>;
  }
  return empty ? <>{empty}</> : null;
};

/**
 * Formats a number that is ALREADY a percentage. This is deliberately not
 * `lib/utils.fmtPct`, which multiplies by 100 for fraction-valued inputs and
 * therefore renders the API's `total_return_pct` (12.5) as "+1250.00%".
 */
const fmtPct = (n: number) =>
  Number.isFinite(n) ? `${n >= 0 ? '+' : ''}${n.toFixed(2)}%` : '—';

const fmtRatio = (n: number) => (Number.isFinite(n) ? n.toFixed(2) : '—');

// ── Stat tile ─────────────────────────────────────────────────────────────────

interface StatTileProps {
  /** Page that explains this figure. Omit for a non-interactive tile. */
  to?: string;
  /** What the destination answers, used in the accessible name. */
  toHint?: string;
  label:     string;
  value:     string;
  positive?: boolean | null;
  sub?:      string;
  /**
   * False when no measurement exists. Suppresses the green/red direction claim
   * (a direction is also unmeasured) and marks the tile for assistive tech and
   * for tests, so "—" is never merely a string that happens to look absent.
   */
  measured?: boolean;
}

/**
 * A portfolio figure. Given `to` the whole tile drills into the page that
 * explains it; without `to` it stays inert rather than becoming an empty tab
 * stop for keyboard users. See audit F187.
 */
const StatTile: React.FC<StatTileProps> = ({ label, value, positive, sub, to, toHint, measured = true }) => {
  const body = (
    <>
      <span className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-500">
        {label}
        {to && (
          <ChevronRight
            size={11} strokeWidth={2.5} aria-hidden
            className="ml-auto text-slate-700 transition-colors duration-150
                       group-hover:text-slate-300 group-focus-visible:text-slate-300"
          />
        )}
      </span>
      <span
        data-measured={measured ? 'true' : 'false'}
        title={measured ? undefined : 'Not measured — no successful reading yet'}
        className={cn(
          'text-[18px] font-bold tabular-nums',
          !measured          ? 'text-[var(--text-dim)]' :
          positive === true  ? 'text-[var(--bull)]' :
          positive === false ? 'text-[var(--bear)]' :
                               'text-[var(--text)]',
        )}
      >
        {value}
      </span>
      {sub && <span className="text-[10px] text-slate-600">{sub}</span>}
    </>
  );

  const base = 'flex flex-col gap-1 px-4 py-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]';
  if (!to) return <div className={base}>{body}</div>;

  return (
    <Link
      to={to}
      aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
      title={`${value}${toHint ? ` — open ${toHint}` : ''}`}
      className={cn(base, `group min-h-[44px] no-underline cursor-pointer transition-colors
        duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--raised)] focus-visible:outline-none
        focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2
        focus-visible:ring-offset-[var(--bg)]`)}
    >
      {body}
    </Link>
  );
};

// ── Account summary ───────────────────────────────────────────────────────────

const AccountSummary: React.FC<{ query: QueryState }> = ({ query }) => {
  const account = useStore(selectAccount);
  // Every tile below is a socket-fed number. When the feed stalls they freeze
  // at their last value and read exactly like current ones — unrealized P&L
  // included, which is the figure a trader watches to decide whether to close
  // (F1-02). The age says how long ago these were true.
  const lastDataAt = useStore((s) => s.lastDataAt);

  if (query.isLoading && !account) {
    return (
      <div role="status" aria-label="Loading account" className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-20 rounded-lg bg-[var(--surface)] border border-[var(--border)] animate-pulse" />
        ))}
      </div>
    );
  }

  if (query.isError && !account) return <QueryStateNotice label="Account" query={query} />;
  if (!account) return <QueryStateNotice label="Account" query={query} empty={<EmptyState compact icon={Inbox} title="No account returned" description="The account read completed, but this user has no portfolio balance to display yet." />} />;

  const balance    = measured(account.balance);
  const equity     = measured(account.equity) ?? balance;
  const margin     = measured(account.margin_used);
  const freeMargin = measured(account.margin_free) ?? (equity != null && margin != null ? equity - margin : null);
  const pnl        = measured(account.total_pnl);
  const dailyPnl   = measured(account.daily_pnl);
  const dailyPct   = balance != null && balance > 0 && dailyPnl != null ? (dailyPnl / balance) * 100 : null;
  const money = (v: number | null) =>
    v == null ? '—' : `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  return (
    <div className="flex flex-col gap-2">
    {query.isError && <QueryStateNotice label="Account" query={query} />}
    <div className="flex items-center justify-end">
      <DataAge at={lastDataAt} label="figures as of" />
    </div>
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
      <StatTile label="Balance"      value={money(balance)}     measured={balance != null} />
      <StatTile label="Equity"       value={money(equity)}      measured={equity != null} />
      <StatTile label="Free Margin"  value={money(freeMargin)}  measured={freeMargin != null} />
      <StatTile label="Margin Used"  value={money(margin)}      measured={margin != null} />
      <StatTile
        label="Unrealized P&L"
        value={pnl == null ? '—' : `${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)}`}
        measured={pnl != null}
        positive={pnl == null ? null : pnl >= 0}
      />
      <StatTile
        label="Daily P&L"
        value={dailyPct == null ? '—' : fmtPct(dailyPct)}
        measured={dailyPct != null}
        positive={dailyPct == null ? null : dailyPct >= 0}
        sub={dailyPnl == null ? 'not measured' : `${dailyPnl >= 0 ? '+' : ''}$${dailyPnl.toFixed(2)}`}
      />
    </div>
    </div>
  );
};

// ── Performance metrics ───────────────────────────────────────────────────────

const PerformanceMetrics: React.FC<{ query: QueryState }> = ({ query }) => {
  const perf = useStore(selectPerformanceSummary);

  // Every field is `number | null` — null means "not measured", and it stays
  // that way all the way to the tile. Units come from the endpoint, not from
  // the tile's habits: `total_return_pct`, `win_rate` and `max_drawdown_pct`
  // are already percentages (api/trading.py get_performance_summary rounds
  // them after multiplying by 100), so they go through this file's
  // percent-passthrough formatter; `cvar_95` is a 5%-tail mean of per-trade
  // return FRACTIONS and is the one field that needs converting. Applying the
  // generic fmtPct to the first three inflated a 12.5% return to "+1250.00%",
  // and the old `fmtPnl(cvar)` dressed a tail-loss fraction up as a dollar
  // amount. Both are labelled in INSTITUTIONAL-BASELINE B3 (VaR/ES are quoted
  // as percentages of portfolio value).
  const totalReturn  = measured(perf?.total_return_pct);
  const sharpe       = measured(perf?.sharpe_ratio);
  const sortino      = measured(perf?.sortino_ratio);
  const maxDD        = measured(perf?.max_drawdown_pct);
  const winRate      = measured(perf?.win_rate);
  const profitFactor = measured(perf?.profit_factor);
  const totalTrades  = measured(perf?.total_trades);
  const avgPnl       = measured(perf?.avg_trade_pnl);
  const bestTrade    = measured(perf?.best_trade);
  const worstTrade   = measured(perf?.worst_trade);
  const cvar         = measured(perf?.cvar_95);
  const pct = (v: number | null) => (v == null ? '—' : fmtPct(v));
  const moneyOrAbsent = (v: number | null) => (v == null ? '—' : fmtPnl(v));

  const metrics: {
    label: string; value: string; positive?: boolean | null; to?: string; toHint?: string; measured?: boolean;
  }[] = [
    { label: 'Total Return',   value: pct(totalReturn),   measured: totalReturn != null,  positive: totalReturn == null ? null : totalReturn >= 0,  to: '/performance', toHint: 'performance detail' },
    { label: 'Sharpe Ratio',   value: sharpe == null ? '—' : fmtRatio(sharpe),   measured: sharpe != null,  positive: sharpe == null ? null : (sharpe >= 1 ? true : sharpe < 0 ? false : null), to: '/performance', toHint: 'risk-adjusted performance' },
    { label: 'Sortino Ratio',  value: sortino == null ? '—' : fmtRatio(sortino), measured: sortino != null, positive: sortino == null ? null : (sortino >= 1 ? true : sortino < 0 ? false : null), to: '/performance', toHint: 'risk-adjusted performance' },
    { label: 'Max Drawdown',   value: pct(maxDD == null ? null : -Math.abs(maxDD)), measured: maxDD != null, positive: maxDD == null ? null : false, to: '/performance', toHint: 'the drawdown curve' },
    { label: 'Win Rate',       value: pct(winRate),       measured: winRate != null,      positive: winRate == null ? null : winRate >= 50,     to: '/journal',     toHint: 'the trades behind it' },
    { label: 'Profit Factor',  value: profitFactor == null ? '—' : fmtRatio(profitFactor), measured: profitFactor != null, positive: profitFactor == null ? null : profitFactor >= 1, to: '/journal', toHint: 'the trades behind it' },
    { label: 'Total Trades',   value: totalTrades == null ? '—' : String(totalTrades), measured: totalTrades != null, to: '/journal', toHint: 'the trade journal' },
    { label: 'Avg Trade P&L',  value: moneyOrAbsent(avgPnl),      measured: avgPnl != null,      positive: avgPnl == null ? null : avgPnl >= 0,       to: '/pnl',         toHint: 'the P&L breakdown' },
    { label: 'Best Trade',     value: moneyOrAbsent(bestTrade),   measured: bestTrade != null,   positive: bestTrade == null ? null : true,            to: '/journal',     toHint: 'the trade journal' },
    { label: 'Worst Trade',    value: moneyOrAbsent(worstTrade),  measured: worstTrade != null,  positive: worstTrade == null ? null : false,          to: '/journal',     toHint: 'the trade journal' },
    // The endpoint stores CVaR as `abs(...)` of the 5%-tail mean, so the
    // magnitude is all that arrives; the tile supplies the sign because a
    // tail loss is read as a loss, exactly as Max Drawdown does above.
    { label: 'CVaR 95%',       value: cvar == null ? '—' : fmtPct(-Math.abs(cvar) * 100), measured: cvar != null, positive: cvar == null ? null : false, to: '/risk-calculator', toHint: 'the Risk Calculator' },
  ];

  if (query.isLoading && !perf) return <Panel title="Performance"><QueryStateNotice label="performance" query={query} /></Panel>;
  if (query.isError && !perf) return <Panel title="Performance"><QueryStateNotice label="Performance" query={query} /></Panel>;
  if (!perf) return <Panel title="Performance"><QueryStateNotice label="Performance" query={query} empty={<EmptyState compact icon={Inbox} title="No performance result" description="Performance becomes measurable after the first completed trade." />} /></Panel>;

  return (
    <Panel title="Performance">
      <QueryStateNotice label="performance" query={query} />
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
        {metrics.map(({ label, value, positive, to, toHint, measured: isMeasured }) => (
          <StatTile key={label} label={label} value={value} positive={positive} to={to} toHint={toHint} measured={isMeasured} />
        ))}
      </div>
    </Panel>
  );
};

// ── Trade history ─────────────────────────────────────────────────────────────

interface TradeRecord {
  id:          string;
  symbol:      string;
  side:        string;
  quantity:    number;
  entry_price: number;
  exit_price:  number;
  pnl:         number;
  opened_at:   string;
  closed_at:   string;
}

type TradeFilter = 'all' | 'long' | 'short' | 'win' | 'loss';

const TradeHistory: React.FC = () => {
  const navigate = useNavigate();
  const { data: trades, isLoading, isError, isFetching, error: tradesError, refetch: refetchTrades } = useQuery<TradeRecord[]>({
    queryKey: ['trades', 'history'],
    queryFn:  async () => {
      const res = await tradingApi.trades(100);
      const raw = res.data as TradeRecord[] | { trades: TradeRecord[] };
      return Array.isArray(raw) ? raw : (raw?.trades ?? []);
    },
    staleTime:       60_000,
    refetchInterval: 60_000,
  });

  const [filter, setFilter]   = useState<TradeFilter>('all');
  const [search, setSearch]   = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo]     = useState('');

  const filtered = useMemo(() => {
    if (!trades) return [];
    const fromMs = dateFrom ? new Date(dateFrom).getTime() : 0;
    const toMs   = dateTo   ? new Date(dateTo + 'T23:59:59').getTime() : Infinity;
    return trades.filter((t) => {
      const matchDir = filter === 'all' ? true
        : filter === 'long'  ? positionSide(t) === 'long'
        : filter === 'short' ? positionSide(t) === 'short'
        : filter === 'win'   ? t.pnl >= 0
        : t.pnl < 0;
      const matchSearch = !search || t.symbol.toLowerCase().includes(search.toLowerCase());
      const closedMs = t.closed_at ? new Date(t.closed_at).getTime() : 0;
      const matchDate = closedMs >= fromMs && closedMs <= toMs;
      return matchDir && matchSearch && matchDate;
    });
  }, [trades, filter, search, dateFrom, dateTo]);

  const totalPnl = filtered.reduce((s, t) => s + t.pnl, 0);
  const wins     = filtered.filter((t) => t.pnl >= 0).length;

  const FILTERS: { id: TradeFilter; label: string; icon?: React.ReactNode; color: string }[] = [
    { id: 'all',   label: 'ALL',     color: 'var(--text-muted)' },
    { id: 'long',  label: '▲ LONG',  color: 'var(--gain)' },
    { id: 'short', label: '▼ SHORT', color: 'var(--loss)' },
    { id: 'win',   label: 'WINS',    icon: <Check size="1em" aria-hidden="true" />, color: 'var(--gain)' },
    { id: 'loss',  label: 'LOSSES',  icon: <X size="1em" aria-hidden="true" />,     color: 'var(--loss)' },
  ];

  const dateInputStyle: React.CSSProperties = {
    background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 4,
    padding: '2px 6px', fontSize: 10, color: 'var(--text-dim)', outline: 'none',
    colorScheme: 'dark' as React.CSSProperties['colorScheme'],
  };

  const headerRight = (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
      {/* Date range */}
      <input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} style={dateInputStyle}
             title="From date" aria-label="From date" />
      <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>→</span>
      <input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} style={dateInputStyle}
             title="To date" aria-label="To date" />
      {(dateFrom || dateTo) && (
        <button onClick={() => { setDateFrom(''); setDateTo(''); }} style={{
          background: 'transparent', border: 'none', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', cursor: 'pointer', padding: '0 2px',
        }} title="Clear date filter"><X size="1em" aria-hidden /></button>
      )}
      <div style={{ width: 1, height: 14, background: 'var(--border)' }} />
      {/* Search */}
      <input aria-label="Symbol"
        type="text"
        placeholder="Symbol…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="bg-[var(--raised)] border border-[var(--border)] rounded px-2 py-1 text-[11px] text-slate-300 outline-none w-20"
      />
      {/* Filter pills */}
      {FILTERS.map(({ id, label, icon, color }) => (
        <button
          key={id}
          onClick={() => setFilter(id)}
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 3,
            padding: '2px 8px', borderRadius: 4,
            background: filter === id ? `${color}18` : 'transparent',
            border: `1px solid ${filter === id ? `${color}50` : 'var(--border)'}`,
            color: filter === id ? color : 'var(--text-faint)',
            fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 0.8, cursor: 'pointer',
          }}
        >
          {icon}{label}
        </button>
      ))}
      {filtered.length > 0 && (
        <span style={{ fontSize: 'var(--fs-micro)', color: totalPnl >= 0 ? 'var(--bull)' : 'var(--bear)', fontFamily: 'monospace', fontWeight: 700 }}>
          {Number.isFinite(totalPnl) ? `${totalPnl >= 0 ? '+' : ''}${totalPnl.toFixed(2)}` : '—'} ({wins}/{filtered.length})
        </span>
      )}
    </div>
  );

  return (
    <Panel title="Trade History" headerRight={headerRight} noPad>
      {isLoading && <PanelSkeleton rows={5} />}

      {isError && (
        <div role="alert" className="flex flex-wrap items-center justify-center gap-3 px-4 py-6 text-center text-[12px] text-red-400">
          <span>Could not load trade history — {extractApiError(tradesError, 'check your connection')}</span>
          <button type="button" onClick={() => { void refetchTrades(); }} className="min-h-touch rounded border border-[var(--bear)]/50 px-3 py-1.5 font-semibold hover:bg-[var(--raised)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">Retry trade history</button>
        </div>
      )}

      {!isLoading && !isError && isFetching && <div role="status" className="px-4 py-2 text-[11px] text-slate-500">Refreshing trade history…</div>}

      {!isLoading && !isError && filtered.length === 0 && (
        <EmptyState
          compact
          icon={Inbox}
          title={!trades || trades.length === 0 ? 'No closed trades yet' : `No ${filter} trades`}
          description={!trades || trades.length === 0
            ? 'Closed positions appear here once a trade completes. Open the ticket to place one.'
            : 'Change the filter above to see other trade types.'}
          links={[
            { label: 'Open the ticket', href: '/trade' },
            { label: 'Trade journal', href: '/journal' },
          ]}
        />
      )}

      {filtered.length > 0 && (
        <div className="overflow-x-auto -webkit-overflow-scrolling-touch">
          <table className="w-full text-[12px] min-w-[560px]">
            <caption className="sr-only">
              Closed trade history — symbol, side, size, entry and exit price, P&amp;L, and open and close times
            </caption>
            <thead>
              <tr className="border-b border-[var(--border)]">
                {['Symbol', 'Side', 'Size', 'Entry', 'Exit', 'P&L', 'Opened', 'Closed'].map((h) => (
                  <th
                    key={h}
                    className="px-3 py-2 text-left text-[10px] font-semibold uppercase tracking-wider text-slate-500 whitespace-nowrap"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map((t) => {
                // F5-02: one owner for this rule. The hand-rolled variant
                // drops `direction` and any casing the API sends.
                const isLong = positionSide(t) === 'long';
                const pnlPos = t.pnl >= 0;
                return (
                  // The row opens the ticket for that instrument, carrying
                  // symbol and side through router state (F225). Keyboard
                  // operable, not mouse-only.
                  <tr
                    key={t.id}
                    role="link"
                    tabIndex={0}
                    aria-label={`${t.symbol} ${isLong ? 'long' : 'short'}, P&L ${t.pnl >= 0 ? '+' : ''}${t.pnl.toFixed(2)} — open the ticket`}
                    onClick={() => navigate('/trade', { state: { signal: { symbol: t.symbol, direction: isLong ? 'BUY' : 'SELL' } } })}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        navigate('/trade', { state: { signal: { symbol: t.symbol, direction: isLong ? 'BUY' : 'SELL' } } });
                      }
                    }}
                    className="border-b border-[var(--surface)] cursor-pointer transition-colors duration-150
                               hover:bg-[var(--border)]/40 focus-visible:outline-none focus-visible:ring-2
                               focus-visible:ring-inset focus-visible:ring-sky-500"
                  >
                    <td className="px-3 py-2.5 font-semibold text-slate-200 whitespace-nowrap">
                      {t.symbol}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          'inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider',
                          isLong
                            ? 'bg-[var(--raised)] text-[var(--bull)]'
                            : 'bg-[var(--raised)] text-[var(--bear)]',
                        )}
                      >
                        {isLong ? '▲ Long' : '▼ Short'}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 tabular-nums text-slate-300">{t.quantity}</td>
                    <td className="px-3 py-2.5 tabular-nums text-slate-300">{fmtPrice(t.entry_price)}</td>
                    <td className="px-3 py-2.5 tabular-nums text-slate-200 font-medium">{fmtPrice(t.exit_price)}</td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          'inline-block px-1.5 py-0.5 rounded text-[11px] font-semibold tabular-nums',
                          pnlPos
                            ? 'bg-[var(--raised)] text-[var(--bull)]'
                            : 'bg-[var(--raised)] text-[var(--bear)]',
                        )}
                      >
                        {fmtPnl(t.pnl)}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-slate-500 whitespace-nowrap">
                      {fmtDateTime(t.opened_at)}
                    </td>
                    <td className="px-3 py-2.5 text-slate-500 whitespace-nowrap">
                      {fmtDateTime(t.closed_at)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
};

// ── Allocation pie chart (SVG) ────────────────────────────────────────────────

// A categorical palette is an identity, not a role — but it still has to
// follow the theme, or two slices change colour when the theme does and five
// do not. Every entry is a token, and no two entries are the same hue.
const PIE_COLORS = ['var(--link)','var(--gain)','var(--warn)','var(--ai-model)','var(--loss)','var(--info)','var(--q-mine)'];

const AllocationPie: React.FC<{ slices: { label: string; value: number; pct: number }[] }> = ({ slices }) => {
  const R = 60; const CX = 80; const CY = 80;
  let cumAngle = -Math.PI / 2;
  // A slice covering the whole circle has identical start and end points, and an
  // SVG arc from a point to itself renders nothing — so a single-position
  // portfolio drew an empty ring. Two half-arcs describe a full circle instead.
  const isSingleFullSlice = slices.length === 1 && (slices[0]?.pct ?? 0) >= 99.99;

  const paths = slices.map((s, i) => {
    const angle = (s.pct / 100) * 2 * Math.PI;
    const x1 = CX + R * Math.cos(cumAngle);
    const y1 = CY + R * Math.sin(cumAngle);
    cumAngle += angle;
    const x2 = CX + R * Math.cos(cumAngle);
    const y2 = CY + R * Math.sin(cumAngle);
    const large = angle > Math.PI ? 1 : 0;
    const d = isSingleFullSlice
      ? `M${CX},${CY - R} A${R},${R} 0 1,1 ${CX - 0.01},${CY - R} Z`
      : `M${CX},${CY} L${x1.toFixed(1)},${y1.toFixed(1)} A${R},${R} 0 ${large},1 ${x2.toFixed(1)},${y2.toFixed(1)} Z`;
    return { d, color: PIE_COLORS[i % PIE_COLORS.length] ?? 'var(--text-muted)', label: s.label, pct: s.pct };
  });

  return (
    <div className="flex items-center gap-6 flex-wrap">
      <svg width={160} height={160} viewBox="0 0 160 160">
        {paths.map((p, i) => (
          <path key={i} d={p.d} fill={p.color} opacity={0.85} stroke="var(--bg)" strokeWidth={1.5}>
            <title>{p.label}: {p.pct.toFixed(1)}%</title>
          </path>
        ))}
        <circle cx={CX} cy={CY} r={28} fill="var(--bg)" />
        <text x={CX} y={CY + 4} textAnchor="middle" fill="var(--text-dim)" fontSize={10} fontWeight={600}>
          {slices.length} pos
        </text>
      </svg>
    </div>
  );
};

// ── Drawdown chart (SVG) ──────────────────────────────────────────────────────

const DrawdownChart: React.FC<{ equityPoints: { t: number; v: number }[] }> = ({ equityPoints }) => {
  if (equityPoints.length < 2) return (
    <div className="flex items-center justify-center h-24 text-slate-600 text-[12px]">Not enough data</div>
  );
  const W = 600; const H = 80;
  // Compute running max and drawdown %
  // `equityPoints.length < 2` returned above, but that does not narrow [0].
  let peak = equityPoints[0]?.v ?? 0;
  const dd = equityPoints.map((p) => {
    if (p.v > peak) peak = p.v;
    return { t: p.t, dd: peak > 0 ? ((p.v - peak) / peak) * 100 : 0 };
  });
  const minDd = Math.min(...dd.map((d) => d.dd));
  const minT  = dd[0]?.t ?? 0; const maxT = dd[dd.length - 1]?.t ?? minT; const rangeT = maxT - minT || 1;
  const coords = dd.map((d) => ({
    x: ((d.t - minT) / rangeT) * W,
    y: minDd < 0 ? (d.dd / minDd) * H : 0,
  }));
  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const fillPath = `${linePath} L${W},${H} L0,${H} Z`;
  const maxDdPct = Math.abs(minDd).toFixed(2);

  return (
    <div>
      <div className="flex justify-between text-[10px] text-slate-500 mb-1">
        <span>Drawdown</span>
        <span className="text-[var(--bear)] font-semibold">Max: -{maxDdPct}%</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 80 }} preserveAspectRatio="none">
        <defs>
          <linearGradient id="ddGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor='var(--loss)' stopOpacity={0.4} />
            <stop offset="100%" stopColor='var(--loss)' stopOpacity={0.05} />
          </linearGradient>
        </defs>
        <path d={fillPath} fill="url(#ddGrad)" />
        <path d={linePath} fill="none" stroke='var(--loss)' strokeWidth={1.5} />
      </svg>
    </div>
  );
};

// ── Per-symbol P&L sparklines ─────────────────────────────────────────────────

const SymbolPnLSparklines: React.FC = () => {
  const positions = useStore(selectPositions);
  if (positions.length === 0) return null;

  const bySymbol: Record<string, { pnl: number; side: string }[]> = {};
  for (const p of positions) {
    if (!bySymbol[p.symbol]) bySymbol[p.symbol] = [];
    (bySymbol[p.symbol] ??= []).push({ pnl: p.unrealized_pnl, side: positionSide(p) ?? 'unknown' });
  }

  // Largest absolute per-symbol P&L, used to scale the mini bars against each
  // other rather than against a fixed dollar figure.
  const maxAbsPnl = Math.max(
    ...Object.values(bySymbol).map((entries) =>
      Math.abs(entries.reduce((sum, e) => sum + e.pnl, 0)),
    ),
    0,
  );

  return (
    <Panel title="Open Positions — P&L by Symbol">
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
        {Object.entries(bySymbol).map(([sym, entries]) => {
          const totalPnl = entries.reduce((s, e) => s + e.pnl, 0);
          const isPos    = totalPnl >= 0;
          return (
            <div key={sym} className="flex flex-col gap-1 px-3 py-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
              <div className="flex justify-between items-center">
                <span className="text-[11px] font-bold text-slate-200">{sym}</span>
                <span className={cn('text-[11px] font-semibold tabular-nums', isPos ? 'text-[var(--bull)]' : 'text-[var(--bear)]')}>
                  {fmtPnl(totalPnl)}
                </span>
              </div>
              <div className="flex gap-1 flex-wrap">
                {entries.map((e, i) => (
                  <span key={i} className={cn('text-[9px] px-1 py-0.5 rounded', e.side === 'long' ? 'bg-[var(--raised)] text-[var(--bull)]' : 'bg-[var(--raised)] text-[var(--bear)]')}>
                    {e.side === 'long' ? '▲' : '▼'} {Number.isFinite(e.pnl) ? `$${e.pnl.toFixed(2)}` : '—'}
                  </span>
                ))}
              </div>
              {/* Mini P&L bar. Scaled against the largest absolute P&L on the
                  page, so the bars compare positions to each other. The
                  denominator used to be a hardcoded $100, which pegged every
                  position over $100 at full width — on a real account that is
                  all of them, and the bar carried no information. */}
              <div className="h-1 rounded bg-[var(--border)] overflow-hidden mt-1">
                <div
                  className="h-1 rounded transition-all"
                  style={{
                    width: `${maxAbsPnl > 0 ? Math.min((Math.abs(totalPnl) / maxAbsPnl) * 100, 100) : 0}%`,
                    background: isPos ? 'var(--bull)' : 'var(--bear)',
                    marginLeft: isPos ? 0 : 'auto',
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
};

// ── Allocation breakdown ──────────────────────────────────────────────────────

const AllocationBreakdown: React.FC = () => {
  const positions = useStore(selectPositions);

  if (positions.length === 0) return null;

  const bySymbol: Record<string, { long: number; short: number }> = {};
  for (const p of positions) {
    const row = (bySymbol[p.symbol] ??= { long: 0, short: 0 });
    const notional = p.size * p.current_price;
    // F5-02: a 'buy' position was counted as short exposure here.
    if (positionSide(p) === 'long') row.long  += notional;
    else                   row.short += notional;
  }

  const totalNotional = Object.values(bySymbol).reduce((acc, v) => acc + v.long + v.short, 0);
  const slices = Object.entries(bySymbol).map(([label, { long, short }]) => ({
    label,
    value: long + short,
    pct: totalNotional > 0 ? ((long + short) / totalNotional) * 100 : 0,
  }));

  return (
    <Panel title="Allocation by Symbol">
      <div className="flex flex-col gap-4">
        <AllocationPie slices={slices} />
        <div className="flex flex-col gap-2">
          {slices.map(({ label, value, pct }, i) => (
            <div key={label} className="flex items-center gap-3">
              <span className="w-2.5 h-2.5 rounded-sm flex-shrink-0" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
              <span className="text-[12px] font-semibold text-slate-200 w-20 flex-shrink-0">{label}</span>
              <div className="flex-1 h-1.5 rounded bg-[var(--surface)] overflow-hidden">
                <div className="h-1.5 rounded transition-all" style={{ width: `${pct}%`, background: PIE_COLORS[i % PIE_COLORS.length] }} />
              </div>
              <span className="text-[11px] text-slate-400 tabular-nums w-12 text-right">{pct.toFixed(1)}%</span>
              <span className="text-[11px] text-slate-500 tabular-nums w-24 text-right">
                ${value.toLocaleString('en-US', { maximumFractionDigits: 0 })}
              </span>
            </div>
          ))}
        </div>
      </div>
    </Panel>
  );
};

// ── Page ──────────────────────────────────────────────────────────────────────

const Portfolio: React.FC = () => {
  const equityQuery = useEquityCurve();
  const accountQuery = useAccount();
  const performanceQuery = usePerformanceSummary();
  const positionsQuery = usePositions();
  const positions = useStore(selectPositions);
  const equityHistory = useStore(selectEquityCurve);
  const feedLive = useStore(selectFeedLive);
  const toast = useToast();
  const [exportState, setExportState] = useState<{ kind: 'idle' | 'loading' | 'success' | 'refusal' | 'error'; message?: string }>({ kind: 'idle' });

  const equityPoints = useMemo(() =>
    (equityHistory ?? []).map((p) => ({ t: new Date(p.timestamp).getTime() / 1000, v: p.equity })),
    [equityHistory],
  );

  const handleExport = async () => {
    setExportState({ kind: 'loading', message: 'Exporting trade history…' });
    try {
      const res = await tradingApi.trades(1000);
      const raw = res.data as TradeRecord[] | { trades: TradeRecord[] };
      const trades = Array.isArray(raw) ? raw : (raw?.trades ?? []);
      if (trades.length === 0) {
        setExportState({ kind: 'refusal', message: 'Export refused: there are no completed trades to export.' });
        toast.warning('No trades to export.');
        return;
      }
      const headers = ['id','symbol','side','quantity','entry_price','exit_price','pnl','opened_at','closed_at'];
      const csv = [
        headers.join(','),
        ...trades.map(t =>
          headers.map(h => JSON.stringify((t as unknown as Record<string, unknown>)[h] ?? '')).join(',')
        ),
      ].join('\n');
      const blob = new Blob([csv], { type: 'text/csv' });
      const url  = URL.createObjectURL(blob);
      const a    = document.createElement('a');
      a.href = url; a.download = `hopefx-trades-${new Date().toISOString().slice(0,10)}.csv`;
      a.click(); URL.revokeObjectURL(url);
      setExportState({ kind: 'success', message: `Export complete: ${trades.length} trade${trades.length === 1 ? '' : 's'} downloaded.` });
      toast.success('Trade history exported.');
    } catch (err) {
      const message = extractApiError(err, 'please try again');
      setExportState({ kind: 'error', message: `Export failed — ${message}` });
      toast.error('Export failed. Please try again.');
    }
  };

  return (
    <PageShell
      title="Portfolio"
      icon={Briefcase}
      subtitle="Balances, equity curve, allocation, and trade history"
      breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Portfolio' },
        ]}
      actions={
          // Cross-links move to the related-pages footer; the header keeps
          // only the control that acts on this page.
          <button
            onClick={handleExport}
            disabled={exportState.kind === 'loading'}
            aria-busy={exportState.kind === 'loading'}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-[11px]
                       font-semibold bg-accent-soft text-[var(--link)] ring-1 ring-inset ring-accent
                       cursor-pointer transition-colors duration-150 hover:bg-[rgb(var(--info-rgb)/0.3)]
                       focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
          >
            <Download size={13} strokeWidth={1.75} aria-hidden />
            {exportState.kind === 'loading' ? 'Exporting…' : 'Export CSV'}
          </button>
        }
      width="standard" related={[
          { to: '/trade',           label: 'Trading ticket',  hint: 'Open or close a position',           icon: Zap },
          { to: '/performance',     label: 'Performance',     hint: 'Sharpe, drawdown, equity curve',      icon: Trophy },
          { to: '/pnl',             label: 'P&L breakdown',   hint: 'Where the money came from',           icon: LineChart },
          { to: '/journal',         label: 'Trade journal',   hint: 'Notes and mistakes per trade',        icon: BookOpen },
          { to: '/risk-calculator', label: 'Risk calculator', hint: 'Size the next position',              icon: Shield },
          { to: '/watchlist',       label: 'Watchlist',       hint: 'Instruments you are following',       icon: Radar },
        ]}
    >
      {exportState.kind !== 'idle' && <div role={exportState.kind === 'error' ? 'alert' : 'status'} className={cn(
        'mb-3 rounded-lg border px-4 py-3 text-[12px]',
        exportState.kind === 'success' ? 'border-[var(--bull)]/30 text-[var(--bull)] bg-[var(--raised)]' :
        exportState.kind === 'refusal' ? 'border-[var(--warn)]/30 text-[var(--warn)] bg-[var(--raised)]' :
        exportState.kind === 'error' ? 'border-[var(--bear)]/30 text-[var(--bear)] bg-[var(--raised)]' :
        'border-[var(--border)] text-slate-400 bg-[var(--raised)]',
      )}>{exportState.message}</div>}
      {/* Balances, P&L and allocation below are all last-received values. Say
          so when they have stopped being refreshed (F1-02). */}
      <LiveFeedNotice live={feedLive} what="balances and P&amp;L" />

      <AccountSummary query={accountQuery} />

      <QueryStateNotice label="equity curve" query={equityQuery} empty={equityHistory.length === 0 ? <div className="text-[12px] text-slate-500">No equity observations yet. The curve will appear after the first account snapshot.</div> : undefined} />
      {!equityQuery.isLoading && (!equityQuery.isError || equityHistory.length > 0) && equityHistory.length > 0 && <EquityCurveChart />}

      {/* Drawdown chart */}
      {equityPoints.length >= 2 && (
        <Panel title="Drawdown">
          <DrawdownChart equityPoints={equityPoints} />
        </Panel>
      )}

      {/* The book as a place: the same positions the table below lists, as records you can open
          four levels deep (position → prices → protection → why nothing stops it). It sits above
          the table rather than replacing it — the table is for scanning, this is for inspecting. */}
      <Panel title="Open Positions — spatial record view">
        <QueryStateNotice label="positions" query={positionsQuery} />
        {!positionsQuery.isLoading && (!positionsQuery.isError || positions.length > 0) && <PositionsWorkspace />}
      </Panel>

      <PerformanceMetrics query={performanceQuery} />
      <SymbolPnLSparklines />
      <AllocationBreakdown />
      {!positionsQuery.isLoading && <PositionsTable />}
      <TradeHistory />

      <CrossLinkBar title="Related" links={[
        { label: 'AI Charts',       href: '/ai-chart',        icon: TrendingUp, color: 'var(--link)' },
        { label: 'Performance',     href: '/performance',     icon: BarChart3, color: 'var(--gain)' },
        { label: 'P&L Dashboard',   href: '/pnl',             icon: Banknote, color: 'var(--warn)' },
        { label: 'Risk Calculator', href: '/risk-calculator', icon: Shield, color: 'var(--loss)' },
        { label: 'Trade Journal',   href: '/journal',         icon: NotebookPen, color: 'var(--ai-model)' },
        { label: 'Watchlist',       href: '/watchlist',       icon: Eye, color: 'var(--focus)' },
      ]} />

    </PageShell>
  );
};

export default Portfolio;
