/**
 * Memory — the AI's memory as a product surface, not a black box.
 *
 * Blueprint rule: memory has tiers with stated limits and stated retention,
 * and a LONG-TERM write is a proposal until a human approves it — never a
 * silent write. This page shows the measured totals per tier, the retention
 * contract the server publishes for each tier, the pending long-term proposals
 * with their approve/reject lifecycle, and — kept apart, as the destructive
 * tier demands — forgetting, behind a typed confirmation.
 *
 * Nothing here is inferred: the tier list, the limits and the retention text
 * are the server's; when it does not answer, the page says so and offers no
 * write at all.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Brain, CheckCircle2, Trash2, XCircle } from 'lucide-react';
import { aiMemoryApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { Metric, StatusBadge, apiErrorDetail, label, panel } from '../console';

type MemorySummary = { operator?: string; tiers?: Record<string, string[]>; total?: number; graph_edges?: number; pending_long_term?: number };
type MemoryTiers = { tiers?: string[]; limits?: Record<string, number>; retention?: Record<string, string> };
type Proposal = { proposal_id?: string; id?: string; tier?: string; key?: string; content?: string; summary?: string; rationale?: string; created_at?: string; state?: string };
type PendingEnvelope = { operator?: string; pending?: Proposal[] };

const MemoryWorkspace: React.FC = () => {
  const queryClient = useQueryClient();
  const [outcome, setOutcome] = useState<{ kind: 'ok' | 'refused'; text: string } | null>(null);
  const [forgetEntryId, setForgetEntryId] = useState('');
  const [forgetReason, setForgetReason] = useState('');
  const [forgetConfirm, setForgetConfirm] = useState('');

  const summary = useQuery<MemorySummary>({ queryKey: ['ai-memory', 'summary'], queryFn: async () => (await aiMemoryApi.summary()).data, refetchInterval: 30_000, retry: 1 });
  const tiers = useQuery<MemoryTiers>({ queryKey: ['ai-memory', 'tiers'], queryFn: async () => (await aiMemoryApi.tiers()).data, staleTime: 300_000, retry: 1 });
  const pending = useQuery<PendingEnvelope>({ queryKey: ['ai-memory', 'pending'], queryFn: async () => (await aiMemoryApi.pending()).data, refetchInterval: 20_000, retry: 1 });

  const decide = useMutation({
    mutationFn: async (input: { id: string; decision: 'approve' | 'reject' }) =>
      input.decision === 'approve' ? (await aiMemoryApi.approve(input.id)).data : (await aiMemoryApi.reject(input.id)).data,
    onSuccess: (_data: unknown, input: { id: string; decision: 'approve' | 'reject' }) => {
      setOutcome({ kind: 'ok', text: `${input.decision === 'approve' ? 'Approved' : 'Rejected'} ${input.id}.` });
      void queryClient.invalidateQueries({ queryKey: ['ai-memory'] });
    },
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  const forget = useMutation({
    mutationFn: async () => (await aiMemoryApi.forget({ entry_id: forgetEntryId.trim(), reason: forgetReason.trim() })).data,
    onSuccess: () => {
      setOutcome({ kind: 'ok', text: `Forget request accepted for ${forgetEntryId.trim()}.` });
      setForgetEntryId(''); setForgetReason(''); setForgetConfirm('');
      void queryClient.invalidateQueries({ queryKey: ['ai-memory'] });
    },
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  const tierNames = tiers.data?.tiers ?? Object.keys(summary.data?.tiers ?? {});
  const proposals = pending.data?.pending ?? [];
  const forgetArmed = forgetEntryId.trim() !== '' && forgetReason.trim() !== '' && forgetConfirm.trim() === 'FORGET';

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Memory product surface</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>What the AI remembers — tier by tier, with the retention contract</h2>
        </div>
        <StatusBadge status={summary.isError ? 'red' : summary.data ? 'green' : 'blue'}>
          {summary.isError ? 'MEMORY STORE UNAVAILABLE' : summary.data ? `${summary.data.total ?? 0} ENTRIES MEASURED` : 'LOADING'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 780, marginBottom: 0 }}>
        Memory is scoped to the signed-in operator, and long-term writes go through an approval: a fact the AI wants to keep
        forever appears below as a proposal until a human accepts it. This surface reads the counts the server reports and
        never presents an inference of its own as a stored fact.
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
      <Metric name="Total entries" value={summary.data ? String(summary.data.total ?? 0) : 'Unavailable'} sub="all tiers, this operator" status={summary.data ? 'green' : 'muted'} />
      <Metric name="Long-term pending" value={summary.data ? String(summary.data.pending_long_term ?? proposals.length) : 'Unavailable'} sub="awaiting human approval" status={(summary.data?.pending_long_term ?? proposals.length) > 0 ? 'amber' : 'green'} />
      <Metric name="Graph edges" value={summary.data ? String(summary.data.graph_edges ?? 0) : 'Unavailable'} sub="links between remembered items" status={summary.data ? 'blue' : 'muted'} />
      <Metric name="Operator scope" value={summary.data?.operator ? `${summary.data.operator.slice(0, 8)}…` : 'Unavailable'} sub="memory is per-operator" status={summary.data?.operator ? 'green' : 'muted'} />
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={label}>Tiers, limits and retention</div>
      {tiers.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The tier contract did not answer, so no limit or retention claim is printed.</p>
        : !tiers.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={4} /></div>
        : <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
          {(tierNames.length ? tierNames : ['working', 'session', 'episodic', 'project', 'long_term']).map((tier) => {
            const count = summary.data?.tiers?.[tier]?.length;
            const limit = tiers.data?.limits?.[tier];
            return <div key={tier} style={{ padding: 11, border: '1px solid var(--border)', borderRadius: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', textTransform: 'capitalize' }}>{tier.replace(/_/g, ' ')}</strong>
                <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
                  {count != null ? `${count} entr${count === 1 ? 'y' : 'ies'}` : 'count unavailable'}{limit != null ? ` of ${limit} allowed` : ''}
                </span>
              </div>
              {tiers.data?.retention?.[tier] && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{tiers.data.retention[tier]}</div>}
              {tier === 'long_term' && <div style={{ marginTop: 6 }}><StatusBadge status="amber">WRITE BY APPROVAL ONLY</StatusBadge></div>}
            </div>;
          })}
        </div>}
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><Brain size={14} color="var(--link)" /><div style={label}>Long-term proposals — the human gate</div></div>
      {pending.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The proposal queue did not answer; nothing is assumed pending or clear.</p>
        : !pending.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
        : proposals.length ? <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
          {proposals.map((proposal) => {
            const id = String(proposal.proposal_id ?? proposal.id ?? '');
            return <div key={id || proposal.key} style={{ padding: 11, border: '1px solid var(--border)', borderRadius: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{proposal.key ?? id ?? 'unnamed proposal'}</strong>
                <StatusBadge status="amber">{proposal.state ?? 'PENDING'}</StatusBadge>
              </div>
              {(proposal.content ?? proposal.summary) && <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 5 }}>{proposal.content ?? proposal.summary}</div>}
              {proposal.rationale && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>why it wants this: {proposal.rationale}</div>}
              <div style={{ display: 'flex', gap: 8, marginTop: 9 }}>
                <button type="button" disabled={!id || decide.isPending} onClick={() => decide.mutate({ id, decision: 'approve' })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '7px 11px', borderRadius: 7, border: 0, backgroundColor: id ? 'var(--link)' : 'var(--surface-hover)', color: id ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}><CheckCircle2 size={12} /> Approve</button>
                <button type="button" disabled={!id || decide.isPending} onClick={() => decide.mutate({ id, decision: 'reject' })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '7px 11px', borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}><XCircle size={12} /> Reject</button>
              </div>
            </div>;
          })}
        </div>
        : <EmptyState icon="·" title="No long-term writes awaiting approval" description="The queue is empty: nothing is half-remembered and waiting. This is the measured state of the store, not a placeholder." links={[]} />}
      {outcome && <p role={outcome.kind === 'refused' ? 'alert' : 'status'} style={{ marginTop: 10, marginBottom: 0, color: outcome.kind === 'refused' ? 'var(--failed)' : 'var(--ok)', fontSize: 'var(--fs-label)' }}>{outcome.kind === 'refused' ? 'Refused — printed verbatim: ' : ''}{outcome.text}</p>}
    </section>

    {/* Destructive tier — surfaced ALONE, behind a typed confirmation, because a
        memory wipe that shares a panel with normal controls is a mis-click away. */}
    <section style={{ ...panel, padding: 16, borderColor: 'rgb(var(--loss-rgb) / .35)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><Trash2 size={14} color="var(--failed)" /><div style={label}>Destructive — forgetting, alone</div></div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.6, maxWidth: 760 }}>
        Forgetting removes one entry by id and records the reason. It is kept apart from every other control on this page on
        purpose: the destructive tier is never batched with read/write actions. The server is the authority on whether the id
        exists and whether this operator may remove it — a refusal is printed verbatim.
      </p>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 220 }}>
          <span style={label}>Entry id</span>
          <input aria-label="Entry id to forget" value={forgetEntryId} onChange={(event) => setForgetEntryId(event.target.value)} placeholder="uuid of the memory entry" style={{ padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }} />
        </span>
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 240, flex: 1 }}>
          <span style={label}>Reason (recorded)</span>
          <input aria-label="Reason for forgetting" value={forgetReason} onChange={(event) => setForgetReason(event.target.value)} placeholder="why this entry must go" style={{ padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }} />
        </span>
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 150 }}>
          <span style={label}>Type FORGET</span>
          <input aria-label="Confirmation text" value={forgetConfirm} onChange={(event) => setForgetConfirm(event.target.value)} placeholder="FORGET" style={{ padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }} />
        </span>
        <button type="button" disabled={!forgetArmed || forget.isPending} onClick={() => forget.mutate()} style={{ padding: '9px 14px', borderRadius: 7, border: 0, backgroundColor: forgetArmed ? 'var(--failed)' : 'var(--surface-hover)', color: forgetArmed ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 900, cursor: forgetArmed ? 'pointer' : 'not-allowed' }}>
          Forget entry
        </button>
      </div>
      {!forgetArmed && <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>Armed only when an entry id, a reason and the literal word FORGET are all present.</p>}
    </section>
  </div>;
};

export default MemoryWorkspace;
