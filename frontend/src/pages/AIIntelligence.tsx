/**
 * AI Command Center — /intelligence.
 *
 * Rebuilt under the owner's 2026-10-16 directive ("the AI hub face is just a
 * picture — make it real"). Every number on this page is now one of three
 * things, and nothing else:
 *
 *   1. MEASURED — read from a live authoritative endpoint (/trading/prices,
 *      /trading/brain-state, /ml/health, /safe-platform/*, /backtesting/*,
 *      /signals/*) and stamped with its source and age;
 *   2. HONESTLY ABSENT — "Unavailable", "Unmeasured", "not connected", with
 *      the reason, when no authoritative source provides the value;
 *   3. LOCAL CONFIG — the operator's own saved views and required-control
 *      selections, persisted in this browser and labeled as such.
 *
 * The previous file hardcoded a futures price board (GC JUN26 2,381.40), a
 * settlement queue (TRD-20418), strategy gate badges (DRIFT 0.18σ, Walk-forward
 * OOS 1.84 R), a forecast polyline, and a "data 1.2s ago" freshness stamp.
 * Those were theatre: pictures of measurements that were never taken. They are
 * gone. In their place:
 *
 *   - Overview metrics read ml-health (OOS accuracy, model freshness) and
 *     brain-state (margin, equity) — measured, with their source named;
 *   - the chart draws the SESSION PRICE HISTORY accumulated from live
 *     /trading/prices polls — every point a real tick, labeled with its
 *     window, count, and age, and it says so while it is still collecting;
 *   - Futures & Markets prints the REAL measured price board (all symbols,
 *     bid/ask/last/spread/age from the feed) and states plainly that futures
 *     and options chains are not connected; the settlement queue is the real
 *     open-orders feed;
 *   - Strategy Lab is a REAL experiment launcher: strategies come from
 *     /backtesting/strategies (the registry that POST /run builds from), the
 *     run button POSTs /backtesting/run, the scorecard prints the engine's
 *     measured metrics, and a refusal is printed verbatim — what/why/next;
 *   - Operations and Approvals read the real supervisor task and proposal
 *     lifecycle from /safe-platform/*;
 *   - freshness stamps are computed from real data timestamps;
 *   - every select, chip, search box, and button on the page now changes
 *     something real: instrument drives every workspace, timeframe/session/
 *     evidence chips filter the real signal queue, search matches workspaces,
 *     signals and strategies, Save view persists and re-applies the whole
 *     console state.
 *
 * Safety posture is unchanged: this surface READS and runs PAPER experiments.
 * It places no orders, touches no live capital, and every consequential action
 * still routes through the approval-gated surfaces (/ai-operations, /replay).
 */
import { PageShell } from '../components/system/PageShell';
import { Link } from 'react-router-dom';
import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  Activity, AlertTriangle, Brain, Bot, Camera, CheckCircle2, ChevronDown,
  CircleDot, Command, Crosshair, Database, ExternalLink, Gauge, GitBranch,
  Layers3, LockKeyhole, Play, RefreshCw, RotateCcw, Search,
  Eye, ShieldCheck, SlidersHorizontal, Sparkles, Users, XCircle,
} from 'lucide-react';
import { aiCoreApi, backtestApi, safePlatformApi, signalsApi, tradingApi } from '../hooks/useApi';
import type { GenerationJob } from '../components/ai/GenerationWorkbench';
import AIChat from '../components/ai/AIChat';
import ModelRouteBadge from '../components/ai/ModelRouteBadge';
import { useAICommandCenter } from '../hooks/useAICommandCenter';
import { ModelHealthWorkspace } from '../components/intelligence/ModelHealthWorkspace';
import { MlSafetyStrip } from '../components/intelligence/MlSafetyStrip';
import { RiskTransparencyStrip } from '../components/intelligence/RiskTransparencyStrip';
import { SignalIntelligenceCard } from '../components/intelligence/SignalIntelligenceCard';
import { EmptyState } from '../components/EmptyState';
import { PanelSkeleton } from '../components/ui/Skeleton';
import type { EngineSignal, MlHealth, SignalAnalyticsReport } from '../types';
import { HologramPanel, VisionScanner, VisualizationsPanel } from '../components/intelligence/VisualIntelligenceWorkspaces';
import AISurfaceBanner from '../components/ai/AISurfaceBanner';

type Workspace = 'Overview' | 'Ask AI' | 'Model Health' | 'Signals' | 'Agents & Teams' | 'Strategy Lab' | 'Futures & Markets' | 'Risk & Governance' | 'Approvals' | 'Replay & Backtest' | 'Operations' | 'AI Hologram' | 'Vision Scanner' | 'Visualizations';

type Tone = 'green' | 'amber' | 'red' | 'blue' | 'muted';

const tone = (value: Tone): React.CSSProperties => ({ color: ({ green: 'var(--ok)', amber: 'var(--degraded)', red: 'var(--failed)', blue: 'var(--link)', muted: 'var(--text-muted)' } as Record<Tone, string>)[value] });
const panel: React.CSSProperties = { backgroundImage: 'linear-gradient(145deg, rgb(var(--surface-rgb) / .96), rgb(var(--bg-rgb) / .96))', border: '1px solid var(--border)', borderRadius: 12, boxShadow: '0 10px 30px rgba(0,0,0,.16)' };
const label: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: '.09em', textTransform: 'uppercase' };

const workspaces: { name: Workspace; icon: React.ElementType; count?: string }[] = [
  { name: 'Overview', icon: Activity }, { name: 'Ask AI', icon: Bot }, { name: 'Model Health', icon: Brain }, { name: 'Signals', icon: Crosshair }, { name: 'Agents & Teams', icon: Users },
  { name: 'Strategy Lab', icon: GitBranch }, { name: 'Futures & Markets', icon: Layers3 },   { name: 'Risk & Governance', icon: ShieldCheck },
  { name: 'AI Hologram', icon: Sparkles }, { name: 'Vision Scanner', icon: Camera }, { name: 'Visualizations', icon: Eye },
  { name: 'Approvals', icon: CheckCircle2 }, { name: 'Replay & Backtest', icon: RotateCcw }, { name: 'Operations', icon: Gauge },
];

/** Evidence chips: each one is a real predicate over the measured signal payload. */
const chips = ['Direction', 'Strength', 'Confidence', 'Strategy', 'Model', 'Regime', 'Session', 'Evidence'] as const;
type Chip = (typeof chips)[number];

const chipPredicates: Record<Chip, (signal: EngineSignal) => boolean> = {
  Direction: (s) => s.direction !== 'hold',
  Strength: (s) => s.strength === 'strong' || s.strength === 'very_strong',
  Confidence: (s) => typeof s.confidence === 'number' && s.confidence >= 0.6,
  Strategy: (s) => s.strategies_agreeing.length * 2 >= Math.max(1, s.total_strategies),
  Model: (s) => Boolean(s.metadata && typeof s.metadata === 'object' && 'model_version' in s.metadata),
  Regime: (s) => Boolean(s.regime) && s.regime.toLowerCase() !== 'unknown',
  Session: (s) => Boolean(s.session) && s.session.toLowerCase() !== 'unknown',
  Evidence: (s) => s.risk_reward_ratio > 0 && s.stop_loss > 0 && s.take_profit > 0,
};

/** AND-combine the active evidence chips. Exported for the safety tests. */
export function applyEvidenceChips(signals: EngineSignal[], active: string[]): EngineSignal[] {
  const predicates = active
    .filter((name): name is Chip => (chips as readonly string[]).includes(name))
    .map((name) => chipPredicates[name]);
  if (!predicates.length) return signals;
  return signals.filter((signal) => predicates.every((predicate) => predicate(signal)));
}

export function filterSignalsByDirection(signals: EngineSignal[], direction: 'all' | 'BUY' | 'SELL'): EngineSignal[] {
  if (direction === 'all') return signals;
  return signals.filter((signal) => signal.direction.toUpperCase() === direction);
}

// ── measured helpers ────────────────────────────────────────────────────────

/** A wall clock that ticks — freshness stamps must age while you watch them. */
function useNow(intervalMs = 5000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}

