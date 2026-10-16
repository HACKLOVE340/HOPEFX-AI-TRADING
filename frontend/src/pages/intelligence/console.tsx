/**
 * AI Command Center — shared console core.
 *
 * One console, fourteen workspaces, one shared instrument/filter/view state.
 * This module holds what every workspace needs and nothing that belongs to a
 * single one: the truth-class helpers, the measured formatters, the evidence
 * chips (real predicates over the measured signal payload), the operator's
 * local config (saved views, required controls), the atoms the panels are
 * built from, the session chart, and the console context provider.
 *
 * The provider is the reason the split could preserve behaviour exactly: the
 * instrument, direction/timeframe/session filters, evidence chips, saved views
 * and required-control selections live ONCE here, are mirrored into the URL
 * (every console state is a deep link), and every workspace route reads them
 * from `useConsole()` instead of from a parent component's props.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { NavigateFunction, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
  Activity, Bot, Boxes, Brain, Camera, CheckCircle2, ChevronDown, Crosshair, Eye, FlaskConical, Gauge,
  GitBranch, Layers3, ListChecks, Receipt, RotateCcw, ShieldCheck, Sparkles, Users, Workflow, Wrench,
} from 'lucide-react';
import { safePlatformApi, signalsApi } from '../../hooks/useApi';
import { useAICommandCenter } from '../../hooks/useAICommandCenter';
import type { EngineSignal, SignalAnalyticsReport } from '../../types';


// ── the console catalogue: one workspace = one route ────────────────────────
//
// Before the split these fourteen workspaces were branches of a single 985-line
// page: nothing was linkable, the browser back button left the console, and
// every workspace paid for every other workspace's queries. The catalogue is
// now the single source of truth for the rail, the saved-view navigation and
// the route table in App.tsx.

export type Workspace =
  | 'Overview' | 'Ask AI' | 'Model Health' | 'Signals' | 'Agents & Teams'
  | 'Strategy Lab' | 'Futures & Markets' | 'Risk & Governance' | 'Approvals'
  | 'Replay & Backtest' | 'Operations' | 'AI Hologram' | 'Vision Scanner'
  | 'Visualizations'
  // the bops-parity control plane: what the AI may do, what it will run, what it
  // remembers, what it spent, and what a human still has to approve
  | 'Capabilities' | 'Tools' | 'Jobs' | 'Memory' | 'Usage'
  | 'Action lifecycle' | 'Evals & trust';

export type WorkspaceGroup = 'Console' | 'Research' | 'Control plane' | 'Governance';

export interface WorkspaceEntry {
  name: Workspace;
  /** Absolute route. The console lives at /intelligence; every workspace has its own. */
  path: string;
  icon: React.ElementType;
  group: WorkspaceGroup;
  /** One line an operator can act on — printed on the rail tooltip and the page. */
  purpose: string;
}

