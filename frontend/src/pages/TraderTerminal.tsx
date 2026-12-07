/**
 * TraderTerminal — the trader's home workspace.
 *
 * Chosen design (docs/design/trader-workspace-example.png): chart-first, with the
 * order ticket, order book and signal beside it, and the working book underneath.
 *
 * Everything the former dashboard showed is still here. The sections are the
 * dashboard's own components, imported rather than copied, so a fix made to a
 * panel applies in both places. The terminal adds the things a trader works with
 * minute to minute: a candle chart with timeframes, the order ticket and order
 * book beside it, and a status strip that states the trading mode, feed freshness
 * and risk headroom before anything else.
 *
 * Nothing on this page is a placeholder figure. A value that is not measured is
 * shown as a dash or an empty state with the reason.
 */

import { useTradingMode } from '../hooks/useTradingMode';
import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { extractApiError } from '../lib/utils';
import { Zap, TrendingUp, ArrowRight } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { CandleChart, type OHLCBar } from '../components/CandleChart';
import { EmptyState } from '../components';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import { OrderBookDepth } from '../components/panels/OrderBookDepth';
import { RiskHeadroomPanel } from '../components/system/RiskHeadroomPanel';
import { useOHLCV } from '../features/chart-bot/hooks/useChartData';
import {
  useStore,
  selectAccount,
  selectEquityCurve,
  selectWsStatus,
  selectFeedLive,
} from '../store';
import {
  StatCard,
  PriceTicker,
  EquityChart,
  PositionsTable,
  SignalsPanel,
  MlAccuracyCard,
  MarketRegimePanel,
  RiskSnapshotPanel,
  QuickNav,
  WsBadge,
  fmtUSD,
  fmt,
  fmtPct,
  has,
  orDash,
  WIN_RATE_GOOD_PCT,
  SHARPE_GOOD,
  DRAWDOWN_WARN_PCT,
} from './Dashboard';

const SYMBOLS = ['XAU/USD', 'XAG/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY', 'BTC/USD'] as const;
const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1d'] as const;
type Tab = 'positions' | 'equity' | 'regime' | 'risk' | 'ml' | 'navigate';
const TABS: { id: Tab; label: string }[] = [
  { id: 'positions', label: 'Positions' },
  { id: 'equity',    label: 'Equity' },
  { id: 'regime',    label: 'Market regime' },
  { id: 'risk',      label: 'Risk' },
  { id: 'ml',        label: 'ML accuracy' },
  { id: 'navigate',  label: 'Navigate' },
];

// ── Trading mode: the same source the sidebar badge uses ─────────────────────

// ── Bars: accept unix seconds or ISO strings, drop anything unusable ─────────

function toBars(raw: unknown[] | undefined): OHLCBar[] {
  if (!raw) return [];
  const out: OHLCBar[] = [];
  for (const row of raw) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    let time: number;
    if (typeof r.time === 'number') time = r.time;
    else if (typeof r.time === 'string') time = Math.floor(Date.parse(r.time) / 1000);
    else continue;
    const open = Number(r.open), high = Number(r.high), low = Number(r.low), close = Number(r.close);
    if (![time, open, high, low, close].every(Number.isFinite)) continue;
    out.push({ time, open, high, low, close });
  }
  return out.sort((a, b) => a.time - b.time);
}

// ── Status strip ─────────────────────────────────────────────────────────────

const Chip: React.FC<{ label: string; children: React.ReactNode; tone?: 'neutral' | 'warn' | 'ok' }> = ({
  label, children, tone = 'neutral',
}) => {
  const color =
    tone === 'warn' ? 'var(--warn)' : tone === 'ok' ? 'var(--gain)' : 'var(--text-strong)';
  return (
    <div
      style={{
        display: 'flex', flexDirection: 'column', gap: 'var(--space-2)', minWidth: 0,
        padding: '8px 12px', border: '1px solid var(--border)', borderRadius: 10,
        background: 'var(--surface)',
      }}
    >
      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.6 }}>
        {label}
      </span>
      <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color }}>{children}</span>
    </div>
  );
};