function ageLabel(fromEpochSeconds: number | undefined, now: number): string {
  if (typeof fromEpochSeconds !== 'number' || !Number.isFinite(fromEpochSeconds)) return 'unmeasured';
  const seconds = Math.max(0, Math.round(now / 1000 - fromEpochSeconds));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

function ageSeconds(fromEpochSeconds: number | undefined, now: number): number | null {
  if (typeof fromEpochSeconds !== 'number' || !Number.isFinite(fromEpochSeconds)) return null;
  return Math.max(0, Math.round(now / 1000 - fromEpochSeconds));
}

function isoAge(iso: string | null | undefined, now: number): string {
  if (!iso) return 'never recorded';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return 'unreadable timestamp';
  const days = Math.max(0, Math.round((now - t) / 86_400_000));
  if (days === 0) return 'today';
  return `${days}d ago`;
}

function fmt(value: number | null | undefined, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Unavailable';
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function priceDigits(last: number): number {
  if (last >= 1000) return 2;
  if (last >= 10) return 3;
  return 5;
}

/** Pull the human-readable refusal out of an API error — printed verbatim. */
function apiErrorDetail(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = response?.data?.detail;
  const text = typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : '';
  const status = response?.status ? ` (${response.status})` : '';
  return text ? `${text}${status}` : err instanceof Error ? err.message : 'Unknown failure';
}

// ── local config (persisted, labeled as local) ─────────────────────────────

interface IntelligenceView {
  name: string;
  workspace: Workspace;
  symbol: string;
  chips: string[];
  direction: 'all' | 'BUY' | 'SELL';
  timeframe: string;
  session: string;
}

const VIEWS_KEY = 'hopefx.intelligence.saved-views.v1';
const CONTROLS_KEY = 'hopefx.intelligence.required-controls.v1';

function loadViews(): IntelligenceView[] {
  try {
    const raw = window.localStorage.getItem(VIEWS_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as IntelligenceView[]).filter((v) => v && typeof v.name === 'string') : [];
  } catch {
    return [];
  }
}

function persistViews(views: IntelligenceView[]): void {
  try {
    window.localStorage.setItem(VIEWS_KEY, JSON.stringify(views));
  } catch {
    /* storage full or blocked — the view simply is not remembered */
  }
}

const REQUIRED_CONTROLS = ['Market data freshness', 'Model evidence completeness', 'Risk policy selected', 'Human approval quorum', 'Settlement review owner', 'Paper/live mode lock'] as const;

function loadRequiredControls(): Record<string, boolean> {
  const defaults: Record<string, boolean> = {};
  for (const control of REQUIRED_CONTROLS) defaults[control] = control !== 'Human approval quorum' && control !== 'Settlement review owner';
  try {
    const raw = window.localStorage.getItem(CONTROLS_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === 'object') return { ...defaults, ...(parsed as Record<string, boolean>) };
  } catch {
    /* corrupt config — fall back to defaults */
  }
  return defaults;
}

// ── shared atoms ────────────────────────────────────────────────────────────

const StatusBadge: React.FC<{ children: React.ReactNode; status?: Tone; title?: string }> = ({ children, status = 'muted', title }) => (
  <span title={title} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 7px', borderRadius: 5, backgroundColor: status === 'green' ? 'rgb(var(--gain-rgb) / .1)' : status === 'amber' ? 'rgb(var(--warn-rgb) / .1)' : status === 'red' ? 'rgb(var(--loss-rgb) / .1)' : 'var(--surface-hover)', border: `1px solid ${status === 'green' ? 'rgb(var(--gain-rgb) / .3)' : status === 'amber' ? 'rgb(var(--warn-rgb) / .3)' : status === 'red' ? 'rgb(var(--loss-rgb) / .3)' : 'var(--border)'}`, fontSize: 'var(--fs-micro)', fontWeight: 800, color: ({ green: 'var(--ok)', amber: 'var(--degraded)', red: 'var(--failed)', blue: 'var(--link)', muted: 'var(--text-muted)' } as Record<Tone, string>)[status] }}>{children}</span>
);

/**
 * A cycling selector. Fully controlled wherever state exists — every instance
 * on this page now drives something real (instrument, filters, strategy,
 * window, saved views); the decorative uses are gone.
 */
const MiniSelect: React.FC<{ label: string; value: string; options?: string[]; onChange?: (next: string) => void; disabled?: boolean }> = ({ label: fieldLabel, value, options = [], onChange, disabled }) => {
  const choices = options.length ? options : [value];
  const advance = () => {
    if (!onChange || disabled) return;
    const next = choices[(choices.indexOf(value) + 1) % choices.length] ?? value;
    onChange(next);
  };
  return <button type="button" aria-label={`${fieldLabel}: ${value}`} disabled={disabled} onClick={advance} style={{ display: 'flex', flexDirection: 'column', gap: 3, alignItems: 'flex-start', minWidth: 104, padding: '7px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: disabled ? 'var(--surface-hover)' : 'var(--surface)', color: disabled ? 'var(--text-faint)' : 'var(--text)', cursor: disabled ? 'not-allowed' : 'pointer' }}>
    <span style={label}>{fieldLabel}</span><span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-body)', fontWeight: 700 }}>{value}<ChevronDown size={13} color="var(--text-muted)" /></span>
  </button>;
};

const Metric: React.FC<{ name: string; value: string; sub: string; status?: Tone }> = ({ name, value, sub, status = 'muted' }) => <div style={{ ...panel, padding: '12px 14px', flex: 1, minWidth: 130 }}><div style={label}>{name}</div><div style={{ fontSize: 'var(--fs-head)', fontWeight: 850, marginTop: 5, ...tone(status) }}>{value}</div><div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 3 }}>{sub}</div></div>;

// ── the real chart: session price history from measured ticks ───────────────

type TickPoint = { t: number; last: number };

/**
 * Accumulates the ticks this browser session has actually measured for one
 * symbol from /trading/prices polls. Nothing is pre-drawn: the series starts
 * empty and grows with real observations, and switching instrument starts a
 * fresh, honestly-labeled window.
 */
function useSessionPriceHistory(symbol: string, prices?: Record<string, { bid: number; ask: number; last: number; timestamp: number }>): { points: TickPoint[]; lastTickAt?: number } {
  const [points, setPoints] = useState<TickPoint[]>([]);
  const [forSymbol, setForSymbol] = useState(symbol);
  useEffect(() => {
    if (forSymbol !== symbol) { setPoints([]); setForSymbol(symbol); return; }
    const row = prices?.[symbol];
    if (!row || typeof row.last !== 'number' || !Number.isFinite(row.last)) return;
    const t = typeof row.timestamp === 'number' && Number.isFinite(row.timestamp) ? row.timestamp : Date.now() / 1000;
    setPoints((prev) => {
      const lastPoint = prev[prev.length - 1];
      if (lastPoint && Math.abs(lastPoint.t - t) < 1e-9 && lastPoint.last === row.last) return prev;
      return [...prev, { t, last: row.last }].slice(-240);
    });
  }, [prices, symbol, forSymbol]);
  const lastTickAt = points.length ? points[points.length - 1]?.t : undefined;
  return { points, lastTickAt };
}

const SessionChart: React.FC<{ symbol: string; points: TickPoint[]; regime?: string; lastTickAt?: number; now: number }> = ({ symbol, points, regime, lastTickAt, now }) => {
  if (points.length < 2) {
    return <div style={{ position: 'relative', height: 218, overflow: 'hidden', borderRadius: 8, backgroundImage: 'linear-gradient(180deg, rgb(var(--info-rgb) / .16), rgb(var(--bg-rgb) / .28))', display: 'grid', placeItems: 'center' }}>
      <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 18 }}>
        <Activity size={22} style={{ marginBottom: 8, color: 'var(--link)' }} />
        <div style={{ fontWeight: 800, color: 'var(--text)' }}>Collecting measured ticks — {points.length} so far</div>
        <div style={{ fontSize: 'var(--fs-micro)', marginTop: 5 }}>The series draws from live {symbol} price polls as they arrive. Nothing is pre-drawn and no shape is invented while the window fills.</div>
      </div>
    </div>;
  }
  const values = points.map((p) => p.last);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const coords = points.map((p, i) => `${(i / (points.length - 1)) * 100},${100 - ((p.last - min) / span) * 92 - 4}`).join(' ');
  // Bind the endpoints ONCE, with fallbacks — index access is not asserted present.
  const firstValue = values[0] ?? min;
  const lastValue = values[values.length - 1] ?? min;
  const rising = (points[points.length - 1]?.last ?? 0) >= (points[0]?.last ?? 0);
  const clock = (t: number) => new Date(t * 1000).toLocaleTimeString(undefined, { hour12: false });
  const digits = priceDigits(points[points.length - 1]?.last ?? 0);
  return <div style={{ position: 'relative', height: 218, overflow: 'hidden', borderRadius: 8, backgroundImage: 'linear-gradient(180deg, rgb(var(--info-rgb) / .16), rgb(var(--bg-rgb) / .28))' }}>
    <div style={{ position: 'absolute', inset: 0, backgroundImage: 'linear-gradient(var(--border-strong) 1px, transparent 1px), linear-gradient(90deg, var(--border-strong) 1px, transparent 1px)', backgroundSize: '25% 25%', opacity: .45 }} />
    <div style={{ position: 'absolute', left: 10, top: 11, display: 'flex', gap: 8, zIndex: 1 }}>
      <StatusBadge status="blue">{symbol} · measured session</StatusBadge>
      {regime && <StatusBadge status="muted">REGIME: {regime.toUpperCase()}</StatusBadge>}
      <StatusBadge status={rising ? 'green' : 'red'}>{rising ? 'NET UP' : 'NET DOWN'} {fmt(((points[points.length - 1]?.last ?? 0) - (points[0]?.last ?? 0)), digits)}</StatusBadge>
    </div>
    <div style={{ position: 'absolute', right: 10, top: 11, zIndex: 1 }}><StatusBadge status="muted">max {fmt(max, digits)} · min {fmt(min, digits)}</StatusBadge></div>
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: 'absolute', inset: '42px 0 22px', width: '100%', height: 'calc(100% - 64px)' }} aria-label={`${symbol} measured session price chart`}>
      <defs><linearGradient id="sessionFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--link)" stopOpacity=".24" /><stop offset="1" stopColor="var(--link)" stopOpacity="0" /></linearGradient></defs>
      <polygon points={`0,${100 - ((firstValue - min) / span) * 92 - 4} ${coords} 100,100 0,100`} fill="url(#sessionFill)" />
      <polyline points={coords} fill="none" stroke="var(--link)" strokeWidth="1.3" vectorEffect="non-scaling-stroke" />
      <circle cx="100" cy={100 - ((lastValue - min) / span) * 92 - 4} r="1.8" fill="var(--link)" />
    </svg>
    <div style={{ position: 'absolute', bottom: 7, left: 10, right: 10, display: 'flex', justifyContent: 'space-between', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', zIndex: 1 }}>
      <span>{points.length} measured ticks · {clock(points[0]?.t ?? 0)} → {clock(points[points.length - 1]?.t ?? 0)}</span>
      <span>last tick {ageLabel(lastTickAt, now)} · this browser session only</span>
    </div>
  </div>;
};

// Retained layout reference, not the operational agent roster and never counted as a live agent.
const _AgentRow: React.FC<{ name: string; role: string; status: Tone; confidence: string; task: string; permission: string }> = ({ name, role, status, confidence, task, permission }) => <div style={{ display: 'grid', gridTemplateColumns: '1.15fr .9fr 1.2fr .7fr .9fr', gap: 12, alignItems: 'center', padding: '11px 12px', borderTop: '1px solid var(--border)', fontSize: 'var(--fs-label)'}}><div style={{ display: 'flex', alignItems: 'center', gap: 9 }}><div style={{ width: 25, height: 25, display: 'grid', placeItems: 'center', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--link)' }}><Bot size={14} /></div><div><strong style={{ color: 'var(--text)', display: 'block' }}>{name}</strong><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>{role}</span></div></div><StatusBadge status={status}>{status === 'green' ? 'ONLINE' : status === 'amber' ? 'REVIEW' : 'PAUSED'}</StatusBadge><span style={{ color: 'var(--text-muted)' }}>{task}</span><span style={{ fontWeight: 800, ...tone(status === 'red' ? 'red' : 'green') }}>{confidence}</span><span style={{ color: 'var(--text-muted)' }}>{permission}</span></div>;

// ── Overview: measured metrics + real required controls ─────────────────────

type SourceSnapshot<T> = { data?: T; status: string; updatedAt?: number };
type BrainState = { margin_used?: number; equity?: number; account_balance?: number; market_regime?: Record<string, string>; system_state?: string };
type SafeOverview = { paper_mode?: boolean; human_approval_required?: boolean; pending_proposals?: number; capabilities?: Record<string, boolean> };

const Overview: React.FC<{
  signals: EngineSignal[];
  analytics?: SignalAnalyticsReport;
  sourceState?: string;
  onConfigureControls?: () => void;
  mlHealth: SourceSnapshot<MlHealth>;
  brain: SourceSnapshot<BrainState>;
  safe: SourceSnapshot<SafeOverview>;
  prices: SourceSnapshot<Record<string, { bid: number; ask: number; last: number; timestamp: number }>>;
  symbol: string;
  chartPoints: TickPoint[];
  lastTickAt?: number;
  requiredControls: Record<string, boolean>;
  now: number;
}> = ({ signals, analytics: _analytics, sourceState = 'authoritative sources loading', onConfigureControls, mlHealth, brain, safe, prices, symbol, chartPoints, lastTickAt, requiredControls, now }) => {
  const ml = mlHealth.data;
  const brainData = brain.data;
  const safeData = safe.data;
  const tickAge = ageSeconds(lastTickAt ?? (prices.data?.[symbol]?.timestamp), now);
  const regime = brainData?.market_regime?.[symbol];

  // Required controls: every row is a measured state or an honest absence,
  // annotated with the operator's own local requirement selection.
  const controlRows: Array<[string, string, Tone]> = [
    ['Market data', prices.status === 'ready' && tickAge !== null ? (tickAge < 60 ? `fresh · ${tickAge}s` : `aging · ${tickAge}s`) : `source ${prices.status}`, prices.status === 'ready' && tickAge !== null && tickAge < 60 ? 'green' : prices.status === 'ready' ? 'amber' : 'red'],
    ['Model evidence', ml ? `${ml.status} · OOS ${ml.oos_accuracy !== null ? `${(ml.oos_accuracy * 100).toFixed(1)}%` : 'unmeasured'}` : 'ml health unavailable', ml?.status === 'ok' ? 'green' : ml ? 'amber' : 'red'],
    ['Risk policy', safeData?.paper_mode === true ? 'paper-safe (measured)' : safeData?.paper_mode === false ? 'live-capable (measured)' : 'safe platform unavailable', safeData?.paper_mode === true ? 'green' : safeData?.paper_mode === false ? 'red' : 'amber'],
    ['Human approval', safeData ? `${safeData.pending_proposals ?? 0} pending · ${safeData.human_approval_required ? 'required' : 'not required'}` : 'unavailable', (safeData?.pending_proposals ?? 0) > 0 ? 'amber' : safeData ? 'green' : 'red'],
    ['Settlement ops', 'reconciliation source not connected', 'muted'],
    ['Live capital', safeData?.paper_mode === true ? 'locked by paper mode (measured)' : safeData?.paper_mode === false ? 'UNLOCKED — review gates' : 'mode unmeasured', safeData?.paper_mode === true ? 'muted' : safeData?.paper_mode === false ? 'red' : 'amber'],
  ];

  return <>
    <div role="status" style={{ ...panel, padding: '8px 12px', marginBottom: 12, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>Data state: <strong style={{ color: sourceState === 'authoritative sources ready' ? 'var(--ok)' : 'var(--degraded)' }}>{sourceState}</strong>. Unavailable values are not substituted with mock data.</div>
    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
      <Metric name="Active signals" value={sourceState === 'authoritative sources ready' ? String(signals.length) : 'Unmeasured'} sub="from the active signal source" />
      <Metric name="Model OOS accuracy" value={ml?.oos_accuracy != null ? `${(ml.oos_accuracy * 100).toFixed(1)}%` : 'Unavailable'} sub={ml ? `${ml.model_id ?? 'unregistered model'} · ${ml.feature_count} features` : 'no verified ml-health measurement'} status={ml ? (ml.status === 'ok' ? 'green' : 'amber') : 'muted'} />
      <Metric name="Live exposure" value={brainData?.margin_used != null ? `$${fmt(brainData.margin_used)}` : 'Unavailable'} sub={brainData?.equity != null ? `equity $${fmt(brainData.equity)} · brain state` : 'no verified brain-state measurement'} status={brainData ? 'green' : 'muted'} />
      <Metric name="Model freshness" value={ml?.last_trained_at ? isoAge(ml.last_trained_at, now) : 'Unavailable'} sub={ml?.last_trained_at ? `trained ${ml.last_trained_at.slice(0, 10)} · calibrator ${ml.calibrator_available ? 'available' : 'unavailable'}` : 'no verified training record'} status={ml?.last_trained_at ? (ml.calibrator_available ? 'green' : 'amber') : 'muted'} />
    </div>
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.55fr) minmax(280px, .8fr)', gap: 12, alignItems: 'stretch' }}>
      <section style={{ ...panel, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}><div><div style={label}>Market intelligence</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-title)', color: 'var(--text)' }}>{symbol} session surface</h2></div><div style={{ display: 'flex', gap: 5 }}><StatusBadge status={prices.status === 'ready' ? 'green' : 'amber'}>{prices.status === 'ready' ? 'LIVE TICKS' : `SOURCE ${prices.status.toUpperCase()}`}</StatusBadge><StatusBadge status="muted">SOURCE: /TRADING/PRICES</StatusBadge></div></div>
        <SessionChart symbol={symbol} points={chartPoints} regime={regime} lastTickAt={lastTickAt} now={now} />
        <div style={{ display: 'flex', gap: 18, marginTop: 10, color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, backgroundColor: 'var(--link)', marginRight: 5 }} />measured last price</span><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, backgroundColor: 'var(--ok)', marginRight: 5 }} />net direction this session</span><span>every point is a real observation — the window starts empty and fills as ticks arrive</span></div>
      </section>
      <section style={{ ...panel, padding: 14 }}><div style={{ ...label, marginBottom: 10 }}>Required controls — measured states</div>
        {controlRows.map(([name, value, rowTone]) => <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '9px 0', borderBottom: '1px solid var(--border)', fontSize: 'var(--fs-label)'}}>
          <span style={{ color: 'var(--text-muted)' }}>{name}{requiredControls[name] === false && <em style={{ display: 'block', fontSize: 'var(--fs-micro)', fontStyle: 'normal', color: 'var(--text-faint)' }}>not required (your local config)</em>}</span>
          <strong style={tone(rowTone)}>{value}</strong>
        </div>)}
        <button type="button" onClick={onConfigureControls} style={{ marginTop: 12, width: '100%', display: 'flex', justifyContent: 'center', gap: 7, alignItems: 'center', padding: '8px 10px', borderRadius: 7, backgroundColor: 'var(--raised)', border: '1px solid var(--border)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' }}><SlidersHorizontal size={14} /> Configure required controls</button>
      </section>
    </div>
    <div style={{ marginTop: 12 }}><RiskTransparencyStrip /></div><div style={{ marginTop: 12 }}><MlSafetyStrip /></div>
    <div style={{ ...panel, marginTop: 12, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}><div><div style={label}>Active signal queue</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>What the brain is considering now</h2></div><StatusBadge status={signals.length ? 'green' : 'muted'}>{sourceState === 'authoritative sources ready' ? `${signals.length} ACTIVE` : 'UNMEASURED'}</StatusBadge></div>{signals.length ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>{signals.slice(0, 3).map(signal => <SignalIntelligenceCard key={signal.id} signal={signal} />)}</div> : <EmptyState icon="·" title={sourceState === 'authoritative sources ready' ? 'No active signals' : 'Signal source unavailable'} description={sourceState === 'authoritative sources ready' ? 'No current signals were returned.' : 'The signal source has not provided a usable snapshot.'} links={[]} />}</div>
  </>;
};