export const WORKSPACES: WorkspaceEntry[] = [
  { name: 'Overview',          path: '/intelligence',                icon: Activity,    group: 'Console',    purpose: 'Measured state of the whole console: sources, model, exposure, controls.' },
  { name: 'Ask AI',            path: '/intelligence/ask',            icon: Sparkles,    group: 'Console',    purpose: 'Ask the model about the platform; answers are identified as model output.' },
  { name: 'Signals',           path: '/intelligence/signals',        icon: Crosshair,   group: 'Console',    purpose: 'The measured signal queue, filtered by direction, timeframe, session and evidence.' },
  { name: 'Model Health',      path: '/intelligence/model-health',   icon: GitBranch,   group: 'Console',    purpose: 'Model registry, staleness, drift and calibration — every figure sourced.' },
  { name: 'Agents & Teams',    path: '/intelligence/agents',         icon: Users,       group: 'Console',    purpose: 'Generation slots, supervisor tasks and the team directory.' },
  { name: 'Strategy Lab',      path: '/intelligence/strategy-lab',   icon: Layers3,     group: 'Research',   purpose: 'Launch real paper backtests and read the engine’s measured metrics or its refusal.' },
  { name: 'Futures & Markets', path: '/intelligence/markets',        icon: Gauge,       group: 'Research',   purpose: 'The measured price board and the real open-orders settlement queue.' },
  { name: 'Replay & Backtest', path: '/intelligence/replay',         icon: RotateCcw,   group: 'Research',   purpose: 'Replay and walk-forward windows; stored measured runs.' },
  { name: 'Visualizations',    path: '/intelligence/visualizations', icon: Eye,         group: 'Research',   purpose: 'Visual analytics surfaces built from measured data.' },
  { name: 'AI Hologram',       path: '/intelligence/hologram',       icon: Sparkles,    group: 'Research',   purpose: 'Spatial view of the platform’s live state.' },
  { name: 'Vision Scanner',    path: '/intelligence/vision',         icon: Camera,      group: 'Research',   purpose: 'Chart-image interpretation through the sandboxed vision service.' },
  { name: 'Risk & Governance', path: '/intelligence/risk',           icon: ShieldCheck, group: 'Governance', purpose: 'Risk controls, gates and paper/live posture with their measured state.' },
  { name: 'Approvals',         path: '/intelligence/approvals',      icon: CheckCircle2,group: 'Governance', purpose: 'The proposal queue awaiting human review, from /safe-platform.' },
  { name: 'Operations',        path: '/intelligence/operations',     icon: Gauge,       group: 'Governance', purpose: 'Supervisor task lifecycle — real events, never a reenactment.' },
  { name: 'Capabilities',      path: '/intelligence/capabilities',   icon: Boxes,       group: 'Control plane', purpose: 'What this AI may do, as the server decides it — declarations against implementation.' },
  { name: 'Tools',             path: '/intelligence/tools',          icon: Wrench,      group: 'Control plane', purpose: 'Tools offered here, tools deliberately withheld, and why each one is withheld.' },
  { name: 'Jobs',              path: '/intelligence/jobs',           icon: ListChecks,  group: 'Control plane', purpose: 'The governed job console: catalog-defined types, approval-referenced submissions.' },
  { name: 'Memory',            path: '/intelligence/memory',         icon: Brain,       group: 'Control plane', purpose: 'Tiered memory with its retention contract; long-term writes wait for a human.' },
  { name: 'Usage',             path: '/intelligence/usage',          icon: Receipt,     group: 'Control plane', purpose: 'Spend against ceilings, calls served, and the response cache — per scope.' },
  { name: 'Action lifecycle',  path: '/intelligence/actions',        icon: Workflow,    group: 'Control plane', purpose: 'One queue from draft to rollback: reason, prepared change, validation checklist, and who owns the approval.' },
  { name: 'Evals & trust',     path: '/intelligence/evals',          icon: FlaskConical, group: 'Governance',  purpose: 'The promotion gate, confidence against outcome, the depth ladder, and what the AI may present.' },
];

export const WORKSPACE_BY_PATH: Record<string, Workspace> = Object.fromEntries(
  WORKSPACES.map((entry) => [entry.path, entry.name]),
) as Record<string, Workspace>;

export const WORKSPACE_PATH: Record<Workspace, string> = Object.fromEntries(
  WORKSPACES.map((entry) => [entry.name, entry.path]),
) as Record<Workspace, string>;

export function workspaceForPath(pathname: string): Workspace | null {
  return WORKSPACE_BY_PATH[pathname.replace(/\/+$/, '') || '/intelligence'] ?? null;
}

export type Tone = 'green' | 'amber' | 'red' | 'blue' | 'muted';

export const tone = (value: Tone): React.CSSProperties => ({ color: ({ green: 'var(--ok)', amber: 'var(--degraded)', red: 'var(--failed)', blue: 'var(--link)', muted: 'var(--text-muted)' } as Record<Tone, string>)[value] });
export const panel: React.CSSProperties = { backgroundImage: 'linear-gradient(145deg, rgb(var(--surface-rgb) / .96), rgb(var(--bg-rgb) / .96))', border: '1px solid var(--border)', borderRadius: 12, boxShadow: '0 10px 30px rgba(0,0,0,.16)' };
export const label: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: '.09em', textTransform: 'uppercase' };
/**
 * The evidence chips. Named EVIDENCE_CHIPS, not `chips`, because ConsoleProvider
 * holds the ACTIVE chips in a state variable of that name: a state initializer
 * that referenced a bare `chips` would read the state binding — still in its
 * temporal dead zone — instead of this list. That is exactly how the console
 * died on a deep link such as `?chips=Direction,Confidence`, the one code path
 * where the initializer is asked to validate anything at all. `chips` stays
 * exported for the surfaces that only render the list.
 */
