/**
 * AICore — the operator's view of the AI control plane (plan Task 13, item 18).
 *
 * Every panel on this page reads a live endpoint under /api/ai-core. That is
 * the whole design constraint, and it is the D6 rule applied page-wide: the
 * surface this replaces rendered its status from constants, so a control plane
 * that had degraded looked exactly like one that had not.
 *
 * Three consequences, visible throughout:
 *
 *  * **Absence is a state, not a blank.** "No eval report", "no cache
 *    installed", "this provider has no credential" are rendered as findings
 *    with their own wording, because each of them is the reason something else
 *    is refusing, and hiding them turns a diagnosable gap into a silent one.
 *  * **A failed request never renders as a healthy value.** Each panel owns its
 *    own loading, error and empty state; a panel whose request failed says so
 *    where it sits rather than letting a neighbouring panel's success imply the
 *    page loaded.
 *  * **No control is decorative.** The only interactive elements are the
 *    workspace tabs and a refetch button, both of which do exactly what they
 *    say. Capabilities this role does not hold are rendered as text — a button
 *    the server would refuse is worse than no button.
 *
 * The AI Hub is the primary interface and coordinator; AI Core remains the
 * backend capability/model/evidence service, and the owner remains the ultimate
 * authority over approvals and execution.
 */

import React, { Suspense, lazy, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  compositionFor, initialPresenceLayout, storePresenceLayout, type PresenceLayout,
} from '../lib/presenceLayout';
import { useQuery } from '@tanstack/react-query';
import {
  Activity, AlertTriangle, BadgeCheck, Ban, Brain, CheckCircle2, CircleSlash, Clock,
  Coins, Database, KeyRound, Layers3, Network, Radio, RefreshCw, ScrollText, ShieldCheck, XCircle,
} from 'lucide-react';
import { EmptyState, ErrorBanner } from '../components';
import { PageShell } from '../components/system/PageShell';
import { InstrumentSurface } from '../components/system/InstrumentSurface';
import { GenerationWorkbench } from '../components/ai/GenerationWorkbench';
import { PresencePanel } from '../components/ai/PresencePanel';
// The presence world (owner directive 49) is lazy so three.js stays out of this page's bundle.
const PresenceWorld = lazy(() => import('../hub/world/PresenceWorld'));
import { CouncilPanel } from '../components/ai/CouncilPanel';
import { useStore, selectUser } from '../store';
import { isSuperAdmin } from '../lib/subscription';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { DefensiveIntelligencePanel, type DefensiveIntelligenceData } from '../components/ai/DefensiveIntelligencePanel';
import { AiOperatingSystemPanel, type AiOsStatusData, type AiOsMission } from '../components/ai/AiOperatingSystemPanel';
import { BoundedAgentTrace } from '../components/ai/BoundedAgentTrace';
import { DefenderContextPanel } from '../components/ai/DefenderContextPanel';
import { EvidenceExplanationPanel } from '../components/ai/EvidenceExplanationPanel';
import { GovernedActionPanel } from '../components/ai/GovernedActionPanel';
import { AgentThreadView } from '../components/ai/AgentThreadView';
import { RecurringTasksPanel } from '../components/ai/RecurringTasksPanel';
import { WidgetWorkspace } from '../components/ai/WidgetWorkspace';
import { TransparentOperatorPrototype } from '../components/ai/TransparentOperatorPrototype';
import { aiCoreApi } from '../hooks/useApi';
import { auditDurabilitySentence, type AuditSinkHealth } from '../lib/audit_durability';

// ── shared visual language (matches the intelligence workspaces) ──────────────

// Seven literals became seven tokens, so this page follows the instrument
// palette rather than restating a private copy of it. Health is deliberately
// --ok / --degraded / --failed and not the money ramp: a control plane going
// red must not read as a price falling (same argument as the --q-* set).
const COLOR = {
  ok: 'var(--ok)',
  warn: 'var(--degraded)',
  bad: 'var(--failed)',
  info: 'var(--accent)',
  muted: 'var(--text-faint)',
  text: 'var(--text-strong)',
  dim: 'var(--text-dim)',
} as const;

const panel: React.CSSProperties = {
  // Translucent over the plotting field rather than opaque on top of it: the
  // grid should read as the surface these panels are resting on.
  background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: 'var(--pad-card)',
  boxShadow: 'var(--e-1)',
  backdropFilter: 'blur(6px)',
};

const label: React.CSSProperties = {
  color: COLOR.muted, fontSize: 'var(--fs-micro)', fontWeight: 700,
  letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase',
};

/** Wide content scrolls inside its own box; the page body never scrolls sideways. */
const scrollBox: React.CSSProperties = { overflowX: 'auto', WebkitOverflowScrolling: 'touch' };

const cell: React.CSSProperties = {
  padding: 'var(--pad-row) var(--sp-3)', borderTop: '1px solid var(--hairline)',
  fontSize: 'var(--fs-body)', color: COLOR.dim, textAlign: 'left', whiteSpace: 'nowrap',
};

const headCell: React.CSSProperties = { ...cell, ...label, borderTop: 'none', paddingBottom: 'var(--space-6)' };

