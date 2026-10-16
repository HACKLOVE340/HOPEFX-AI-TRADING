/**
 * Jobs — the governed job console (blueprint slice 1).
 *
 * This is the AI hub's execution surface, and it is deliberately the smallest
 * one that can work. The catalog is whatever the RUNNER says it will accept
 * (`/ai-core/jobs/catalog`, served by the bounded gateway — a separate service
 * with signed manifests, a nonce, an expiry and a fixed handler catalog). A
 * submission carries a job type, a profile, an approval reference and the
 * signed-in operator's id — never a command string — and the console polls the
 * job the runner created.
 *
 * There is no free-text field here that could become a shell, and no
 * client-side list of job types that could drift from the server's: if the
 * catalog does not answer, the console offers nothing and prints the runner's
 * refusal verbatim. A console that invented job types when the gateway is down
 * would be worse than no console at all.
 *
 * The one client-side list on this page is the jobs THIS browser submitted in
 * this session — labeled as such, because there is no list endpoint and
 * pretending otherwise would be a fabrication.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Ban, Play, RefreshCw, ShieldQuestion } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { useStore } from '../../../store';
import { EmptyState } from '../../../components/EmptyState';
import { MiniSelect, StatusBadge, apiErrorDetail, label, panel } from '../console';
import type { Tone } from '../console';

type CatalogEntry = { id?: string; name?: string; description?: string; profiles?: string[]; handler?: string };
type JobCatalog = {
  job_types?: Array<CatalogEntry | string>;
  profiles?: Record<string, unknown> | string[];
  approval_required?: boolean;
  boundary?: string;
  note?: string;
  live_mode?: boolean;
  version?: string;
  kit?: string;
};
type RunnerJob = {
  job_id?: string; id?: string; state?: string; status?: string; job_type?: string; profile?: string;
  created_at?: string; finished_at?: string | null; error?: string | null; result?: unknown; steps?: unknown[];
};

const stateTone = (state: string): Tone => {
  const s = state.toLowerCase();
  if (s.includes('succeed') || s === 'done' || s === 'completed') return 'green';
  if (s.includes('fail') || s.includes('timeout')) return 'red';
  if (s.includes('cancel')) return 'muted';
  if (s.includes('run') || s.includes('queue') || s.includes('wait') || s.includes('start') || s.includes('pending')) return 'blue';
  return 'amber';
};

/** The refusal the RUNNER gave, printed as the server wrote it. */
function runnerUnavailable(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return null;
}