export const EVIDENCE_CHIPS = ['Direction', 'Strength', 'Confidence', 'Strategy', 'Model', 'Regime', 'Session', 'Evidence'] as const;
export const chips = EVIDENCE_CHIPS;
export type Chip = (typeof chips)[number];

export const chipPredicates: Record<Chip, (signal: EngineSignal) => boolean> = {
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
export function useNow(intervalMs = 5000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}

export function ageLabel(fromEpochSeconds: number | undefined, now: number): string {
  if (typeof fromEpochSeconds !== 'number' || !Number.isFinite(fromEpochSeconds)) return 'unmeasured';
  const seconds = Math.max(0, Math.round(now / 1000 - fromEpochSeconds));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

export function ageSeconds(fromEpochSeconds: number | undefined, now: number): number | null {
  if (typeof fromEpochSeconds !== 'number' || !Number.isFinite(fromEpochSeconds)) return null;
  return Math.max(0, Math.round(now / 1000 - fromEpochSeconds));
}

export function isoAge(iso: string | null | undefined, now: number): string {
  if (!iso) return 'never recorded';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return 'unreadable timestamp';
  const days = Math.max(0, Math.round((now - t) / 86_400_000));
  if (days === 0) return 'today';
  return `${days}d ago`;
}

export function fmt(value: number | null | undefined, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Unavailable';
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function priceDigits(last: number): number {
  if (last >= 1000) return 2;
  if (last >= 10) return 3;
  return 5;
}

/** Pull the human-readable refusal out of an API error — printed verbatim. */
export function apiErrorDetail(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = response?.data?.detail;
  const text = typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : '';
  const status = response?.status ? ` (${response.status})` : '';
  return text ? `${text}${status}` : err instanceof Error ? err.message : 'Unknown failure';
}

// ── local config (persisted, labeled as local) ─────────────────────────────

export interface IntelligenceView {
  name: string;
  workspace: Workspace;
  symbol: string;
  chips: string[];
  direction: 'all' | 'BUY' | 'SELL';
  timeframe: string;
  session: string;
}

export const VIEWS_KEY = 'hopefx.intelligence.saved-views.v1';
export const CONTROLS_KEY = 'hopefx.intelligence.required-controls.v1';

export function loadViews(): IntelligenceView[] {
  try {
    const raw = window.localStorage.getItem(VIEWS_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as IntelligenceView[]).filter((v) => v && typeof v.name === 'string') : [];
  } catch {
    return [];
  }
}

export function persistViews(views: IntelligenceView[]): void {
  try {
    window.localStorage.setItem(VIEWS_KEY, JSON.stringify(views));
  } catch {
    /* storage full or blocked — the view simply is not remembered */
  }
}

export const REQUIRED_CONTROLS = ['Market data freshness', 'Model evidence completeness', 'Risk policy selected', 'Human approval quorum', 'Settlement review owner', 'Paper/live mode lock'] as const;

export function loadRequiredControls(): Record<string, boolean> {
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

/**
 * Print a server-supplied value that is PROBABLY a scalar — and never throw on
 * the day it is not.
 *
 * This console exists to print measurements from endpoints it does not own, and
 * a contract that says `number` or `string[]` is a promise the server has not
 * made. The capability endpoint returns `invalid_vectors` as a NUMBER when
 * something failed validation and an OBJECT when nothing did; rendering that
 * object as a child crashed the whole workspace into the error boundary. One
 * honest helper is cheaper than one defensive check per field, and it keeps the
 * failure legible: an object becomes its JSON, a null becomes the fallback, and
 * an empty container becomes the fallback rather than an empty box.
 */
export function text(value: unknown, fallback = 'unavailable'): string {
  if (value === null || value === undefined) return fallback;
  if (typeof value === 'string') return value.trim() === '' ? fallback : value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) {
    const parts = value.map((entry) => text(entry, '')).filter((entry) => entry !== '');
    return parts.length ? parts.join(', ') : fallback;
  }
  try {
    const json = JSON.stringify(value);
    return json === '{}' || json === '[]' ? fallback : json;
  } catch {
    return fallback;
  }
}

/** Count entries of a value that may be a number, an array, or a keyed object. */
export function countOf(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (Array.isArray(value)) return value.length;
  if (value && typeof value === 'object') return Object.keys(value as Record<string, unknown>).length;
  return null;
}

// ── shared atoms ────────────────────────────────────────────────────────────

export const StatusBadge: React.FC<{ children: React.ReactNode; status?: Tone; title?: string }> = ({ children, status = 'muted', title }) => (
  <span title={title} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 7px', borderRadius: 5, backgroundColor: status === 'green' ? 'rgb(var(--gain-rgb) / .1)' : status === 'amber' ? 'rgb(var(--warn-rgb) / .1)' : status === 'red' ? 'rgb(var(--loss-rgb) / .1)' : 'var(--surface-hover)', border: `1px solid ${status === 'green' ? 'rgb(var(--gain-rgb) / .3)' : status === 'amber' ? 'rgb(var(--warn-rgb) / .3)' : status === 'red' ? 'rgb(var(--loss-rgb) / .3)' : 'var(--border)'}`, fontSize: 'var(--fs-micro)', fontWeight: 800, color: ({ green: 'var(--ok)', amber: 'var(--degraded)', red: 'var(--failed)', blue: 'var(--link)', muted: 'var(--text-muted)' } as Record<Tone, string>)[status] }}>{children}</span>
);

/**
 * A cycling selector. Fully controlled wherever state exists — every instance
 * on this page now drives something real (instrument, filters, strategy,
 * window, saved views); the decorative uses are gone.
 */
export const MiniSelect: React.FC<{ label: string; value: string; options?: string[]; onChange?: (next: string) => void; disabled?: boolean }> = ({ label: fieldLabel, value, options = [], onChange, disabled }) => {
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

export const Metric: React.FC<{ name: string; value: string; sub: string; status?: Tone }> = ({ name, value, sub, status = 'muted' }) => <div style={{ ...panel, padding: '12px 14px', flex: 1, minWidth: 130 }}><div style={label}>{name}</div><div style={{ fontSize: 'var(--fs-head)', fontWeight: 850, marginTop: 5, ...tone(status) }}>{value}</div><div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 3 }}>{sub}</div></div>;

// ── drill-down: a row that opens its own detail ─────────────────────────────
//
// The 2026-10-09 frontend audit's core complaint was systemic: data is displayed
// but cannot be extended. `scripts/frontend_drilldown_ratchet.py` measures that
// shape — a file that maps lists with nothing to open is DEBT — and its debt file
// is empty, so no page may render a list that cannot be opened.
//
// These three atoms are that affordance, shared: the same selection state, the
// same keyboard behaviour, the same close control and the same aria wiring on
// every workspace, rather than seven pages each inventing one. A row is a real
// `<button>`: it takes focus and it answers Enter and Space, which a clickable
// `<div>` does not.

export function useSelection<T>(): { selected: T | null; select: (value: T | null) => void } {
  const [selected, setSelected] = useState<T | null>(null);
  return { selected, select: setSelected };
}

const caret = (open: boolean): React.CSSProperties => ({
  transform: open ? 'rotate(180deg)' : 'none',
  transition: 'transform 140ms ease',
});

/** One row of a list, whose whole surface opens the detail for that row. */
export const DetailRow: React.FC<{ onClick: () => void; open: boolean; children: React.ReactNode; hint?: string }> = ({ onClick, open, children, hint = 'Open the detail for this row' }) => (
  <button type="button" onClick={onClick} aria-expanded={open} title={hint}
    style={{ display: 'flex', width: '100%', alignItems: 'center', gap: 8, padding: 10, textAlign: 'left', border: `1px solid ${open ? 'var(--link)' : 'var(--border)'}`, borderRadius: 7, backgroundColor: open ? 'var(--surface-hover)' : 'var(--surface)', color: 'var(--text)', cursor: 'pointer' }}>
    <span style={{ flex: 1, minWidth: 0 }}>{children}</span>
    <ChevronDown size={14} color="var(--text-muted)" style={caret(open)} aria-hidden />
  </button>
);

/**
 * The detail a row opens. `facts` is the measured field list — name/value pairs,
 * rendered as a definition list so a screen reader reads the pairing rather than
 * a run of loose text — and `children` carries the prose nothing else fits.
 */
export const DetailPanel: React.FC<{ title: string; onClose: () => void; facts?: Array<[string, string]>; children?: React.ReactNode }> = ({ title, onClose, facts = [], children }) => (
  <div role="region" aria-label={title} style={{ border: '1px solid var(--link)', borderRadius: 9, padding: 12, backgroundColor: 'var(--surface)', marginTop: 6 }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ ...label, flex: 1 }}>{title}</div>
      <button type="button" onClick={onClose} aria-label={`Close ${title}`} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: '3px 8px', backgroundColor: 'var(--surface-hover)', color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-micro)' }}>Close</button>
    </div>
    {facts.length > 0 && <dl style={{ display: 'grid', gridTemplateColumns: 'minmax(120px, auto) 1fr', gap: '5px 12px', margin: '10px 0 0' }}>
      {facts.map(([name, value]) => (<React.Fragment key={name}>
        <dt style={label}>{name}</dt>
        <dd style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>{value}</dd>
      </React.Fragment>))}
    </dl>}
    {children && <div style={{ marginTop: 10, color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>{children}</div>}
  </div>
);

// ── the real chart: session price history from measured ticks ───────────────

export type TickPoint = { t: number; last: number };

/**
 * Accumulates the ticks this browser session has actually measured for one
 * symbol from /trading/prices polls. Nothing is pre-drawn: the series starts
 * empty and grows with real observations, and switching instrument starts a
 * fresh, honestly-labeled window.
 */
export function useSessionPriceHistory(symbol: string, prices?: Record<string, { bid: number; ask: number; last: number; timestamp: number }>): { points: TickPoint[]; lastTickAt?: number } {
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

export const SessionChart: React.FC<{ symbol: string; points: TickPoint[]; regime?: string; lastTickAt?: number; now: number }> = ({ symbol, points, regime, lastTickAt, now }) => {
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
// ── console context: the one place console state lives ──────────────────────

export type SourceSnapshot<T> = { data?: T; status: string; updatedAt?: number };
export type BrainState = { margin_used?: number; equity?: number; account_balance?: number; market_regime?: Record<string, string>; system_state?: string };
export type SafeOverview = { paper_mode?: boolean; human_approval_required?: boolean; pending_proposals?: number; capabilities?: Record<string, boolean> };
export type PriceRow = { bid: number; ask: number; last: number; timestamp: number };

export interface SearchMatch { kind: string; name: string; action: () => void }

export interface ConsoleValue {
  /** Every measured slice the console polls, with source + age per slice. */
  commandCenter: ReturnType<typeof useAICommandCenter>;
  safe: SourceSnapshot<SafeOverview>;
  signals: EngineSignal[];
  signalsReady: boolean;
  signalsError: boolean;
  analytics?: SignalAnalyticsReport;
  filteredSignals: EngineSignal[];
  chartPoints: TickPoint[];
  lastTickAt?: number;
  now: number;
  sourceState: string;
  freshnessLabel: string;
  searchMatches: SearchMatch[];
  workspace: Workspace | null;
  symbol: string; setSymbol: (next: string) => void;
  chips: string[]; toggleChip: (chip: string) => void;
  direction: 'all' | 'BUY' | 'SELL'; setDirection: (next: 'all' | 'BUY' | 'SELL') => void;
  timeframe: string; setTimeframe: (next: string) => void;
  session: string; setSession: (next: string) => void;
  selectedSignal: EngineSignal | null; inspectSignal: (signal: EngineSignal) => void; closeSignal: () => void;
  requiredControls: Record<string, boolean>; toggleRequiredControl: (control: string) => void;
  requiredControlsOpen: boolean; openRequiredControls: () => void; closeRequiredControls: () => void;
  savedViews: IntelligenceView[]; activeView: string;
  applyView: (name: string) => void; saveCurrentView: (name: string) => void; deleteActiveView: () => void;
  saveDialogOpen: boolean; openSaveDialog: () => void; closeSaveDialog: () => void;
  searchOpen: boolean; toggleSearch: () => void; searchTerm: string; setSearchTerm: (next: string) => void;
  closeSearch: () => void;
}

const ConsoleContext = React.createContext<ConsoleValue | null>(null);

/** Search-param names. The URL is the deep link; nothing here is a secret. */
const PARAM = { symbol: 'symbol', chips: 'chips', direction: 'direction', timeframe: 'timeframe', session: 'session' } as const;

function readParam(params: URLSearchParams, key: string): string | null {
  const value = params.get(key);
  return value && value.trim() ? value : null;
}

export const ConsoleProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const navigate: NavigateFunction = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const initial = searchParams;
  const [symbol, setSymbol] = useState(() => readParam(initial, PARAM.symbol) ?? 'XAUUSD');
  const [chips, setChips] = useState<string[]>(() => {
    const raw = readParam(initial, PARAM.chips);
    return raw
      ? raw.split(',').filter((chip): chip is string => (EVIDENCE_CHIPS as readonly string[]).includes(chip))
      : ['Direction', 'Confidence', 'Evidence'];
  });
  const [direction, setDirection] = useState<'all' | 'BUY' | 'SELL'>(() => {
    const raw = readParam(initial, PARAM.direction);
    return raw === 'BUY' || raw === 'SELL' ? raw : 'all';
  });
  const [timeframe, setTimeframe] = useState(() => readParam(initial, PARAM.timeframe) ?? 'All timeframes');
  const [session, setSession] = useState(() => readParam(initial, PARAM.session) ?? 'All sessions');
  const [selectedSignal, setSelectedSignal] = useState<EngineSignal | null>(null);
  const [requiredControlsOpen, setRequiredControlsOpen] = useState(false);
  const [requiredControls, setRequiredControls] = useState<Record<string, boolean>>(() => loadRequiredControls());
  const [savedViews, setSavedViews] = useState<IntelligenceView[]>(() => loadViews());
  const [activeView, setActiveView] = useState('Live state (unsaved)');
  const [saveDialogOpen, setSaveDialogOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');

  const now = useNow(5000);
  const commandCenter = useAICommandCenter(symbol);
  const workspace = workspaceForPath(location.pathname);
  const safeQuery = useQuery({ queryKey: ['intelligence', 'safe-overview'], queryFn: async () => (await safePlatformApi.overview()).data, refetchInterval: 30_000, retry: 1 });
  const signalsQuery = useQuery({ queryKey: ['signals', 'active'], queryFn: async () => { const d = (await signalsApi.active()).data as { signals?: EngineSignal[] } | EngineSignal[]; return Array.isArray(d) ? d : (d.signals ?? []); }, refetchInterval: 20_000 });
  const analyticsQuery = useQuery({ queryKey: ['signals', 'analytics'], queryFn: async () => (await signalsApi.analytics()).data as SignalAnalyticsReport, refetchInterval: 60_000 });
  const signals = useMemo(() => signalsQuery.data ?? [], [signalsQuery.data]);

  const pricesData = commandCenter.sources.prices.data;
  const { points: chartPoints, lastTickAt } = useSessionPriceHistory(symbol, pricesData);

  const filteredSignals = useMemo(() => {
    let list = filterSignalsByDirection(signals, direction);
    if (timeframe !== 'All timeframes') list = list.filter((signal) => signal.timeframe === timeframe);
    if (session !== 'All sessions') list = list.filter((signal) => signal.session.toLowerCase().includes(session.toLowerCase()));
    return applyEvidenceChips(list, chips);
  }, [signals, direction, timeframe, session, chips]);

  const safe: SourceSnapshot<SafeOverview> = { data: safeQuery.data as SafeOverview | undefined, status: safeQuery.isError ? 'degraded' : safeQuery.data ? 'ready' : 'loading', updatedAt: safeQuery.dataUpdatedAt };

  const freshest = Math.max(
    commandCenter.sources.prices.updatedAt ?? 0,
    commandCenter.sources.brain.updatedAt ?? 0,
    safeQuery.dataUpdatedAt ?? 0,
    signalsQuery.dataUpdatedAt ?? 0,
  );
  const freshnessLabel = freshest ? ageLabel(freshest / 1000, now) : 'awaiting first measurement';

  const sourceState = signalsQuery.isError ? 'signal source unavailable'
    : signalsQuery.data === undefined ? 'authoritative sources loading'
    : commandCenter.hasDegradedSources ? 'degraded authoritative sources'
    : commandCenter.isRefreshing ? 'authoritative sources refreshing'
    : 'authoritative sources ready';

  /** Real search: workspaces (navigate), signals (inspect), instruments (retarget). */
  const searchMatches = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return [];
    const matches: SearchMatch[] = [];
    for (const entry of WORKSPACES) {
      if (entry.name.toLowerCase().includes(q) || entry.purpose.toLowerCase().includes(q)) {
        matches.push({ kind: 'Workspace', name: entry.name, action: () => { navigate(entry.path); setSearchOpen(false); } });
      }
    }
    for (const signal of signals) {
      if (signal.id.toLowerCase().includes(q) || signal.symbol.toLowerCase().includes(q)) {
        matches.push({ kind: 'Signal', name: `${signal.id} · ${signal.symbol} ${signal.direction}`, action: () => { setSelectedSignal(signal); navigate(WORKSPACE_PATH.Signals); setSearchOpen(false); } });
      }
    }
    for (const spec of Array.isArray(commandCenter.sources.symbols.data) ? (commandCenter.sources.symbols.data as Array<{ symbol: string }>) : []) {
      if (spec.symbol.toLowerCase().includes(q)) matches.push({ kind: 'Instrument', name: spec.symbol, action: () => { setSymbol(spec.symbol); setSearchOpen(false); } });
    }
    return matches.slice(0, 8);
  }, [searchTerm, signals, commandCenter.sources.symbols.data, navigate]);

  // Mirror the console state into the URL so every selection is a deep link.
  // Written with `replace` — chrome state is not a navigation history.
  useEffect(() => {
    const next = new URLSearchParams(window.location.search);
    const put = (key: string, value: string | null) => { if (value === null || value === '') next.delete(key); else next.set(key, value); };
    put(PARAM.symbol, symbol === 'XAUUSD' ? null : symbol);
    put(PARAM.chips, chips.join(','));
    put(PARAM.direction, direction === 'all' ? null : direction);
    put(PARAM.timeframe, timeframe === 'All timeframes' ? null : timeframe);
    put(PARAM.session, session === 'All sessions' ? null : session);
    if (next.toString() !== searchParams.toString()) setSearchParams(next, { replace: true });
  }, [symbol, chips, direction, timeframe, session, searchParams, setSearchParams]);

  const applyView = (name: string) => {
    setActiveView(name);
    if (name === 'Live state (unsaved)') return;
    const view = savedViews.find((candidate) => candidate.name === name);
    if (!view) return;
    const route = WORKSPACE_PATH[view.workspace];
    if (route) navigate(route);
    setSymbol(view.symbol);
    setChips(view.chips);
    setDirection(view.direction);
    setTimeframe(view.timeframe);
    setSession(view.session);
  };

  const saveCurrentView = (name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    const view: IntelligenceView = { name: trimmed, workspace: workspace ?? 'Overview', symbol, chips, direction, timeframe, session };
    const next = [...savedViews.filter((candidate) => candidate.name !== trimmed), view];
    setSavedViews(next);
    persistViews(next);
    setActiveView(trimmed);
    setSaveDialogOpen(false);
  };

  const deleteActiveView = () => {
    if (activeView === 'Live state (unsaved)') return;
    const next = savedViews.filter((candidate) => candidate.name !== activeView);
    setSavedViews(next);
    persistViews(next);
    setActiveView('Live state (unsaved)');
  };

  const toggleRequiredControl = (control: string) => {
    const next = { ...requiredControls, [control]: !(requiredControls[control] ?? false) };
    setRequiredControls(next);
    try { window.localStorage.setItem(CONTROLS_KEY, JSON.stringify(next)); } catch { /* not persisted this time */ }
  };

  const value: ConsoleValue = {
    commandCenter, safe, signals, signalsReady: signalsQuery.data !== undefined, signalsError: signalsQuery.isError, analytics: analyticsQuery.data,
    filteredSignals, chartPoints, lastTickAt, now, sourceState, freshnessLabel, searchMatches, workspace,
    symbol, setSymbol,
    chips, toggleChip: (chip: string) => setChips((current) => current.includes(chip) ? current.filter((item) => item !== chip) : [...current, chip]),
    direction, setDirection, timeframe, setTimeframe, session, setSession,
    selectedSignal, inspectSignal: setSelectedSignal, closeSignal: () => setSelectedSignal(null),
    requiredControls, toggleRequiredControl, requiredControlsOpen,
    openRequiredControls: () => setRequiredControlsOpen(true), closeRequiredControls: () => setRequiredControlsOpen(false),
    savedViews, activeView, applyView, saveCurrentView, deleteActiveView,
    saveDialogOpen, openSaveDialog: () => setSaveDialogOpen(true), closeSaveDialog: () => setSaveDialogOpen(false),
    searchOpen, toggleSearch: () => setSearchOpen((open) => !open), searchTerm, setSearchTerm, closeSearch: () => setSearchOpen(false),
  };

  return <ConsoleContext.Provider value={value}>{children}</ConsoleContext.Provider>;
};

/** Read the console. Every workspace route uses this; there is no prop drilling. */
export function useConsole(): ConsoleValue {
  const value = React.useContext(ConsoleContext);
  if (!value) throw new Error('useConsole must be used inside ConsoleProvider');
  return value;
}

export { _AgentRow };