/** 44px minimum target, visible focus, pointer cursor — all three are required. */
const button: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 'var(--space-7)', justifyContent: 'center',
  minHeight: 44, padding: '0 14px', borderRadius: 8,
  background: 'var(--raised)', border: '1px solid var(--border)', color: 'var(--text)',
  fontSize: 'var(--fs-body)', fontWeight: 800, cursor: 'pointer',
};

/**
 * A yes/no fact, stated in words as well as colour.
 *
 * Colour alone would fail both the contrast rule and any operator who cannot
 * distinguish the two greens — and this page's whole job is being read
 * correctly under pressure.
 */
const Verdict: React.FC<{ ok: boolean; yes: string; no: string }> = ({ ok, yes, no }) => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-5)', color: ok ? COLOR.ok : COLOR.bad, fontWeight: 800, fontSize: 'var(--fs-body)'}}>
    {ok ? <CheckCircle2 size="1em" aria-hidden /> : <XCircle size="1em" aria-hidden />}
    {ok ? yes : no}
  </span>
);

const Stat: React.FC<{ name: string; value: React.ReactNode; sub?: string; color?: string }> = ({ name, value, sub, color }) => (
  <div style={{ ...panel, padding: '12px 14px', flex: 1, minWidth: 150 }}>
    <div style={label}>{name}</div>
    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 850, marginTop: 'var(--space-4)', color: color ?? COLOR.text }}>{value}</div>
    {sub && <div style={{ color: COLOR.muted, fontSize: 'var(--fs-micro)', marginTop: 'var(--space-3)' }}>{sub}</div>}
  </div>
);

/**
 * One panel's request, rendered honestly in all four of its states.
 *
 * `error` carries its own retry, because an error with no recovery path leaves
 * the operator with nothing to do but reload the whole page.
 */
function PanelState({
  isLoading, isError, onRetry, what, children,
}: {
  isLoading: boolean; isError: boolean; onRetry: () => void; what: string; children: React.ReactNode;
}) {
  if (isLoading) return <PanelSkeleton />;
  if (isError) {
    return (
      <div>
        <ErrorBanner level="error" message={`Could not load ${what}. This panel is showing nothing rather than a stale or assumed value.`} />
        <button type="button" style={{ ...button, marginTop: 'var(--space-10)' }} onClick={onRetry}>
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      </div>
    );
  }
  return <>{children}</>;
}

const Section: React.FC<{ title: string; icon: React.ElementType; note?: string; children: React.ReactNode }> = ({ title, icon: Icon, note, children }) => (
  <section style={{ ...panel, marginBottom: 'var(--space-14)' }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-9)', marginBottom: 'var(--space-4)' }}>
      <Icon size={16} color={COLOR.info} aria-hidden />
      <h2 style={{ margin: 0, fontSize: 'var(--fs-value)', color: COLOR.text }}>{title}</h2>
    </div>
    {note && <p style={{ margin: '0 0 12px', color: COLOR.muted, fontSize: 'var(--fs-label)', lineHeight: 1.6, maxWidth: '72ch' }}>{note}</p>}
    {children}
  </section>
);

// ── response shapes (api/ai_core.py) ──────────────────────────────────────────

interface Summary {
  role: string; is_superadmin: boolean;
  reasoning_primary: string | null; reasoning_primary_reachable: boolean;
  fallback_available: boolean;
  providers_reachable: string[]; providers_unreachable: string[];
  local_inference_enabled: boolean;
  calls_recorded: number; calls_unserved: number; spent_usd: number; cache_enabled: boolean;
  /** Which of the AI's durable stores are installed. Optional so an older
   *  server, or a partial response, still renders the rest of the header. */
  durability?: {
    budget_shared: boolean;
    /** A sink is INSTALLED. Whether it acknowledged a write is `audit_health`. */
    audit_durable: boolean;
    /** What the sink's own writes returned — the measurement, when there is one. */
    audit_health?: AuditSinkHealth | null;
    eval_report_shared: boolean;
    /** null when the eval schedule is off, which is the default. */
    eval_schedule_hours: number | null;
  };
}
interface PresenceSnapshot {
  presence: { status: string; value: { providers_reachable: number; providers_total: number; reasoning_primary: string | null } };
  risk: { status: string; value: { headroom: number | null } };
  budget: { status: string; value: { headroom_usd: number; ceiling_usd: number } };
  /**
   * The job pool, measured from the runner's own snapshot. `running` is null
   * when the pool was not observed — an unobserved pool is not an idle one, and
   * the plane's Agents panel says so rather than drawing a zero.
   */
  agents?: { status: string; value: { running?: number | null; job_pool?: { measured?: boolean; running?: number; queued?: number; reason?: string } } };
  /**
   * `symbol` is the MEASURED symbol, null when no quote has arrived. The plane
   * surveys the approved universe now, so `live_count`/`universe_size` say how
   * much of it actually answered — one live symbol out of eight is not a market.
   */
  market?: {
    status: string;
    value: {
      symbol?: string | null;
      requested_symbols?: string[];
      universe_size?: number;
      quoted_count?: number;
      live_count?: number;
      freshness?: string;
    };
  };
}
interface ChainLeg { position: number; provider: string; model: string; reachable: boolean; local: boolean }
interface ChainRole { role: string; legs: ChainLeg[]; usable_legs: number; fallback_available: boolean; primary_reachable: boolean }
interface Chain {
  roles: ChainRole[]; providers: Record<string, boolean>;
  embedding: { provider: string; model: string } | null;
  local_provider: string; local_inference_enabled: boolean;
}
interface Budget {
  scope: 'self' | 'platform'; operator: string; spent_usd: number;
  per_operator_ceiling_usd: number; headroom_usd: number;
  operators?: Record<string, number>;
  global_spent_usd?: number; global_ceiling_usd?: number; global_headroom_usd?: number;
}
interface CallRecord {
  at: string; operator: string; role: string; prompt_sha256: string;
  attempts: { provider?: string | null; model?: string; reason?: string; skipped?: boolean }[];
  served_by: string | null; model: string | null;
  latency_ms: number; cost_usd: number; tokens_in: number; tokens_out: number;
}
interface Calls { scope: string; calls: CallRecord[]; returned: number; total_visible: number; retention: string }
interface Cache { enabled: boolean; entries: number; hits: number; misses: number; hit_rate: number; ttl_s?: number; max_entries?: number; detail?: string }
interface Evals {
  report: { score: number; total: number; passed: number; failed_case_ids: string[]; ran_at: number } | null;
  promotion_allowed: boolean; promotion_detail: string; gate_target: string;
}
interface CapabilityRow {
  name: string; tier: string; min_role: string;
  requires_2fa: boolean; quorum_needs_superadmin: boolean; permitted: boolean;
}
interface Capabilities { role: string; is_superadmin: boolean; capabilities: CapabilityRow[]; tiers: Record<string, string[]>; quorum_needs_superadmin_kinds: string[] }

