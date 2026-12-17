/**
 * Bot Operations — where the trading bot is seen working.
 *
 * Measured finding this page answers (2026-10-08): the platform has every part
 * of a bot — price engine, signal engine, risk gate, paper broker, order path,
 * positions, trades — and no single screen that shows it operating. The landing
 * page counted trades that could not be found anywhere inside the app, and the
 * only way to place anything was the manual ticket.
 *
 * So this page shows the pipeline end to end, with the live state of each
 * stage: price feed → signal engine → risk gate → broker → execution → book.
 * Nothing on it is decorative. Every number comes from an endpoint, every
 * blocked stage names its reason, and the empty states say why they are empty
 * rather than dressing the absence as a result.
 *
 * Controls are role-honest. The engine pause/resume and kill switch are
 * superadmin operations server-side (`_require_superadmin`) and are rendered
 * only for a superadmin; the paper account start/stop is per-user onboarding
 * and is available to anyone. A page that offered buttons the server refuses
 * would be the dead-control shape this repository keeps finding.
 *
 * Polling is scoped to this page: one interval for status-class data, one for
 * book-class data, both suspended while the tab is hidden. That is the same
 * rule the boot sequence is being trimmed to.
 */

import { useConfirm } from '../components/ConfirmDialog';
import { CONTROL_CONFIRMS } from '../lib/controlConfirms';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity, AlertTriangle, Ban, Bot, CheckCircle2, CircleSlash, Clock, Gauge,
  Pause, Play, Power, RefreshCw, ShieldAlert, TrendingUp, Zap,
} from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { Panel } from '../components/ui/Panel';
import { MetricTile } from '../components/ui/MetricTile';
import { StatusDot } from '../components/ui/StatusDot';
import { botApi, signalsApi, tradingApi } from '../hooks/useApi';
import { useStore, selectUser } from '../store';
import { isSuperAdmin } from '../lib/subscription';
import { extractApiError } from '../lib/utils';

// ── Response shapes (all measured against the running API, 2026-10-08) ───────

interface EngineState {
  ml_available?: boolean;
  symbols?: string[];
  interval_seconds?: number;
  auto_trade?: boolean;
  phase1_mtf?: { is_ready?: boolean; h4_bars?: number; d1_bars?: number; bootstrap_error?: string | null };
  phase2_anomaly?: { fitted?: boolean };
  phase3_online?: { ready?: boolean };
}

interface GateCheck { passed: boolean; message: string }
interface GateReport {
  allowed: boolean;
  reason: string;
  checked_at?: string;
  checks?: Record<string, GateCheck>;
}

interface KillSwitchStatus {
  active: boolean;
  reason: string;
  activated_at?: string | null;
  deactivation_token_configured?: boolean;
}

interface EngineStatus {
  status?: string; running?: boolean; mode?: string; uptime_seconds?: number;
  last_signal_at?: string | null; positions_open?: number; heartbeat_ok?: boolean;
  kill_switch_active?: boolean; decision_engine_cycles?: number;
  decision_engine_executed?: number; decision_engine_blocked?: number;
}

interface PaperAccount {
  account_id?: string; balance?: number; equity?: number; margin_free?: number;
  daily_pnl?: number; total_pnl?: number; open_trades?: number; win_rate?: number | null;
}

interface PriceTick { bid: number; ask: number; last: number; timestamp: number }

interface LiveSignal {
  symbol?: string; direction?: string; confidence?: number; signal_grade?: string;
  created_at?: string; timeframe?: string;
}

interface TradeRow {
  id?: string; symbol?: string; direction?: string; quantity?: number;
  entry_price?: number; exit_price?: number | null; pnl?: number | null;
  status?: string; opened_at?: string; closed_at?: string | null;
}

interface PositionRow {
  id?: string; symbol?: string; side?: string; quantity?: number;
  entry_price?: number; current_price?: number; unrealized_pnl?: number;
  stop_loss?: number | null; take_profit?: number | null;
}

type ReadPhase = 'idle' | 'loading' | 'loaded' | 'error' | 'denied' | 'not-found';
type ReadKey = 'engine' | 'gate' | 'kill' | 'prices' | 'superStatus' | 'account' | 'positions' | 'orders' | 'trades' | 'signals';
interface ReadState { phase: ReadPhase; error?: unknown }

const INITIAL_READ_STATES: Record<ReadKey, ReadState> = {
  engine: { phase: 'idle' }, gate: { phase: 'idle' }, kill: { phase: 'idle' }, prices: { phase: 'idle' },
  superStatus: { phase: 'idle' }, account: { phase: 'idle' }, positions: { phase: 'idle' }, orders: { phase: 'idle' },
  trades: { phase: 'idle' }, signals: { phase: 'idle' },
};

function readPhaseForError(error: unknown): ReadPhase {
  const status = (error as { response?: { status?: number } })?.response?.status;
  if (status === 401 || status === 403) return 'denied';
  if (status === 404) return 'not-found';
  return 'error';
}

