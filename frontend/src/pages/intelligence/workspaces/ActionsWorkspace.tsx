/**
 * Action lifecycle — the ONE path from "the AI noticed something" to "something
 * changed", read end to end.
 *
 * Blueprint rule: a single lifecycle, and every stage names who advanced it.
 * A proposal is drafted (by a person, or by `awareness:<department>`), checked
 * against policy, then either refused or held for approval, executed, and
 * reconciled — and it carries its own rollback plan and checkpoints, because an
 * action whose reversal is not written down before it runs is not an action
 * that can be governed, only one that can be regretted.
 *
 * This surface reads the queue and can run the server's own VALIDATION. It does
 * NOT execute: execution takes a confirmation string, and the approval matrix
 * that owns that decision lives on the governance surface — a console that both
 * requests and grants an approval is not a control, it is a formality. Anything
 * the server refuses is printed verbatim rather than paraphrased.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Check, CheckCircle2, FileClock, GitBranch, LockKeyhole, ShieldQuestion, X } from 'lucide-react';
import { safePlatformApi } from '../../../hooks/useApi';
import type { ProposalRow } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { Metric, MiniSelect, StatusBadge, isoAge, label, panel, text, tone } from '../console';
import type { Tone } from '../console';

const ENVIRONMENTS = ['sandbox', 'paper', 'canary'] as const;
type Environment = (typeof ENVIRONMENTS)[number];

/** The server's check names, said the way a person would. */
const CHECK_LABELS: Record<string, string> = {
  secrets_redacted: 'No credential appears in the prepared change',
  live_trading_disabled: 'Live trading is off, so validation cannot reach a broker',
  rollback_checkpoint_planned: 'The rollback plan is real, not a placeholder',
  checkpoint_present: 'A last-known-good checkpoint exists',
  human_approval_present: 'A human approval is already on the record',
  eval_gate_passed: 'The eval gate that guards this environment has passed',
};

type Validation = {
  id?: string; proposal_id?: string; environment?: string; status?: string;
  checks?: Record<string, unknown>; validated_by?: string; validated_at?: string;
};

/** Status → tone, with the unknown case left visibly unknown rather than green. */
const STATUS_TONE: Record<string, Tone> = {
  pending: 'amber',
  awaiting_approval: 'amber',
  approved: 'blue',
  executing: 'blue',
  executed: 'green',
  succeeded: 'green',
  completed: 'green',
  refused: 'red',
  rejected: 'red',
  failed: 'red',
  rolled_back: 'muted',
  rolledback: 'muted',
};

const LIFECYCLE = [
  'drafted — a person, or an awareness pass, writes the reason and the rollback plan',
  'policy-checked — the server validates the scope and the environment before anything runs',
  'approval — held for a human; the quorum can require a second approver or a superadmin',
  'executed — only once approval exists, and only in the environment that was validated',
  'reconciled — checkpoints and the rollback plan stay attached to the proposal afterwards',
];

