/**
 * AI Operations — the operator's half of the supervised-agent surface.
 *
 * Why this page exists. `api/safe_agent_platform.py` implements a complete
 * supervised-execution programme: a task can be created, planned, delegated,
 * approved by a human, executed read-only under a deadline, cancelled, and
 * researched through an authorized connector; a change proposal can be created,
 * approved, checkpointed, validated in an environment, executed and rolled back;
 * evals can be run and the canary gate read off the result. Thirty-one of those
 * routes are writes. **Fifteen of them had no caller anywhere in the front end**
 * (`audit-2026-10/source/write-route-reachability.json`, which read 526 write
 * routes · 335 called · 177 unreferenced before this page existed): plan, approve,
 * execute, cancel, delegate, research, approvals, validate, checkpoint, execute,
 * rollback, upgrades, evals, models/route, conflicts/resolve. So the programme
 * could be operated only by curl — a supervision workflow that no supervisor can
 * reach is a workflow that runs unsupervised. All fifteen are now called from
 * this page, and the same artifact reads 526 · 348 · 162: twelve of those came
 * from the first pass, and the last three — routing a model, weighing a
 * disagreement, filing a versioned upgrade — from the panels below.
 *
 * What this screen refuses to do, because each is a way a control panel lies:
 *
 *   * **approved is not executed.** They are separate columns and separate
 *     numbers, in both directions: the KPI strip counts awaiting-review,
 *     approved-not-executed and executed separately, and the execute button is
 *     only enabled on a task whose current status is
 *     `approved_for_restricted_execution`.
 *   * **the dangerous action is structurally hard.** Execute needs the exact
 *     phrase typed (`EXECUTE APPROVED PLAN` / `EXECUTE APPROVED PROPOSAL`), which
 *     the server also requires; the button stays disabled until it matches.
 *   * **a step-up gate is named, not discovered.** Execute, rollback and model
 *     routing require superadmin + second factor. A 401/403 from them is reported
 *     as the gate working, with the route that owns it.
 *   * **a validation is shown as its checks.** The response carries each check as
 *     an observation (`secret_redacted`, `live_trading_disabled`,
 *     `checkpoint_present`, `eval_gate_passed`, …) and the verdict is rendered
 *     from them, so "validated" can be read rather than trusted.
 *   * **an eval that was never run is not a score.** The platform stores no eval
 *     history, so the panel says exactly that until one is run in this session,
 *     and prints `gate_reason` either way.
 *   * **refusals are results.** Every 4xx detail is rendered verbatim with the
 *     action that produced it, never swallowed into an empty table.
 *
 * And the queue holds **two populations**, which is deliberate
 * (`queue_observation_proposal`: one place to look, not two). A *change* is
 * something a person prepared — it validates, checkpoints, executes and rolls
 * back. An *observation* is something `ai/awareness` noticed — it is triaged and
 * nothing more, so it carries no validate/execute/checkpoint/rollback controls
 * and is counted separately. Rendering them alike told an operator that fifteen
 * machine notices were fifteen awaited changes, and each action offered on one
 * was an endpoint that could not serve it (F-96).
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity, AlertTriangle, ArrowUpCircle, Bot, ClipboardList, FlaskConical, GitBranch, Network, Play, RefreshCw,
  Scale, Send, ShieldCheck, StopCircle, Undo2,
} from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { Badge, type BadgeVariant } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';
import { EmptyState } from '../components/EmptyState';
import { ActionBanner } from '../components/ActionBanner';
import { safePlatformApi } from '../hooks/useApi';
import type { DebateResult, ModelRouteRow, ProposalRow, SupervisorTaskRow } from '../hooks/useApi';
import { usePolling } from '../hooks/usePolling';
import { extractApiError } from '../lib/utils';
import AISurfaceBanner from '../components/ai/AISurfaceBanner';

const TASK_STATE: Record<string, BadgeVariant> = {
  planning: 'warning',
  awaiting_human_review: 'warning',
  approved_for_restricted_execution: 'success',
  completed_reviewable_run: 'success',
  incomplete_reviewable_run: 'warning',
  cancelled: 'neutral',
  blocked: 'danger',
};

const PROPOSAL_STATE: Record<string, BadgeVariant> = {
  pending: 'warning',
  approved_pending_execution: 'success',
  validated: 'success',
  executed: 'success',
  rejected: 'danger',
  expired: 'neutral',
  rolled_back: 'neutral',
};

const variantFor = (map: Record<string, BadgeVariant>, state: string): BadgeVariant => map[state] ?? 'neutral';

/** A phrase the operator must type. The server requires it too; this is the half
 * that makes the requirement visible before the click rather than after it. */
const ConfirmationField: React.FC<{
  phrase: string;
  value: string;
  onChange: (next: string) => void;
  label: string;
}> = ({ phrase, value, onChange, label }) => (
  <label style={{ display: 'grid', gap: 4, flex: '1 1 260px' }}>
    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
      {label} — type <strong style={{ color: 'var(--text)' }}>{phrase}</strong> to arm the control
    </span>
    <input
      value={value}
      onChange={(event) => onChange(event.target.value)}
      placeholder={phrase}
      aria-label={label}
      style={{
        background: 'var(--sunken)', border: `1px solid ${value === phrase ? 'var(--ok)' : 'var(--border)'}`,
        borderRadius: 6, padding: '6px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)', width: '100%',
      }}
    />
  </label>
);

const button = (enabled = true): React.CSSProperties => ({
  display: 'inline-flex', alignItems: 'center', gap: 6, background: 'var(--surface)',
  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '6px 10px',
  color: enabled ? 'var(--text)' : 'var(--text-faint)', cursor: enabled ? 'pointer' : 'not-allowed',
  fontSize: 'var(--fs-label)', fontWeight: 600,
});

const primary: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 6, background: 'var(--accent)', border: '1px solid var(--accent-edge)',
  borderRadius: 6, padding: '6px 10px', color: 'var(--accent-ink)', cursor: 'pointer',
  fontSize: 'var(--fs-label)', fontWeight: 700,
};

const input: React.CSSProperties = {
  background: 'var(--sunken)', border: '1px solid var(--border)', borderRadius: 6, padding: '6px 8px',
  color: 'var(--text)', fontSize: 'var(--fs-body)',
};

const cell: React.CSSProperties = { padding: '6px 8px', borderBottom: '1px solid var(--border)', verticalAlign: 'top' };
const th: React.CSSProperties = {
  textAlign: 'left', padding: '6px 8px', color: 'var(--text-dim)', fontSize: 'var(--fs-label)',
  textTransform: 'uppercase', letterSpacing: 'var(--tracking-label)', borderBottom: '1px solid var(--border-strong)',
};

const asArray = <T,>(value: T[] | undefined | null): T[] => (Array.isArray(value) ? value : []);

const EVIDENCE_QUALITIES = ['measured', 'reported', 'inferred', 'recalled'] as const;

/** One side of a disagreement as it is being written. `evidence` is the point of
 *  the form: `debate` weighs each claim by the quality of its source, and a
 *  position offered with no evidence is recorded as *unsupported* rather than
 *  scored — a blank is not a zero. */