function ReadNotice({ label, state, retry }: { label: string; state: ReadState; retry: () => void }) {
  if (state.phase === 'idle' || state.phase === 'loaded') return null;
  if (state.phase === 'loading') return <div role="status" style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', padding: '8px 0' }}>Loading {label}…</div>;
  const message = state.phase === 'denied'
    ? `${label} access was denied.`
    : state.phase === 'not-found'
      ? `${label} was not found.`
      : `${label} unavailable — ${extractApiError(state.error, 'check your connection')}`;
  return <div role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', color: state.phase === 'error' ? 'var(--loss)' : 'var(--warn)', fontSize: 'var(--fs-label)', padding: '8px 0' }}>
    <span>{message}</span>
    <button type="button" onClick={retry} style={{ padding: '5px 9px', borderRadius: 7, border: '1px solid var(--border)', background: 'transparent', color: 'var(--link)', cursor: 'pointer', fontSize: 'var(--fs-label)' }}>Retry {label}</button>
  </div>;
}
// ── Small helpers ────────────────────────────────────────────────────────────

const GATE_STAGE_LABELS: Record<string, string> = {
  config_consistency: 'Mode configuration',
  kill_switch: 'Kill switch',
  paper_clock: 'Paper clock (30 days)',
  model_eligibility: 'Model eligibility',
  oos_accuracy: 'Out-of-sample accuracy',
  sharpe_gate: 'Sharpe evidence',
  model_evidence: 'Model evidence',
  venue_evidence: 'Venue evidence',
  feature_flag: 'Live feature flag',
};