const JobsWorkspace: React.FC = () => {
  const queryClient = useQueryClient();
  const operatorId = useStore((s) => s.user?.id) ?? '';
  const [jobType, setJobType] = useState('');
  const [profile, setProfile] = useState('smoke');
  const [approvalRef, setApprovalRef] = useState('');
  const [outcome, setOutcome] = useState<{ kind: 'ok' | 'refused'; text: string } | null>(null);
  /** Jobs submitted from THIS browser in THIS session — no server list exists. */
  const [sessionJobs, setSessionJobs] = useState<string[]>([]);

  const catalog = useQuery<JobCatalog>({
    queryKey: ['ai-core', 'jobs-catalog'],
    queryFn: async () => (await aiCoreApi.jobCatalog()).data,
    retry: 1,
    staleTime: 60_000,
  });

  const entries: CatalogEntry[] = (() => {
    const raw = catalog.data?.job_types;
    if (!Array.isArray(raw)) return [];
    return raw.map((entry) => (typeof entry === 'string' ? { id: entry } : entry));
  })();
  const typeOptions = entries.map((entry) => entry.id ?? entry.name ?? '').filter((name) => name !== '');
  const profileOptions = (() => {
    const raw = catalog.data?.profiles;
    if (!raw) return ['smoke', 'standard', 'extended'];
    return Array.isArray(raw) ? raw : Object.keys(raw);
  })();
  const selectedType = jobType || typeOptions[0] || '';
  const selectedEntry = entries.find((entry) => (entry.id ?? entry.name) === selectedType);

  const submit = useMutation({
    mutationFn: async () => (await aiCoreApi.submitJob({
      job_type: selectedType as 'report',
      approval_ref: approvalRef,
      requested_by: operatorId,
      profile: profile as 'smoke',
    })).data,
    onSuccess: (data: unknown) => {
      const record = data as RunnerJob;
      const id = record.job_id ?? record.id;
      if (id) setSessionJobs((current) => [id, ...current.filter((entry) => entry !== id)].slice(0, 20));
      setOutcome({ kind: 'ok', text: `Accepted${id ? ` as ${id}` : ''} (${record.state ?? 'queued'}). It is polled below until it settles.` });
      setApprovalRef('');
    },
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  const cancel = useMutation({
    mutationFn: async (jobId: string) => (await aiCoreApi.cancelJob(jobId)).data,
    onSuccess: () => setOutcome({ kind: 'ok', text: 'Cancellation accepted by the runner.' }),
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Governed execution</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>Job console — catalog-defined, approval-referenced</h2>
        </div>
        <StatusBadge status={catalog.isError ? 'red' : catalog.data ? 'green' : 'blue'}>
          RUNNER CATALOG: {catalog.isError ? 'UNAVAILABLE' : catalog.data ? 'MEASURED' : 'LOADING'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 760, marginBottom: 0 }}>
        Job types come from the runner's own fixed catalog — this console cannot invent one. A submission carries an approval
        reference, never a command: the gateway verifies the signed manifest, the nonce and the expiry, then dispatches to a
        versioned handler ({catalog.data?.kit ?? 'kit:unstated'}). Anything outside that catalog is refused, and the refusal is
        printed verbatim.
        {catalog.data?.boundary ? ` Boundary: ${catalog.data.boundary}` : ''}
      </p>
      {runnerUnavailable(catalog.error) && <p role="alert" style={{ marginTop: 10, marginBottom: 0, color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>
        Runner says: “{runnerUnavailable(catalog.error)}” — the bounded gateway is a separate service; until it is reachable this
        console offers no job type rather than a plausible-looking one.
      </p>}
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={label}>Submit</div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 10 }}>
        <MiniSelect label="Job type" value={selectedType || 'no catalog entry'} options={typeOptions.length ? typeOptions : [selectedType || 'no catalog entry']} onChange={setJobType} disabled={!typeOptions.length} />
        <MiniSelect label="Profile" value={profile} options={profileOptions.length ? profileOptions : [profile]} onChange={setProfile} disabled={!profileOptions.length} />
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 220 }}>
          <span style={label}>Approval reference</span>
          <input
            aria-label="Approval reference"
            value={approvalRef}
            onChange={(event) => setApprovalRef(event.target.value)}
            placeholder="e.g. APPR-2026-118"
            style={{ padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
          />
        </span>
        <button
          type="button"
          disabled={!selectedType || !approvalRef.trim() || !operatorId || submit.isPending}
          onClick={() => submit.mutate()}
          style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '9px 14px', borderRadius: 7, border: 0, backgroundColor: selectedType && approvalRef.trim() && operatorId ? 'var(--link)' : 'var(--surface-hover)', color: selectedType && approvalRef.trim() && operatorId ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 900, cursor: selectedType && approvalRef.trim() && operatorId ? 'pointer' : 'not-allowed' }}
        >
          <Play size={13} /> Submit job
        </button>
        <button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: ['ai-core', 'jobs-catalog'] })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>
          <RefreshCw size={13} /> Refresh catalog
        </button>
      </div>
      {selectedEntry?.description && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>{selectedEntry.description}{selectedEntry.handler ? ` · handler ${selectedEntry.handler}` : ''}</p>}
      {!operatorId && <p style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)', marginBottom: 0 }}>No signed-in operator id is available, and the runner requires <code>requested_by</code> to be the operator who asked. Submission stays disabled rather than borrowing someone else's identity.</p>}
      {outcome && <p role={outcome.kind === 'refused' ? 'alert' : 'status'} style={{ marginTop: 12, marginBottom: 0, color: outcome.kind === 'refused' ? 'var(--failed)' : 'var(--ok)', fontSize: 'var(--fs-label)' }}>
        {outcome.kind === 'refused' ? 'Refused — printed verbatim: ' : ''}{outcome.text}
      </p>}
      <p style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 12, marginBottom: 0 }}>
        <ShieldQuestion size={12} /> No shell, no model-written code: the runner accepts a fixed job type and its declared
        profile. Executing an approved order remains additionally gated by the safety kernel, the live-trading gate and
        reconciliation — this console cannot bypass any of them.
      </p>
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={label}>Submitted from this browser (this session)</div>
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{sessionJobs.length} tracked · no server-side list endpoint exists, so this list is local</span>
      </div>
      {sessionJobs.length
        ? <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
          {sessionJobs.map((jobId) => <JobRow key={jobId} jobId={jobId} onCancel={(id) => cancel.mutate(id)} cancelling={cancel.isPending} />)}
        </div>
        : <EmptyState icon="·" title="No jobs submitted from this browser" description="Submit one above once an approval reference exists. Jobs started elsewhere are polled by their own surface." links={[]} />}
    </section>
  </div>;
};