const REFETCH_MS = 30_000;

/** How a failed AI Core query failed, for the presence world's reasons. */
function presenceOutcome(err: unknown): { status?: number; network?: boolean } {
  const status = (err as { response?: { status?: unknown } } | null)?.response?.status;
  return typeof status === 'number' ? { status } : { network: true };
}

type Tab = 'Presence' | 'Council' | 'Workbench' | 'Overview' | 'Model chain' | 'Spend' | 'Calls' | 'Governance';

const TABS: { key: Tab; label: string }[] = [
  // First, and the default when the flag is on for the Super Admin: AI Hub is the primary interface
  // and its presence is hosted on this existing AI Core route for the rollout.
  // AI Core remains the backend capability/model/evidence service; nothing below
  // it moved or was removed — what changed is which one opens.
  { key: 'Presence', label: 'Presence' },
  { key: 'Council', label: 'Council' },
  { key: 'Workbench', label: 'Workbench' },
  { key: 'Overview', label: 'Overview' },
  { key: 'Model chain', label: 'Model chain' },
  { key: 'Spend', label: 'Spend' },
  { key: 'Calls', label: 'Calls' },
  { key: 'Governance', label: 'Governance' },
];

/**
 * The AI Core tab an in-page path names (`/ai-core?tab=Model%20chain`), or null.
 *
 * The presence artwork's Model Route and Agents hotspots used to open plain
 * `/ai-core` — the page they are drawn on — so clicking them did nothing
 * (measured in Chromium 2026-11-09). They now name a tab, and this page
 * switches to it instead of navigating to itself.
 */
export function tabFromPath(path: string): Tab | null {
  const [route, query = ''] = path.split('?');
  if (route !== '/ai-core') return null;
  const wanted = new URLSearchParams(query).get('tab');
  return TABS.find(({ key }) => key === wanted)?.key ?? null;
}

