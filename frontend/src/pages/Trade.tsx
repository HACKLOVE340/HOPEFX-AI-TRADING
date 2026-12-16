/**
 * Trade page — real-time multi-symbol price board with integrated order entry.
 *
 * Layout:
 *   - Account metrics bar
 *   - Symbol selector strip (live bid/ask/mid/change% + sparkline per symbol)
 *   - Order entry (left) + Symbol positions (right)
 *   - Bottom tabbed section: All Positions | Trade History
 *
 * Data sources:
 *   1. Live WebSocket feed → Zustand store (prices, priceHistory, positions)
 *   2. REST polling fallback via usePositions / useAccount
 *   3. TanStack Query for trade history
 *
 * Wires to:
 *   POST   /api/trading/orders
 *   GET    /api/trading/trades
 *   DELETE /api/trading/positions/{id}
 *   DELETE /api/trading/positions
 */

import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useCallback, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation, Link, useSearchParams } from 'react-router-dom';
import { useConfirm } from '../components/ConfirmDialog';
import { useToast } from '../components/Toast';
import { useFlashHighlight } from '../hooks/useFlashHighlight';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { useStore, selectWsStatus, useHasHydrated, selectIsAuth, selectSignals, selectRiskSnapshot, selectFeedLive } from '../store';

const TRADE_CROSS_LINKS = [
  { label: 'Trading Terminal', href: '/terminal',       icon: Monitor, color: 'var(--link)' },
  { label: 'Dashboard',        href: '/dashboard',      icon: BarChart3, color: 'var(--focus)' },
  { label: 'Watchlist',        href: '/watchlist',      icon: Eye,  color: 'var(--gain)' },
  { label: 'Risk Calculator',  href: '/risk-calculator',icon: Shield,  color: 'var(--warn)' },
  { label: 'Trade Journal',    href: '/journal',        icon: NotebookPen, color: 'var(--ai-model)' },
  { label: 'Copy Trading',     href: '/copy-trading',   icon: Repeat, color: 'var(--degraded)' },
];
import { usePositions, useAccount } from '../hooks/useOrchestratorData';
import { tradingApi } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useInstrumentSpecs';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import { LiveApprovalRequests } from '../components/panels/LiveApprovalRequests';
import { PositionsTable } from '../components/panels/PositionsTable';
import { Sparkline } from '../components/ui/Sparkline';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { cn, fmtPrice, fmtPnl, fmtDateTime, extractApiError, fmtMarginLevel, marginLevelIsSafe, sameSymbol, describeCloseAll, positionSide } from '../lib/utils';
import type { PriceTick } from '../types';
import { AlertTriangle, BarChart3, Briefcase, CandlestickChart, Eye, Monitor, NotebookPen, Repeat, Shield, X } from 'lucide-react';
// ── Constants ─────────────────────────────────────────────────────────────────

// The strip's universe is the server's catalogue, filtered to tickers that map
// cleanly to BASE/QUOTE, via `useTradeableSymbols` (ADR 0044). This page carried
// a hand-copied list of twelve for the same reason every duplicated list in this
// codebase did — it was written before the question "what can I trade?" had an
// answer the client could read — and a hand copy is a claim that goes stale the
// day the catalogue moves. The offline default lives beside the hook and is
// verified against the catalogue, order included, by
// `tests/unit/test_instrument_specs_match_the_frontend.py`.

// ── Types ─────────────────────────────────────────────────────────────────────

interface ClosedTrade {
  id: string;
  symbol: string;
  side: string;
  size: number;
  entry_price: number;
  exit_price: number;
  realized_pnl: number;
  opened_at: string;
  closed_at: string;
  duration_minutes?: number;
}

// ── Symbol card ───────────────────────────────────────────────────────────────

interface SymbolCardProps {
  symbol:   string;
  tick:     PriceTick | undefined;
  history:  PriceTick[];
  selected: boolean;
  onClick:  () => void;
}