const StatusStrip: React.FC = () => {
  const mode = useTradingMode();
  const lastDataAt = useStore((st) => st.lastDataAt);
  const feedLive = useStore(selectFeedLive);
  const wsStatus = useStore(selectWsStatus);
  const acc = useStore(selectAccount);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const age = lastDataAt ? Math.max(0, Math.round((now - lastDataAt) / 1000)) : null;
  const stale = age !== null && age > 30;
  const modeLabel = mode === 'live' ? 'LIVE' : mode === 'paper' ? 'PAPER' : '—';
  const headroom = acc && has(acc.max_drawdown) ? DRAWDOWN_WARN_PCT - acc.max_drawdown : undefined;

  return (
    <div
      role="region"
      aria-label="Trading status"
      style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 'var(--space-10)' }}
    >
      <Chip label="Mode" tone={mode === 'live' ? 'ok' : 'warn'}>{modeLabel}</Chip>
      <Chip label="Feed" tone={feedLive && !stale ? 'ok' : 'warn'}>
        {feedLive ? (stale ? `Stalled · ${age}s` : `Live${age !== null ? ` · ${age}s` : ''}`) : 'No live feed'}
      </Chip>
      <Chip label="Connection" tone={wsStatus === 'connected' ? 'ok' : 'warn'}>
        {wsStatus === 'connected' ? 'Connected' : String(wsStatus ?? 'Offline')}
      </Chip>
      <Chip label="Drawdown headroom" tone={headroom !== undefined && headroom < 0 ? 'warn' : 'neutral'}>
        {headroom === undefined ? '—' : `${headroom.toFixed(2)} pts to ${DRAWDOWN_WARN_PCT}%`}
      </Chip>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end' }}>
        <WsBadge />
      </div>
    </div>
  );
};

/** The server's own refusal for a timeframe, when it sent one. */
function ohlcvRefusal(err: unknown): { message: string; available: string[] | null } | null {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (!detail || typeof detail !== 'object') return null;
  const d = detail as { message?: unknown; available_timeframes?: unknown };
  if (typeof d.message !== 'string' || !d.message) return null;
  const available = Array.isArray(d.available_timeframes)
    ? d.available_timeframes.filter((x): x is string => typeof x === 'string')
    : null;
  return { message: d.message, available };
}

// ── Chart panel ──────────────────────────────────────────────────────────────

const ChartPanel: React.FC<{ symbol: string }> = ({ symbol }) => {
  const [tf, setTf] = useState<(typeof TIMEFRAMES)[number]>('5m');
  const ohlcv = useOHLCV(symbol, tf, 500);
  const bars = useMemo(() => toBars(ohlcv.data as unknown[] | undefined), [ohlcv.data]);
  // The server says which timeframes it cannot serve and which it can
  // (503 `ohlcv_unavailable` with `available_timeframes`). Keep that answer so
  // the button, the empty state and the offer all say the same thing.
  const refusal = ohlcvRefusal(ohlcv.error);
  const [noData, setNoData] = useState<Record<string, string>>({});
  const [servable, setServable] = useState<string[] | null>(null);
  useEffect(() => {
    if (!refusal) return;
    setNoData((m) => (m[tf] === refusal.message ? m : { ...m, [tf]: refusal.message }));
    if (refusal.available) setServable(refusal.available);
  }, [tf, refusal?.message, refusal?.available?.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps
  const offer = (servable ?? []).filter((t): t is (typeof TIMEFRAMES)[number] =>
    (TIMEFRAMES as readonly string[]).includes(t) && t !== tf);
  const tick = useStore((st) => st.prices[symbol]);
  const feedLive = useStore(selectFeedLive);
  const price = tick?.mid;

  return (
    <section aria-label={`${symbol} chart`} className="card" style={cardStyle}>
      <header style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-12)', flexWrap: 'wrap', marginBottom: 'var(--space-10)' }}>
        <h2 style={{ ...titleStyle, margin: 0 }}>{symbol}</h2>
        <span style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>
          {price !== undefined && Number.isFinite(price) ? fmt(price, 2) : '—'}
        </span>
        {!feedLive && (
          <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--warn)' }}>REFERENCE</span>
        )}
        <div role="group" aria-label="Timeframe" style={{ display: 'flex', gap: 'var(--space-4)', marginLeft: 'auto', flexWrap: 'wrap' }}>
          {TIMEFRAMES.map((t) => (
            <button
              key={t}
              type="button"
              aria-pressed={tf === t}
              title={noData[t] ? `No data for ${t}: ${noData[t]}` : undefined}
              onClick={() => setTf(t)}
              style={{
                minHeight: 32, padding: '0 10px', borderRadius: 6, cursor: 'pointer',
                border: `1px solid ${tf === t ? 'var(--accent-edge)' : 'var(--border)'}`,
                background: tf === t ? 'var(--accent-soft)' : 'transparent',
                color: tf === t ? 'var(--link)' : 'var(--text-dim)',
                fontSize: 'var(--fs-label)', fontWeight: 700,
              }}
            >
              {t}
              {noData[t] && <span aria-hidden style={{ marginLeft: 4, color: 'var(--warn)' }}>·</span>}
            </button>
          ))}
        </div>
      </header>
      {ohlcv.isLoading ? (
        <div style={{ height: 420, display: 'grid', placeItems: 'center', color: 'var(--text-muted)' }}>Loading price history…</div>
      ) : ohlcv.isError || bars.length === 0 ? (
        <EmptyState
          icon={TrendingUp}
          title={`No ${tf} price history for ${symbol}`}
          description="The chart stays empty rather than showing another timeframe’s or instrument’s data."
          serverNote={refusal?.message ?? (ohlcv.isError ? extractApiError(ohlcv.error, 'No response from the server.') : null)}
          action={offer.length > 0 ? (
            <div style={{ display: 'flex', gap: 'var(--space-6)', flexWrap: 'wrap', justifyContent: 'center' }}>
              {offer.map((t) => (
                <button key={t} type="button" className="btn btn-secondary" onClick={() => setTf(t)}>
                  Show {t}
                </button>
              ))}
            </div>
          ) : undefined}
          compact
        />
      ) : (
        <CandleChart data={bars} height={420} />
      )}
    </section>
  );
};