export const AICore: React.FC = () => {
  const transparentOperatorPrototype = import.meta.env.DEV
    && typeof window !== 'undefined'
    && new URLSearchParams(window.location.search).get('prototype') === 'transparent-operator';
  // What this page opens on.
  //
  // The Super Admin's first view is the AI Core Presence command room. It is
  // the product's high-level intelligence surface: the artwork provides the
  // spatial frame, while the live evidence blocks explain what is reachable,
  // what is measured, and what is unavailable. Every observability and
  // governance tab remains one click away.
  // The Presence tab IS the AI Hub. Owner decision 2026-10-18 (AI_HUB_DECISIONS D5):
  // the Hub is the Super Admin's alone, so for every other operator this page
  // has no Presence tab and never opens on one. The server refuses the Hub's
  // inputs to them too; this only keeps the page honest about what it offers.
  const hubOperator = useStore((state) => {
    const user = selectUser(state);
    return user ? isSuperAdmin(user.role) : false;
  });
  const tabs = TABS.filter(({ key }) => key !== 'Presence' || hubOperator);
  const [tab, setTab] = useState<Tab>(hubOperator ? 'Presence' : 'Overview');
  const navigate = useNavigate();
  const location = useLocation();
  // Presence layout: `?layout=command` deep link, then the viewer's remembered
  // choice, then the approved stage (owner decision 2026-11-09).
  const [presenceLayout, setPresenceLayout] = useState<PresenceLayout>(() => initialPresenceLayout(location.search));
  const chooseLayout = (next: PresenceLayout) => {
    setPresenceLayout(next);
    storePresenceLayout(next);
    const params = new URLSearchParams(location.search);
    if (params.has('layout')) {
      params.set('layout', next);
      navigate({ pathname: location.pathname, search: `?${params.toString()}` }, { replace: true });
    }
  };

  const summary = useQuery<Summary>({
    queryKey: ['ai-core', 'summary'],
    queryFn: async () => (await aiCoreApi.summary()).data,
    refetchInterval: REFETCH_MS,
  });
  const presenceSnapshot = useQuery<PresenceSnapshot>({
    queryKey: ['ai-core', 'presence'],
    queryFn: async () => (await aiCoreApi.presence()).data,
    refetchInterval: REFETCH_MS,
  });
  const chain = useQuery<Chain>({
    queryKey: ['ai-core', 'chain'],
    queryFn: async () => (await aiCoreApi.chain()).data,
    refetchInterval: REFETCH_MS,
  });
  const budget = useQuery<Budget>({
    queryKey: ['ai-core', 'budget'],
    queryFn: async () => (await aiCoreApi.budget()).data,
    refetchInterval: REFETCH_MS,
  });
  const calls = useQuery<Calls>({
    queryKey: ['ai-core', 'calls'],
    queryFn: async () => (await aiCoreApi.calls(50)).data,
    refetchInterval: REFETCH_MS,
  });
  const cache = useQuery<Cache>({
    queryKey: ['ai-core', 'cache'],
    queryFn: async () => (await aiCoreApi.cache()).data,
    refetchInterval: REFETCH_MS,
  });
  const evals = useQuery<Evals>({
    queryKey: ['ai-core', 'evals'],
    queryFn: async () => (await aiCoreApi.evals()).data,
    refetchInterval: REFETCH_MS,
  });
  const capabilities = useQuery<Capabilities>({
    queryKey: ['ai-core', 'capabilities'],
    queryFn: async () => (await aiCoreApi.capabilities()).data,
  });
  const defensiveIntelligence = useQuery<DefensiveIntelligenceData>({
    queryKey: ['ai-core', 'defensive-intelligence'],
    queryFn: async () => (await aiCoreApi.defensiveIntelligence()).data,
    refetchInterval: REFETCH_MS,
  });

  // The operating system is its own engine, so it is its own query. It does
  // not refetch on the AI Core interval: a mission is an operator-triggered
  // event, not a live counter, and polling it would make the page look busy
  // while nothing was happening.
  const aiOsStatus = useQuery<AiOsStatusData>({
    queryKey: ['ai-os', 'status'],
    queryFn: async () => (await aiCoreApi.aiOsStatus()).data,
  });
  const aiOsMissions = useQuery<AiOsMission[]>({
    queryKey: ['ai-os', 'missions'],
    queryFn: async () => {
      const body = (await aiCoreApi.aiOsMissions(20)).data as { missions?: AiOsMission[] };
      return body.missions ?? [];
    },
  });

  const refreshAll = () => {
    void summary.refetch(); void presenceSnapshot.refetch(); void chain.refetch(); void budget.refetch();
    void calls.refetch(); void cache.refetch(); void evals.refetch(); void capabilities.refetch();
    void defensiveIntelligence.refetch();
    void aiOsStatus.refetch(); void aiOsMissions.refetch();
  };

  const s = summary.data;
  const p = presenceSnapshot.data;

  // The measured symbol plus how much of the surveyed universe answered behind
  // it: "XAUUSD (1/8 live)". A single live ticker labelled as the market is the
  // reading this panel used to give, and it was true of one symbol.
  const marketLabel = (() => {
    const symbol = p?.market?.value.symbol ?? null;
    if (!symbol) return null;
    const live = p?.market?.value.live_count;
    const size = p?.market?.value.universe_size;
    return typeof live === 'number' && typeof size === 'number' && size > 1
      ? `${symbol} (${live}/${size} live)`
      : symbol;
  })();

  /*
   * On the standard shell, inside the instrument surface.
   *
   * The page carried `maxWidth: 1360` and its own padding — a bespoke width,
   * which is the twelfth `PageShell` exists to replace. `wide` is 1440, so the
   * plane gets MORE room than it had, not less; nothing is cropped.
   *
   * `InstrumentSurface` stays outside the shell. It paints the AI palette and
   * the plotting field for everything inside it, and that includes the page
   * header — an instrument whose title bar was dressed as an ordinary page
   * would be two surfaces on one screen.
   */
  return (
    <InstrumentSurface>
    <PageShell
      title="AI Core"
      subtitle="Which model answers, what it cost, what was refused, and why — read live from the gateway."
      icon={Brain}
      width="wide"
      actions={(
        <button type="button" style={button} onClick={refreshAll} aria-label="Refresh every AI Core panel">
          <RefreshCw size={14} aria-hidden /> Refresh
        </button>
      )}
    >

      {/* Tabs. Native buttons so keyboard order matches visual order. */}
      <div role="tablist" aria-label="AI Core workspaces" style={{ display: 'flex', gap: 'var(--space-8)', margin: '14px 0', ...scrollBox }}>
        {tabs.map(({ key, label: text }) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            style={{
              ...button,
              background: tab === key ? 'var(--accent-soft)' : 'var(--raised)',
              borderColor: tab === key ? 'var(--accent)' : 'var(--border)',
              color: tab === key ? 'var(--accent)' : COLOR.dim,
            }}
          >
            {text}
          </button>
        ))}
      </div>

      {/* ── Workbench ───────────────────────────────────────────────────────── */}
      {/* The one tab that acts rather than reports. Its own component because
          it owns live state the read-only panels do not, and because a page
          that already renders six report sections should not also grow a job
          queue inline. */}
      {tab === 'Presence' && (transparentOperatorPrototype
        ? <TransparentOperatorPrototype />
        : presenceLayout === 'world'
        ? (
          // Owner directive 49: the 3D presence world replaces the presence
          // page. Lazy, so three.js loads only when the world is shown.
          <Suspense fallback={<p role="status" className="text-dim">Loading the presence world…</p>}>
            <PresenceWorld
              snapshot={p ?? null}
              snapshotOutcome={presenceSnapshot.isError ? presenceOutcome(presenceSnapshot.error) : null}
              layout={presenceLayout}
              onLayoutChange={chooseLayout}
            />
          </Suspense>
        )
        : <PresencePanel
            providersReachable={p?.presence.value.providers_reachable}
            ready={presenceSnapshot.isSuccess}
            riskHeadroom={p?.risk.value.headroom ?? null}
            activeAgents={typeof p?.agents?.value.running === 'number' ? p.agents.value.running : null}
            marketSymbol={marketLabel}
            feedFreshness={p?.market?.value.freshness ?? null}
            composition={compositionFor(presenceLayout)}
            presenceLayout={presenceLayout}
            onLayoutChange={chooseLayout}
            onExit={() => setTab('Overview')}
            onOpenPath={(path) => { const own = tabFromPath(path); if (own) setTab(own); else navigate(path); }}
            aiBudget={budget.data ? (p?.budget.value ? { headroomUsd: p.budget.value.headroom_usd, ceilingUsd: p.budget.value.ceiling_usd } : { headroomUsd: budget.data.headroom_usd, ceilingUsd: budget.data.per_operator_ceiling_usd }) : p?.budget.value ? { headroomUsd: p.budget.value.headroom_usd, ceilingUsd: p.budget.value.ceiling_usd } : null}
          />)}

      {tab === 'Council' && <CouncilPanel />}

      {tab === 'Workbench' && <GenerationWorkbench />}

      {/* ── Overview ────────────────────────────────────────────────────────── */}
      {tab === 'Overview' && (
        <Section
          title="Control plane at a glance"
          icon={Activity}
          note="Every figure here is read at the moment of the request. A provider with no credential is reported as unreachable rather than omitted, because that is the reason a later leg never answers."
        >
          <PanelState isLoading={summary.isLoading} isError={summary.isError} onRetry={() => void summary.refetch()} what="the control-plane summary">
            {s && (
              <>
                <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap', marginBottom: 'var(--space-12)' }}>
                  <Stat
                    name="Reasoning primary"
                    value={s.reasoning_primary ?? 'none configured'}
                    sub={s.reasoning_primary_reachable ? 'credential present' : 'no credential — this leg cannot answer'}
                    color={s.reasoning_primary_reachable ? COLOR.ok : COLOR.bad}
                  />
                  <Stat
                    name="Fallback"
                    value={<Verdict ok={s.fallback_available} yes="Available" no="Not available" />}
                    sub={s.fallback_available ? 'a second reachable leg exists' : 'one reachable leg — a fallback on paper only'}
                  />
                  <Stat name="Calls recorded" value={s.calls_recorded} sub="in the audit ring" />
                  <Stat
                    name="Calls unserved"
                    value={s.calls_unserved}
                    sub={s.calls_unserved ? 'every leg failed on these' : 'no call went unanswered'}
                    color={s.calls_unserved ? COLOR.bad : COLOR.ok}
                  />
                  <Stat name="Spend (you)" value={`$${s.spent_usd.toFixed(2)}`} sub="this month, your operator id" />
                </div>
                <div style={{ display: 'grid', gap: 'var(--space-8)', fontSize: 'var(--fs-body)', color: COLOR.dim }}>
                  <div>
                    <strong style={{ color: COLOR.text }}>Reachable providers: </strong>
                    {s.providers_reachable.length ? s.providers_reachable.join(', ') : <span style={{ color: COLOR.bad }}>none — no model call can succeed</span>}
                  </div>
                  <div>
                    <strong style={{ color: COLOR.text }}>Unreachable: </strong>
                    {s.providers_unreachable.length ? s.providers_unreachable.join(', ') : 'none'}
                  </div>
                  {s.durability && (
                    <div>
                      <strong style={{ color: COLOR.text }}>State on restart: </strong>
                      {(() => {
                        const d = s.durability;
                        // Named by consequence, not by setting. "budget_shared:
                        // false" tells an operator nothing they can act on; "the
                        // ceiling resets on restart" tells them the number in
                        // the settings form is not the number that binds.
                        // The audit line comes from the sink's own acknowledgements
                        // when it has any: `audit_durable` only says a writer is
                        // installed, and a configured writer whose writes fail is
                        // exactly the state this line exists to expose.
                        const auditLine = auditDurabilitySentence(d.audit_durable, d.audit_health);
                        const perProcess = [
                          !d.budget_shared && 'the spend ceiling resets on restart and each worker holds its own full allowance',
                          auditLine,
                          !d.eval_report_shared && 'the promotion gate forgets its eval report on restart, and a worker that did not run the suite refuses promotion',
                        ].filter(Boolean) as string[];
                        return perProcess.length === 0 ? (
                          <span style={{ color: COLOR.ok }}>
                            spend, audit trail and eval report all survive a restart and are shared across workers
                          </span>
                        ) : (
                          <span style={{ color: COLOR.warn }}>{perProcess.join('; ')}</span>
                        );
                      })()}
                    </div>
                  )}
                  {s.durability && (
                    <div>
                      <strong style={{ color: COLOR.text }}>Eval schedule: </strong>
                      {/* Off is the default and a legitimate choice — every eval
                          case is a paid model call — so this is never styled as
                          a fault. Rendering it in red would push an operator to
                          switch on a recurring bill to clear a warning. */}
                      {s.durability.eval_schedule_hours == null
                        ? 'off — the suite is run by hand, and its report ages out after 24h'
                        : `every ${s.durability.eval_schedule_hours}h (each run is a paid model call)`}
                    </div>
                  )}
                  <div>
                    <strong style={{ color: COLOR.text }}>Local inference: </strong>
                    {s.local_inference_enabled
                      ? 'enabled — optional, and never a primary leg; capability drops sharply against a hosted model'
                      : 'not configured (optional, off by default)'}
                  </div>
                </div>
              </>
            )}
          </PanelState>
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Defensive intelligence"
          icon={ShieldCheck}
          note="Live evidence from the capability registry and telemetry owners. Unknown stays unknown; this workspace reports, correlates, and creates review context but never executes against an external target."
        >
          <DefensiveIntelligencePanel
            data={defensiveIntelligence.data}
            isLoading={defensiveIntelligence.isLoading}
            isError={defensiveIntelligence.isError}
            onRetry={() => void defensiveIntelligence.refetch()}
          />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="AI operating system"
          icon={Network}
          note="Eight specialist agents, institutional memory, the world model, blue-team coverage and governed capability growth — read-only, and grouped so a section that fails says so without blanking the rest."
        >
          <AiOperatingSystemPanel
            status={aiOsStatus.data}
            missions={aiOsMissions.data}
            isLoading={aiOsStatus.isLoading}
            isError={aiOsStatus.isError}
            onRetry={() => void aiOsStatus.refetch()}
          />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Bounded agent trace"
          icon={Brain}
          note="The AI can perceive, correlate, plan a review, and retain audit context. The executor stage is deliberately limited to safe review-task context; external execution remains refused."
        >
          <BoundedAgentTrace data={defensiveIntelligence.data} />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Evidence explanation"
          icon={Brain}
          note="A step-by-step evidence summary, not hidden chain-of-thought: observed inputs, bounded conclusion, supporting facts, unknowns, and the next safe review step."
        >
          <EvidenceExplanationPanel
            data={defensiveIntelligence.data}
            onOpenGovernance={() => setTab('Governance')}
          />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Defensive context"
          icon={ShieldCheck}
          note="Curated defensive references keep AI reasoning grounded without turning conceptual offensive material into an operational control."
        >
          <DefenderContextPanel />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Governed explanation and review loop"
          icon={ShieldCheck}
          note="Model output is grounded on an allowlisted evidence projection. Writes create only operator-scoped review records; tools are fixed read-only ToolBus actions; speech, haptics, and avatar form are opt-in presentation controls."
        >
          <GovernedActionPanel data={defensiveIntelligence.data} />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Specialist thread"
          icon={Radio}
          note="What one specialist handed to another, read from the agent bus in this operator's scope. An empty thread means nothing has been handed off yet; a hand-off that reached no subscriber says so."
        >
          <AgentThreadView />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Recurring tasks"
          icon={Clock}
          note="Every loop this deployment runs again and again, the interval the running code applies, and whether it spends model calls. Read-only: this panel reports and cannot start, stop or re-time anything."
        >
          <RecurringTasksPanel />
        </Section>
      )}

      {tab === 'Overview' && (
        <Section
          title="Widget workspace"
          icon={Layers3}
          note="Read-only widgets in one saved layout. Unknown stays unknown. Moving, resizing, adding and removing change the draft only until Save layout succeeds."
        >
          <WidgetWorkspace />
        </Section>
      )}

      {/* ── Model chain ─────────────────────────────────────────────────────── */}
      {tab === 'Model chain' && (
        <Section
          title="Model chain"
          icon={Layers3}
          note="The chain as resolved right now, primary first. A leg with no credential is skipped at dispatch, so a role showing three legs and one usable leg has no fallback in practice — that is reported as its own column rather than left to be inferred from the rows."
        >
          <PanelState isLoading={chain.isLoading} isError={chain.isError} onRetry={() => void chain.refetch()} what="the model chain">
            {chain.data && (
              <>
                {chain.data.roles.map((role) => (
                  <div key={role.role} style={{ marginBottom: 'var(--space-16)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', flexWrap: 'wrap', marginBottom: 'var(--space-6)' }}>
                      <span style={{ ...label, color: COLOR.text, fontSize: 'var(--fs-body)'}}>{role.role}</span>
                      <Verdict ok={role.fallback_available} yes="fallback available" no="no usable fallback" />
                      <span style={{ color: COLOR.muted, fontSize: 'var(--fs-label)'}}>{role.usable_legs} of {role.legs.length} legs usable</span>
                    </div>
                    <div style={scrollBox}>
                      <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 520 }}>
                        <thead>
                          <tr>
                            <th style={headCell} scope="col">#</th>
                            <th style={headCell} scope="col">Provider</th>
                            <th style={headCell} scope="col">Model</th>
                            <th style={headCell} scope="col">Credential</th>
                          </tr>
                        </thead>
                        <tbody>
                          {role.legs.map((leg) => (
                            <tr key={`${role.role}-${leg.position}`}>
                              <td style={cell}>{leg.position === 0 ? 'primary' : `fallback ${leg.position}`}</td>
                              <td style={{ ...cell, color: COLOR.text }}>
                                {leg.provider}{leg.local ? ' (local)' : ''}
                              </td>
                              <td style={cell}>{leg.model}</td>
                              <td style={cell}><Verdict ok={leg.reachable} yes="present" no="missing" /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ))}
                <p style={{ color: COLOR.muted, fontSize: 'var(--fs-label)', margin: '4px 0 0', lineHeight: 1.6, maxWidth: '72ch' }}>
                  Embeddings: <strong style={{ color: COLOR.dim }}>{chain.data.embedding ? `${chain.data.embedding.provider} · ${chain.data.embedding.model}` : 'unavailable'}</strong>.
                  {' '}Credential presence is reported as a yes/no; the key itself never leaves the server.
                </p>
              </>
            )}
          </PanelState>
        </Section>
      )}

      {/* ── Spend ───────────────────────────────────────────────────────────── */}
      {tab === 'Spend' && (
        <Section
          title="Spend against the ceiling"
          icon={Coins}
          note="Checked before a call is issued, not after — a ceiling enforced after the money is spent is a report, not a limit. A cache hit is not charged."
        >
          <PanelState isLoading={budget.isLoading} isError={budget.isError} onRetry={() => void budget.refetch()} what="spend">
            {budget.data && (
              <>
                <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap', marginBottom: 'var(--space-12)' }}>
                  <Stat name="Your spend" value={`$${budget.data.spent_usd.toFixed(2)}`} sub={`ceiling $${budget.data.per_operator_ceiling_usd.toFixed(2)} / month`} />
                  <Stat
                    name="Your headroom"
                    value={`$${budget.data.headroom_usd.toFixed(2)}`}
                    sub={budget.data.headroom_usd > 0 ? 'calls permitted' : 'exhausted — calls are refused'}
                    color={budget.data.headroom_usd > 0 ? COLOR.ok : COLOR.bad}
                  />
                  {budget.data.scope === 'platform' && (
                    <Stat
                      name="Platform spend"
                      value={`$${(budget.data.global_spent_usd ?? 0).toFixed(2)}`}
                      sub={`ceiling $${(budget.data.global_ceiling_usd ?? 0).toFixed(2)} / month`}
                    />
                  )}
                </div>
                {budget.data.scope === 'platform' && budget.data.operators ? (
                  <div style={scrollBox}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 420 }}>
                      <thead>
                        <tr>
                          <th style={headCell} scope="col">Operator</th>
                          <th style={headCell} scope="col">Spent this month</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(budget.data.operators).map(([operator, spent]) => (
                          <tr key={operator}>
                            <td style={{ ...cell, color: COLOR.text }}>{operator}</td>
                            <td style={cell}>${spent.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p style={{ color: COLOR.muted, fontSize: 'var(--fs-label)', margin: 0, lineHeight: 1.6, maxWidth: '72ch' }}>
                    You are seeing your own spend. The per-operator breakdown and the platform total are superadmin-only.
                  </p>
                )}
              </>
            )}
          </PanelState>
        </Section>
      )}

      {/* ── Calls ───────────────────────────────────────────────────────────── */}
      {tab === 'Calls' && (
        <Section
          title="Recent model calls"
          icon={ScrollText}
          note="Newest first. The prompt is never stored or returned — the digest is what makes two calls comparable without retaining position data. A row with no serving model is a call every leg refused."
        >
          <PanelState isLoading={calls.isLoading} isError={calls.isError} onRetry={() => void calls.refetch()} what="the call history">
            {calls.data && (calls.data.calls.length === 0 ? (
              <EmptyState
                icon={Database}
                title="No model calls recorded"
                description="Nothing has called the gateway in this process yet. This is an empty record, not a failed one."
              />
            ) : (
              <>
                <div style={scrollBox}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 780 }}>
                    <thead>
                      <tr>
                        <th style={headCell} scope="col">When</th>
                        <th style={headCell} scope="col">Role</th>
                        <th style={headCell} scope="col">Served by</th>
                        <th style={headCell} scope="col">Model</th>
                        <th style={headCell} scope="col">Latency</th>
                        <th style={headCell} scope="col">Cost</th>
                        <th style={headCell} scope="col">Prompt digest</th>
                      </tr>
                    </thead>
                    <tbody>
                      {calls.data.calls.map((call, index) => (
                        <tr key={`${call.at}-${index}`}>
                          <td style={cell}>{new Date(call.at).toLocaleTimeString()}</td>
                          <td style={cell}>{call.role}</td>
                          <td style={{ ...cell, color: call.served_by ? COLOR.ok : COLOR.bad, fontWeight: 700 }}>
                            {call.served_by ?? 'no leg served'}
                          </td>
                          <td style={cell}>{call.model ?? '—'}</td>
                          <td style={cell}>{call.latency_ms.toFixed(0)} ms</td>
                          <td style={cell}>${call.cost_usd.toFixed(4)}</td>
                          <td style={{ ...cell, fontFamily: 'ui-monospace, monospace', color: COLOR.muted }}>
                            {call.prompt_sha256.slice(0, 12)}…
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p style={{ color: COLOR.muted, fontSize: 'var(--fs-label)', margin: '10px 0 0' }}>
                  Showing {calls.data.returned} of {calls.data.total_visible} visible. Retention: {calls.data.retention}.
                </p>
              </>
            ))}
          </PanelState>
        </Section>
      )}

      {/* ── Governance: cache, evals, capabilities ──────────────────────────── */}
      {tab === 'Governance' && (
        <>
          <Section
            title="Response cache"
            icon={Database}
            note="A repeated identical query does not reach the paid tier. A failure is never cached, the key includes the tool state, and a hit is not charged."
          >
            <PanelState isLoading={cache.isLoading} isError={cache.isError} onRetry={() => void cache.refetch()} what="cache statistics">
              {cache.data && (cache.data.enabled ? (
                <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap' }}>
                  <Stat name="Entries" value={cache.data.entries} sub={cache.data.max_entries ? `bound ${cache.data.max_entries}` : undefined} />
                  <Stat name="Hits" value={cache.data.hits} />
                  <Stat name="Misses" value={cache.data.misses} />
                  <Stat name="Hit rate" value={`${(cache.data.hit_rate * 100).toFixed(1)}%`} />
                </div>
              ) : (
                <EmptyState
                  icon={CircleSlash}
                  title="No response cache installed"
                  description="Every call reaches a provider. This is reported rather than drawn as an idle cache, because a panel reading &quot;enabled&quot; for a store nothing consults is exactly the decorative control this page exists to remove."
                  serverNote={cache.data.detail ?? null}
                />
              ))}
            </PanelState>
          </Section>

          <Section
            title="Evaluation gate"
            icon={BadgeCheck}
            note="Promotion to canary is refused without a passing, recent report. The gate fails closed: no report means no promotion, and that state is shown rather than left blank."
          >
            <PanelState isLoading={evals.isLoading} isError={evals.isError} onRetry={() => void evals.refetch()} what="the eval report">
              {evals.data && (
                <>
                  <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap', marginBottom: 'var(--space-10)' }}>
                    <Stat
                      name={`Promotion to ${evals.data.gate_target}`}
                      value={<Verdict ok={evals.data.promotion_allowed} yes="Permitted" no="Refused" />}
                      sub={evals.data.promotion_detail}
                    />
                    {evals.data.report ? (
                      <>
                        <Stat name="Score" value={evals.data.report.score.toFixed(2)} sub={`${evals.data.report.passed} of ${evals.data.report.total} cases passed`} />
                        <Stat
                          name="Failed cases"
                          value={evals.data.report.failed_case_ids.length}
                          color={evals.data.report.failed_case_ids.length ? COLOR.warn : COLOR.ok}
                          sub={evals.data.report.failed_case_ids.join(', ') || 'none'}
                        />
                      </>
                    ) : null}
                  </div>
                  {!evals.data.report && (
                    <EmptyState
                      icon={AlertTriangle}
                      title="No eval report"
                      description="No suite has been run in this process. The gate refuses on absent evidence — a gate that permits when it has no evidence is not a gate."
                    />
                  )}
                </>
              )}
            </PanelState>
          </Section>

          <Section
            title="What your role may do"
            icon={ShieldCheck}
            note="Resolved by the server, not inferred from the role name. Approval and execution are different privileges: an admin may contribute an approval, and only a superadmin may execute, roll back, or touch credentials, models or budgets — with a 2FA-verified token."
          >
            <PanelState isLoading={capabilities.isLoading} isError={capabilities.isError} onRetry={() => void capabilities.refetch()} what="your capabilities">
              {capabilities.data && (
                <div style={scrollBox}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 620 }}>
                    <caption style={{ ...label, textAlign: 'left', paddingBottom: 'var(--space-8)' }}>
                      Signed in as {capabilities.data.role}
                    </caption>
                    <thead>
                      <tr>
                        <th style={headCell} scope="col">Action</th>
                        <th style={headCell} scope="col">Tier</th>
                        <th style={headCell} scope="col">Minimum role</th>
                        <th style={headCell} scope="col">2FA</th>
                        <th style={headCell} scope="col">You</th>
                      </tr>
                    </thead>
                    <tbody>
                      {capabilities.data.capabilities.map((row) => (
                        <tr key={row.name}>
                          <td style={{ ...cell, color: COLOR.text }}>{row.name.replace(/_/g, ' ')}</td>
                          <td style={cell}>{row.tier}</td>
                          <td style={cell}>{row.min_role}</td>
                          <td style={cell}>
                            {row.requires_2fa
                              ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', color: COLOR.warn }}><KeyRound size={12} aria-hidden /> required</span>
                              : '—'}
                          </td>
                          <td style={cell}>
                            {row.permitted
                              ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', color: COLOR.ok, fontWeight: 700 }}><CheckCircle2 size={12} aria-hidden /> permitted</span>
                              : <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', color: COLOR.muted, fontWeight: 700 }}><Ban size={12} aria-hidden /> not permitted</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </PanelState>
          </Section>
        </>
      )}
    </PageShell>
    </InstrumentSurface>
  );
};

export default AICore;