/** One job's live state, straight from the runner. */
const JobRow: React.FC<{ jobId: string; onCancel: (id: string) => void; cancelling: boolean }> = ({ jobId, onCancel, cancelling }) => {
  const query = useQuery<RunnerJob>({
    queryKey: ['ai-core', 'job', jobId],
    queryFn: async () => (await aiCoreApi.getJob(jobId)).data,
    refetchInterval: (q) => {
      const state = String((q.state.data as RunnerJob | undefined)?.state ?? (q.state.data as RunnerJob | undefined)?.status ?? '').toLowerCase();
      return state.includes('succeed') || state.includes('fail') || state.includes('cancel') || state === 'done' ? false : 4_000;
    },
    retry: 1,
  });
  const job = query.data;
  const state = String(job?.state ?? job?.status ?? (query.isError ? 'unreachable' : 'loading'));
  const steps = Array.isArray(job?.steps) ? job?.steps?.length ?? 0 : 0;
  const cancellable = state.toLowerCase().includes('run') || state.toLowerCase().includes('queue') || state.toLowerCase().includes('wait') || state.toLowerCase().includes('pending');
  return <div style={{ padding: 11, border: '1px solid var(--border)', borderRadius: 8 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
      <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{jobId}</strong>
      <StatusBadge status={stateTone(state)}>{state.replace(/_/g, ' ').toUpperCase()}</StatusBadge>
    </div>
    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
      <span>type {job?.job_type ?? 'unrecorded'}</span>
      <span>profile {job?.profile ?? 'default'}</span>
      {steps > 0 && <span>{steps} steps reported</span>}
      {job?.created_at && <span>created {job.created_at.slice(0, 19).replace('T', ' ')}</span>}
      {job?.finished_at && <span>finished {job.finished_at.slice(0, 19).replace('T', ' ')}</span>}
    </div>
    {query.isError && <div style={{ marginTop: 6, color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>{apiErrorDetail(query.error)}</div>}
    {job?.error && <div style={{ marginTop: 6, color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>error: {job.error}</div>}
    {job?.result != null && <pre style={{ marginTop: 6, marginBottom: 0, padding: 8, overflowX: 'auto', backgroundColor: 'var(--surface)', borderRadius: 6, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{JSON.stringify(job.result, null, 2).slice(0, 1200)}</pre>}
    {cancellable && <button type="button" onClick={() => onCancel(jobId)} disabled={cancelling} style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
      <Ban size={12} /> Cancel job
    </button>}
    {job?.result == null && !cancellable && !query.isError && <div style={{ marginTop: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>No result artifact returned yet.</div>}
  </div>;
};

export default JobsWorkspace;