// ── Page ─────────────────────────────────────────────────────────────────────

const TraderTerminal: React.FC = () => {
  const [symbol, setSymbol] = useState<(typeof SYMBOLS)[number]>('XAU/USD');
  const [tab, setTab] = useState<Tab>('positions');
  const acc = useStore(selectAccount);
  const equityHistory = useStore(selectEquityCurve);
  const feedLive = useStore(selectFeedLive);

  return (
    <PageShell
      title="Trading terminal"
      subtitle="Chart, ticket, book and the working position, in one place"
      icon={TrendingUp}
      breadcrumbs={[{ label: 'Trading' }, { label: 'Terminal' }]}
      actions={
        <Link
          to="/trade"
          style={{
            background: 'var(--accent)', border: '1px solid var(--accent-edge)', borderRadius: 8,
            color: 'var(--accent-ink)', fontSize: 'var(--fs-body)', fontWeight: 700,
            minHeight: 44, padding: '0 18px', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)',
            textDecoration: 'none',
          }}
        >
          <Zap size={15} strokeWidth={2} aria-hidden /> Full ticket
        </Link>
      }
      width="wide"
    >
      <StatusStrip />
      {!feedLive && (
        <div role="note" style={{ fontSize: 'var(--fs-label)', color: 'var(--warn)', fontWeight: 600 }}>
          No live feed. Prices below are reference values, not live quotes. Do not place orders on them.
        </div>
      )}
      <PriceTicker />

      {/* Account KPIs, the same figures and drill-downs as the dashboard. */}
      {acc && (
        <div className="stat-row-scope">
          <div className="stat-row">
            <StatCard label="Balance" to="/wallet" toHint="Wallet" value={orDash(acc.balance, (v) => '$' + fmt(v))} tier={2} />
            <StatCard label="Equity" to="/portfolio" toHint="Portfolio" value={orDash(acc.equity, (v) => '$' + fmt(v))} tier={1} />
            <StatCard label="Daily P&L" to="/pnl" toHint="the P&L breakdown" value={orDash(acc.daily_pnl, fmtUSD)} tier={2}
              positive={has(acc.daily_pnl) ? acc.daily_pnl >= 0 : undefined}
              sub={orDash(acc.daily_pnl_pct, fmtPct)} />
            <StatCard label="Total P&L" to="/pnl" toHint="the P&L breakdown" value={orDash(acc.total_pnl, fmtUSD)} tier={2}
              positive={has(acc.total_pnl) ? acc.total_pnl >= 0 : undefined} />
            <StatCard label="Win Rate" to="/journal" toHint="the trades behind it" value={orDash(acc.win_rate, (v) => v.toFixed(1) + '%')} tier={3}
              positive={has(acc.win_rate) ? acc.win_rate >= WIN_RATE_GOOD_PCT : undefined} />
            <StatCard label="Sharpe" to="/performance" toHint="risk-adjusted performance" value={orDash(acc.sharpe_ratio, (v) => v.toFixed(2))} tier={3}
              positive={has(acc.sharpe_ratio) ? acc.sharpe_ratio >= SHARPE_GOOD : undefined} />
            <StatCard label="Account DD" to="/performance" toHint="the drawdown curve" value={orDash(acc.max_drawdown, (v) => v.toFixed(2) + '%')} tier={3}
              positive={has(acc.max_drawdown) ? acc.max_drawdown < DRAWDOWN_WARN_PCT : undefined} />
            <StatCard label="Open Trades" to="/portfolio" toHint="your positions" value={orDash(acc.open_trades, String)} tier={3} />
          </div>
        </div>
      )}

      {/* Symbol switcher: drives the chart, the ticket and the book together. */}
      <div role="tablist" aria-label="Instrument" style={{ display: 'flex', gap: 'var(--space-6)', flexWrap: 'wrap' }}>
        {SYMBOLS.map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            aria-selected={symbol === s}
            onClick={() => setSymbol(s)}
            style={{
              minHeight: 36, padding: '0 14px', borderRadius: 8, cursor: 'pointer',
              border: `1px solid ${symbol === s ? 'var(--accent-edge)' : 'var(--border)'}`,
              background: symbol === s ? 'var(--accent-soft)' : 'var(--surface)',
              color: symbol === s ? 'var(--link)' : 'var(--text)',
              fontSize: 'var(--fs-body)', fontWeight: 700,
            }}
          >
            {s}
          </button>
        ))}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(300px, 380px)', gap: 'var(--space-16)', alignItems: 'start' }}>
        <ChartPanel symbol={symbol} />

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-16)' }}>
          <section aria-label="Signal" className="card" style={cardStyle}>
            <header style={headerRow}>
              <h2 style={titleStyle}>Signal</h2>
              <Link to="/ai-strategy" style={linkStyle}>AI strategy <ArrowRight size={12} aria-hidden /></Link>
            </header>
            <SignalsPanel />
          </section>
          <section aria-label="Order ticket" className="card" style={cardStyle}>
            <header style={headerRow}>
              <h2 style={titleStyle}>Order ticket</h2>
            </header>
            <OrderEntryForm symbol={symbol} />
          </section>
          <section aria-label="Order book" className="card" style={cardStyle}>
            <header style={headerRow}>
              <h2 style={titleStyle}>Order book</h2>
            </header>
            <OrderBookDepth />
          </section>
        </div>
      </div>

      {/* Working book and analysis, one tab at a time so the page stays readable. */}
      <section aria-label="Working book and analysis" className="card" style={cardStyle}>
        <div role="tablist" aria-label="Terminal panels" style={{ display: 'flex', gap: 'var(--space-4)', borderBottom: '1px solid var(--border)', marginBottom: 'var(--space-12)', flexWrap: 'wrap' }}>
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`terminal-tab-${t.id}`}
              aria-selected={tab === t.id}
              aria-controls={`terminal-panel-${t.id}`}
              onClick={() => setTab(t.id)}
              style={{
                minHeight: 40, padding: '0 14px', background: 'transparent', cursor: 'pointer',
                border: 'none', borderBottom: `2px solid ${tab === t.id ? 'var(--accent)' : 'transparent'}`,
                color: tab === t.id ? 'var(--text-strong)' : 'var(--text-dim)',
                fontSize: 'var(--fs-body)', fontWeight: 600,
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`terminal-panel-${tab}`} aria-labelledby={`terminal-tab-${tab}`}>
          {tab === 'positions' && <PositionsTable />}
          {tab === 'equity' &&
            (equityHistory.length === 0 ? (
              <EmptyState icon={TrendingUp} title="No equity history yet" description="Start trading to see your equity curve grow here." compact />
            ) : (
              <EquityChart data={equityHistory} />
            ))}
          {tab === 'regime' && <MarketRegimePanel />}
          {tab === 'risk' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-16)' }}>
              <RiskHeadroomPanel />
              <RiskSnapshotPanel />
            </div>
          )}
          {tab === 'ml' && <MlAccuracyCard />}
          {tab === 'navigate' && <QuickNav />}
        </div>
      </section>
    </PageShell>
  );
};

/* Colour, edge and glass come from the shared `.card` class (index.css), in both
   themes. Only layout lives here, so the terminal cards match every other card. */
const cardStyle: React.CSSProperties = {
  borderRadius: 12,
  padding: 'var(--space-14)',
  minWidth: 0,
};
const headerRow: React.CSSProperties = {
  display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--space-8)', marginBottom: 'var(--space-10)',
};
const titleStyle: React.CSSProperties = {
  fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', margin: 0,
};
const linkStyle: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', fontSize: 'var(--fs-label)',
  color: 'var(--link)', textDecoration: 'none', minHeight: 44,
};

export { ChartPanel as TerminalChartPanel };
export default TraderTerminal;