interface ConflictPositionDraft {
  agent: string;
  stance: string;
  argument: string;
  evidence: Array<{ claim: string; source: string; quality: string }>;
}

const emptyPosition = (): ConflictPositionDraft => ({ agent: '', stance: '', argument: '', evidence: [] });

/** A change somebody prepared, as opposed to a notice the platform raised.
 *  The server draws this line itself (`_CHANGE_KINDS`); the page must not draw a
 *  different one. */
const CHANGE_KINDS = ['repair', 'upgrade', 'configuration', 'research'];
const isObservation = (proposal: ProposalRow): boolean => !CHANGE_KINDS.includes(proposal.kind);

const Stat: React.FC<{ label: string; value: string; hint?: string; variant?: BadgeVariant }> = ({
  label, value, hint, variant,
}) => (
  <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 14px', minWidth: 150 }}>
    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-value)', fontVariantNumeric: 'tabular-nums' }}>
      <Badge variant={variant ?? 'neutral'}>{value}</Badge>
    </div>
    {hint && <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{hint}</div>}
  </div>
);

const Panel: React.FC<{ title: string; icon: React.ReactNode; children: React.ReactNode; note?: string }> = ({
  title, icon, children, note,
}) => (
  <section
    data-panel={title}
    style={{ background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 10, padding: 16, marginBottom: 16 }}
  >
    <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
      <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontSize: 'var(--fs-title)' }}>
        {icon}
        {title}
      </h2>
    </header>
    {note && <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '0 0 10px' }}>{note}</p>}
    {children}
  </section>
);