const SymbolCard: React.FC<SymbolCardProps> = ({ symbol, tick, history, selected, onClick }) => {
  const change    = tick?.change_pct ?? 0;
  const isUp      = change >= 0;
  const sparkData = history.slice(-40).map((t) => t.mid);
  const flash     = useFlashHighlight(tick?.mid);

  return (
    <button
      onClick={onClick}
      style={{ background: selected ? undefined : flash, transition: 'background 0.4s ease' }}
      className={cn(
        'hover-lift flex flex-col gap-1.5 px-3 py-2.5 rounded-lg border text-left transition-all',
        'min-w-[148px] flex-shrink-0',
        selected
          ? 'bg-accent-soft border-accent shadow-[0_0_0_1px_var(--info)]'
          : 'bg-[var(--surface)] border-[var(--border)] hover:border-[var(--border-strong)]',
      )}
    >
      {/* Symbol + change badge */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12px] font-bold text-[var(--text-strong)] tracking-wide">{symbol}</span>
        {tick && (
          <span
            className={cn(
              'text-[10px] font-semibold px-1.5 py-0.5 rounded',
              isUp ? 'bg-[var(--raised)] text-[var(--bull)]' : 'bg-[var(--raised)] text-[var(--bear)]',
            )}
          >
            {isUp ? '+' : ''}{change.toFixed(2)}%
          </span>
        )}
      </div>

      {/* Mid price — prominent */}
      {tick ? (
        <span className="text-[15px] font-bold tabular-nums text-[var(--text-strong)] leading-none">
          {fmtPrice(tick.mid)}
        </span>
      ) : (
        <span className="text-[12px] text-[var(--text-muted)]">No feed</span>
      )}

      {tick?.paper_only && (
        <span className="text-[9px] text-amber-400 uppercase">Paper reference · not live</span>
      )}
      {/* Bid / Ask / Spread row */}
      {tick && (
        <div className="flex gap-3 text-[10px] tabular-nums">
          <div className="flex flex-col gap-0.5">
            <span className="text-[8px] text-[var(--text-muted)] uppercase">Bid</span>
            <span className="text-loss font-semibold">{fmtPrice(tick.bid)}</span>
          </div>
          <div className="flex flex-col gap-0.5">
            <span className="text-[8px] text-[var(--text-muted)] uppercase">Ask</span>
            <span className="text-[var(--bull)] font-semibold">{fmtPrice(tick.ask)}</span>
          </div>
          <div className="flex flex-col gap-0.5">
            <span className="text-[8px] text-[var(--text-muted)] uppercase">Sprd</span>
            <span className="text-[var(--text-muted)]">{fmtPrice(tick.ask - tick.bid, 3)}</span>
          </div>
        </div>
      )}

      {/* Sparkline */}
      {sparkData.length >= 2 && (
        <Sparkline data={sparkData} width={132} height={22} />
      )}
    </button>
  );
};

// ── Broker status banner ──────────────────────────────────────────────────────
// Shown when the account endpoint returns no balance (broker still starting up).

const BrokerStatusBanner: React.FC = () => {
  const account  = useStore((s) => s.account);
  // F10-01: `selectFeedLive`, not `wsStatus`. A stalled socket stays
  // 'connected', so this banner was suppressed during the outage it describes.
  const feedLive = useStore(selectFeedLive);

  // Only show when we have no account data AND the feed is not delivering
  // (avoids flash during normal load)
  if (account || feedLive) return null;

  return (
    <div className="flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[color-mix(in_srgb,var(--warn)_12%,var(--surface))] border border-[color-mix(in_srgb,var(--warn)_40%,transparent)] text-[11px]">
      <span className="text-warn font-bold"><AlertTriangle size="1em" aria-hidden /></span>
      <span className="text-warn font-semibold">
        Paper trading broker is initialising — orders will be accepted once ready.
        The account bar will populate automatically.
      </span>
    </div>
  );
};

// ── Account bar ───────────────────────────────────────────────────────────────