// ── Agents & Teams: unchanged real wiring (generation jobs + supervisor tasks) ──

const Agents: React.FC<{ teams: ReturnType<typeof useAICommandCenter>['sources']['teams'] }> = ({ teams }) => {
  const tasks = useQuery<{ items: Array<{ id: string; prompt: string; status: string; last_execution?: { graph?: { succeeded?: number; failed?: number; timed_out?: number } } }> }>({
    queryKey: ['ai-core', 'supervisor-tasks'],
    queryFn: async () => (await aiCoreApi.supervisorTasks()).data,
    refetchInterval: 6000,
  });
  const jobs = useQuery<{ jobs: GenerationJob[]; running: number; queued: number; max_concurrent: number; max_queued: number }>({
    queryKey: ['ai-core', 'generate-jobs'],
    queryFn: async () => (await aiCoreApi.generateJobs()).data,
    refetchInterval: (query) => query.state.data?.running || query.state.data?.queued ? 900 : 6000,
  });
  const snapshot = jobs.data;
  const activeJobs = snapshot?.jobs.filter(job => job.state === 'running' || job.state === 'queued') ?? [];
  return <section style={{ ...panel, padding: 16 }}>
    <div style={label}>Agent control plane</div>
    <h2 style={{ color: 'var(--text)', margin: '5px 0 12px' }}>Operator work</h2>
    <p role="status" style={{ color: 'var(--text-dim)' }}>
      {jobs.isError ? 'Generation status unavailable. Capacity and activity cannot be verified.'
        : !snapshot ? 'Loading operator job status…'
        : `Generations: ${snapshot.running} running of ${snapshot.max_concurrent} configured slots · ${snapshot.queued} waiting of ${snapshot.max_queued} queue slots`}
    </p>
    {activeJobs.length ? <div style={{ display: 'grid', gap: 8 }}>
      {activeJobs.map(job =>
        <div key={job.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 7 }}>
          <strong style={{ color: 'var(--text)' }}>{job.state === 'queued' ? 'Waiting' : 'Running'}</strong>
          <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{job.prompt}</span>
        </div>)}
    </div> : snapshot && <p style={{ color: 'var(--text-muted)' }}>No active generation jobs for this operator.</p>}
    <h3 style={{ color: 'var(--text)', margin: '18px 0 8px' }}>Stored supervisor task status</h3>
    {tasks.isError ? <p role="alert" style={{ color: 'var(--degraded)' }}>Supervisor task status unavailable.</p>
      : !tasks.data ? <p style={{ color: 'var(--text-muted)' }}>Loading supervisor tasks…</p>
      : tasks.data.items.length ? <div style={{ display: 'grid', gap: 8 }}>
        {tasks.data.items.slice(0, 10).map(task => <div key={task.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 7 }}>
          <strong style={{ color: 'var(--text)' }}>{task.status.replace(/_/g, ' ')}</strong>
          <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{task.prompt}</span>
          {task.last_execution?.graph && <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: 5 }}>
            {task.last_execution.graph.succeeded ?? 'unmeasured'} succeeded · {task.last_execution.graph.failed ?? 'unmeasured'} failed · {task.last_execution.graph.timed_out ?? 'unmeasured'} timed out
          </small>}
        </div>)}
      </div> : <p style={{ color: 'var(--text-muted)' }}>No supervisor tasks for this operator.</p>}
    <p style={{ color: 'var(--text-muted)' }}>Team directory: {teams.status}. Supervisor tasks run only after approval; generation slots and read-only task slots are separate pools.</p>
    <Link to="/ai-core" style={{ color: 'var(--text)' }}>Open AI Core workbench</Link>
  </section>;
};

