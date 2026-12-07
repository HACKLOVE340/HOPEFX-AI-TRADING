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
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [pauseReason, setPauseReason] = useState('');

  const loadStatus = useCallback(async () => {
    const results = await Promise.allSettled([
      signalsApi.engine(),
      botApi.gate(),
      botApi.killSwitchStatus(),
      tradingApi.prices(),
      canControlEngine ? botApi.engineStatus() : Promise.resolve(null),
    ]);
    const [eng, gt, ks, px, ss] = results;
    if (eng.status === 'fulfilled') setEngine((eng.value?.data?.engine ?? eng.value?.data ?? null) as EngineState);
    if (gt.status === 'fulfilled')  setGate(gt.value?.data as GateReport);
    if (ks.status === 'fulfilled')  setKill(ks.value?.data as KillSwitchStatus);
    if (px.status === 'fulfilled')  setPrices((px.value?.data ?? {}) as Record<string, PriceTick>);
    if (ss.status === 'fulfilled' && ss.value) setSuperStatus(ss.value.data as EngineStatus);
    // Only surface an error when everything failed — a single degraded call is
    // reported by its own panel's empty state instead.
    const failed = results.filter((r) => r.status === 'rejected').length;
    setError(failed === results.length ? 'The API is not answering — status unavailable.' : null);
  }, [canControlEngine]);

  const loadBook = useCallback(async () => {
    const results = await Promise.allSettled([
      tradingApi.account(),
      tradingApi.positions(),
      tradingApi.orders({ limit: 20 }),
      tradingApi.trades({ limit: 20 }),
      signalsApi.latest(),
    ]);
    const [acc, pos, ord, trd, sig] = results;
    if (acc.status === 'fulfilled') setAccount(acc.value?.data as PaperAccount);
    if (pos.status === 'fulfilled') setPositions((pos.value?.data ?? []) as PositionRow[]);
    if (ord.status === 'fulfilled') setOrders((ord.value?.data?.orders ?? []) as TradeRow[]);
    if (trd.status === 'fulfilled') setTrades((trd.value?.data?.trades ?? []) as TradeRow[]);
    if (sig.status === 'fulfilled') setSignals((sig.value?.data?.signals ?? []) as LiveSignal[]);
  }, []);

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
    try {
      await fn();
      setNote(`${label} — done.`);
      await loadStatus();
      await loadBook();
    } catch (err) {
      setNote(`${label} — ${extractApiError(err, 'the server refused the request')}`);
    } finally {
      setBusy(null);
    }
  }, [loadStatus, loadBook]);

  const row: React.CSSProperties = {
    display: 'grid', gridTemplateColumns: '1.4fr 1fr 1fr 1fr', gap: 'var(--space-8)',
    padding: '8px 4px', borderBottom: '1px solid color-mix(in srgb, var(--border) 45%, transparent)',
    fontSize: 'var(--fs-body)', alignItems: 'center',
  };
  const dim: React.CSSProperties = { color: 'var(--text-dim)', fontSize: 'var(--fs-caption)' };

  return (
    <PageShell
      width="wide"
      title="Bot Operations"
      subtitle="The trading pipeline end to end — feed, signals, risk gate, broker, execution, book."
      actions={
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', flexWrap: 'wrap' }}>
          <Link to="/terminal" style={{ textDecoration: 'none' }}>
            <span style={{ ...dim, color: 'var(--link)' }}>Manual ticket →</span>
          </Link>
          <Link to="/signals" style={{ textDecoration: 'none' }}>
            <span style={{ ...dim, color: 'var(--link)' }}>Signal feed →</span>
          </Link>
          <button
            onClick={() => { void loadStatus(); void loadBook(); }}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '6px 10px',
              borderRadius: 8, border: '1px solid var(--border)', background: 'transparent',
              color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-caption)',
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
          label="Trades recorded" value={account ? '—' : String(trades.length)} to="/pnl"
          icon={<Bot size="1em" aria-hidden />}
          sub={`${orders.length} order${orders.length === 1 ? '' : 's'} · ${signals.length} signal${signals.length === 1 ? '' : 's'} in view`}
        />
      </div>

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
                  <div style={{ fontSize: 'var(--fs-caption)', color: 'var(--text-dim)', lineHeight: 1.55 }}>{check.message}</div>
                </div>
              </div>
            ))}
            {!gate?.checks && <div style={dim}>Gate status unavailable — the endpoint did not answer.</div>}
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
          {signals.length === 0 && (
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
          {orders.length === 0 && (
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
          {positions.length === 0 && (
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
          {trades.length === 0 && (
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