const ActionsWorkspace: React.FC = () => {
  const queryClient = useQueryClient();
  const [environment, setEnvironment] = useState<Environment>('sandbox');
  const queue = useQuery({
    queryKey: ['safe-platform', 'proposals', 'ai-console'],
    queryFn: async () => (await safePlatformApi.proposals()).data,
    retry: 1,
    refetchInterval: 60_000,
  });

  const validate = useMutation({
    mutationFn: async (proposalId: string) =>
      (await safePlatformApi.validateProposal({ proposal_id: proposalId, environment })).data,
  });
  const verdict = validate.data?.validation as Validation | undefined;
  const checks = Object.entries(verdict?.checks ?? {});
  const verdictFailed = typeof verdict?.status === 'string' && verdict.status.startsWith('failed');

  const items = queue.data?.items ?? [];
  const byStatus = (names: string[]) => items.filter((row) => names.includes(row.status)).length;
  const awaiting = byStatus(['pending', 'awaiting_approval']);
  const awareness = items.filter((row) => (row.created_by ?? '').startsWith('awareness:')).length;

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Control plane</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>The action lifecycle — one queue, every stage on the record</h2>
        </div>
        <StatusBadge status={queue.isError ? 'red' : awaiting ? 'amber' : items.length ? 'green' : 'blue'}>
          {queue.isError ? 'QUEUE UNAVAILABLE' : awaiting ? `${awaiting} AWAITING A HUMAN` : items.length ? 'NOTHING WAITING' : 'NO PROPOSALS'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 820, marginBottom: 0 }}>
        Every row below came from the server’s own proposal store. Validation can be run from here — that is a read-only
        policy check that runs in a named environment — but <strong style={{ color: 'var(--text)' }}>execution cannot</strong>:
        it requires an approval bound to the exact invocation, and that decision belongs to the approval matrix, not to the
        console that displays the request. This surface never requests and grants the same approval.
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
      <Metric name="Proposals in the queue" value={queue.data ? String(items.length) : 'Unavailable'} sub="safe-platform proposal store" status={queue.data ? 'blue' : 'muted'} />
      <Metric name="Awaiting a human" value={queue.data ? String(awaiting) : 'Unavailable'} sub="pending or awaiting approval" status={awaiting ? 'amber' : queue.data ? 'green' : 'muted'} />
      <Metric name="Raised by awareness" value={queue.data ? String(awareness) : 'Unavailable'} sub="the AI noticing a condition itself" status={awareness ? 'blue' : 'muted'} />
      <Metric name="Approval required for changes" value={queue.data ? (queue.data.approval_required ? 'yes' : 'no') : 'Unavailable'} sub="as the server states it" status={queue.data?.approval_required ? 'green' : 'amber'} />
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><GitBranch size={13} /> The lifecycle, in the order it runs</div>
      <ol style={{ margin: '10px 0 0', paddingLeft: 20, display: 'grid', gap: 5, color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.55 }}>
        {LIFECYCLE.map((stage) => <li key={stage}>{stage}</li>)}
      </ol>
      <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>
        A stage the server has no record for is not shown as passed. “No record” and “passed” are different claims.
      </p>
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={label}>The queue — every proposal, with its reason and its reversal</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <MiniSelect label="Validate in" value={environment} options={[...ENVIRONMENTS]} onChange={(next) => setEnvironment(next as Environment)} />
          <button
            type="button"
            onClick={() => { void queryClient.invalidateQueries({ queryKey: ['safe-platform', 'proposals', 'ai-console'] }); }}
            style={{ padding: '7px 11px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' }}
          >Refresh queue</button>
        </div>
      </div>

      {queue.isError
        ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The proposal store did not answer, so nothing is claimed about what is waiting.</p>
        : !queue.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={4} /></div>
        : items.length === 0
          ? <EmptyState icon="·" title="Nothing is waiting on a human" description="The proposal store answered with an empty queue. That is the measured state, not a placeholder — an observation or a prepared change appears here the moment one exists." links={[]} />
          : <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
            {items.slice(0, 25).map((row: ProposalRow) => {
              const statusTone = STATUS_TONE[row.status] ?? 'muted';
              return <div key={row.id} style={{ padding: 12, border: '1px solid var(--border)', borderRadius: 9, background: 'var(--surface)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>{text(row.title, 'untitled proposal')}</div>
                    <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 3 }}>
                      {text(row.kind, 'unclassified')} · scope {text(row.scope, 'unstated')} · raised by {text(row.created_by, 'unrecorded')}
                      {row.created_at ? ` · ${isoAge(row.created_at, Date.now())}` : ''}
                    </div>
                  </div>
                  <StatusBadge status={statusTone} title={row.status}>{text(row.status, 'unknown').replace(/_/g, ' ').toUpperCase()}</StatusBadge>
                </div>

                <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.55, margin: '9px 0 0' }}>{text(row.reason, 'the server recorded no reason')}</p>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 8, marginTop: 9 }}>
                  <div style={{ padding: 9, border: '1px solid var(--border)', borderRadius: 7 }}>
                    <div style={{ ...label, fontSize: 'var(--fs-micro)' }}>What would change</div>
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', marginTop: 4, wordBreak: 'break-word' }}>{text(row.changes, 'nothing prepared — this is an observation')}</div>
                  </div>
                  <div style={{ padding: 9, border: '1px solid var(--border)', borderRadius: 7 }}>
                    <div style={{ ...label, fontSize: 'var(--fs-micro)' }}>Rollback plan</div>
                    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', marginTop: 4, wordBreak: 'break-word' }}>{text(row.rollback_plan, 'none recorded — treat an execution without one as ungoverned')}</div>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 10 }}>
                  <button
                    type="button"
                    disabled={validate.isPending}
                    onClick={() => validate.mutate(row.id)}
                    style={{ padding: '7px 11px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800, cursor: validate.isPending ? 'progress' : 'pointer' }}
                  >{validate.isPending && validate.variables === row.id ? 'Validating…' : `Validate for ${environment}`}</button>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
                    <LockKeyhole size={11} /> Execution needs an approval bound to this exact invocation — it is not offered here.
                  </span>
                  {(row.quorum_pending || (row.checkpoints?.length ?? 0) > 0) && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
                    <FileClock size={11} />
                    {row.quorum_pending ? `waiting on ${text(row.quorum_pending)}` : ''}
                    {row.quorum_pending && (row.checkpoints?.length ?? 0) > 0 ? ' · ' : ''}
                    {(row.checkpoints?.length ?? 0) > 0 ? `${row.checkpoints?.length} checkpoint(s) recorded` : ''}
                  </span>}
                </div>

                {validate.data && validate.variables === row.id && <div
                  role="status"
                  style={{ marginTop: 10, padding: 11, border: `1px solid ${verdictFailed ? 'var(--failed)' : 'var(--border)'}`, borderRadius: 8, background: 'var(--surface)' }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                    <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>Server verdict — {environment}</strong>
                    <StatusBadge status={verdictFailed ? 'red' : verdict?.status === 'passed' ? 'green' : 'amber'}>
                      {text(verdict?.status, 'unstated').replace(/_/g, ' ').toUpperCase()}
                    </StatusBadge>
                  </div>
                  <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>
                    {text(validate.data.message, 'the server answered with no message')}
                    {verdict?.validated_at ? ` · ${isoAge(verdict.validated_at, Date.now())}` : ''}
                  </div>
                  {checks.length > 0 && <div style={{ display: 'grid', gap: 5, marginTop: 9 }}>
                    {checks.map(([name, ok]) => <div key={name} style={{ display: 'flex', alignItems: 'flex-start', gap: 7, fontSize: 'var(--fs-micro)', color: ok === true ? 'var(--text-dim)' : 'var(--degraded)' }}>
                      {ok === true
                        ? <Check size={12} style={{ marginTop: 2, color: 'var(--ok)', flexShrink: 0 }} aria-hidden />
                        : <X size={12} style={{ marginTop: 2, color: 'var(--failed)', flexShrink: 0 }} aria-hidden />}
                      <span><strong style={{ color: ok === true ? 'var(--text)' : 'var(--degraded)' }}>{CHECK_LABELS[name] ?? name}</strong>{ok === true ? '' : ' — not satisfied, so this environment is refused for now'}</span>
                    </div>)}
                  </div>}
                  {checks.length === 0 && <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 6 }}>{text(validate.data.validation, 'no validation record returned')}</div>}
                </div>}
              </div>;
            })}
            {items.length > 25 && <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Showing the 25 oldest of {items.length}. The rest are in the store, not missing.</p>}
          </div>}

      {validate.isError && <p role="alert" style={{ color: 'var(--failed)', fontSize: 'var(--fs-label)', marginTop: 10 }}>
        Validation refused: {text((validate.error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail, 'the server did not say why')}
      </p>}
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><ShieldQuestion size={13} /> What this page will not do</div>
      <ul style={{ margin: '9px 0 0', paddingLeft: 18, display: 'grid', gap: 5, color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.55 }}>
        <li>It does not approve. Approval comes from the approval matrix, with the approver’s identity on the record.</li>
        <li>It does not execute. Execution needs the confirmation the governance surface collects, plus the safety kernel and the live-trading gate for anything that reaches a broker.</li>
        <li>It does not summarise a refusal into a friendlier sentence. If the server refuses, the refusal is shown as written.</li>
      </ul>
      <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>
        <CheckCircle2 size={11} style={{ verticalAlign: '-1px' }} /> Read-only with respect to the account: no figure on this
        page changes an order, a position or a risk limit.
      </p>
    </section>

    <p style={{ color: tone('muted').color as string, fontSize: 'var(--fs-micro)', margin: 0 }}>
      <AlertTriangle size={11} style={{ verticalAlign: '-1px' }} /> A pending proposal is not a decision and an executed one is
      not a success — the statuses are the server’s words, and a rollback is recorded like any other action.
    </p>
  </div>;
};

export default ActionsWorkspace;