// ── Futures & Markets: the real measured price board ────────────────────────

type PriceRow = { bid: number; ask: number; last: number; timestamp: number };

const Markets: React.FC<{
  market: ReturnType<typeof useAICommandCenter>['sources']['prices'];
  symbols: ReturnType<typeof useAICommandCenter>['sources']['symbols'];
  now: number;
}> = ({ market, symbols, now }) => {
  const [marketFilter, setMarketFilter] = useState('All markets');
  const [sortMode, setSortMode] = useState('Symbol A→Z');
  const priceMap: Record<string, PriceRow> = market.data ?? {};
  const specs = Array.isArray(symbols.data) ? symbols.data : [];
  const categoryOf = (symbol: string): string => specs.find((spec) => spec.symbol === symbol)?.category ?? 'other';

  const ordersQuery = useQuery<{ orders?: Array<Record<string, unknown>>; count?: number; total?: number }>({
    queryKey: ['intelligence', 'open-orders'],
    queryFn: async () => (await tradingApi.orders({ status: 'open', limit: 10 })).data,
    refetchInterval: 20_000,
    retry: 1,
  });
  const openOrders = Array.isArray(ordersQuery.data?.orders) ? ordersQuery.data!.orders! : Array.isArray(ordersQuery.data) ? (ordersQuery.data as unknown as Array<Record<string, unknown>>) : [];

  const filters = ['All markets', ...Array.from(new Set(specs.map((spec) => spec.category || 'other'))).sort()];
  const rows = Object.entries(priceMap)
    .filter(([symbol]) => marketFilter === 'All markets' || categoryOf(symbol) === marketFilter)
    .map(([symbol, row]) => ({ symbol, category: categoryOf(symbol), ...row, spread: typeof row.ask === 'number' && typeof row.bid === 'number' ? row.ask - row.bid : null }))
    .sort((a, b) => sortMode === 'Widest spread' ? (b.spread ?? 0) - (a.spread ?? 0)
      : sortMode === 'Stalest tick' ? (a.timestamp ?? 0) - (b.timestamp ?? 0)
      : a.symbol.localeCompare(b.symbol));
  const newestTick = rows.reduce((newest, row) => Math.max(newest, row.timestamp ?? 0), 0);

  return <div style={{ display: 'grid', gridTemplateColumns: '1.3fr .7fr', gap: 12 }}>
    <section style={{ ...panel, padding: 10, gridColumn: '1 / -1', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
      <StatusBadge status={market.status === 'ready' ? 'green' : market.status === 'loading' ? 'blue' : 'amber'}>MARKET SOURCE: {market.status.toUpperCase()}</StatusBadge>
      <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)'}}>{market.status === 'ready' ? `${rows.length} symbols measured · snapshot ${ageLabel(newestTick || undefined, now)}` : market.status === 'loading' ? 'Waiting for authoritative market data' : 'Market values unavailable; no fallback data is shown'}</span>
      <span style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
        <MiniSelect label="Market" value={marketFilter} options={filters.length > 1 ? filters : ['All markets']} onChange={setMarketFilter} disabled={market.status !== 'ready'} />
        <MiniSelect label="Sort" value={sortMode} options={['Symbol A→Z', 'Widest spread', 'Stalest tick']} onChange={setSortMode} disabled={market.status !== 'ready'} />
      </span>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Measured prices</div>
      <h2 style={{ margin: '4px 0 10px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Live board — {market.status === 'ready' ? `${rows.length} symbols` : `source ${market.status}`}</h2>
      {market.status === 'ready' && rows.length ? <div style={{ maxHeight: 420, overflowY: 'auto' }}>
        {rows.map((row) => {
          const digits = priceDigits(row.last ?? 0);
          const tickAge = ageSeconds(row.timestamp, now);
          return <div key={row.symbol} style={{ display: 'grid', gridTemplateColumns: '1.1fr .6fr .75fr .75fr .75fr .9fr', gap: 10, alignItems: 'center', padding: '9px 0', borderBottom: '1px solid var(--border)', fontSize: 'var(--fs-label)' }}>
            <div><strong style={{ color: 'var(--text)', display: 'block' }}>{row.symbol}</strong><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{row.category}</span></div>
            <StatusBadge status={tickAge !== null && tickAge < 60 ? 'green' : 'amber'}>{tickAge !== null ? `${tickAge}s` : 'age n/a'}</StatusBadge>
            <span style={{ color: 'var(--text-muted)' }}>bid {fmt(row.bid, digits)}</span>
            <span style={{ color: 'var(--text-muted)' }}>ask {fmt(row.ask, digits)}</span>
            <strong style={tone('blue')}>{fmt(row.last, digits)}</strong>
            <span style={{ color: 'var(--text-muted)' }}>spread {row.spread !== null ? fmt(row.spread, digits) : 'n/a'}</span>
          </div>;
        })}
      </div> : market.status === 'loading' ? <PanelSkeleton rows={6} /> : <EmptyState icon="·" title="Market source unavailable" description="No measured prices to print. Fallback numbers are never substituted." links={[]} />}
      <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
        {[['Futures chain', 'not connected — no GC contract data on this deployment'], ['Options chain', 'not connected — exercise/assignment data unavailable']].map(([name, reason]) =>
          <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '9px 0', borderTop: '1px solid var(--border)', fontSize: 'var(--fs-label)' }}>
            <span style={{ color: 'var(--text-muted)' }}>{name}<em style={{ display: 'block', fontStyle: 'normal', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{reason}</em></span>
            <StatusBadge status="muted">UNAVAILABLE</StatusBadge>
          </div>)}
      </div>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Settlement queue — real open orders</div>
      <h2 style={{ margin: '4px 0 10px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Operator review</h2>
      {ordersQuery.isError ? <EmptyState icon="·" title="Order source unavailable" description="The orders endpoint did not answer; no queue is invented." links={[]} />
        : openOrders.length ? openOrders.slice(0, 8).map((order) => {
          const id = String(order.order_id ?? order.id ?? 'order');
          const orderStatus = String(order.status ?? 'unknown');
          return <div key={id} style={{ padding: '11px 0', borderBottom: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-label)' }}>
              <strong style={{ color: 'var(--text)' }}>{id.slice(0, 12)}</strong>
              <StatusBadge status={orderStatus === 'open' ? 'amber' : 'blue'}>{orderStatus.toUpperCase()}</StatusBadge>
            </div>
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{String(order.symbol ?? 'symbol n/a')} · {String(order.side ?? 'side n/a')} · measured from /trading/orders</div>
          </div>;
        })
        : <EmptyState icon="·" title="No open orders" description="The blotter is empty — nothing is awaiting settlement. This is the measured state, not a placeholder." links={[]} />}
      <Link to="/orders" style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 6, textDecoration: 'none' }}>Open the orders blotter<ExternalLink size={12} /></Link>
    </section>
  </div>;
};

// ── Strategy Lab: a real experiment launcher ────────────────────────────────

interface RunBacktestResult {
  run_id?: string; strategy?: string; symbol?: string; status?: string; error?: string | null;
  total_return_pct?: number; max_drawdown_pct?: number; sharpe_ratio?: number;
  total_trades?: number; win_rate_pct?: number; created_at?: string;
  /** Non-empty decisions the strategy produced (entries + exits). */
  signals?: number;
  /** Named honesty note from the engine — set when a run completes with zero
   *  signals, so a flat 0.00% is never read as the strategy's performance. */
  notice?: string | null;
}

const windowPresets: Record<string, number> = { '90 days': 90, '1 year': 365, '2 years': 730, '4 years': 1460 };

const StrategyLab: React.FC<{
  backtests: ReturnType<typeof useAICommandCenter>['sources']['backtests'];
  walkForward: ReturnType<typeof useAICommandCenter>['sources']['walkForward'];
  mlHealth: SourceSnapshot<MlHealth>;
  symbols: ReturnType<typeof useAICommandCenter>['sources']['symbols'];
  selectedSymbol: string;
  setSelectedSymbol: (next: string) => void;
}> = ({ backtests, walkForward, mlHealth, symbols, selectedSymbol, setSelectedSymbol }) => {
  const [strategy, setStrategy] = useState<string | null>(null);
  const [windowPreset, setWindowPreset] = useState('1 year');
  const [capital, setCapital] = useState('10000');

  const strategiesQuery = useQuery<{ strategies?: string[] } | string[]>({
    queryKey: ['intelligence', 'backtest-strategies'],
    queryFn: async () => (await backtestApi.strategies()).data,
    staleTime: 300_000,
    retry: 1,
  });
  const strategyNames = useMemo(() => {
    const data = strategiesQuery.data;
    const list = Array.isArray(data) ? data : Array.isArray(data?.strategies) ? data!.strategies! : [];
    return list.filter((name): name is string => typeof name === 'string');
  }, [strategiesQuery.data]);

  const runBacktest = useMutation({
    mutationFn: async (): Promise<RunBacktestResult> => {
      const days = windowPresets[windowPreset] ?? 365;
      const end = new Date();
      const start = new Date(end.getTime() - days * 86_400_000);
      const response = await backtestApi.run({
        strategy: strategy ?? strategyNames[0] ?? 'MovingAverageCrossover',
        symbol: selectedSymbol,
        start_date: start.toISOString().slice(0, 10),
        end_date: end.toISOString().slice(0, 10),
        initial_capital: Number(capital) || 10000,
        data_frequency: '1d',
      });
      return response.data as RunBacktestResult;
    },
  });

  const stored: unknown = backtests.data;
  const storedRuns: RunBacktestResult[] = Array.isArray(stored)
    ? (stored as RunBacktestResult[])
    : Array.isArray((stored as { runs?: unknown } | undefined)?.runs)
      ? ((stored as { runs: RunBacktestResult[] }).runs)
      : [];
  const latest: RunBacktestResult | null = runBacktest.data ?? storedRuns[0] ?? null;

  const wfData = walkForward.data as { results?: Array<Record<string, unknown>>; total?: number } | Array<Record<string, unknown>> | undefined;
  const wfRuns = Array.isArray(wfData) ? wfData : Array.isArray(wfData?.results) ? wfData!.results! : [];
  const ml = mlHealth.data;

  const scorecardRows: Array<[string, string, Tone]> = latest ? [
    ['Sharpe ratio', fmt(latest.sharpe_ratio, 4), (latest.sharpe_ratio ?? -1) >= 0 ? 'green' : 'red'],
    ['Max drawdown', `${fmt(latest.max_drawdown_pct, 2)}%`, (latest.max_drawdown_pct ?? 100) <= 10 ? 'green' : (latest.max_drawdown_pct ?? 100) <= 20 ? 'amber' : 'red'],
    ['Total return', `${fmt(latest.total_return_pct, 2)}%`, (latest.total_return_pct ?? 0) >= 0 ? 'green' : 'red'],
    ['Win rate', `${fmt(latest.win_rate_pct, 1)}%`, 'blue'],
    ['Signals emitted', String(latest.signals ?? 0), (latest.signals ?? 0) > 0 ? 'blue' : 'amber'],
    ['Trades', String(latest.total_trades ?? 0), (latest.total_trades ?? 0) > 0 ? 'blue' : 'amber'],
    ['Engine status', String(latest.status ?? 'unknown'), latest.status === 'completed' ? 'green' : 'amber'],
  ] : [];

  return <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
    <section style={{ ...panel, padding: 10, gridColumn: '1 / -1', color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
      Sources — stored backtests: <strong style={{ color: backtests.status === 'ready' ? 'var(--ok)' : 'var(--degraded)' }}>{backtests.status.toUpperCase()}</strong> ({storedRuns.length} measured) · walk-forward: <strong style={{ color: walkForward.status === 'ready' ? 'var(--ok)' : 'var(--degraded)' }}>{walkForward.status === 'degraded' ? 'NO MEASURED RUNS' : `${wfRuns.length} MEASURED`}</strong> · strategy registry: <strong style={{ color: strategiesQuery.isError ? 'var(--failed)' : 'var(--ok)' }}>{strategiesQuery.isError ? 'UNAVAILABLE' : `${strategyNames.length} BUILDABLE`}</strong>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Experiment builder — real runs</div>
      <h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Compose and launch a measured backtest</h2>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <MiniSelect label="Strategy" value={strategy ?? (strategiesQuery.isLoading ? 'loading registry…' : strategiesQuery.isError ? 'registry unavailable' : strategyNames[0] ?? 'none buildable')} options={strategyNames} onChange={setStrategy} disabled={!strategyNames.length} />
        <MiniSelect label="Symbol" value={selectedSymbol} options={Array.isArray(symbols.data) && symbols.data.length ? (symbols.data as Array<{ symbol: string }>).map((spec) => spec.symbol) : [selectedSymbol]} onChange={setSelectedSymbol} />
        <MiniSelect label="Window" value={windowPreset} options={Object.keys(windowPresets)} onChange={setWindowPreset} />
        <MiniSelect label="Capital (USD)" value={capital} options={['10000', '25000', '50000']} onChange={setCapital} />
        <MiniSelect label="Frequency" value="1d" options={['1d']} />
      </div>
      <div style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap' }}>
        <button type="button" disabled={runBacktest.isPending || !strategyNames.length} onClick={() => runBacktest.mutate()} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', borderRadius: 7, backgroundColor: runBacktest.isPending || !strategyNames.length ? 'var(--surface-hover)' : 'var(--link)', color: runBacktest.isPending || !strategyNames.length ? 'var(--text-faint)' : 'var(--accent-ink)', fontSize: 'var(--fs-label)', fontWeight: 900, border: 0, cursor: runBacktest.isPending || !strategyNames.length ? 'not-allowed' : 'pointer' }}>
          <Play size={13} /> {runBacktest.isPending ? 'Running measured backtest…' : 'Run backtest (paper data)'}
        </button>
        <Link to="/replay" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}><RotateCcw size={13} /> Replay workspace</Link>
        <Link to="/ab-testing" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Compare candidates</Link>
      </div>
      {runBacktest.isError && <div role="alert" style={{ ...panel, marginTop: 12, padding: 12, borderColor: 'rgb(var(--loss-rgb) / .4)' }}>
        <div style={{ ...label, color: 'var(--failed)' }}>Run refused — printed verbatim</div>
        <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.6, margin: '6px 0 0' }}>{apiErrorDetail(runBacktest.error)}</p>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', margin: '6px 0 0' }}>Next: the engine refuses rather than fabricates — a symbol without local history or a plan without backtest access is named in the message above. Nothing was persisted from a refused run.</p>
      </div>}
      <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
        <StatusBadge status={wfRuns.length ? 'green' : 'muted'} title="measured from /backtesting/walk-forward">WALK-FORWARD: {wfRuns.length} MEASURED RUNS</StatusBadge>
        <StatusBadge status={ml?.calibrator_available ? 'green' : 'amber'} title="measured from /ml/health">CALIBRATOR {ml?.calibrator_available ? 'AVAILABLE' : 'UNAVAILABLE'}</StatusBadge>
        <StatusBadge status="muted" title="no drift probe is wired to this surface; the value is not invented">DRIFT: UNMEASURED</StatusBadge>
      </div>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Candidate scorecard — measured engine output</div>
      <h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>{latest ? `${latest.strategy ?? 'Run'} · ${latest.symbol ?? selectedSymbol}` : 'Promotion gates'}</h2>
      {latest ? <>
        {latest.notice && <div role="alert" style={{ ...panel, marginBottom: 10, padding: 10, borderColor: 'rgb(var(--warn-rgb) / .45)' }}>
          <div style={{ ...label, color: 'var(--degraded)' }}>Engine notice — zero-signal run</div>
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.6, margin: '6px 0 0' }}>{latest.notice}</p>
        </div>}
        {scorecardRows.map(([name, value, rowTone]) => <div key={name} style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border)', padding: '9px 0', fontSize: 'var(--fs-label)' }}>
          <span style={{ color: 'var(--text-muted)' }}>{name}</span><strong style={tone(rowTone)}>{value}</strong>
        </div>)}
        <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10 }}>{runBacktest.data ? 'From the run you just launched' : 'Newest stored run'}{latest.created_at ? ` · ${latest.created_at.slice(0, 19).replace('T', ' ')}` : ''}{latest.run_id ? ` · run ${latest.run_id.slice(0, 8)}` : ''}</p>
        {latest.error && <p role="alert" style={{ color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>Engine reported: {latest.error}</p>}
      </> : <EmptyState icon="·" title="No measured runs" description="Nothing is pre-filled. Launch a backtest above or check the stored-run source — the scorecard prints only engine-measured metrics." links={[]} />}
      <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border)', padding: '9px 0', fontSize: 'var(--fs-label)', marginTop: latest ? 0 : 12 }}>
        <span style={{ color: 'var(--text-muted)' }}>Promotion approval</span><strong style={tone('red')}>quorum required · locked</strong>
      </div>
      <button type="button" disabled title="Promotion needs measured runs plus the approval quorum on /ai-operations" style={{ marginTop: 12, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 800 }}><LockKeyhole size={13} /> Request promotion approval</button>
    </section>
  </div>;
};