const AccountBar: React.FC = () => {
  const { data: account } = useAccount();
  const wsStatus = useStore(selectWsStatus);
  // F10-01: "live" must describe the feed, not the socket — the same defect
  // fixed in Dashboard's WsBadge, surviving here because this page is a
  // near-duplicate of it and nobody knew the badge existed three times.
  const feedLive = useStore(selectFeedLive);

  if (!account) return null;

  const equity     = account.equity      ?? account.balance ?? 0;
  const balance    = account.balance     ?? 0;
  const margin     = account.margin_used ?? 0;
  const freeMargin = account.margin_free ?? (equity - margin);
  const pnl        = account.total_pnl   ?? 0;

  return (
    <div className="grid grid-cols-2 xs:grid-cols-3 sm:flex sm:flex-wrap gap-x-4 gap-y-2 px-3 sm:px-4 py-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-[11px]">
      {[
        { label: 'Balance',      value: `$${balance.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,    color: 'text-[var(--text-strong)]' },
        { label: 'Equity',       value: `$${equity.toLocaleString('en-US',  { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,    color: 'text-[var(--text-strong)]' },
        { label: 'Free Margin',  value: `$${freeMargin.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`, color: 'text-[var(--text)]' },
        {
          label: 'Unrealized P&L',
          value: `${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)}`,
          color: pnl >= 0 ? 'text-[var(--bull)]' : 'text-[var(--bear)]',
        },
        {
          label: 'Margin Level',
          value: fmtMarginLevel(account.margin_level, account.margin_used),
          color:
            marginLevelIsSafe(account.margin_level) ? 'text-[var(--bull)]' :
            (account.margin_level ?? 300) > 100 ? 'text-warn' : 'text-[var(--bear)]',
        },
      ].map(({ label, value, color }) => (
        <div key={label} className="flex flex-col gap-0.5">
          <span className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">{label}</span>
          <span className={cn('font-semibold tabular-nums', color)}>{value}</span>
        </div>
      ))}

      <div className="ml-auto flex items-center gap-1.5">
        <span
          className={cn(
            'w-1.5 h-1.5 rounded-full',
            feedLive ? 'bg-[var(--bull)] animate-pulse' : 'bg-warn',
          )}
        />
        <span className="text-[10px] text-[var(--text-muted)] capitalize">
          {feedLive ? 'live'
            : wsStatus === 'connected' ? 'stalled'
            : wsStatus === 'connecting' ? 'connecting…' : 'REST fallback'}
        </span>
      </div>
    </div>
  );
};

// ── Trade history table ────────────────────────────────────────────────────────

function TradeHistoryTab() {
  const userId   = useStore((s) => s.user?.id);
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();

  const { data, isPending, isError, error } = useQuery<ClosedTrade[]>({
    queryKey: ['recent-trades-tab', userId],
    queryFn: async () => {
      const r   = await tradingApi.trades({ limit: 30 });
      const raw = r.data as ClosedTrade[] | { trades?: ClosedTrade[] };
      return Array.isArray(raw) ? raw : (raw.trades ?? []);
    },
    enabled:         hydrated && isAuth,
    refetchInterval: 30_000,
    staleTime:       15_000,
    // T-10: an HTTP answer (4xx/5xx, 503 included) is the server's verdict —
    // show it now rather than sit on a skeleton through the app-wide 503
    // retries (2 s + 4 s + 8 s). Only a request that got no answer retries.
    retry: (failureCount, err) =>
      !(err as { response?: unknown })?.response && failureCount < 2,
  });

  // isPending (not isLoading): a query that has not been allowed to run yet
  // has no data either, and must not read as "No closed trades yet".
  if (isError) return (
    <div role="alert" className="p-4 text-[11px] text-[var(--bear)]">
      Failed to load trade history: {extractApiError(error, 'no response from the server')}
    </div>
  );
  if (isPending) return <div className="p-4"><PanelSkeleton rows={5} /></div>;
  if (!data?.length) return (
    <div className="flex items-center justify-center h-20 text-[var(--text-muted)] text-[12px]">
      No closed trades yet
    </div>
  );

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[11px]">
        <thead>
          <tr className="border-b border-[var(--border)]">
            {['Symbol','Side','Size','Entry','Exit','P&L','Opened','Closed','Duration'].map((h) => (
              <th
                key={h}
                className="px-3 py-2 text-left text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap"
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((t) => {
            const isLong = positionSide(t) === 'long';  // F5-02
            const pnlPos = t.realized_pnl >= 0;
            return (
              <tr key={t.id} className="border-b border-[var(--surface)] hover:bg-[var(--border)]/30 transition-colors">
                <td className="px-3 py-2 font-semibold text-[var(--text-strong)] whitespace-nowrap">{t.symbol}</td>
                <td className="px-3 py-2">
                  <span className={cn(
                    'px-1.5 py-0.5 rounded text-[10px] font-bold uppercase',
                    isLong ? 'bg-[var(--raised)] text-[var(--bull)]' : 'bg-[var(--raised)] text-[var(--bear)]',
                  )}>
                    {isLong ? '▲ Long' : '▼ Short'}
                  </span>
                </td>
                <td className="px-3 py-2 tabular-nums text-[var(--text)]">{t.size}</td>
                <td className="px-3 py-2 tabular-nums text-[var(--text)]">{fmtPrice(t.entry_price)}</td>
                <td className="px-3 py-2 tabular-nums text-[var(--text)]">{fmtPrice(t.exit_price)}</td>
                <td className="px-3 py-2">
                  <span className={cn('font-semibold tabular-nums', pnlPos ? 'text-[var(--bull)]' : 'text-[var(--bear)]')}>
                    {fmtPnl(t.realized_pnl)}
                  </span>
                </td>
                <td className="px-3 py-2 text-[var(--text-muted)] whitespace-nowrap">{fmtDateTime(t.opened_at)}</td>
                <td className="px-3 py-2 text-[var(--text-muted)] whitespace-nowrap">{fmtDateTime(t.closed_at)}</td>
                <td className="px-3 py-2 text-[var(--text-muted)] tabular-nums">
                  {t.duration_minutes != null ? `${t.duration_minutes}m` : '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ── AI Signal panel for selected symbol ──────────────────────────────────────

const AISignalPanel: React.FC<{ symbol: string }> = ({ symbol }) => {
  const signals = useStore(selectSignals);
  const symSignals = signals
    .filter((s) => sameSymbol(s.symbol, symbol) && s.status === 'active')
    .slice(0, 3);

  if (symSignals.length === 0) {
    return (
      <div className="flex items-center justify-center h-16 text-[var(--text-muted)] text-[11px]">
        No active AI signals for {symbol}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {symSignals.map((sig) => {
        const isLong = sig.direction === 'long';
        const conf   = (sig.confidence ?? 0) * 100;
        return (
          <div key={sig.id} className="flex items-center gap-3 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <span className={cn(
              'text-[10px] font-bold px-2 py-0.5 rounded uppercase',
              isLong ? 'bg-[var(--raised)] text-[var(--bull)]' : 'bg-[var(--raised)] text-[var(--bear)]',
            )}>
              {isLong ? '▲ Long' : '▼ Short'}
            </span>
            <div className="flex flex-col gap-0.5 flex-1 min-w-0">
              <div className="flex gap-3 text-[10px] tabular-nums">
                <span className="text-[var(--text-muted)]">Entry <span className="text-[var(--text)]">{fmtPrice(sig.entry_price)}</span></span>
                <span className="text-loss">SL {fmtPrice(sig.stop_loss)}</span>
                <span className="text-[var(--bull)]">TP {fmtPrice(sig.take_profit)}</span>
              </div>
              <div className="flex items-center gap-2">
                <div className="flex-1 h-1 rounded bg-[var(--border)]">
                  <div
                    className="h-1 rounded transition-all"
                    style={{
                      width: `${conf}%`,
                      background: conf >= 75 ? 'var(--bull)' : conf >= 55 ? 'var(--warn)' : 'var(--bear)',
                    }}
                  />
                </div>
                <span className="text-[10px] text-[var(--text-muted)] tabular-nums">{conf.toFixed(0)}%</span>
                <span className="text-[10px] text-[var(--text-muted)]">{sig.model}</span>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

// ── Risk bar ──────────────────────────────────────────────────────────────────

const RiskBar: React.FC = () => {
  const risk = useStore(selectRiskSnapshot);
  if (!risk) return null;

  const items = [
    { label: 'Daily Loss', value: risk.daily_loss_pct != null ? `${risk.daily_loss_pct.toFixed(2)}%` : '—', warn: (risk.daily_loss_pct ?? 0) > 3 },
    { label: 'Max DD',     value: risk.max_drawdown_pct != null ? `${risk.max_drawdown_pct.toFixed(2)}%` : '—', warn: (risk.max_drawdown_pct ?? 0) > 8 },
    { label: 'Open Risk',  value: risk.open_risk_pct != null ? `${risk.open_risk_pct.toFixed(2)}%` : '—', warn: (risk.open_risk_pct ?? 0) > 5 },
    { label: 'Kill Switch', value: risk.kill_switch_active ? 'ACTIVE' : 'Off', warn: !!risk.kill_switch_active },
  ];

  return (
    <div className="grid grid-cols-2 xs:grid-cols-3 sm:flex sm:flex-wrap gap-x-4 gap-y-2 px-3 sm:px-4 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-[11px]">
      {items.map(({ label, value, warn }) => (
        <div key={label} className="flex flex-col gap-0.5">
          <span className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">{label}</span>
          <span className={cn('font-semibold tabular-nums', warn ? 'text-[var(--bear)]' : 'text-[var(--text)]')}>{value}</span>
        </div>
      ))}
    </div>
  );
};

// ── Bottom section (tabbed) ───────────────────────────────────────────────────

type BottomTab = 'all-positions' | 'history';

function BottomSection() {
  const [tab, setTab] = useState<BottomTab>('all-positions');

  const tabs: { id: BottomTab; label: string }[] = [
    { id: 'all-positions', label: 'All Positions' },
    { id: 'history',       label: 'Trade History' },
  ];

  return (
    <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg overflow-hidden">
      <div className="flex items-center gap-1 px-3 py-2 border-b border-[var(--border)]">
        {tabs.map(({ id, label }) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={cn(
              'px-3 py-1 rounded text-[11px] font-semibold border transition-colors',
              tab === id
                ? 'bg-accent-soft border-accent text-[var(--link)]'
                : 'bg-transparent border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)]',
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <div>
        {tab === 'all-positions' && <PositionsTable />}
        {tab === 'history'       && <TradeHistoryTab />}
      </div>
    </div>
  );
}

// ── Keyboard shortcut hint bar ────────────────────────────────────────────────

const KeyboardHints: React.FC = () => (
  <div className="flex flex-wrap gap-3 px-3 py-1.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[10px] text-[var(--text-muted)]">
    {[
      // Digits select from the catalogue-derived strip, of which only the first
      // nine are reachable by a single keypress — the hint once said 1–6 while
      // twelve were listed, which is what a hand-maintained count buys you.
      ['1–9', 'Select symbol'],
      // B and S pre-select a side in the order ticket. They do NOT place an
      // order; labelling them "Buy market" on a live trading terminal claimed a
      // keystroke would execute.
      ['B', 'Pre-fill buy'],
      ['S', 'Pre-fill sell'],
      ['Esc', 'Cancel / deselect'],
      ['Cmd+K', 'Command palette'],
    ].map(([key, desc]) => (
      <span key={key} className="flex items-center gap-1">
        <kbd className="px-1.5 py-0.5 rounded bg-[var(--border)] text-[var(--text-dim)] font-mono text-[9px]">{key}</kbd>
        <span>{desc}</span>
      </span>
    ))}
  </div>
);

// ── Page ──────────────────────────────────────────────────────────────────────

const Trade: React.FC = () => {
  const location    = useLocation();
  const signalState = (location.state as { signal?: {
    symbol?: string; direction?: string;
    entry_price?: number; stop_loss?: number; take_profit?: number; quantity?: number;
  } } | null)?.signal;

  const [searchParams] = useSearchParams();
  const urlSymbol = (searchParams.get('symbol') || '').toUpperCase().replace('_', '/');
  const { symbols, failed } = useTradeableSymbols();
  const [selectedSymbol, setSelectedSymbol] = useState(
    symbols.includes(urlSymbol) ? urlSymbol : (signalState?.symbol ?? 'XAU/USD'),
  );

  // Deep link (price-ticker drill-down): arriving with ?symbol= while already
  // mounted must still switch the instrument. ?side= (order-book level pick)
  // pre-selects the side the way the B/S keys do — it never places an order.
  // A `signalState.symbol` the strip does not list is passed through untouched:
  // the form owns validity, the strip only decides which card is highlighted.
  useEffect(() => {
    if (symbols.includes(urlSymbol)) setSelectedSymbol(urlSymbol);
    const urlSide = (searchParams.get('side') || '').toLowerCase();
    if (urlSide === 'buy' || urlSide === 'sell') setPendingSide(urlSide);
  }, [urlSymbol, searchParams, symbols]);
  const [closingAll, setClosingAll]         = useState(false);
  const [pendingSide, setPendingSide]       = useState<'buy' | 'sell' | null>(null);
  const prices      = useStore((s) => s.prices);
  const positions   = useStore((s) => s.positions);
  const allHistory  = useStore((s) => s.priceHistory);
  const qc          = useQueryClient();
  const confirm     = useConfirm();
  const toast       = useToast();

  usePositions();

  const handleCloseAll = useCallback(async () => {
    // State the magnitude, not the category. "Every open position" is
    // something a trader cannot check before agreeing to it — they are not told
    // how many, which symbols, or what P&L they are about to realise. Shared
    // with PositionsTable so the two confirmations cannot drift (S10-03).
    const ok = await confirm({
      title:        'Close all positions?',
      description:  describeCloseAll(positions),
      confirmLabel: 'Close All',
      variant:      'danger',
    });
    if (!ok) return;
    setClosingAll(true);
    try {
      await tradingApi.closeAllPositions();
      await qc.invalidateQueries({ queryKey: ['positions'] });
      void qc.invalidateQueries({ queryKey: ['account'] });
      void qc.invalidateQueries({ queryKey: ['trades'] });
      void qc.invalidateQueries({ queryKey: ['recent-trades-tab'] });
      void qc.invalidateQueries({ queryKey: ['performance'] });
      toast.success('All positions closed.');
    } catch (e: unknown) {
      toast.error(extractApiError(e, 'Failed to close positions.'));
    } finally {
      setClosingAll(false);
    }
  }, [confirm, positions, qc, toast]);

  // ── Keyboard shortcuts ──────────────────────────────────────────────────────
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      // Ignore when typing in an input/textarea
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;

      // Digits 1–9 select a symbol by index. `parseInt` is deliberately bounded
      // to a single character: without it, any key parsing as a number could
      // index the list.
      if (!/^[1-9]$/.test(e.key)) {
        switch (e.key.toLowerCase()) {
          case 'b': setPendingSide('buy');  break;
          case 's': setPendingSide('sell'); break;
          case 'escape': setPendingSide(null); break;
        }
        return;
      }
      const idx = parseInt(e.key, 10) - 1;
      const sym = symbols[idx];
      // Bind then guard: the bounds check does not narrow symbols[idx] for the
      // compiler (audit #38).
      if (sym) setSelectedSymbol(sym);
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [symbols]);

  return (
    <PageShell
      title="Trade"
      icon={CandlestickChart}
      subtitle="Real-time execution — market, limit and stop orders"
      breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Trade' },
        ]}
      actions={
          <div className="flex flex-wrap items-center gap-1.5">
            <Link
              to="/watchlist"
              className="flex items-center px-2.5 py-1.5 rounded text-[11px] font-semibold bg-[var(--surface)] border border-accent-soft text-[var(--focus)] hover:bg-[var(--surface-hover)] transition-colors min-h-[36px]"
              style={{ textDecoration: 'none' }}
            >
              <Eye size="1em" aria-hidden /> <span className="hidden xs:inline ml-1">Watchlist</span>
            </Link>
            <Link
              to="/portfolio"
              className="flex items-center px-2.5 py-1.5 rounded text-[11px] font-semibold bg-[var(--surface)] border border-[var(--ai-model)] text-[var(--ai-model)] hover:bg-[var(--surface-hover)] transition-colors min-h-[36px]"
              style={{ textDecoration: 'none' }}
            >
              <Briefcase size="1em" aria-hidden /> <span className="hidden xs:inline ml-1">Portfolio</span>
            </Link>
            <Link
              to="/risk-calculator"
              className="flex items-center px-2.5 py-1.5 rounded text-[11px] font-semibold bg-[var(--raised)] border border-[var(--border-strong)] text-[var(--text-dim)] hover:bg-[var(--border-strong)]/40 transition-colors min-h-[36px]"
              style={{ textDecoration: 'none' }}
            >
              <Shield size="1em" aria-hidden /> <span className="hidden xs:inline ml-1">Risk Calc</span>
            </Link>
            <button
              onClick={handleCloseAll}
              disabled={closingAll}
              className="flex items-center px-2.5 py-1.5 rounded text-[11px] font-bold bg-[var(--raised)] border border-[var(--bear)]/30 text-[var(--bear)] hover:bg-[var(--raised)] transition-colors disabled:opacity-50 min-h-[36px]"
            >
              {closingAll ? 'Closing…' : <><X size="1em" aria-hidden="true" /> Close All</>}
            </button>
          </div>
        }
      width="standard"
    >



      {/* Broker readiness banner — shown only when broker is still starting */}
      <BrokerStatusBanner />

      {/* Account metrics */}
      <AccountBar />

      {/* Risk bar */}
      <RiskBar />

      {/* Keyboard shortcut hints */}
      <KeyboardHints />

      {/* Catalogue provenance — F1-01: the offline list must not render like a
          fact. Every other read on this page degrades loudly; the strip was the
          one surface that could silently show the built-in twelve as if the
          server had answered. When the catalogue could not be read, say so
          beside the cards it affects. */}
      {failed && (
        <div className="flex items-center gap-2 px-3 py-1.5 rounded bg-[color-mix(in_srgb,var(--warn)_12%,var(--surface))] border border-[color-mix(in_srgb,var(--warn)_40%,transparent)] text-[10px]">
          <span className="text-warn font-bold"><AlertTriangle size="1em" aria-hidden /></span>
          <span className="text-warn font-semibold">
            Instrument catalogue unreachable — showing the built-in list; the live set may differ.
          </span>
        </div>
      )}

      {/* Symbol selector strip — digits 1–9 select via keyboard */}
      <div className="stagger flex gap-2 overflow-x-auto pb-1 scrollbar-thin scrollbar-thumb-[var(--border)]">
        {symbols.map((sym, _i) => (
          <SymbolCard
            key={sym}
            symbol={sym}
            tick={prices[sym]}
            history={allHistory[sym] ?? []}
            selected={selectedSymbol === sym}
            onClick={() => setSelectedSymbol(sym)}
          />
        ))}
      </div>

      {/* Order entry + symbol positions + AI signals */}
      <div className="grid grid-cols-1 lg:grid-cols-[380px_1fr] gap-4 items-start">
        <OrderEntryForm
          symbol={selectedSymbol}
          defaultSide={
            pendingSide ??
            (signalState?.direction === 'SELL' ? 'sell' : signalState?.direction === 'BUY' ? 'buy' : undefined)
          }
          defaultLimitPx={signalState?.entry_price ? String(signalState.entry_price) : undefined}
          defaultSl={signalState?.stop_loss ? String(signalState.stop_loss) : undefined}
          defaultTp={signalState?.take_profit ? String(signalState.take_profit) : undefined}
          defaultQty={signalState?.quantity ? signalState.quantity.toFixed(2) : undefined}
          onOrderPlaced={() => {
            setPendingSide(null);
            void qc.invalidateQueries({ queryKey: ['positions'] });
            void qc.invalidateQueries({ queryKey: ['account'] });
            void qc.invalidateQueries({ queryKey: ['performance'] });
          }}
        />
        <div className="flex flex-col gap-4">
          <PositionsTable symbol={selectedSymbol} />
          <LiveApprovalRequests symbol={selectedSymbol} />
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg p-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-2">
              AI Signals — {selectedSymbol}
            </div>
            <AISignalPanel symbol={selectedSymbol} />
          </div>
        </div>
      </div>

      {/* Bottom: all positions + trade history tabs */}
      <BottomSection />

      <CrossLinkBar links={TRADE_CROSS_LINKS} title="Related" style={{ marginTop: 'var(--space-24)' }} />
    </PageShell>
  );
};

export { BottomSection as TradeBottomSection };
export default Trade;
