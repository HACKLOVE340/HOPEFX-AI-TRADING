/** Approvals owns the safe-platform proposal queue and human decision action. */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldCheck } from 'lucide-react';
import { safePlatformApi } from '../../../hooks/useApi';
import type { ProposalRow } from '../../../hooks/useApi';
import { extractApiError } from '../../../lib/utils';
import { panel, label } from '../console';
import type { SourceSnapshot, SafeOverview } from '../console';

const buttonStyle: React.CSSProperties = { border: '1px solid var(--border-strong)', borderRadius: 7, padding: '8px 11px', background: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' };
const inputStyle: React.CSSProperties = { ...buttonStyle, background: 'var(--surface)', fontWeight: 500, width: '100%', boxSizing: 'border-box' };
type ActionMessage = { ok: boolean; message: string };

function responseStatus(error: unknown): number | undefined { return (error as { response?: { status?: number } })?.response?.status; }
function errorMessage(error: unknown): string {
  const status = responseStatus(error);
  if (status === 401 || status === 403) return `Decision denied (${status}). The server did not authorize this action.`;
  if (status === 404) return 'Proposal not found (404). It may have been resolved or withdrawn.';
  return extractApiError(error, 'The approval decision was refused.');
}
function StatusMessage({ message, ok = false }: { message: string; ok?: boolean }) {
  return <div role={ok ? 'status' : 'alert'} style={{ display: 'flex', alignItems: 'center', gap: 7, color: ok ? 'var(--ok)' : 'var(--failed)', fontSize: 'var(--fs-body)', marginTop: 10 }}>{ok ? <CheckCircle2 size={15} aria-hidden /> : <AlertTriangle size={15} aria-hidden />} {message}</div>;
}
function normalizeQueue(raw: unknown): { items: ProposalRow[]; approvalRequired?: boolean } {
  if (Array.isArray(raw)) return { items: raw as ProposalRow[] };
  if (raw && typeof raw === 'object' && Array.isArray((raw as { items?: unknown }).items)) {
    const value = raw as { items: ProposalRow[]; approval_required?: boolean };
    return { items: value.items, approvalRequired: value.approval_required };
  }
  throw new Error('Approval service returned an unreadable queue.');
}

const ApprovalsWorkspace: React.FC<{ safe: SourceSnapshot<SafeOverview> }> = () => {
  const queryClient = useQueryClient();
  const queueQuery = useQuery({ queryKey: ['intelligence', 'approvals', 'queue'], queryFn: async () => normalizeQueue((await safePlatformApi.proposals()).data) });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [action, setAction] = useState<ActionMessage | null>(null);
  const decisionMutation = useMutation({
    mutationFn: ({ proposalId, decision }: { proposalId: string; decision: 'approve' | 'reject' }) => safePlatformApi.decideProposal({ proposal_id: proposalId, decision, reason: reason.trim() }),
    onSuccess: (response) => {
      setAction({ ok: true, message: response.data?.message ?? 'Decision recorded by the approval service.' });
      setReason('');
      void queryClient.invalidateQueries({ queryKey: ['intelligence', 'approvals', 'queue'] });
    },
    onError: (error) => setAction({ ok: false, message: errorMessage(error) }),
  });
  const items = queueQuery.data?.items ?? [];
  const pending = items.filter((item) => ['pending', 'awaiting_approval', 'proposed'].includes(item.status.toLowerCase())).length;
  const selected = items.find((item) => item.id === selectedId) ?? null;
  const decide = (decision: 'approve' | 'reject') => { if (selectedId && reason.trim().length >= 3) decisionMutation.mutate({ proposalId: selectedId, decision }); };
  return <section style={{ ...panel, padding: 18 }}><div style={label}>Approvals</div><h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Approval queue — measured state</h2><p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 760, lineHeight: 1.6, marginTop: 0 }}>Inspect proposals returned by <code>/safe-platform/proposals</code> and record an approve or reject decision without leaving this route. No decision is inferred from an empty or failed read.</p><div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 14 }}><div style={{ padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 8 }}><strong>Pending proposals</strong><div style={{ color: 'var(--text-muted)', marginTop: 3 }}>{queueQuery.isSuccess ? pending : 'Unmeasured'}</div></div>{queueQuery.data?.approvalRequired !== undefined && <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>Human approval: {queueQuery.data.approvalRequired ? 'required' : 'not required'} (server state)</span>}<button type="button" style={buttonStyle} onClick={() => { void queueQuery.refetch(); setAction(null); }} disabled={queueQuery.isFetching}><RefreshCw size={13} aria-hidden /> {queueQuery.isFetching ? 'Refreshing…' : 'Refresh queue'}</button></div>
    {queueQuery.isLoading && <p style={{ color: 'var(--text-muted)' }}>Loading approval queue…</p>}
    {queueQuery.isError && <><StatusMessage message={responseStatus(queueQuery.error) === 401 || responseStatus(queueQuery.error) === 403 ? `Access denied (${responseStatus(queueQuery.error)}). The approval queue is not available for this account.` : responseStatus(queueQuery.error) === 404 ? 'Approval queue not found (404). This capability is not provisioned for this account.' : extractApiError(queueQuery.error, 'Approval queue could not be loaded.')} /><button type="button" style={buttonStyle} onClick={() => void queueQuery.refetch()}>Retry loading queue</button></>}
    {!queueQuery.isLoading && !queueQuery.isError && items.length === 0 && <div style={{ padding: 20, border: '1px dashed var(--border-strong)', borderRadius: 9, color: 'var(--text-dim)' }}><strong>No proposals awaiting review</strong><div style={{ marginTop: 5 }}>The queue answered successfully and is empty. This is not a claim that the service was unavailable.</div></div>}
    {!queueQuery.isLoading && !queueQuery.isError && items.length > 0 && <div style={{ display: 'grid', gridTemplateColumns: selected ? 'minmax(240px, .9fr) minmax(280px, 1.1fr)' : '1fr', gap: 12 }}><div style={{ display: 'grid', gap: 8 }}>{items.map((item) => <button type="button" key={item.id} onClick={() => { setSelectedId(item.id); setAction(null); }} style={{ ...buttonStyle, textAlign: 'left', background: selectedId === item.id ? 'var(--surface-hover)' : 'var(--raised)' }}><strong>{item.title}</strong><span style={{ display: 'block', color: 'var(--text-muted)', marginTop: 4 }}>{item.status} · {item.kind} · {item.scope}</span></button>)}</div>{selected && <div style={{ padding: 14, border: '1px solid var(--border)', borderRadius: 9 }}><div style={label}>Proposal detail</div><h3 style={{ color: 'var(--text)', margin: '6px 0' }}>{selected.title}</h3><div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6 }}>Status: <strong>{selected.status}</strong><br />Reason: {selected.reason}<br />Created by: {selected.created_by ?? 'Unmeasured'}<br />Rollback plan: {selected.rollback_plan ?? 'Not recorded'}</div><label style={{ display: 'block', marginTop: 12, color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Decision reason (required)<input aria-label="Approval decision reason" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="At least three characters" style={{ ...inputStyle, marginTop: 4 }} /></label><div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}><button type="button" style={{ ...buttonStyle, background: 'var(--ok)', color: 'var(--accent-ink)' }} disabled={decisionMutation.isPending || reason.trim().length < 3} onClick={() => decide('approve')}><ShieldCheck size={13} aria-hidden /> Approve</button><button type="button" style={buttonStyle} disabled={decisionMutation.isPending || reason.trim().length < 3} onClick={() => decide('reject')}>{decisionMutation.isPending ? 'Recording…' : 'Reject'}</button></div></div>}</div>}
    {action && <StatusMessage message={action.message} ok={action.ok} />}
  </section>;
};

export default ApprovalsWorkspace;