// ── Approvals + Operations: real safe-platform lifecycle ────────────────────

const ApprovalsWorkspace: React.FC<{ safe: SourceSnapshot<SafeOverview> }> = ({ safe }) => {
  const overview = safe.data;
  const capabilityEntries = Object.entries(overview?.capabilities ?? {});
  const enabled = capabilityEntries.filter(([, on]) => on).length;
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>Approvals</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Approval queue — measured state</h2>
    {safe.status !== 'ready' ? <p style={{ color: 'var(--degraded)', fontSize: 'var(--fs-body)' }}>Safe-platform overview is {safe.status}; approval state cannot be measured right now. Nothing is assumed pending or clear.</p> : <>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
        <Metric name="Pending proposals" value={String(overview?.pending_proposals ?? 0)} sub="from /safe-platform/overview" status={(overview?.pending_proposals ?? 0) > 0 ? 'amber' : 'green'} />
        <Metric name="Human approval" value={overview?.human_approval_required ? 'Required' : 'Not required'} sub="measured policy state" status={overview?.human_approval_required ? 'green' : 'amber'} />
        <Metric name="Capabilities on" value={`${enabled}/${capabilityEntries.length}`} sub="safe-platform capability map" status="blue" />
        <Metric name="Paper mode" value={overview?.paper_mode ? 'Engaged' : 'DISENGAGED'} sub="capital lock state" status={overview?.paper_mode ? 'green' : 'red'} />
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6, marginTop: 12 }}>Human review is required for promotion, live enablement, repair, rollback, and settlement exceptions. The proposal lifecycle (plan → approve → execute) operates on the AI Operations surface; this panel prints its measured state.</p>
    </>}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      <Link to="/ai-operations" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', borderRadius: 7, backgroundColor: 'var(--link)', color: 'var(--accent-ink)', fontSize: 'var(--fs-label)', fontWeight: 900, textDecoration: 'none' }}>Open the proposal lifecycle<ExternalLink size={12} /></Link>
      <Link to="/audit" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Audit trail<ExternalLink size={12} /></Link>
      <Link to="/ab-testing" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Strategy approvals<ExternalLink size={12} /></Link>
    </div>
  </section>;
};