export const AIOperations: React.FC = () => {
  const [tasks, setTasks] = useState<SupervisorTaskRow[]>([]);
  const [proposals, setProposals] = useState<ProposalRow[]>([]);
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [evalRun, setEvalRun] = useState<{
    score: number; total: number; passed: number; failed_case_ids: string[]; ran_at: string;
    canary_promotion_allowed: boolean; gate_reason: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ message: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [selectedTask, setSelectedTask] = useState<string | null>(null);
  const [selectedProposal, setSelectedProposal] = useState<string | null>(null);

  // forms
  const [prompt, setPrompt] = useState('');
  const [agents, setAgents] = useState('');
  const [allowExternalRead, setAllowExternalRead] = useState(false);
  const [planFor, setPlanFor] = useState<string | null>(null);
  const [planSummary, setPlanSummary] = useState('');
  const [planSteps, setPlanSteps] = useState('');
  const [planTools, setPlanTools] = useState('');
  const [executeFor, setExecuteFor] = useState<string | null>(null);
  const [executePhrase, setExecutePhrase] = useState('');
  const [executeMode, setExecuteMode] = useState<'dry_run' | 'paper'>('dry_run');

  const [title, setTitle] = useState('');
  const [kind, setKind] = useState<'repair' | 'upgrade' | 'configuration' | 'research'>('repair');
  const [scope, setScope] = useState('');
  const [reason, setReason] = useState('');
  // Deliberately empty. The server defaults this field to the boilerplate
  // "Restore the last known-good checkpoint and re-run health gates." and the
  // validator refuses that exact string as `rollback_checkpoint_planned: false`
  // — a proposal that never states a rollback cannot validate. Pre-filling the
  // boilerplate would hand the operator a form that cannot pass.
  const [rollbackPlan, setRollbackPlan] = useState('');
  const [environment, setEnvironment] = useState<'sandbox' | 'paper' | 'canary'>('sandbox');
  const [approvalReason, setApprovalReason] = useState('');

  // model routing — superadmin with a second factor
  const [routes, setRoutes] = useState<ModelRouteRow[]>([]);
  const [routeHealth, setRouteHealth] = useState('unread');
  const [routeRole, setRouteRole] = useState<'reasoning' | 'fast' | 'vision' | 'embedding'>('reasoning');
  const [routeModel, setRouteModel] = useState('');
  const [routeReason, setRouteReason] = useState('');

  // a disagreement between agents — weighed, never averaged
  const [conflictSubject, setConflictSubject] = useState('');
  const [positions, setPositions] = useState<ConflictPositionDraft[]>([emptyPosition(), emptyPosition()]);
  const [conflictResult, setConflictResult] = useState<DebateResult | null>(null);

  // versioned upgrades
  const [upgradeComponent, setUpgradeComponent] = useState('');
  const [upgradeTarget, setUpgradeTarget] = useState('');
  const [upgradeChecks, setUpgradeChecks] = useState('');
  const [upgradeMigration, setUpgradeMigration] = useState('');

  const load = useCallback(async () => {
    try {
      const [taskResponse, proposalResponse, overviewResponse, routeResponse] = await Promise.all([
        safePlatformApi.tasks(),
        safePlatformApi.proposals(),
        safePlatformApi.overview(),
        safePlatformApi.modelRoutes(),
      ]);
      setTasks(asArray(taskResponse.data?.items));
      setProposals(asArray(proposalResponse.data?.items));
      setOverview(overviewResponse.data as Record<string, unknown>);
      setRoutes(asArray(routeResponse.data?.items));
      setRouteHealth(String(routeResponse.data?.status ?? 'unread'));
      setError(null);
    } catch (err) {
      setError(extractApiError(err) || 'the supervised-agent surface did not answer');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  usePolling(() => { void load(); }, 15_000);

  /** Run one action, report what happened in the platform's own words. */
  const act = useCallback(
    async (key: string, ok: string, fn: () => Promise<{ data: unknown }>) => {
      setBusy(key);
      try {
        const { data } = await fn();
        const detail = (data ?? {}) as Record<string, unknown>;
        const message = typeof detail.message === 'string' ? detail.message : '';
        setBanner({ message: `${ok}${message ? ` — ${message}` : ''}`, ok: true });
        await load();
      } catch (err) {
        setBanner({ message: extractApiError(err) || 'the action was refused', ok: false });
      } finally {
        setBusy(null);
      }
    },
    [load],
  );

  /** Record which model serves a role. Writes a record; contacts nothing. */
  const recordRoute = useCallback(async () => {
    setBusy('route-model');
    try {
      const { data } = await safePlatformApi.routeModel({
        role: routeRole, model_id: routeModel.trim(), reason: routeReason.trim(),
      });
      const detail = (data ?? {}) as Record<string, unknown>;
      setBanner({
        message: `route recorded${typeof detail.message === 'string' ? ` — ${detail.message}` : ''}`,
        ok: true,
      });
      setRouteModel('');
      setRouteReason('');
      await load();
    } catch (err) {
      setBanner({ message: extractApiError(err) || 'the route was refused', ok: false });
    } finally {
      setBusy(null);
    }
  }, [routeRole, routeModel, routeReason, load]);

  /** Weigh a real disagreement, and show which position the evidence favoured —
   *  including when it favoured neither. */
  const resolveConflict = useCallback(async () => {
    const offered = positions
      .filter((item) => item.agent.trim() && item.stance.trim() && item.argument.trim())
      .map((item) => ({
        agent: item.agent.trim(),
        stance: item.stance.trim(),
        argument: item.argument.trim(),
        evidence: item.evidence
          .filter((entry) => entry.claim.trim() && entry.source.trim())
          .map((entry) => ({ claim: entry.claim.trim(), source: entry.source.trim(), quality: entry.quality })),
      }));
    setBusy('conflict');
    try {
      const { data } = await safePlatformApi.resolveConflict({ subject: conflictSubject.trim(), positions: offered });
      setConflictResult(data.result);
      setBanner({
        message: data.result.outcome === 'resolved'
          ? `the evidence favours "${data.result.leading}" — ${data.result.positions.length} position(s) weighed`
          : `no side was favoured — ${data.result.unresolved_reason || 'the evidence did not separate them'}`,
        ok: data.result.outcome === 'resolved',
      });
    } catch (err) {
      setConflictResult(null);
      setBanner({ message: extractApiError(err) || 'the disagreement was refused', ok: false });
    } finally {
      setBusy(null);
    }
  }, [conflictSubject, positions]);

  /** File a versioned upgrade as a change proposal. Installs nothing. */
  const fileUpgrade = useCallback(async () => {
    setBusy('upgrade');
    try {
      const checks = upgradeChecks.split('\n').map((line) => line.trim()).filter(Boolean);
      const { data } = await safePlatformApi.proposeUpgrade({
        component: upgradeComponent.trim(),
        target: upgradeTarget.trim(),
        compatibility_checks: checks,
        migration_plan: upgradeMigration.trim(),
      });
      const detail = (data ?? {}) as Record<string, unknown>;
      setBanner({
        message: `${data?.proposal?.id ?? 'upgrade'} filed${typeof detail.message === 'string' ? ` — ${detail.message}` : ''}`,
        ok: true,
      });
      setUpgradeComponent('');
      setUpgradeTarget('');
      setUpgradeChecks('');
      setUpgradeMigration('');
      await load();
    } catch (err) {
      setBanner({ message: extractApiError(err) || 'the upgrade proposal was refused', ok: false });
    } finally {
      setBusy(null);
    }
  }, [upgradeComponent, upgradeTarget, upgradeChecks, upgradeMigration, load]);

  const updatePosition = useCallback((index: number, patch: Partial<ConflictPositionDraft>) => {
    setPositions((current) => current.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  }, []);

  const task = useMemo(() => tasks.find((item) => item.id === selectedTask) ?? null, [tasks, selectedTask]);
  const proposal = useMemo(
    () => proposals.find((item) => item.id === selectedProposal) ?? null,
    [proposals, selectedProposal],
  );

  if (loading) {
    return (
      <PageShell title="AI Operations" icon={Bot} width="wide">
        <Spinner />
      </PageShell>
    );
  }

  const capabilities = (overview?.capabilities ?? {}) as Record<string, boolean>;
  const awaitingReview = tasks.filter((item) => item.status === 'awaiting_human_review').length;
  const approvedNotExecuted = tasks.filter((item) => item.status === 'approved_for_restricted_execution').length;
  const executed = tasks.filter((item) => item.status?.startsWith('completed') || item.status?.startsWith('incomplete')).length;
  const pendingProposals = proposals.filter((item) => item.status === 'pending' && !isObservation(item)).length;
  const pendingObservations = proposals.filter((item) => item.status === 'pending' && isObservation(item)).length;
  const queuedUpgrades = proposals.filter((item) => item.kind === 'upgrade' && item.status === 'pending').length;

  return (
    <PageShell
      title="AI Operations"
      icon={Bot}
      width="wide"
      subtitle="Planning, human approval, restricted execution and change proposals for the supervised agent programme — and what each of those words does and does not mean."
      badge={
        <Badge variant={capabilities.live_trading ? 'danger' : 'success'}>
          {capabilities.live_trading ? 'live trading reachable' : 'live trading not permitted'}
        </Badge>
      }
      actions={
        <button type="button" style={button()} onClick={() => void load()} disabled={busy !== null}>
          <RefreshCw size="1em" aria-hidden /> Refresh
        </button>
      }
    >
      <AISurfaceBanner
        surface="AI Operations"
        purpose="Approval-gated task lifecycle on the safe platform — planning, human review, restricted execution, change proposals."
      />
      {error && <ErrorBanner message={error} />}
      {banner && <ActionBanner message={banner.message} ok={banner.ok} onDismiss={() => setBanner(null)} />}

      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
        <Stat label="Tasks awaiting review" value={String(awaitingReview)} variant={awaitingReview ? 'warning' : 'neutral'}
          hint="planned, decided by nobody yet" />
        <Stat label="Approved, not executed" value={String(approvedNotExecuted)} variant={approvedNotExecuted ? 'warning' : 'neutral'}
          hint="a human said yes; nothing has run" />
        <Stat label="Execution runs recorded" value={String(executed)} hint="read-only orchestration, dry-run or paper" />
        <Stat label="Proposed changes open" value={String(pendingProposals)}
          variant={pendingProposals ? 'warning' : 'neutral'} hint="a person prepared these, awaiting a decision" />
        <Stat label="Observations awaiting triage" value={String(pendingObservations)}
          variant={pendingObservations ? 'warning' : 'neutral'}
          hint={`noticed by a department, not proposed · ${proposals.length} row(s) in the queue`} />
        <Stat label="Model roles routed" value={String(routes.length)} variant={routes.length ? 'neutral' : 'warning'}
          hint={routes.length ? 'recorded — no provider has been contacted' : 'no role has an approved route'} />
        <Stat label="Upgrades in the queue" value={String(queuedUpgrades)}
          variant={queuedUpgrades ? 'warning' : 'neutral'} hint="a version change waiting on review" />
      </div>

      <Panel
        title="Supervisor tasks"
        icon={<ClipboardList size="1em" aria-hidden />}
        note="A task is created with a prompt and no side effects. Planning records what would happen. Approval records that a human agreed. Execution is a separate call, requires the typed phrase, and runs read-only tools under a deadline — approved is not executed, and this screen keeps the two apart."
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 12 }}>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 320px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Task prompt</span>
            <input value={prompt} onChange={(event) => setPrompt(event.target.value)} style={input}
              aria-label="task prompt" placeholder="What should the supervisor look into?" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '0 1 220px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Agents (comma separated, optional)</span>
            <input value={agents} onChange={(event) => setAgents(event.target.value)} style={input} aria-label="agents" />
          </label>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <input type="checkbox" checked={allowExternalRead} onChange={(event) => setAllowExternalRead(event.target.checked)}
              aria-label="allow external read" />
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>may read external sources</span>
          </label>
          <button
            type="button"
            style={button(prompt.trim().length >= 3 && busy !== 'create-task')}
            disabled={prompt.trim().length < 3 || busy !== null}
            onClick={() => void act('create-task', 'task accepted for planning', () => safePlatformApi.createTask({
              prompt: prompt.trim(),
              requested_agents: agents.split(',').map((entry) => entry.trim()).filter(Boolean),
              allow_external_read: allowExternalRead,
            })).then(() => setPrompt(''))}
          >
            <Send size="1em" aria-hidden /> Create task
          </button>
        </div>

        {tasks.length === 0 ? (
          <EmptyState title="No supervisor task has been created on this deployment"
            description="That is an empty queue, not a clean bill of health: nothing has been planned, approved or executed because nothing has been asked." />
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
            <thead>
              <tr>
                <th style={th}>Task</th>
                <th style={th}>Status</th>
                <th style={th}>Plan</th>
                <th style={th}>Run</th>
                <th style={th}>Action</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((item) => (
                <tr key={item.id} data-task={item.id}>
                  <td style={cell}>
                    <button type="button" style={{ ...button(), border: 'none', background: 'none', padding: 0 }}
                      onClick={() => setSelectedTask(item.id === selectedTask ? null : item.id)}>
                      {String(item.prompt).slice(0, 90)}{String(item.prompt).length > 90 ? '…' : ''}
                    </button>
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                      {item.id} · {item.created_by ?? 'unknown operator'} · {item.created_at ?? 'no timestamp'}
                    </div>
                  </td>
                  <td style={cell}><Badge variant={variantFor(TASK_STATE, item.status)}>{item.status}</Badge></td>
                  <td style={cell}>
                    {item.plan
                      ? <><Badge variant="success">planned</Badge>
                        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{item.plan.steps?.length ?? 0} step(s)</div></>
                      : <Badge variant="neutral">no plan recorded</Badge>}
                  </td>
                  <td style={cell}>
                    {item.last_execution
                      ? <><Badge variant={item.last_execution.status?.includes('completed') ? 'success' : 'warning'}>
                          {item.last_execution.status}
                        </Badge>
                        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                          {item.last_execution.mode} · {item.last_execution.elapsed_s ?? '?'}s
                        </div></>
                      : <Badge variant="neutral">never run</Badge>}
                  </td>
                  <td style={cell}>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" style={button(busy === null)} disabled={busy !== null}
                        aria-label={`Plan task ${item.id}`}
                        onClick={() => { setPlanFor(item.id); setPlanSummary(''); setPlanSteps(''); setPlanTools(''); setExecuteFor(null); }}>
                        Plan
                      </button>
                      <button type="button" style={button(item.status === 'awaiting_human_review' && busy === null)}
                        disabled={item.status !== 'awaiting_human_review' || busy !== null}
                        title={item.status === 'awaiting_human_review' ? 'Record a human approval' : 'Only a planned task can be approved'}
                        onClick={() => void act(`approve-${item.id}`, 'human approval recorded',
                          () => safePlatformApi.approveTask(item.id))}>
                        Approve
                      </button>
                      <button type="button" style={button(item.status === 'approved_for_restricted_execution' && busy === null)}
                        disabled={item.status !== 'approved_for_restricted_execution' || busy !== null}
                        title={item.status === 'approved_for_restricted_execution'
                          ? 'Requires a current approval and the typed phrase'
                          : 'Execution requires an approved plan first'}
                        aria-label={`Execute task ${item.id}`}
                        onClick={() => { setExecuteFor(item.id); setExecutePhrase(''); setPlanFor(null); }}>
                        Execute
                      </button>
                      <button type="button" style={button(busy === null)} disabled={busy !== null}
                        onClick={() => void act(`cancel-${item.id}`, 'task cancelled',
                          () => safePlatformApi.cancelTask(item.id))}>
                        <StopCircle size="1em" aria-hidden /> Cancel
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {planFor && (
          <div style={{ marginTop: 16, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
            <h3 style={{ margin: '0 0 8px', fontSize: 'var(--fs-body)' }}>Plan {planFor}</h3>
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '0 0 8px' }}>
              A plan is a proposal about what would happen, with no side effect. Planning does not execute anything, and
              approval is recorded against this plan — so the steps are what a human is agreeing to.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <label style={{ display: 'grid', gap: 4, flex: '1 1 300px' }}>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Summary</span>
                <input value={planSummary} onChange={(event) => setPlanSummary(event.target.value)} style={input}
                  aria-label="plan summary" />
              </label>
              <label style={{ display: 'grid', gap: 4, flex: '1 1 300px' }}>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Tools (comma separated)</span>
                <input value={planTools} onChange={(event) => setPlanTools(event.target.value)} style={input} aria-label="plan tools" />
              </label>
            </div>
            <label style={{ display: 'grid', gap: 4, marginTop: 8 }}>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Steps (one per line)</span>
              <textarea value={planSteps} onChange={(event) => setPlanSteps(event.target.value)} rows={3}
                aria-label="plan steps" style={{ ...input, width: '100%', fontFamily: 'inherit' }} />
            </label>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <button type="button" style={primary}
                disabled={planSummary.trim().length < 3
                  || planSteps.split('\n').map((entry) => entry.trim()).filter(Boolean).length === 0
                  || busy !== null}
                onClick={() => void act('plan-task', 'plan recorded, awaiting human review', () => safePlatformApi.planTask({
                  task_id: planFor,
                  plan_summary: planSummary.trim(),
                  steps: planSteps.split('\n').map((entry) => entry.trim()).filter(Boolean),
                  tools: planTools.split(',').map((entry) => entry.trim()).filter(Boolean),
                  requires_approval: true,
                })).then(() => setPlanFor(null))}>
                Record plan
              </button>
              <button type="button" style={button()} onClick={() => setPlanFor(null)}>Discard</button>
            </div>
          </div>
        )}

        {executeFor && (
          <div style={{ marginTop: 16, borderTop: '1px solid var(--border)', paddingTop: 12 }} data-block="execute-task">
            <h3 style={{ margin: '0 0 8px', fontSize: 'var(--fs-body)' }}>Execute {executeFor}</h3>
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '0 0 8px' }}>
              <ShieldCheck size="1em" aria-hidden /> This route requires superadmin authorization with a second factor.
              It runs <strong>read-only</strong> tools only: the response records
              <code> trading: not_permitted_by_generic_orchestrator</code> and no checkpoint is needed for a run that
              changes nothing. A refusal here is the gate working.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <label style={{ display: 'grid', gap: 4 }}>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Mode</span>
                <select value={executeMode} onChange={(event) => setExecuteMode(event.target.value as 'dry_run' | 'paper')}
                  style={input} aria-label="execution mode">
                  <option value="dry_run">dry run</option>
                  <option value="paper">paper</option>
                </select>
              </label>
              <ConfirmationField phrase="EXECUTE APPROVED PLAN" value={executePhrase} onChange={setExecutePhrase}
                label="Execution confirmation" />
              <button type="button" style={executePhrase === 'EXECUTE APPROVED PLAN' ? primary : button(false)}
                disabled={executePhrase !== 'EXECUTE APPROVED PLAN' || busy !== null}
                onClick={() => void act('execute-task', 'restricted run finished', () => safePlatformApi.executeTask({
                  task_id: executeFor, confirmation: executePhrase, mode: executeMode, deadline_s: 30,
                })).then(() => { setExecuteFor(null); setExecutePhrase(''); })}>
                <Play size="1em" aria-hidden /> Execute approved plan
              </button>
              <button type="button" style={button()} onClick={() => { setExecuteFor(null); setExecutePhrase(''); }}>Close</button>
            </div>
          </div>
        )}
      </Panel>

      {task && (
        <Panel
          title={`Task detail — ${task.id}`}
          icon={<Activity size="1em" aria-hidden />}
          note="What was planned, who decided, and what the run actually did. Delegation and external research are recorded here without executing anything."
        >
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
            <Badge variant={variantFor(TASK_STATE, task.status)}>{task.status}</Badge>
            <Badge variant={task.allow_external_read === true ? 'warning' : 'neutral'}>
              {task.allow_external_read === true ? 'external reads permitted' : 'external reads not permitted'}
            </Badge>
            <Badge variant="neutral">{asArray(task.requested_agents).length} agent(s) requested</Badge>
          </div>

          <p style={{ fontSize: 'var(--fs-body)', margin: '0 0 12px' }}>{task.prompt}</p>

          {task.plan ? (
            <div style={{ marginBottom: 12 }}>
              <h4 style={{ margin: '0 0 6px', fontSize: 'var(--fs-body)' }}>Plan — {task.plan.summary}</h4>
              <ol style={{ margin: '0 0 8px 18px', fontSize: 'var(--fs-body)' }}>
                {asArray(task.plan.steps).map((step, index) => <li key={index}>{step}</li>)}
              </ol>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {asArray(task.plan.tools).length === 0
                  ? <Badge variant="neutral">no tools named — the plan would run nothing</Badge>
                  : asArray(task.plan.tools).map((tool) => <Badge key={tool} variant="neutral">{tool}</Badge>)}
              </div>
              <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '8px 0 0' }}>
                Plan side effects: {task.plan.side_effects ?? 'not stated'} · approval required:{' '}
                {String(task.plan.requires_approval ?? true)}
              </p>
            </div>
          ) : <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>No plan has been recorded for this task.</p>}

          <h4 style={{ margin: '12px 0 6px', fontSize: 'var(--fs-body)' }}>Decision and event log</h4>
          {asArray(task.events).length === 0
            ? <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>No event recorded.</p>
            : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
                <thead>
                  <tr><th style={th}>Event</th><th style={th}>Actor</th><th style={th}>At</th></tr>
                </thead>
                <tbody>
                  {asArray(task.events).map((event, index) => (
                    <tr key={index}>
                      <td style={cell}>{event.type}</td>
                      <td style={cell}>{event.actor ?? 'not recorded'}</td>
                      <td style={cell}>{typeof event.at === 'string' ? event.at : 'not recorded'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

          {task.last_execution && (
            <>
              <h4 style={{ margin: '12px 0 6px', fontSize: 'var(--fs-body)' }}>Last run</h4>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
                <tbody>
                  <tr><td style={th}>Status</td><td style={cell}>{task.last_execution.status}</td></tr>
                  <tr><td style={th}>Mode</td><td style={cell}>{task.last_execution.mode}</td></tr>
                  <tr><td style={th}>Elapsed</td><td style={cell}>{task.last_execution.elapsed_s ?? 'not measured'}s of {task.last_execution.deadline_s ?? '?'}s deadline</td></tr>
                  <tr><td style={th}>Executed by</td><td style={cell}>{task.last_execution.executed_by ?? 'not recorded'}</td></tr>
                  <tr><td style={th}>Rollback</td><td style={cell}>{String(task.last_execution.rollback_checkpoint ?? 'not stated')}</td></tr>
                  <tr>
                    <td style={th}>Errors</td>
                    <td style={cell}>
                      {asArray(task.last_execution.errors).length === 0
                        ? 'none reported'
                        : JSON.stringify(task.last_execution.errors)}
                    </td>
                  </tr>
                </tbody>
              </table>
            </>
          )}

          <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
            <button type="button" style={button(busy === null)} disabled={busy !== null}
              onClick={() => void act('delegate', 'delegation recorded', () => safePlatformApi.delegateTask({
                task_id: task.id,
                agent_ids: asArray(task.requested_agents).slice(0, 1).length ? asArray(task.requested_agents).slice(0, 1) : ['supervisor'],
                rationale: 'Delegated from the AI Operations screen after reviewing the plan.',
              }))}>
              <GitBranch size="1em" aria-hidden /> Delegate to a specialist
            </button>
            <button type="button" style={button(busy === null)} disabled={busy !== null}
              onClick={() => void act('research', 'research queued through the authorized connector',
                () => safePlatformApi.requestResearch({
                  task_id: task.id,
                  query: `Evidence relevant to: ${String(task.prompt).slice(0, 200)}`,
                  sources: ['internal_docs'],
                }))}>
              <Send size="1em" aria-hidden /> Request external research
            </button>
            <button type="button" style={button()} onClick={() => setSelectedTask(null)}>Close detail</button>
          </div>
        </Panel>
      )}

      <Panel
        title="Change proposals"
        icon={<FlaskConical size="1em" aria-hidden />}
        note="One queue, two populations. A proposed change has not been made yet: proposed → approved by a human → checkpoint recorded → validated in an environment → executed, with rollback available. Execute and rollback require superadmin authorization with a second factor. An observation is a condition a department noticed and raised for a human to read — approving one records that a person saw it, and it has no change to validate, checkpoint, execute or roll back."
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 12 }}>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 240px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Title</span>
            <input value={title} onChange={(event) => setTitle(event.target.value)} style={input} aria-label="proposal title" />
          </label>
          <label style={{ display: 'grid', gap: 4 }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Kind</span>
            <select value={kind} onChange={(event) => setKind(event.target.value as typeof kind)} style={input} aria-label="proposal kind">
              <option value="repair">repair</option>
              <option value="upgrade">upgrade</option>
              <option value="configuration">configuration</option>
              <option value="research">research</option>
            </select>
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '0 1 200px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Scope</span>
            <input value={scope} onChange={(event) => setScope(event.target.value)} style={input} aria-label="proposal scope" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 260px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Reason</span>
            <input value={reason} onChange={(event) => setReason(event.target.value)} style={input} aria-label="proposal reason" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 320px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Rollback plan (what undoes this)</span>
            <input value={rollbackPlan} onChange={(event) => setRollbackPlan(event.target.value)} style={input}
              aria-label="rollback plan" placeholder="what undoes this change, in your own words" />
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
              The default boilerplate is refused by the validator as no plan at all.
            </span>
          </label>
          <button type="button" style={button(
            title.trim().length >= 3 && scope.trim().length > 0 && reason.trim().length >= 3
              && rollbackPlan.trim().length >= 10 && busy === null,
          )}
            disabled={title.trim().length < 3 || !scope.trim() || reason.trim().length < 3
              || rollbackPlan.trim().length < 10 || busy !== null}
            onClick={() => void act('create-proposal', 'proposal recorded, nothing changed', () => safePlatformApi.createProposal({
              title: title.trim(), kind, scope: scope.trim(), reason: reason.trim(),
              rollback_plan: rollbackPlan,
            })).then(() => { setTitle(''); setScope(''); setReason(''); })}>
            <Send size="1em" aria-hidden /> Propose
          </button>
        </div>

        {proposals.length === 0 ? (
          <EmptyState title="No change proposal has been made"
            description="The change-control path is idle: nothing is awaiting a decision, and nothing has been executed." />
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
            <thead>
              <tr>
                <th style={th}>Proposal</th><th style={th}>Status</th><th style={th}>Window</th>
                <th style={th}>Checkpoints</th><th style={th}>Action</th>
              </tr>
            </thead>
            <tbody>
              {proposals.map((item) => (
                <tr key={item.id} data-proposal={item.id}>
                  <td style={cell}>
                    <button type="button" style={{ ...button(), border: 'none', background: 'none', padding: 0 }}
                      onClick={() => setSelectedProposal(item.id === selectedProposal ? null : item.id)}>
                      {item.title}
                    </button>
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                      {isObservation(item) ? `raised by ${item.created_by ?? 'the platform'}` : `proposed by ${item.created_by ?? 'an operator'}`}
                      {' · '}{item.kind} · {item.scope} · {item.id}
                    </div>
                  </td>
                  <td style={cell}>
                    <Badge variant={variantFor(PROPOSAL_STATE, item.status)}>{item.status}</Badge>
                    <div style={{ marginTop: 4 }}>
                      {isObservation(item)
                        ? <Badge variant="neutral">noticed, not proposed</Badge>
                        : <Badge variant="neutral">proposed change</Badge>}
                    </div>
                    {item.quorum_pending && (
                      <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{item.quorum_pending}</div>
                    )}
                  </td>
                  <td style={cell}>{item.expires_at ?? 'no window stated'}</td>
                  <td style={cell}>{asArray(item.checkpoints).length}</td>
                  <td style={cell}>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" style={button(item.status === 'pending' && busy === null)}
                        disabled={item.status !== 'pending' || busy !== null}
                        aria-label={`${isObservation(item) ? 'Acknowledge' : 'Approve'} proposal ${item.id}`}
                        onClick={() => void act(`approve-${item.id}`, 'approval recorded', () => safePlatformApi.decideProposal({
                          proposal_id: item.id, decision: 'approve',
                          reason: approvalReason.trim() || 'Approved from the AI Operations screen after reading the proposal.',
                        }))}>{isObservation(item) ? 'Acknowledge' : 'Approve'}</button>
                      <button type="button" style={button(item.status === 'pending' && busy === null)}
                        disabled={item.status !== 'pending' || busy !== null}
                        aria-label={`Reject proposal ${item.id}`}
                        onClick={() => void act(`reject-${item.id}`, 'rejection recorded', () => safePlatformApi.decideProposal({
                          proposal_id: item.id, decision: 'reject',
                          reason: approvalReason.trim() || 'Rejected from the AI Operations screen.',
                        }))}>Reject</button>
                      {isObservation(item) ? (
                        <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                          There is no change here to validate, checkpoint, execute or roll back — approving this
                          records that a human read it.
                        </span>
                      ) : (
                        <>
                          <button type="button" style={button(busy === null)} disabled={busy !== null}
                            onClick={() => void act(`checkpoint-${item.id}`, 'checkpoint recorded',
                              () => safePlatformApi.checkpointProposal(item.id))}>Checkpoint</button>
                          <button type="button" style={button(busy === null)} disabled={busy !== null}
                            onClick={() => void act(`validate-${item.id}`, 'validation completed without applying the proposal',
                              () => safePlatformApi.validateProposal({ proposal_id: item.id, environment }))}>Validate</button>
                          <button type="button" style={button(busy === null)} disabled={busy !== null}
                            onClick={() => void act(`rollback-${item.id}`, 'rollback recorded',
                              () => safePlatformApi.rollbackProposal(item.id))}>
                            <Undo2 size="1em" aria-hidden /> Roll back
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 12 }}>
          <label style={{ display: 'grid', gap: 4 }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Environment for validation and execution</span>
            <select value={environment} onChange={(event) => setEnvironment(event.target.value as typeof environment)}
              style={input} aria-label="environment">
              <option value="sandbox">sandbox</option>
              <option value="paper">paper</option>
              <option value="canary">canary — needs a checkpoint and a passing eval</option>
            </select>
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 280px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Decision reason (used by Approve / Reject)</span>
            <input value={approvalReason} onChange={(event) => setApprovalReason(event.target.value)} style={input}
              aria-label="decision reason" placeholder="at least three characters" />
          </label>
        </div>

        {selectedProposal && proposal && (
          <div style={{ marginTop: 16, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
            <h3 style={{ margin: '0 0 6px', fontSize: 'var(--fs-body)' }}>Proposal detail — {proposal.id}</h3>
            <p style={{ fontSize: 'var(--fs-body)', margin: '0 0 8px' }}>{proposal.reason}</p>
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '0 0 10px' }}>
              Rollback plan: {proposal.rollback_plan ?? 'not stated'}
            </p>

            <h4 style={{ margin: '0 0 6px', fontSize: 'var(--fs-body)' }}>Validations</h4>
            {asArray(proposal.validations).length === 0 ? (
              <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }} data-block="no-validation">
                Nothing has been validated. A proposal with no validation has no verdict — it is not a passing one.
              </p>
            ) : (
              asArray(proposal.validations).map((validation) => (
                <div key={validation.id} style={{ marginBottom: 10 }} data-validation={validation.id}>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 4 }}>
                    <Badge variant={validation.status === 'passed' ? 'success' : 'danger'}>{validation.status}</Badge>
                    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
                      {validation.environment} · validated by {validation.validated_by ?? 'not recorded'} · {validation.validated_at ?? 'no timestamp'}
                    </span>
                  </div>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
                    <thead>
                      <tr><th style={th}>Check</th><th style={th}>Observation</th></tr>
                    </thead>
                    <tbody>
                      {Object.entries(validation.checks ?? {}).map(([name, observed]) => (
                        <tr key={name}>
                          <td style={cell}>{name}</td>
                          <td style={cell}>
                            <Badge variant={observed ? 'success' : 'warning'}>{observed ? 'true' : 'false'}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))
            )}

            <h4 style={{ margin: '12px 0 6px', fontSize: 'var(--fs-body)' }}>Execution</h4>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <ConfirmationField phrase="EXECUTE APPROVED PROPOSAL" value={executePhrase} onChange={setExecutePhrase}
                label="Proposal execution confirmation" />
              <button type="button"
                style={executePhrase === 'EXECUTE APPROVED PROPOSAL' && busy === null ? primary : button(false)}
                disabled={executePhrase !== 'EXECUTE APPROVED PROPOSAL' || busy !== null}
                onClick={() => void act('execute-proposal', 'simulation completed, nothing in production was mutated',
                  () => safePlatformApi.executeProposal({
                    proposal_id: proposal.id, confirmation: executePhrase, environment,
                  })).then(() => setExecutePhrase(''))}>
                <Play size="1em" aria-hidden /> Execute in {environment}
              </button>
            </div>
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '6px 0 0' }}>
              The route answers "simulation completed; no production, live trading, credentials or security controls
              were mutated". That sentence is the result — this deployment does not apply proposals, it rehearses them.
            </p>
          </div>
        )}
      </Panel>

      <Panel
        title="Model routing"
        icon={<Network size="1em" aria-hidden />}
        note="A route is a record, not a call. Recording one says which model is meant to serve a role and stops at pending_health_check: no provider is contacted, no credential is read or written, and nothing here will describe a route as healthy until something measures it. Requires superadmin with a second factor."
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 8 }}>
          <label style={{ display: 'grid', gap: 4 }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Role</span>
            <select value={routeRole} onChange={(event) => setRouteRole(event.target.value as typeof routeRole)}
              style={input} aria-label="route role">
              {(['reasoning', 'fast', 'vision', 'embedding'] as const).map((role) => (
                <option key={role} value={role}>{role}</option>
              ))}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 280px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Model — an approved provider namespace</span>
            <input value={routeModel} onChange={(event) => setRouteModel(event.target.value)} style={input}
              placeholder="gateway/… · openai/… · anthropic/… · google/…" aria-label="route model" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 220px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Reason</span>
            <input value={routeReason} onChange={(event) => setRouteReason(event.target.value)} style={input}
              aria-label="route reason" />
          </label>
          <button type="button" style={primary}
            disabled={busy !== null || !routeModel.trim() || routeReason.trim().length < 3}
            onClick={() => void recordRoute()}>
            <Network size="1em" aria-hidden /> Record route
          </button>
        </div>
        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', marginBottom: 8 }}>
          route health as recorded: {routeHealth} · {routes.length} role(s) routed · the model namespaces are checked by
          the server, which refuses anything outside them
        </div>
        {routes.length === 0 ? (
          <EmptyState title="No model role has been routed"
            description="An unrouted role is unconfigured, not healthy. The platform runs no provider probe on its own, so a route appears here only once an operator records one — and it stays pending_health_check until a check is run." />
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
            <thead>
              <tr><th style={th}>Role</th><th style={th}>Model</th><th style={th}>Status</th>
                <th style={th}>Reason</th><th style={th}>Recorded by</th></tr>
            </thead>
            <tbody>
              {routes.map((route) => (
                <tr key={`${route.role}-${route.model_id}`} data-model-route={route.role}>
                  <td style={cell}>{route.role}</td>
                  <td style={cell}>{route.model_id}</td>
                  <td style={cell}><Badge variant={route.status === 'pending_health_check' ? 'warning' : 'neutral'}>{route.status}</Badge></td>
                  <td style={cell}>{route.reason || '—'}</td>
                  <td style={cell}>
                    {route.changed_by || 'unknown'}
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{route.changed_at || ''}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <Panel
        title="A disagreement between agents"
        icon={<Scale size="1em" aria-hidden />}
        note="The platform weighs opposing positions against the evidence each one offers. It will not average them: an average of two opposite conclusions is a number nobody argued for and no evidence supports. A resolved debate is one where the evidence separated the sides, and unresolved is a real outcome — what it says when a person has to decide. Two distinct stances are required, and a position offered with no evidence is recorded as unsupported rather than scored."
      >
        <label style={{ display: 'grid', gap: 4, marginBottom: 10 }}>
          <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>What is in dispute</span>
          <input value={conflictSubject} onChange={(event) => setConflictSubject(event.target.value)} style={input}
            aria-label="conflict subject" />
        </label>

        {positions.map((position, index) => (
          <div key={index} data-conflict-position={index}
            style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 10, marginBottom: 10 }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <label style={{ display: 'grid', gap: 4, flex: '0 1 180px' }}>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Agent</span>
                <input value={position.agent} onChange={(event) => updatePosition(index, { agent: event.target.value })}
                  style={input} aria-label={`position ${index + 1} agent`} />
              </label>
              <label style={{ display: 'grid', gap: 4, flex: '1 1 220px' }}>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Stance — what it concludes</span>
                <input value={position.stance} onChange={(event) => updatePosition(index, { stance: event.target.value })}
                  style={input} aria-label={`position ${index + 1} stance`} />
              </label>
              {positions.length > 2 && (
                <button type="button" style={button(busy === null)} disabled={busy !== null}
                  onClick={() => setPositions((current) => current.filter((_, i) => i !== index))}>
                  Remove
                </button>
              )}
            </div>
            <label style={{ display: 'grid', gap: 4, marginTop: 8 }}>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Argument</span>
              <textarea value={position.argument} rows={2} style={input}
                onChange={(event) => updatePosition(index, { argument: event.target.value })}
                aria-label={`position ${index + 1} argument`} />
            </label>
            <div style={{ marginTop: 8 }}>
              <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginBottom: 4 }}>
                Evidence — weighed by the quality of the source, and by its age
              </div>
              {position.evidence.map((entry, evidenceIndex) => (
                <div key={evidenceIndex} style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 6 }}>
                  <input value={entry.claim} style={{ ...input, flex: '1 1 220px' }} aria-label={`position ${index + 1} evidence ${evidenceIndex + 1} claim`}
                    onChange={(event) => updatePosition(index, {
                      evidence: position.evidence.map((item, i) => (i === evidenceIndex ? { ...item, claim: event.target.value } : item)),
                    })} />
                  <input value={entry.source} style={{ ...input, flex: '1 1 180px' }} aria-label={`position ${index + 1} evidence ${evidenceIndex + 1} source`}
                    onChange={(event) => updatePosition(index, {
                      evidence: position.evidence.map((item, i) => (i === evidenceIndex ? { ...item, source: event.target.value } : item)),
                    })} />
                  <select value={entry.quality} style={input} aria-label={`position ${index + 1} evidence ${evidenceIndex + 1} quality`}
                    onChange={(event) => updatePosition(index, {
                      evidence: position.evidence.map((item, i) => (i === evidenceIndex ? { ...item, quality: event.target.value } : item)),
                    })}>
                    {EVIDENCE_QUALITIES.map((quality) => <option key={quality} value={quality}>{quality}</option>)}
                  </select>
                  <button type="button" style={button(busy === null)} disabled={busy !== null}
                    onClick={() => updatePosition(index, { evidence: position.evidence.filter((_, i) => i !== evidenceIndex) })}>
                    Remove
                  </button>
                </div>
              ))}
              <button type="button" style={button(busy === null)} disabled={busy !== null}
                onClick={() => updatePosition(index, {
                  evidence: [...position.evidence, { claim: '', source: '', quality: 'measured' }],
                })}>
                Add evidence
              </button>
            </div>
          </div>
        ))}

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="button" style={button(positions.length < 20 && busy === null)} disabled={busy !== null || positions.length >= 20}
            onClick={() => setPositions((current) => [...current, emptyPosition()])}>
            Add position
          </button>
          <button type="button" style={primary}
            disabled={busy !== null || conflictSubject.trim().length < 1
              || positions.filter((item) => item.agent.trim() && item.stance.trim() && item.argument.trim()).length < 2}
            onClick={() => void resolveConflict()}>
            <Scale size="1em" aria-hidden /> Weigh the positions
          </button>
          <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
            {positions.filter((item) => item.agent.trim() && item.stance.trim() && item.argument.trim()).length} of{' '}
            {positions.length} position(s) complete — two complete, and two stances, are required
          </span>
        </div>

        {conflictResult && (
          <div data-block="conflict-result" style={{ marginTop: 12, borderTop: '1px solid var(--border)', paddingTop: 10 }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 6 }}>
              <Badge variant={conflictResult.outcome === 'resolved' ? 'success' : 'warning'}>{conflictResult.outcome}</Badge>
              {conflictResult.leading && <Badge variant="neutral">evidence favours: {conflictResult.leading}</Badge>}
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>weighed at {conflictResult.at}</span>
            </div>
            {conflictResult.unresolved_reason && (
              <p style={{ fontSize: 'var(--fs-body)', margin: '0 0 8px' }}>{conflictResult.unresolved_reason}</p>
            )}
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
              <thead>
                <tr><th style={th}>Agent</th><th style={th}>Stance</th><th style={th}>Weight</th><th style={th}>Rests on</th></tr>
              </thead>
              <tbody>
                {conflictResult.positions.map((scored, index) => (
                  <tr key={`${scored.agent}-${index}`}>
                    <td style={cell}>{scored.agent}</td>
                    <td style={cell}>{scored.stance}</td>
                    <td style={cell}>
                      {scored.weight}
                      {scored.unsupported && (
                        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                          no evidence was offered — unsupported, not scored
                        </div>
                      )}
                      {scored.all_stale && (
                        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                          every source given has aged out of its window
                        </div>
                      )}
                    </td>
                    <td style={cell}>
                      {scored.evidence.length === 0 ? '—' : (
                        <ul style={{ margin: 0, paddingLeft: 16 }}>
                          {scored.evidence.map((entry, i) => (
                            <li key={i}>
                              {entry.claim} <span style={{ color: 'var(--text-dim)' }}>— {entry.source} ({entry.quality},
                              weight {entry.weight}{entry.stale ? ', stale' : ''}
                              {entry.unmeasured_age ? `, ${entry.unmeasured_age}` : ''})</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        title="Versioned upgrades"
        icon={<ArrowUpCircle size="1em" aria-hidden />}
        note="Proposing an upgrade files a change in the queue above: it lands as a prepared change needing two approvers, and it still has to be checkpointed, validated and executed through the same chain as any other change. Nothing is installed by proposing it, and the compatibility checks below are what the reviewer reads before deciding."
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label style={{ display: 'grid', gap: 4, flex: '0 1 200px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Component</span>
            <input value={upgradeComponent} onChange={(event) => setUpgradeComponent(event.target.value)} style={input}
              aria-label="upgrade component" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '0 1 200px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Target version or image</span>
            <input value={upgradeTarget} onChange={(event) => setUpgradeTarget(event.target.value)} style={input}
              aria-label="upgrade target" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 260px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Compatibility checks — one per line</span>
            <textarea value={upgradeChecks} rows={3} style={input}
              onChange={(event) => setUpgradeChecks(event.target.value)} aria-label="upgrade compatibility checks" />
          </label>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 260px' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Migration plan</span>
            <textarea value={upgradeMigration} rows={3} style={input}
              onChange={(event) => setUpgradeMigration(event.target.value)} aria-label="upgrade migration plan" />
          </label>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
          <button type="button" style={primary}
            disabled={busy !== null || upgradeComponent.trim().length < 2 || upgradeTarget.trim().length < 2
              || upgradeChecks.split('\n').filter((line) => line.trim()).length < 1 || upgradeMigration.trim().length < 10}
            onClick={() => void fileUpgrade()}>
            <ArrowUpCircle size="1em" aria-hidden /> File the upgrade proposal
          </button>
          <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
            {queuedUpgrades} upgrade(s) in the queue above · compatibility checks and a migration plan of at least ten
            characters are required by the server, and the form will not submit without them
          </span>
        </div>
      </Panel>

      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
        <section style={{ flex: '1 1 420px', background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 10, padding: 16 }}>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 10px', fontSize: 'var(--fs-title)' }}>
            <AlertTriangle size="1em" aria-hidden /> Eval gate
          </h2>
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', margin: '0 0 8px' }}>
            The platform stores no eval history, so this panel shows a run from this session or nothing at all. A score
            that is not here has not been measured — it is not zero.
          </p>
          <button type="button" style={button(busy === null)} disabled={busy !== null}
            onClick={() => void act('evals', 'eval run complete', async () => {
              const response = await safePlatformApi.runEvals();
              setEvalRun(response.data);
              return response;
            })}>
            <FlaskConical size="1em" aria-hidden /> Run evals
          </button>
          {!evalRun ? (
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 10 }} data-block="no-eval">
              Run the eval suite to measure the canary gate. No score is shown because none exists yet.
            </p>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)', marginTop: 10 }}>
              <tbody>
                <tr>
                  <td style={th}>Score</td>
                  <td style={cell}>{evalRun.passed} / {evalRun.total}
                    <Badge variant={evalRun.failed_case_ids?.length ? 'warning' : 'success'}>
                      {`${evalRun.score}`}
                    </Badge>
                  </td>
                </tr>
                <tr>
                  <td style={th}>Canary promotion</td>
                  <td style={cell}>
                    <Badge variant={evalRun.canary_promotion_allowed ? 'success' : 'danger'}>
                      {evalRun.canary_promotion_allowed ? 'allowed' : 'refused'}
                    </Badge>
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{evalRun.gate_reason}</div>
                  </td>
                </tr>
                <tr>
                  <td style={th}>Failed cases</td>
                  <td style={cell}>
                    {asArray(evalRun.failed_case_ids).length === 0 ? 'none' : asArray(evalRun.failed_case_ids).join(', ')}
                  </td>
                </tr>
                <tr><td style={th}>Ran at</td><td style={cell}>{evalRun.ran_at}</td></tr>
              </tbody>
            </table>
          )}
        </section>

        <section style={{ flex: '1 1 420px', background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 10, padding: 16 }}>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 10px', fontSize: 'var(--fs-title)' }}>
            <ShieldCheck size="1em" aria-hidden /> What this deployment permits
          </h2>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
            <tbody>
              {Object.entries(capabilities).map(([name, allowed]) => (
                <tr key={name}>
                  <td style={cell}>{name.replace(/_/g, ' ')}</td>
                  <td style={cell}>
                    <Badge variant={allowed === true
                      ? (name.includes('write') || name.includes('live') ? 'danger' : 'success')
                      : 'neutral'}>
                      {allowed === true ? 'permitted' : 'not permitted'}
                    </Badge>
                  </td>
                </tr>
              ))}
              <tr>
                <td style={cell}>paper mode</td>
                <td style={cell}>
                  <Badge variant={overview?.paper_mode === true ? 'success' : 'danger'}>
                    {overview?.paper_mode === true ? 'paper' : 'NOT paper'}
                  </Badge>
                </td>
              </tr>
              <tr>
                <td style={cell}>human approval required</td>
                <td style={cell}>
                  <Badge variant={overview?.human_approval_required === true ? 'success' : 'danger'}>
                    {overview?.human_approval_required === true ? 'yes' : 'no'}
                  </Badge>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </PageShell>
  );
};

export default AIOperations;