function age(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '—';
  if (seconds < 60) return `${Math.round(seconds)}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

function uptime(seconds?: number): string {
  if (!Number.isFinite(seconds) || !seconds || seconds < 0) return '—';
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}

function money(value?: number | null, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/**
 * One interval per data class, suspended while the tab is hidden.
 *
 * Returns a `tick` counter the caller uses to decide freshness. Deliberately
 * not a general-purpose poller: this page wants two cadences and no library.
 */
function usePoll(load: () => void, ms: number): number {
  const [tick, setTick] = useState(0);
  const loadRef = useRef(load);
  useEffect(() => { loadRef.current = load; });

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer) return;
      timer = setInterval(() => {
        if (document.hidden) return;
        loadRef.current();
        setTick((t) => t + 1);
      }, ms);
    };
    const stop = () => { if (timer) { clearInterval(timer); timer = null; } };
    const onVisibility = () => {
      if (document.hidden) { stop(); return; }
      loadRef.current();           // catch up immediately on return
      setTick((t) => t + 1);
      start();
    };

    start();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      stop();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [ms]);

  return tick;
}

// ── Pipeline stage ───────────────────────────────────────────────────────────

type Tone = 'ok' | 'warn' | 'off';

const TONE_COLOUR: Record<Tone, string> = {
  ok: 'var(--bull)',
  warn: 'var(--warn)',
  off: 'var(--text-dim)',
};

function Stage(props: {
  icon: React.ReactNode;
  name: string;
  tone: Tone;
  headline: string;
  detail: string;
  last?: boolean;
}) {
  const { icon, name, tone, headline, detail, last } = props;
  return (
    <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'stretch' }}>
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: 26 }}>
        <span style={{
          width: 26, height: 26, borderRadius: 8, display: 'grid', placeItems: 'center',
          background: 'color-mix(in srgb, var(--border) 40%, transparent)',
          color: TONE_COLOUR[tone], flex: '0 0 auto',
        }}>
          {icon}
        </span>
        {!last && (
          <span style={{ flex: 1, width: 2, marginTop: 'var(--space-4)', background: 'color-mix(in srgb, var(--border) 60%, transparent)' }} />
        )}
      </div>
      <div style={{ paddingBottom: last ? 0 : 16, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 650, color: 'var(--text-strong)' }}>{name}</span>
          <StatusDot status={tone === 'ok' ? 'ok' : tone === 'warn' ? 'degraded' : 'offline'} size="sm" />
        </div>
        <div style={{ fontSize: 'var(--fs-body)', color: TONE_COLOUR[tone], marginTop: 'var(--space-2)' }}>{headline}</div>
        <div style={{ fontSize: 'var(--fs-caption)', color: 'var(--text-dim)', marginTop: 'var(--space-2)', lineHeight: 1.6 }}>{detail}</div>
      </div>
    </div>
  );
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function BotOperations() {
  const user = useStore(selectUser);
  const canControlEngine = isSuperAdmin((user?.role ?? 'user') as never);

  const [engine, setEngine] = useState<EngineState | null>(null);
  const [superStatus, setSuperStatus] = useState<EngineStatus | null>(null);
  const [gate, setGate] = useState<GateReport | null>(null);
  const [kill, setKill] = useState<KillSwitchStatus | null>(null);
  const [prices, setPrices] = useState<Record<string, PriceTick>>({});
  const [account, setAccount] = useState<PaperAccount | null>(null);
  const [positions, setPositions] = useState<PositionRow[]>([]);
  const [orders, setOrders] = useState<TradeRow[]>([]);
  const [trades, setTrades] = useState<TradeRow[]>([]);
  const [signals, setSignals] = useState<LiveSignal[]>([]);
  const [readStates, setReadStates] = useState<Record<ReadKey, ReadState>>(INITIAL_READ_STATES);
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [actionState, setActionState] = useState<{ kind: 'success' | 'refusal' | 'error'; message: string } | null>(null);
  const [pauseReason, setPauseReason] = useState('');
  // F-35: the trades count is answered here, from the same rows the book panel
  // reads. Turning it into a link made understanding a number a navigation.
  const [tradesOpen, setTradesOpen] = useState(false);
  // A Refresh that leaves the page byte-identical reads as a dead control. The
  // read time makes the action visible without inventing a result.
  const [lastReadAt, setLastReadAt] = useState<string | null>(null);

  const markRead = useCallback((key: ReadKey, state: ReadState) => {
    setReadStates((current) => ({ ...current, [key]: state }));
  }, []);

  const loadRead = useCallback(async (key: ReadKey) => {
    markRead(key, { phase: 'loading' });
    try {
      const response = key === 'engine' ? await signalsApi.engine()
        : key === 'gate' ? await botApi.gate()
        : key === 'kill' ? await botApi.killSwitchStatus()
        : key === 'prices' ? await tradingApi.prices()
        : key === 'superStatus' ? await botApi.engineStatus()
        : key === 'account' ? await tradingApi.account()
        : key === 'positions' ? await tradingApi.positions()
        : key === 'orders' ? await tradingApi.orders({ limit: 20 })
        : key === 'trades' ? await tradingApi.trades({ limit: 20 })
        : await signalsApi.latest();
      const data = response?.data;
      if (key === 'engine') setEngine((data?.engine ?? data ?? null) as EngineState);
      if (key === 'gate') setGate(data as GateReport);
      if (key === 'kill') setKill(data as KillSwitchStatus);
      if (key === 'prices') setPrices((data ?? {}) as Record<string, PriceTick>);
      if (key === 'superStatus') setSuperStatus(data as EngineStatus);
      if (key === 'account') setAccount(data as PaperAccount);
      if (key === 'positions') setPositions((data?.positions ?? data ?? []) as PositionRow[]);
      if (key === 'orders') setOrders((data?.orders ?? []) as TradeRow[]);
      if (key === 'trades') setTrades((data?.trades ?? []) as TradeRow[]);
      if (key === 'signals') setSignals((data?.signals ?? data ?? []) as LiveSignal[]);
      markRead(key, { phase: 'loaded' });
    } catch (err) {
      // Do not clear a successful panel when its refresh fails. The notice names
      // the stale read and gives it an endpoint-local retry.
      markRead(key, { phase: readPhaseForError(err), error: err });
    }
  }, [markRead]);

  const loadStatus = useCallback(async () => {
    const keys: ReadKey[] = canControlEngine ? ['engine', 'gate', 'kill', 'prices', 'superStatus'] : ['engine', 'gate', 'kill', 'prices'];
    if (!canControlEngine) markRead('superStatus', { phase: 'denied' });
    await Promise.all(keys.map((key) => loadRead(key)));
    setError(null);
  }, [canControlEngine, loadRead, markRead]);

  const loadBook = useCallback(async () => {
    await Promise.all((['account', 'positions', 'orders', 'trades', 'signals'] as ReadKey[]).map((key) => loadRead(key)));
  }, [loadRead]);

  useEffect(() => { void loadStatus(); void loadBook(); }, [loadStatus, loadBook]);
  usePoll(() => { void loadStatus(); }, 5_000);
  usePoll(() => { void loadBook(); }, 10_000);

  // ── Derived live facts ─────────────────────────────────────────────────────

  const gold = prices['XAUUSD'] ?? prices['XAU_USD'];
  const feedAge = gold ? Date.now() / 1000 - gold.timestamp : NaN;
  const feedFresh = Number.isFinite(feedAge) && feedAge < 60;

  const failingCheck = useMemo(() => {
    const checks = gate?.checks ?? {};
    const first = Object.entries(checks).find(([, c]) => !c.passed);
    if (!first) return null;
    const [name, check] = first;
    return { name, label: GATE_STAGE_LABELS[name] ?? name, message: check.message };
  }, [gate]);

  const engineRunning = superStatus?.running ?? (engine?.interval_seconds ? true : false);
  const engineState = kill?.active
    ? 'Halted'
    : superStatus?.status === 'paused'
      ? 'Paused'
      : engineRunning ? 'Running' : 'Standby';

  // A tuple, not an array: each index feeds one Stage and the compiler should
  // hold the six of them to account rather than hand back `Tone | undefined`.
  const stageTones = useMemo<[Tone, Tone, Tone, Tone, Tone, Tone]>(() => {
    const feed: Tone = feedFresh ? 'ok' : 'warn';
    const signalEngine: Tone = engine ? (engine.ml_available ? 'ok' : 'warn') : 'off';
    const risk: Tone = gate ? (gate.allowed ? 'ok' : 'warn') : 'off';
    const broker: Tone = kill?.active ? 'off' : 'ok';
    const execution: Tone = orders.length || trades.length ? 'ok' : 'warn';
    const book: Tone = positions.length || trades.length ? 'ok' : 'warn';
    return [feed, signalEngine, risk, broker, execution, book];
  }, [feedFresh, engine, gate, kill, orders.length, trades.length, positions.length]);

  // ── Controls ───────────────────────────────────────────────────────────────

  const run = useCallback(async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label);
    setNote(null);
    setActionState(null);
    try {
      await fn();
      setActionState({ kind: 'success', message: `${label} succeeded.` });
      setNote(`${label} — done.`);
      await loadStatus();
      await loadBook();
    } catch (err) {
      const message = extractApiError(err, 'the server refused the request');
      const status = (err as { response?: { status?: number } })?.response?.status;
      const kind = status === 401 || status === 403 || status === 409 ? 'refusal' : 'error';
      setActionState({ kind, message: `${label} ${kind === 'refusal' ? 'refused' : 'failed'} — ${message}` });
      setNote(`${label} — ${message}`);
    } finally {
      setBusy(null);
    }
  }, [loadStatus, loadBook]);

  const retryRead = useCallback((key: ReadKey) => { void loadRead(key); }, [loadRead]);

  const row: React.CSSProperties = {
    display: 'grid', gridTemplateColumns: '1.4fr 1fr 1fr 1fr', gap: 'var(--space-8)',
    padding: '8px 4px', borderBottom: '1px solid rgb(var(--border-rgb) / 0.45)',
    fontSize: 'var(--fs-body)', alignItems: 'center',
  };
  const dim: React.CSSProperties = { color: 'var(--text-dim)', fontSize: 'var(--fs-label)' };

  return (
    <PageShell
      width="wide"
      title="Bot Operations"
      subtitle="The trading pipeline end to end — feed, signals, risk gate, broker, execution, book."
      actions={
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', flexWrap: 'wrap' }}>
          {/* F-35: say where it goes. "Manual ticket" named the activity, not the
              destination, so the door had no sign on it. */}
          <Link to="/terminal" style={{ textDecoration: 'none' }}>
            <span style={{ ...dim, color: 'var(--link)' }}>Terminal — manual ticket →</span>
          </Link>
          <Link to="/signals" style={{ textDecoration: 'none' }}>
            <span style={{ ...dim, color: 'var(--link)' }}>Signal feed →</span>
          </Link>
          {lastReadAt && (
            <span style={{ ...dim, fontVariantNumeric: 'tabular-nums' }} role="status">read {lastReadAt}</span>
          )}
          <button
            onClick={() => {
              void Promise.all([loadStatus(), loadBook()])
                .then(() => setLastReadAt(new Date().toLocaleTimeString()));
            }}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '6px 10px',
              borderRadius: 8, border: '1px solid var(--border)', background: 'transparent',
              color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-label)',
            }}
          >
            <RefreshCw size="1em" aria-hidden /> Refresh
          </button>
        </div>
      }
    >
      {error && (
        <div style={{
          display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-16)', padding: '10px 12px',
          borderRadius: 10, border: '1px solid color-mix(in srgb, var(--loss) 40%, transparent)',
          color: 'var(--loss)', fontSize: 'var(--fs-body)',
        }}>
          <AlertTriangle size="1em" aria-hidden /> {error}
        </div>
      )}
      {note && (
        <div style={{ ...dim, marginBottom: 'var(--space-12)' }} role="status">{note}</div>
      )}
      {actionState && (
        <div role={actionState.kind === 'error' ? 'alert' : 'status'} style={{ marginBottom: 12, color: actionState.kind === 'success' ? 'var(--bull)' : actionState.kind === 'refusal' ? 'var(--warn)' : 'var(--loss)', fontSize: 'var(--fs-body)' }}>
          {actionState.message}
        </div>
      )}
      <div style={{ display: 'grid', gap: 4, marginBottom: 12 }} aria-label="Bot read status">
        <ReadNotice label="signal engine" state={readStates.engine} retry={() => retryRead('engine')} />
        <ReadNotice label="price feed" state={readStates.prices} retry={() => retryRead('prices')} />
        <ReadNotice label="risk gate" state={readStates.gate} retry={() => retryRead('gate')} />
        <ReadNotice label="kill-switch status" state={readStates.kill} retry={() => retryRead('kill')} />
        <ReadNotice label="engine control status" state={readStates.superStatus} retry={() => retryRead('superStatus')} />
        <ReadNotice label="paper account" state={readStates.account} retry={() => retryRead('account')} />
        <ReadNotice label="positions" state={readStates.positions} retry={() => retryRead('positions')} />
        <ReadNotice label="orders" state={readStates.orders} retry={() => retryRead('orders')} />
        <ReadNotice label="trades" state={readStates.trades} retry={() => retryRead('trades')} />
        <ReadNotice label="signals" state={readStates.signals} retry={() => retryRead('signals')} />
      </div>

      {/* ── Headline numbers ─────────────────────────────────────────────── */}
      <div style={{ display: 'grid', gap: 'var(--space-12)', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', marginBottom: 'var(--space-20)' }}>
        <MetricTile
          label="Engine" value={engineState} icon={<Gauge size="1em" aria-hidden />}
          valueColor={kill?.active ? 'var(--loss)' : engineState === 'Running' ? 'var(--bull)' : 'var(--warn)'}
          sub={kill?.active ? `kill switch: ${kill.reason || 'active'}` : `mode ${superStatus?.mode ?? 'paper'} · up ${uptime(superStatus?.uptime_seconds)}`}
        />
        <MetricTile
          label="Price feed" value={gold ? `$${money(gold.last)}` : '—'}
          icon={<Activity size="1em" aria-hidden />}
          valueColor={feedFresh ? 'var(--bull)' : 'var(--warn)'}
          sub={gold ? `XAUUSD · ${age(feedAge)}` : 'no tick yet'}
        />
        <MetricTile
          label="Auto-trade" value={engine?.auto_trade ? 'On' : 'Off'}
          icon={<Zap size="1em" aria-hidden />}
          valueColor={engine?.auto_trade ? 'var(--bull)' : 'var(--text-dim)'}
          sub={engine?.auto_trade ? `${engine.symbols?.join(', ') ?? '—'} · ${engine.interval_seconds ?? '—'}s` : 'signals published, not auto-executed'}
        />
        <MetricTile
          label="Risk gate" value={gate ? (gate.allowed ? 'Open' : 'Blocked') : '—'}
          icon={<ShieldAlert size="1em" aria-hidden />}
          valueColor={gate?.allowed ? 'var(--bull)' : 'var(--warn)'}
          sub={failingCheck ? failingCheck.label : gate ? 'all checks pass' : 'unavailable'}
        />
        <MetricTile
          label="Open positions" value={positions.length ? String(positions.length) : (account?.open_trades ?? 0).toString()}
          icon={<TrendingUp size="1em" aria-hidden />}
          sub={account ? `equity $${money(account.equity)}` : '—'}
        />
        <MetricTile
          label="Trades recorded" value={String(trades.length)}
          onActivate={() => setTradesOpen(o => !o)}
          expanded={tradesOpen}
          controls="bot-trade-drill"
          toHint={tradesOpen ? 'hide the trades behind it' : 'show the trades behind it in place'}
          icon={<Bot size="1em" aria-hidden />}
          sub={`${orders.length} order${orders.length === 1 ? '' : 's'} · ${signals.length} signal${signals.length === 1 ? '' : 's'} in view`}
        />
      </div>

      {tradesOpen && (
        <section id="bot-trade-drill" aria-label="Trades recorded — drill" style={{ marginBottom: 'var(--space-20)' }}>
          <Panel title="Trades recorded" subtitle="The rows behind the count — open one to see its fill" headerRight={
            <span style={dim}>{trades.length} in view · {account ? `paper account · ${account.open_trades ?? 0} open` : 'no paper account'}</span>
          }>
            <TradeDrill trades={trades} orders={orders} />
          </Panel>
        </section>
      )}

      <div style={{ display: 'grid', gap: 'var(--space-16)', gridTemplateColumns: 'minmax(300px, 1.05fr) minmax(300px, 1fr)' }}>
        {/* ── The pipeline ───────────────────────────────────────────────── */}
        <Panel title="How it operates" subtitle="Every stage with its live state">
          <Stage
            icon={<Activity size="1em" aria-hidden />} tone={stageTones[0]}
            name="Price feed"
            headline={gold ? `XAUUSD $${money(gold.last)} — bid $${money(gold.bid)} / ask $${money(gold.ask)}` : 'Waiting for the first tick'}
            detail={gold
              ? `Last tick ${age(feedAge)}. The engine trades on this series; no tick means no signal.`
              : 'The price engine has not published yet. Intraday history needs a live feed; daily history is bundled.'}
          />
          <Stage
            icon={<Bot size="1em" aria-hidden />} tone={stageTones[1]}
            name="Signal engine"
            headline={engine
              ? `${engine.ml_available ? 'Model loaded' : 'Model unavailable'} · ${engine.symbols?.join(', ') ?? '—'} · every ${engine.interval_seconds ?? '—'}s`
              : 'Engine status unavailable'}
            detail={engine
              ? `Multi-timeframe phase ${engine.phase1_mtf?.is_ready ? 'ready' : 'not ready'} · anomaly model ${engine.phase2_anomaly?.fitted ? 'fitted' : 'not fitted'}. Auto-trade is ${engine.auto_trade ? 'on' : 'off'}.`
              : 'The signal engine reports its own readiness under /api/signals/engine.'}
          />
          <Stage
            icon={<ShieldAlert size="1em" aria-hidden />} tone={stageTones[2]}
            name="Risk gate"
            headline={gate ? (gate.allowed ? 'Open — live orders permitted' : `Blocked — ${failingCheck?.label ?? 'first failing check'}`) : 'Gate status unavailable'}
            detail={failingCheck
              ? failingCheck.message
              : gate
                ? 'All checks pass. This gate governs live order placement.'
                : 'The live-trading gate is the pre-order safety check; its status is read-only.'}
          />
          <Stage
            icon={<Power size="1em" aria-hidden />} tone={stageTones[3]}
            name="Broker"
            headline={kill?.active ? `Halted — ${kill.reason || 'kill switch active'}` : `Paper broker · ${superStatus?.mode ?? 'paper'} mode`}
            detail={kill?.active
              ? kill.deactivation_token_configured
                ? 'Deactivation requires the HMAC token — it is configured on this deployment.'
                : 'Deactivation requires HOPEFX_KILL_SWITCH_TOKEN, which is not configured.'
              : 'Orders route to the paper broker; a live venue is a separate, gated decision.'}
          />
          <Stage
            icon={<Zap size="1em" aria-hidden />} tone={stageTones[4]}
            name="Execution"
            headline={`${orders.length} open/recent order${orders.length === 1 ? '' : 's'}`}
            detail={orders.length
              ? 'Each fill is recorded to the trade log and the book below.'
              : 'No orders yet. Nothing has asked the broker for a fill — signals publish, and auto-trade is off.'}
          />
          <Stage
            last icon={<TrendingUp size="1em" aria-hidden />} tone={stageTones[5]}
            name="Book & journal"
            headline={`${positions.length} position${positions.length === 1 ? '' : 's'} · ${trades.length} trade${trades.length === 1 ? '' : 's'}`}
            detail={positions.length || trades.length
              ? 'Settled trades feed P&L, the journal and the landing-page statistics.'
              : 'The book is empty because nothing has traded yet — the landing page counts this same table.'}
          />
        </Panel>

        {/* ── Controls + gate checks ─────────────────────────────────────── */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-16)' }}>
          <Panel title="Controls" subtitle="What this account may change">
            {canControlEngine ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
                <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
                  <button
                    onClick={async () => {
                      if (!(await confirm(CONTROL_CONFIRMS.resumeFromPause))) return;
                      void run('Resume trading', () => botApi.resumeTrading());
                    }}
                    disabled={busy !== null || (superStatus?.status !== 'paused')}
                    style={controlStyle(busy === 'Resume trading')}
                  >
                    <Play size="1em" aria-hidden /> Resume
                  </button>
                  <button
                    onClick={async () => {
                      if (!(await confirm(CONTROL_CONFIRMS.enginePause))) return;
                      void run('Pause trading', () => botApi.pauseTrading(pauseReason || 'paused from Bot Operations'));
                    }}
                    disabled={busy !== null || superStatus?.status === 'paused'}
                    style={controlStyle(busy === 'Pause trading')}
                  >
                    <Pause size="1em" aria-hidden /> Pause
                  </button>
                  <button
                    onClick={async () => {
                      // Activating stays one click; lifting confirms first.
                      if (kill?.active && !(await confirm(CONTROL_CONFIRMS.liftKillSwitch))) return;
                      void run(kill?.active ? 'Deactivate kill switch' : 'Activate kill switch', () => botApi.killSwitch(!kill?.active));
                    }}
                    disabled={busy !== null}
                    style={controlStyle(busy?.startsWith(kill?.active ? 'Deactivate' : 'Activate') ?? false, kill?.active ? 'var(--warn)' : 'var(--loss)')}
                  >
                    <Ban size="1em" aria-hidden /> {kill?.active ? 'Lift kill switch' : 'Kill switch'}
                  </button>
                </div>
                <input
                  value={pauseReason}
                  onChange={(e) => setPauseReason(e.target.value)}
                  placeholder="Reason for a pause (recorded in the audit log)"
                  aria-label="Pause reason"
                  style={{
                    padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)',
                    background: 'var(--sunken)', color: 'var(--text-strong)', fontSize: 'var(--fs-body)',
                  }}
                />
                <div style={dim}>
                  Pause and resume stop order submission at the engine level; the kill switch halts everything and
                  cancels orders. Both are recorded in the audit log. Live order placement additionally requires
                  the risk gate above.
                </div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
                <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
                  <CircleSlash size="1em" aria-hidden />
                  Engine pause, resume and the kill switch are superadmin operations.
                </div>
                <button
                  onClick={() => run('Start paper account', () => botApi.startPaper())}
                  disabled={busy !== null}
                  style={controlStyle(busy === 'Start paper account')}
                >
                  <Play size="1em" aria-hidden /> Start my paper account
                </button>
                <div style={dim}>
                  Starts this account's paper balance for manual trading. It does not start the engine.
                </div>
              </div>
            )}
          </Panel>

          <Panel
            title="Live-trading gate"
            subtitle={gate?.checked_at ? `checked ${age(Date.now() / 1000 - Date.parse(gate.checked_at) / 1000)}` : 'pre-order safety checks'}
          >
            {(gate?.checks ? Object.entries(gate.checks) : []).map(([name, check]) => (
              <div key={name} style={{ display: 'flex', gap: 'var(--space-10)', padding: '7px 0', alignItems: 'flex-start' }}>
                <span style={{ color: check.passed ? 'var(--bull)' : 'var(--warn)', marginTop: 'var(--space-2)' }}>
                  {check.passed ? <CheckCircle2 size="1em" aria-hidden /> : <AlertTriangle size="1em" aria-hidden />}
                </span>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)' }}>
                    {GATE_STAGE_LABELS[name] ?? name}
                  </div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.55 }}>{check.message}</div>
                </div>
              </div>
            ))}
            {!gate?.checks && readStates.gate.phase === 'loaded' && <div style={dim}>The gate returned no individual checks.</div>}
            {!gate && readStates.gate.phase === 'loaded' && <div style={dim}>No gate result was returned.</div>}
            {gate && !gate.allowed && (
              <div style={{ ...dim, marginTop: 'var(--space-8)' }}>
                A blocked gate stops <strong>live</strong> auto-execution. Paper trading and manual orders are unaffected.
              </div>
            )}
          </Panel>

          <Panel title="Account" subtitle="Paper balance as the book sees it">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 'var(--space-12)' }}>
              {[
                ['Balance', account ? `$${money(account.balance)}` : '—'],
                ['Equity', account ? `$${money(account.equity)}` : '—'],
                ['Free margin', account ? `$${money(account.margin_free)}` : '—'],
                ['Open trades', account ? String(account.open_trades ?? 0) : '—'],
                ['Daily P&L', account ? `$${money(account.daily_pnl)}` : '—'],
                ['Total P&L', account ? `$${money(account.total_pnl)}` : '—'],
              ].map(([label, value]) => (
                <div key={label}>
                  <div style={{ ...dim, textTransform: 'uppercase', letterSpacing: 0.4 }}>{label}</div>
                  <div style={{ fontSize: 'var(--fs-h3, var(--fs-title))', color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums' }}>{value}</div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      {/* ── Activity ──────────────────────────────────────────────────────── */}
      <div style={{ display: 'grid', gap: 'var(--space-16)', gridTemplateColumns: 'minmax(320px, 1fr) minmax(320px, 1fr)', marginTop: 'var(--space-16)' }}>
        <Panel title="Signals" subtitle="What the model is publishing" headerRight={
          <Link to="/signals" style={{ ...dim, color: 'var(--link)', textDecoration: 'none' }}>Signal feed →</Link>
        }>
          {readStates.signals.phase === 'loaded' && signals.length === 0 && (
            <Empty
              icon={<Clock size="1em" aria-hidden />}
              text="No signals published yet. The engine publishes every interval once the model and feed are ready."
            />
          )}
          {signals.map((s, i) => (
            <div key={`${s.symbol}-${s.created_at}-${i}`} style={row}>
              <span style={{ color: 'var(--text-strong)' }}>{s.symbol ?? '—'}</span>
              <span style={{ color: s.direction === 'BUY' ? 'var(--bull)' : s.direction === 'SELL' ? 'var(--loss)' : 'var(--text-dim)' }}>
                {s.direction ?? '—'}
              </span>
              <span style={{ color: 'var(--text-dim)' }}>{s.signal_grade ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)', textAlign: 'right' }}>
                {s.confidence !== undefined ? `${(s.confidence * 100).toFixed(0)}%` : '—'}
              </span>
            </div>
          ))}
        </Panel>

        <Panel title="Orders & fills" subtitle="What the broker has been asked to do" headerRight={
          <Link to="/pnl" style={{ ...dim, color: 'var(--link)', textDecoration: 'none' }}>P&L →</Link>
        }>
          {readStates.orders.phase === 'loaded' && orders.length === 0 && (
            <Empty
              icon={<CircleSlash size="1em" aria-hidden />}
              text="No orders. With auto-trade off, the bot analyses and publishes; execution waits for a decision."
            />
          )}
          {orders.map((o, i) => (
            <div key={o.id ?? i} style={row}>
              <span style={{ color: 'var(--text-strong)' }}>{o.symbol ?? '—'}</span>
              <span style={{ color: o.direction === 'BUY' ? 'var(--bull)' : 'var(--loss)' }}>{o.direction ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)' }}>{o.quantity ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)', textAlign: 'right' }}>{o.status ?? '—'}</span>
            </div>
          ))}
        </Panel>

        <Panel title="Open positions" subtitle="Live exposure">
          {readStates.positions.phase === 'loaded' && positions.length === 0 && (
            <Empty icon={<CircleSlash size="1em" aria-hidden />} text="Flat. No open positions on this account." />
          )}
          {positions.map((p, i) => (
            <div key={p.id ?? i} style={row}>
              <span style={{ color: 'var(--text-strong)' }}>{p.symbol ?? '—'}</span>
              <span style={{ color: p.side === 'BUY' ? 'var(--bull)' : 'var(--loss)' }}>{p.side ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)' }}>{p.quantity ?? '—'} @ {money(p.entry_price)}</span>
              <span style={{
                textAlign: 'right', fontVariantNumeric: 'tabular-nums',
                color: (p.unrealized_pnl ?? 0) >= 0 ? 'var(--bull)' : 'var(--loss)',
              }}>
                {money(p.unrealized_pnl)}
              </span>
            </div>
          ))}
        </Panel>

        <Panel title="Trade history" subtitle="Settled trades" headerRight={
          <Link to="/journal" style={{ ...dim, color: 'var(--link)', textDecoration: 'none' }}>Journal →</Link>
        }>
          {readStates.trades.phase === 'loaded' && trades.length === 0 && (
            <Empty
              icon={<Clock size="1em" aria-hidden />}
              text="Nothing settled yet. This is the same table the landing page counts — when it fills, that number moves."
            />
          )}
          {trades.map((t, i) => (
            <div key={t.id ?? i} style={row}>
              <span style={{ color: 'var(--text-strong)' }}>{t.symbol ?? '—'}</span>
              <span style={{ color: t.direction === 'BUY' ? 'var(--bull)' : 'var(--loss)' }}>{t.direction ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)' }}>{t.status ?? (t.closed_at ? 'closed' : 'open')}</span>
              <span style={{
                textAlign: 'right', fontVariantNumeric: 'tabular-nums',
                color: (t.pnl ?? 0) >= 0 ? 'var(--bull)' : 'var(--loss)',
              }}>
                {money(t.pnl)}
              </span>
            </div>
          ))}
        </Panel>
      </div>
    </PageShell>
  );
}

// ── Bits ─────────────────────────────────────────────────────────────────────

function controlStyle(busy: boolean, tint = 'var(--link)'): React.CSSProperties {
  return {
    display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '8px 12px',
    borderRadius: 9, border: `1px solid color-mix(in srgb, ${tint} 45%, transparent)`,
    background: `color-mix(in srgb, ${tint} 12%, transparent)`, color: tint,
    cursor: busy ? 'progress' : 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600,
    opacity: busy ? 0.7 : 1,
  };
}

/**
 * The rows behind "Trades recorded" — the drill the tile used to answer with a
 * navigation to /pnl.
 *
 * Three levels, all from the payload already on the page:
 *   1. the trade (symbol, side, status, P&L)
 *   2. its fill facts (entry → exit, quantity, opened/closed, price move)
 *   3. the broker order that carried it, or an explicit refusal when the
 *      order feed (last 20) no longer holds it.
 *
 * Nothing here recomputes a number the API did not send: the price move is a
 * subtraction of two prices on the row, and it is labelled as such.
 */
function TradeDrill({ trades, orders }: { trades: TradeRow[]; orders: TradeRow[] }) {
  const [openTrade, setOpenTrade] = useState<string | null>(null);
  const [openOrder, setOpenOrder] = useState<string | null>(null);

  if (trades.length === 0) {
    return (
      <Empty
        icon={<Clock size="1em" aria-hidden />}
        text="No trades in the last 20 the broker returned. The count above is that same zero — nothing is hidden behind it."
      />
    );
  }

  return (
    <div>
      {trades.map((t, i) => {
        const key = t.id ?? `trade-${i}`;
        const open = openTrade === key;
        const order = orders.find(o => o.id === t.id);
        const orderKey = order?.id ?? `order-${i}`;
        const orderOpen = openOrder === orderKey;
        const move = t.exit_price != null && t.entry_price != null
          ? (t.direction === 'SELL' ? t.entry_price - t.exit_price : t.exit_price - t.entry_price)
          : null;

        return (
          <div key={key} style={{ borderBottom: '1px solid rgb(var(--border-rgb) / 0.45)' }}>
            <button
              type="button"
              aria-expanded={open}
              aria-controls={`bot-trade-${key}`}
              onClick={() => setOpenTrade(open ? null : key)}
              style={{
                display: 'grid', gridTemplateColumns: '1.4fr 0.8fr 0.9fr 1fr auto',
                gap: 8, width: '100%', alignItems: 'center', padding: '9px 4px',
                background: 'transparent', border: 'none', cursor: 'pointer',
                color: 'var(--text-strong)', fontSize: 'var(--fs-body)', textAlign: 'left',
              }}
            >
              <span>{t.symbol ?? '—'}</span>
              <span style={{ color: t.direction === 'BUY' ? 'var(--bull)' : 'var(--loss)' }}>{t.direction ?? '—'}</span>
              <span style={{ color: 'var(--text-dim)' }}>{t.status ?? (t.closed_at ? 'closed' : 'open')}</span>
              <span style={{
                textAlign: 'right', fontVariantNumeric: 'tabular-nums',
                color: (t.pnl ?? 0) >= 0 ? 'var(--bull)' : 'var(--loss)',
              }}>
                {money(t.pnl)}
              </span>
              <span aria-hidden style={{ color: 'var(--text-faint)' }}>{open ? '▾' : '▸'}</span>
            </button>

            {open && (
              <div id={`bot-trade-${key}`} style={{ padding: '2px 4px 12px 4px' }}>
                <div style={{
                  display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
                  gap: 8, marginBottom: 8,
                }}>
                  {([
                    ['Entry', money(t.entry_price)],
                    ['Exit', t.exit_price != null ? money(t.exit_price) : 'still open'],
                    ['Quantity', t.quantity != null ? String(t.quantity) : '—'],
                    ['Price move', move != null ? `${move >= 0 ? '+' : ''}${money(move)}` : 'no exit price'],
                    ['Opened', t.opened_at ? new Date(t.opened_at).toLocaleString() : '—'],
                    ['Closed', t.closed_at ? new Date(t.closed_at).toLocaleString() : 'still open'],
                  ] as Array<[string, string]>).map(([label, value]) => (
                    <div key={label} style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>{label}</span>
                      <span style={{ fontFamily: 'var(--font-mono)', fontVariantNumeric: 'tabular-nums', color: 'var(--text-strong)' }}>{value}</span>
                    </div>
                  ))}
                </div>

                {order ? (
                  <div>
                    <button
                      type="button"
                      aria-expanded={orderOpen}
                      aria-controls={`bot-order-${orderKey}`}
                      onClick={() => setOpenOrder(orderOpen ? null : orderKey)}
                      style={{
                        display: 'inline-flex', gap: 8, alignItems: 'center', padding: '5px 8px',
                        borderRadius: 7, border: '1px solid var(--border)', background: 'transparent',
                        color: 'var(--link)', cursor: 'pointer', fontSize: 'var(--fs-label)',
                      }}
                    >
                      Broker order {order.id ?? '—'} · {order.status ?? 'status not given'}
                      <span aria-hidden>{orderOpen ? '▾' : '▸'}</span>
                    </button>
                    {orderOpen && (
                      <div id={`bot-order-${orderKey}`} style={{
                        marginTop: 6, padding: '8px 10px', borderRadius: 8,
                        border: '1px solid var(--border)', fontSize: 'var(--fs-label)',
                        color: 'var(--text-dim)', display: 'flex', gap: 18, flexWrap: 'wrap',
                      }}>
                        <span>symbol <strong style={{ color: 'var(--text-strong)' }}>{order.symbol ?? '—'}</strong></span>
                        <span>side <strong style={{ color: 'var(--text-strong)' }}>{order.direction ?? '—'}</strong></span>
                        <span>quantity <strong style={{ color: 'var(--text-strong)' }}>{order.quantity != null ? String(order.quantity) : '—'}</strong></span>
                        <span>status <strong style={{ color: 'var(--text-strong)' }}>{order.status ?? '—'}</strong></span>
                      </div>
                    )}
                  </div>
                ) : (
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    No order with this id in the last {orders.length} the broker returned — the order feed is
                    truncated, so the fill may predate it. Nothing is invented to fill the gap.
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Empty({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <div style={{
      display: 'flex', gap: 'var(--space-10)', alignItems: 'flex-start', padding: '10px 2px',
      color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.65,
    }}>
      <span style={{ marginTop: 'var(--space-2)' }}>{icon}</span>
      <span>{text}</span>
    </div>
  );
}