const OperationsTimeline: React.FC = () => {
  const tasks = useQuery<{ items: Array<{ id: string; prompt: string; status: string; updated_at?: string; created_at?: string; last_execution?: { graph?: { succeeded?: number; failed?: number; timed_out?: number } } }> }>({
    queryKey: ['ai-core', 'supervisor-tasks'],
    queryFn: async () => (await aiCoreApi.supervisorTasks()).data,
    refetchInterval: 10_000,
  });
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>Operations</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Operations timeline — real lifecycle events</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6 }}>Supervisor task lifecycle as stored by the safe platform. Assessments, repairs, and broker events live on their own surfaces; nothing here is a reenactment.</p>
    {tasks.isError ? <p role="alert" style={{ color: 'var(--degraded)' }}>Supervisor task source unavailable — the timeline prints no invented events.</p>
      : !tasks.data ? <PanelSkeleton rows={4} />
      : tasks.data.items.length ? <div style={{ ...panel, marginTop: 14, padding: 12 }}>
        {tasks.data.items.slice(0, 8).map((task) => {
          const graph = task.last_execution?.graph;
          const statusTone: Tone = task.status === 'succeeded' || task.status === 'completed' ? 'green' : task.status === 'failed' || task.status === 'timed_out' ? 'red' : task.status === 'running' || task.status === 'executing' ? 'blue' : 'amber';
          return <div key={task.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '9px 0', borderBottom: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
            <span><strong style={{ color: 'var(--text)' }}>{task.prompt.slice(0, 60) || task.id.slice(0, 8)}</strong>{graph ? ` · ${graph.succeeded ?? 0}✓ ${graph.failed ?? 0}✗ ${graph.timed_out ?? 0}⏱` : ' · no execution recorded'}</span>
            <StatusBadge status={statusTone}>{task.status.replace(/_/g, ' ').toUpperCase()}</StatusBadge>
          </div>;
        })}
      </div>
      : <EmptyState icon="·" title="No lifecycle events stored" description="No supervisor tasks have run. Create one on AI Operations — the timeline fills with real events." links={[]} />}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      <Link to="/observability" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Observability<ExternalLink size={12} /></Link>
      <Link to="/auto-heal" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Auto-heal<ExternalLink size={12} /></Link>
      <Link to="/audit" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Audit trail<ExternalLink size={12} /></Link>
    </div>
  </section>;
};

// ── Risk & Governance / Replay: honest navigation, no dead selectors ────────

const GovernanceWorkspace: React.FC<{ workspace: Workspace; degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = ({ workspace, degraded, safe }) => {
  if (workspace === 'Approvals') return <ApprovalsWorkspace safe={safe} />;
  if (workspace === 'Operations') return <OperationsTimeline />;
  const config: Record<string, { title: string; description: string; links: Array<[string, string]> }> = {
    'Risk & Governance': { title: 'Risk and governance controls', description: 'Review kill switch, stale-model, drift, exposure, VaR/CVaR, Kelly sizing, prop-firm policy, broker connectivity, and paper/live gates.', links: [['Risk dashboard', '/risk'], ['Transparency', '/transparency'], ['Route permissions', '/observability']] },
    'Replay & Backtest': { title: 'Replay and backtest workspace', description: 'Historical window, market source, event speed, strategy set, and agent set are configured on the Replay surface itself — its controls are real there. Measured runs you launch from Strategy Lab land in the stored-run list.', links: [['Replay', '/replay'], ['Walk-forward', '/walk-forward'], ['A/B experiments', '/ab-testing']] },
  };
  const fallbackConfig = { title: 'Risk and governance controls', description: 'Review kill switch, stale-model, drift, exposure, VaR/CVaR, Kelly sizing, prop-firm policy, broker connectivity, and paper/live gates.', links: [['Risk dashboard', '/risk'], ['Transparency', '/transparency'], ['Route permissions', '/observability']] as Array<[string, string]> };
  const current = config[workspace] ?? fallbackConfig;
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>{workspace}</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>{current.title}</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6 }}>{current.description}</p>
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      {current.links.map(([action, href]) => <Link key={action} to={href} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>{action}<ExternalLink size={12} /></Link>)}
      <button type="button" disabled title={safe.data?.paper_mode ? 'Capital actions are locked because the platform measures paper mode engaged' : 'Capital action state unmeasured'} style={{ padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'not-allowed' }}>{degraded ? 'Blocked: source degraded' : 'Capital action locked in paper mode'}</button>
    </div>
  </section>;
};

const SourceHealthStrip: React.FC<{ sources: ReturnType<typeof useAICommandCenter>['sources']; symbol: string }> = ({ sources, symbol }) => {
  const items = [
    ['Market data', sources.prices], ['Brain state', sources.brain], ['Risk gate', sources.risk], ['ML health', sources.mlHealth], ['Teams', sources.teams],
  ] as const;
  return <div role="status" aria-live="polite" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
    {items.map(([name, source]) => <StatusBadge key={name} status={source.status === 'ready' ? 'green' : source.status === 'loading' ? 'blue' : 'amber'}>{name}: {source.status.toUpperCase()}</StatusBadge>)}
    <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', alignSelf: 'center' }}>instrument {symbol} · authoritative sources only</span>
  </div>;
};

// ── the page ────────────────────────────────────────────────────────────────

const AIIntelligence: React.FC = () => {
  const [workspace, setWorkspace] = useState<Workspace>('Overview');
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [activeChips, setActiveChips] = useState<string[]>(['Direction', 'Confidence', 'Evidence']);
  const [selectedSymbol, setSelectedSymbol] = useState('XAUUSD');
  const [signalDirection, setSignalDirection] = useState<'all' | 'BUY' | 'SELL'>('all');
  const [timeframe, setTimeframe] = useState('All timeframes');
  const [session, setSession] = useState('All sessions');
  const [selectedSignal, setSelectedSignal] = useState<EngineSignal | null>(null);
  const [requiredControlsOpen, setRequiredControlsOpen] = useState(false);
  const [requiredControls, setRequiredControls] = useState<Record<string, boolean>>(() => loadRequiredControls());
  const [savedViews, setSavedViews] = useState<IntelligenceView[]>(() => loadViews());
  const [activeView, setActiveView] = useState('Live state (unsaved)');
  const [saveDialogOpen, setSaveDialogOpen] = useState(false);
  const [saveName, setSaveName] = useState('');

  const now = useNow(5000);
  const commandCenter = useAICommandCenter(selectedSymbol);
  const safeQuery = useQuery({ queryKey: ['intelligence', 'safe-overview'], queryFn: async () => (await safePlatformApi.overview()).data, refetchInterval: 30_000, retry: 1 });
  const signalsQuery = useQuery({ queryKey: ['signals', 'active'], queryFn: async () => { const d = (await signalsApi.active()).data as { signals?: EngineSignal[] } | EngineSignal[]; return Array.isArray(d) ? d : (d.signals ?? []); }, refetchInterval: 20_000 });
  const analyticsQuery = useQuery({ queryKey: ['signals', 'analytics'], queryFn: async () => (await signalsApi.analytics()).data as SignalAnalyticsReport, refetchInterval: 60_000 });
  // `?? []` builds a new array every render when the query has no data, which
  // makes the memo below recompute the whole workspace on every render.
  const signals = useMemo(() => signalsQuery.data ?? [], [signalsQuery.data]);
  // useAICommandCenter hands out the endpoint PAYLOAD per slice (it unwraps
  // the AxiosResponse once, in resolve()) — the typed map flows straight down.
  const pricesData = commandCenter.sources.prices.data;
  const { points: chartPoints, lastTickAt } = useSessionPriceHistory(selectedSymbol, pricesData);

  // The real filter chain: direction → timeframe → session → evidence chips.
  const filteredSignals = useMemo(() => {
    let list = filterSignalsByDirection(signals, signalDirection);
    if (timeframe !== 'All timeframes') list = list.filter((signal) => signal.timeframe === timeframe);
    if (session !== 'All sessions') list = list.filter((signal) => signal.session.toLowerCase().includes(session.toLowerCase()));
    return applyEvidenceChips(list, activeChips);
  }, [signals, signalDirection, timeframe, session, activeChips]);
  const analytics = analyticsQuery.data;

  const safe: SourceSnapshot<SafeOverview> = { data: safeQuery.data as SafeOverview | undefined, status: safeQuery.isError ? 'degraded' : safeQuery.data ? 'ready' : 'loading', updatedAt: safeQuery.dataUpdatedAt };

  // Real freshness: the newest measurement across every polled source.
  const freshest = Math.max(
    commandCenter.sources.prices.updatedAt ?? 0,
    commandCenter.sources.brain.updatedAt ?? 0,
    safeQuery.dataUpdatedAt ?? 0,
    signalsQuery.dataUpdatedAt ?? 0,
  );
  const freshnessLabel = freshest ? ageLabel(freshest / 1000, now) : 'awaiting first measurement';

  // Real search across workspaces, signals, and the strategy registry.
  const searchMatches = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return [];
    const matches: Array<{ kind: string; name: string; action: () => void }> = [];
    for (const entry of workspaces) {
      if (entry.name.toLowerCase().includes(q)) matches.push({ kind: 'Workspace', name: entry.name, action: () => { setWorkspace(entry.name); setSearchOpen(false); } });
    }
    for (const signal of signals) {
      if (signal.id.toLowerCase().includes(q) || signal.symbol.toLowerCase().includes(q)) matches.push({ kind: 'Signal', name: `${signal.id} · ${signal.symbol} ${signal.direction}`, action: () => { setSelectedSignal(signal); setWorkspace('Signals'); setSearchOpen(false); } });
    }
    for (const spec of Array.isArray(commandCenter.sources.symbols.data) ? (commandCenter.sources.symbols.data as Array<{ symbol: string }>) : []) {
      if (spec.symbol.toLowerCase().includes(q)) matches.push({ kind: 'Instrument', name: spec.symbol, action: () => { setSelectedSymbol(spec.symbol); setSearchOpen(false); } });
    }
    return matches.slice(0, 8);
  }, [searchTerm, signals, commandCenter.sources.symbols.data]);

  const applyView = (name: string) => {
    setActiveView(name);
    if (name === 'Live state (unsaved)') return;
    const view = savedViews.find((candidate) => candidate.name === name);
    if (!view) return;
    setWorkspace(view.workspace);
    setSelectedSymbol(view.symbol);
    setActiveChips(view.chips);
    setSignalDirection(view.direction);
    setTimeframe(view.timeframe);
    setSession(view.session);
  };

  const saveCurrentView = () => {
    const name = saveName.trim();
    if (!name) return;
    const view: IntelligenceView = { name, workspace, symbol: selectedSymbol, chips: activeChips, direction: signalDirection, timeframe, session };
    const next = [...savedViews.filter((candidate) => candidate.name !== name), view];
    setSavedViews(next);
    persistViews(next);
    setActiveView(name);
    setSaveDialogOpen(false);
    setSaveName('');
  };

  const deleteActiveView = () => {
    if (activeView === 'Live state (unsaved)') return;
    const next = savedViews.filter((candidate) => candidate.name !== activeView);
    setSavedViews(next);
    persistViews(next);
    setActiveView('Live state (unsaved)');
  };

  const workspaceContent = useMemo(() => {
    if (workspace === 'Overview') return <Overview signals={signals} analytics={analytics} onConfigureControls={() => setRequiredControlsOpen(true)} sourceState={signalsQuery.isError ? 'signal source unavailable' : signalsQuery.data === undefined ? 'authoritative sources loading' : commandCenter.hasDegradedSources ? 'degraded authoritative sources' : commandCenter.isRefreshing ? 'authoritative sources refreshing' : 'authoritative sources ready'} mlHealth={commandCenter.sources.mlHealth} brain={commandCenter.sources.brain} safe={safe} prices={commandCenter.sources.prices} symbol={selectedSymbol} chartPoints={chartPoints} lastTickAt={lastTickAt} requiredControls={requiredControls} now={now} />;
    if (workspace === 'Agents & Teams') return <Agents teams={commandCenter.sources.teams} />;
    if (workspace === 'Futures & Markets') return <Markets market={commandCenter.sources.prices} symbols={commandCenter.sources.symbols} now={now} />;
    if (workspace === 'Strategy Lab') return <StrategyLab backtests={commandCenter.sources.backtests} walkForward={commandCenter.sources.walkForward} mlHealth={commandCenter.sources.mlHealth} symbols={commandCenter.sources.symbols} selectedSymbol={selectedSymbol} setSelectedSymbol={setSelectedSymbol} />;
    if (workspace === 'Ask AI') return <section style={{ ...panel, padding: 16 }}><ModelRouteBadge /><AIChat sessionId="command-center" intro="Ask about the platform or its available evidence. A model response is identified; unavailable measurements stay unavailable." placeholder="Ask the AI Command Center…" /></section>;
    if (workspace === 'Model Health') return <ModelHealthWorkspace />;
    if (workspace === 'AI Hologram') return <HologramPanel degraded={commandCenter.hasDegradedSources} />;
    if (workspace === 'Vision Scanner') return <VisionScanner />;
    if (workspace === 'Visualizations') return <VisualizationsPanel />;
    if (workspace === 'Signals') return <div style={{ display: 'grid', gap: 12 }}><div style={{ ...panel, padding: 10, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}><span style={label}>Direction</span>{(['all', 'BUY', 'SELL'] as const).map((direction) => <button key={direction} type="button" aria-pressed={signalDirection === direction} onClick={() => setSignalDirection(direction)} style={{ padding: '7px 10px', borderRadius: 6, border: `1px solid ${signalDirection === direction ? 'var(--link)' : 'var(--border)'}`, backgroundColor: signalDirection === direction ? 'var(--accent-soft)' : 'var(--surface)', color: signalDirection === direction ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>{direction === 'all' ? 'ALL DIRECTIONS' : direction}</button>)}<span style={{ ...label, marginLeft: 10 }}>Timeframe</span>{['All timeframes', '5m', '15m', '1h', '4h'].map((option) => <button key={option} type="button" aria-pressed={timeframe === option} onClick={() => setTimeframe(option)} style={{ padding: '7px 10px', borderRadius: 6, border: `1px solid ${timeframe === option ? 'var(--link)' : 'var(--border)'}`, backgroundColor: timeframe === option ? 'var(--accent-soft)' : 'var(--surface)', color: timeframe === option ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>{option.toUpperCase()}</button>)}<span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>{filteredSignals.length} of {signals.length} signals</span></div>{filteredSignals.length ? filteredSignals.map(signal => <button key={signal.id} type="button" onClick={() => setSelectedSignal(signal)} aria-label={`Inspect signal ${signal.id}`} style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, padding: 0, backgroundColor: 'transparent', cursor: 'pointer' }}><SignalIntelligenceCard signal={signal} /></button>) : <EmptyState icon="·" title="No matching signals" description="Adjust direction, timeframe, session or evidence filters — or wait for an authoritative signal payload. No signal is ever invented to fill this list." links={[]} />}</div>;
    return <GovernanceWorkspace workspace={workspace} degraded={commandCenter.hasDegradedSources} safe={safe} />;
  // The workspace branches read more source slices than were once listed —
  // a memo that omits what it reads keeps rendering stale panels.
  }, [analytics, commandCenter.hasDegradedSources, commandCenter.isRefreshing,
      commandCenter.sources.teams, commandCenter.sources.prices,
      commandCenter.sources.backtests, commandCenter.sources.walkForward,
      commandCenter.sources.mlHealth, commandCenter.sources.brain,
      commandCenter.sources.symbols, safeQuery.data, safeQuery.isError,
      signalsQuery.data, signalsQuery.isError, filteredSignals, signalDirection,
      timeframe, session, signals, workspace, selectedSymbol, chartPoints,
      lastTickAt, requiredControls, now]);

  return <PageShell title="Command center" width="standard">
    <AISurfaceBanner
      surface="AI Command Center"
      purpose="One console for measured intelligence: live sources, the model's output, and honest absences — never a fabricated number."
    />
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderBottom: '1px solid var(--border)', backgroundColor: 'var(--raised)', flexWrap: 'wrap' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text)', fontWeight: 850, fontSize: 'var(--fs-value)', minWidth: 205 }}><div style={{ display: 'grid', placeItems: 'center', width: 25, height: 25, borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--link)' }}><Sparkles size={14} /></div> AI Command Center</div>
      <div style={{ height: 27, width: 1, backgroundColor: 'var(--raised)' }} />
      <MiniSelect label="Instrument" value={selectedSymbol} options={Array.isArray(commandCenter.sources.symbols.data) && commandCenter.sources.symbols.data.length ? (commandCenter.sources.symbols.data as Array<{ symbol: string }>).map((spec) => spec.symbol) : [selectedSymbol]} onChange={setSelectedSymbol} />
      <MiniSelect label="Timeframe filter" value={timeframe} options={['All timeframes', '5m', '15m', '1h', '4h']} onChange={setTimeframe} />
      <MiniSelect label="Session filter" value={session} options={['All sessions', 'Asia', 'London', 'New York']} onChange={setSession} />
      <StatusBadge status={safe.data?.paper_mode ? 'green' : safe.data ? 'red' : 'muted'}><CircleDot size={9} /> {safe.data?.paper_mode ? 'PAPER MODE (MEASURED)' : safe.data ? 'LIVE-CAPABLE (MEASURED)' : 'MODE UNMEASURED'}</StatusBadge>
      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>data {freshnessLabel}</span>
        <button type="button" aria-label="Refresh data" onClick={commandCenter.refresh} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)' }}><RefreshCw size={14} /></button>
        <button type="button" aria-label="Open command search" onClick={() => setSearchOpen(value => !value)} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)' }}><Command size={14} /></button>
      </div>
    </div>
    <div style={{ display: 'flex', overflowX: 'auto', gap: 2, padding: '7px 12px', borderBottom: '1px solid var(--border)', backgroundColor: 'var(--raised)' }}>
      {workspaces.map(({ name, icon: Icon, count }) => <button key={name} type="button" onClick={() => setWorkspace(name)} style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '8px 10px', border: 0, borderBottom: workspace === name ? '2px solid var(--link)' : '2px solid transparent', backgroundColor: workspace === name ? 'var(--accent-soft)' : 'transparent', color: workspace === name ? 'var(--text)' : 'var(--text-muted)', whiteSpace: 'nowrap', fontSize: 'var(--fs-micro)', fontWeight: 800, cursor: 'pointer' }}><Icon size={13} />{name}{count && <span style={{ color: workspace === name ? 'var(--link)' : 'var(--text-faint)', fontSize: 'var(--fs-micro)'}}>{count}</span>}</button>)}
    </div>
    <div style={{ padding: '14px 16px 30px', maxWidth: 1500, margin: '0 auto' }}>
      <SourceHealthStrip sources={commandCenter.sources} symbol={selectedSymbol} />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 12, gap: 10, flexWrap: 'wrap' }}>
        <div>
          <StatusBadge status={commandCenter.hasDegradedSources ? 'amber' : 'green'}>{commandCenter.hasDegradedSources ? 'DEGRADED SOURCES' : commandCenter.isRefreshing ? 'REFRESHING' : 'OPERATIONAL'}</StatusBadge>
          <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', margin: '5px 0 0' }}>Every value below is measured from an authoritative source, honestly absent, or your own local configuration.</p>
        </div>
        <div style={{ display: 'flex', gap: 7, alignItems: 'center', flexWrap: 'wrap' }}>
          {/* a real list, not a cycling button: saved views are selectable by name */}
          <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 160 }}>
            <span style={label}>Saved view</span>
            <select aria-label="Saved view" value={activeView} onChange={(event) => applyView(event.target.value)} style={{ padding: '7px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 700, outline: 'none' }}>
              <option value="Live state (unsaved)">Live state (unsaved)</option>
              {savedViews.map((view) => <option key={view.name} value={view.name}>{view.name}</option>)}
            </select>
          </span>
          {activeView !== 'Live state (unsaved)' && <button type="button" aria-label={`Delete saved view ${activeView}`} onClick={deleteActiveView} style={{ display: 'grid', placeItems: 'center', width: 30, height: 30, border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', cursor: 'pointer' }}><XCircle size={14} /></button>}
          <button type="button" onClick={() => setSaveDialogOpen(true)} style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}><Database size={13} /> Save view</button>
          <button type="button" onClick={() => setSearchOpen(value => !value)} style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}><Search size={13} /> Find control</button>
          <Link to="/audit" style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', textDecoration: 'none' }}><Database size={13} /> Audit trail</Link>
        </div>
      </div>
      {searchOpen && <div style={{ ...panel, padding: 10, marginBottom: 12 }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Search size={15} color="var(--link)" />
          <input aria-label="Search workspaces, signals, instruments" autoFocus value={searchTerm} onChange={(event) => setSearchTerm(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && searchMatches[0]) searchMatches[0].action(); }} placeholder="Search workspaces, signals, instruments…" style={{ flex: 1, border: 0, outline: 0, backgroundColor: 'transparent', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
          <button type="button" aria-label="Close search" onClick={() => { setSearchOpen(false); setSearchTerm(''); }} style={{ border: 0, backgroundColor: 'transparent', color: 'var(--text-muted)' }}><XCircle size={15} /></button>
        </div>
        {searchTerm.trim() && <div style={{ marginTop: 8, display: 'grid', gap: 4 }}>
          {searchMatches.length ? searchMatches.map((match) => <button key={`${match.kind}:${match.name}`} type="button" onClick={match.action} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-label)', textAlign: 'left', cursor: 'pointer' }}><span>{match.name}</span><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{match.kind}</span></button>)
            : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', margin: 0 }}>No workspace, signal, or instrument matches “{searchTerm.trim()}”.</p>}
        </div>}
      </div>}
      <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', marginBottom: 12, alignItems: 'center' }}>
        <span style={label}>Evidence filters</span>
        {chips.map(chip => <button key={chip} type="button" aria-pressed={activeChips.includes(chip)} title={chip === 'Direction' ? 'actionable only (not hold)' : chip === 'Strength' ? 'strong or very_strong' : chip === 'Confidence' ? 'confidence ≥ 0.6' : chip === 'Strategy' ? 'strategy consensus ≥ half' : chip === 'Model' ? 'model_version provenance present' : chip === 'Regime' ? 'known regime' : chip === 'Session' ? 'known session' : 'complete SL/TP/RR evidence'} onClick={() => setActiveChips(current => current.includes(chip) ? current.filter(item => item !== chip) : [...current, chip])} style={{ padding: '6px 9px', borderRadius: 5, border: `1px solid ${activeChips.includes(chip) ? 'var(--link)' : 'var(--border)'}`, backgroundColor: activeChips.includes(chip) ? 'var(--accent-soft)' : 'var(--surface)', color: activeChips.includes(chip) ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', cursor: 'pointer' }}><SlidersHorizontal size={11} /> {chip}</button>)}
        <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{filteredSignals.length} of {signals.length} signals pass</span>
      </div>
      {signalsQuery.isLoading && workspace === 'Overview' ? <div style={{ display: 'grid', gap: 12 }}><PanelSkeleton rows={5} /><PanelSkeleton rows={4} /></div> : workspaceContent}
      <p style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 18 }}><AlertTriangle size={12} /> Model output is not financial advice. Values marked unavailable are intentionally not fabricated; verify source freshness before acting.</p>
    </div>
    {saveDialogOpen && <div role="dialog" aria-modal="true" aria-label="Save view" style={{ position: 'fixed', inset: 0, zIndex: 21, display: 'grid', placeItems: 'center', padding: 18, backgroundColor: 'rgba(3,8,16,.68)' }} onClick={() => setSaveDialogOpen(false)}>
      <section style={{ ...panel, width: 'min(440px, 96vw)', padding: 18 }} onClick={(event) => event.stopPropagation()}>
        <div style={label}>Save the console state</div>
        <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)' }}>Named view</h2>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.5 }}>Captures workspace, instrument, evidence chips, direction, timeframe and session. Stored in THIS browser (localStorage) — it is your configuration, not platform data, and it is never presented as a measurement.</p>
        <input aria-label="View name" value={saveName} onChange={(event) => setSaveName(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') saveCurrentView(); }} placeholder="e.g. Gold morning scan" autoFocus style={{ width: '100%', boxSizing: 'border-box', marginTop: 12, padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }} />
        <div style={{ display: 'flex', gap: 8, marginTop: 12, justifyContent: 'flex-end' }}>
          <button type="button" onClick={() => setSaveDialogOpen(false)} style={{ padding: '8px 12px', borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>Cancel</button>
          {/* named distinctly from the toolbar control — two buttons both called
              "Save view" is an ambiguous surface for operators and screen readers alike */}
          <button type="button" disabled={!saveName.trim()} onClick={saveCurrentView} style={{ padding: '8px 12px', borderRadius: 7, border: 0, backgroundColor: saveName.trim() ? 'var(--link)' : 'var(--surface-hover)', color: saveName.trim() ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 900 }}>Save named view</button>
        </div>
      </section>
    </div>}
    {requiredControlsOpen && <div role="dialog" aria-modal="true" aria-label="Required controls" style={{ position: 'fixed', inset: 0, zIndex: 19, display: 'grid', placeItems: 'center', padding: 18, backgroundColor: 'rgba(3,8,16,.68)' }} onClick={() => setRequiredControlsOpen(false)}>
      <section style={{ ...panel, width: 'min(520px, 96vw)', padding: 18 }} onClick={(event) => event.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div><div style={label}>Operator configuration</div><h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)' }}>Required controls</h2></div>
          <button type="button" aria-label="Close required controls" onClick={() => setRequiredControlsOpen(false)} style={{ border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', padding: 7 }}><XCircle size={15} /></button>
        </div>
        <div style={{ display: 'grid', gap: 8, marginTop: 16 }}>
          {REQUIRED_CONTROLS.map((control) => <label key={control} style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '10px 0', borderBottom: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
            <input type="checkbox" aria-label={control} checked={requiredControls[control] ?? false} onChange={(event) => {
              const next = { ...requiredControls, [control]: event.target.checked };
              setRequiredControls(next);
              try { window.localStorage.setItem(CONTROLS_KEY, JSON.stringify(next)); } catch { /* not persisted this time */ }
            }} />{control}
          </label>)}
        </div>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.5, marginBottom: 0 }}>Your selections persist in this browser and annotate the measured control states on Overview. Capital-affecting actions remain permissioned and locked in paper mode.</p>
      </section>
    </div>}
    {selectedSignal && <div role="dialog" aria-modal="true" aria-label="Signal inspection" style={{ position: 'fixed', inset: 0, zIndex: 20, display: 'flex', justifyContent: 'flex-end', backgroundColor: 'rgba(3,8,16,.62)' }} onClick={() => setSelectedSignal(null)}>
      <aside style={{ width: 'min(420px, 94vw)', height: '100%', overflowY: 'auto', padding: 18, backgroundColor: 'var(--raised)', borderLeft: '1px solid var(--border-strong)', boxShadow: '-18px 0 40px rgba(0,0,0,.28)' }} onClick={(event) => event.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div><div style={label}>Signal evidence — measured payload</div><h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-title)'}}>{selectedSignal.id}</h2></div>
          <button type="button" aria-label="Close signal inspection" onClick={() => setSelectedSignal(null)} style={{ border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', padding: 7 }}><XCircle size={15} /></button>
        </div>
        <div style={{ ...panel, padding: 12, marginTop: 16, display: 'grid', gap: 6 }}>
          {([
            ['Direction', String(selectedSignal.direction ?? 'UNAVAILABLE')],
            ['Strength', String(selectedSignal.strength ?? 'UNAVAILABLE')],
            ['Confidence', typeof selectedSignal.confidence === 'number' ? `${(selectedSignal.confidence * 100).toFixed(1)}%` : 'UNAVAILABLE'],
            ['Entry / SL / TP', `${fmt(selectedSignal.entry_price, priceDigits(selectedSignal.entry_price ?? 0))} / ${fmt(selectedSignal.stop_loss, priceDigits(selectedSignal.stop_loss ?? 0))} / ${fmt(selectedSignal.take_profit, priceDigits(selectedSignal.take_profit ?? 0))}`],
            ['Risk : reward', fmt(selectedSignal.risk_reward_ratio, 2)],
            ['Consensus', `${selectedSignal.strategies_agreeing?.length ?? 0} of ${selectedSignal.total_strategies ?? 0} strategies`],
            ['Regime / session', `${selectedSignal.regime || 'unknown'} · ${selectedSignal.session || 'unknown'}`],
            ['Timeframe', String(selectedSignal.timeframe ?? 'UNAVAILABLE')],
            ['Issued', selectedSignal.timestamp ? `${selectedSignal.timestamp.slice(0, 19).replace('T', ' ')} (${isoAge(selectedSignal.timestamp, now)})` : 'UNAVAILABLE'],
          ] as Array<[string, string]>).map(([name, value]) => <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)' }}><span style={{ color: 'var(--text-muted)' }}>{name}</span><strong style={{ color: 'var(--text)' }}>{value}</strong></div>)}
        </div>
        <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
          <StatusBadge status={safe.data?.human_approval_required ? 'amber' : 'muted'}>{safe.data?.human_approval_required ? 'Human approval required (measured)' : 'Approval policy unmeasured'}</StatusBadge>
          <StatusBadge status="muted">{safe.data?.paper_mode ? 'Paper mode · live capital locked (measured)' : 'Mode unmeasured'}</StatusBadge>
          <StatusBadge status={commandCenter.hasDegradedSources ? 'amber' : 'green'}>{commandCenter.hasDegradedSources ? 'Some evidence sources degraded' : 'Evidence sources available'}</StatusBadge>
        </div>
      </aside>
    </div>}
  </PageShell>;
};

export default AIIntelligence;
export { AIIntelligence };
