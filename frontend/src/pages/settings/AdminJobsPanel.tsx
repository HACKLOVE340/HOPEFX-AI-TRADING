// settings/AdminJobsPanel.tsx
// Superadmin-only: start fixed, pre-written heavy jobs (training, backtests,
// reports) and watch them run. No free-form input: only enumerated options.
import React, { useCallback, useEffect, useState } from 'react';
import { Ban, Loader2, Play, TriangleAlert } from 'lucide-react';
import { adminJobsApi } from '../../hooks/useApi';
import { useStore, selectUser } from '../../store';
import { isSuperAdmin } from '../../lib/subscription';
import { extractApiError } from '../../lib/utils';
import { Card, SectionHeader, Button } from './ui';

interface Job {
  id: string; title: string; description: string;
  options: Record<string, string[]>; timeout_s: number; running_run_id: string | null;
}
interface RunState {
  run_id: string; job_id: string; status: 'running' | 'succeeded' | 'failed' | 'timeout' | 'cancelled';
  started_at: string; finished_at: string | null; exit_code: number | null; output_tail: string;
}

const POLL_MS = 2000;
const errText = (e: unknown) => {
  const status = (e as { response?: { status?: number } })?.response?.status;
  const detail = extractApiError(e, 'Request failed');
  if (status === 403) return `Not allowed (403): ${detail}. Super admin with 2FA required.`;
  if (status === 409) return `Already running (409): ${detail}`;
  if (status === 422) return `Invalid option (422): ${detail}`;
  return detail;
};

const JobRow: React.FC<{ job: Job }> = ({ job }) => {
  const [choice, setChoice] = useState<Record<string, string>>(
    () => Object.fromEntries(Object.entries(job.options).map(([k, v]) => [k, v[0] ?? ''])),
  );
  const [confirming, setConfirming] = useState(false);
  const [runId, setRunId] = useState<string | null>(job.running_run_id);
  const [run, setRun] = useState<RunState | null>(null);
  const [error, setError] = useState<string | null>(null);

  const active = runId !== null && (run === null || run.status === 'running');

  useEffect(() => {
    if (!runId) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const r = (await adminJobsApi.run(runId)).data as RunState;
        if (stopped) return;
        setRun(r);
        if (r.status === 'running') timer = setTimeout(tick, POLL_MS);
      } catch (e) {
        if (!stopped) setError(errText(e));
      }
    };
    void tick();
    return () => { stopped = true; if (timer) clearTimeout(timer); };
  }, [runId]);

  const start = useCallback(async () => {
    setConfirming(false); setError(null); setRun(null);
    try {
      const body = Object.keys(choice).length ? choice : undefined;
      const res = await adminJobsApi.start(job.id, body);
      setRunId((res.data as { run_id: string }).run_id);
    } catch (e) { setError(errText(e)); }
  }, [choice, job.id]);

  const cancel = useCallback(async () => {
    if (!runId) return;
    try { await adminJobsApi.cancel(runId); } catch (e) { setError(errText(e)); }
  }, [runId]);

  return (
    <Card>
      <h3 style={{ margin: 0, fontSize: 'var(--fs-title)', color: 'var(--text-strong)' }}>{job.title}</h3>
      <p style={{ margin: '6px 0 12px', fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
        {job.description} Timeout {Math.round(job.timeout_s / 60)} min.
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-12)', alignItems: 'end' }}>
        {Object.entries(job.options).map(([name, values]) => (
          <label key={name} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
            {name}
            <select value={choice[name] ?? ''} disabled={active}
              onChange={(e) => setChoice({ ...choice, [name]: e.target.value })}
              style={{ padding: '8px 10px', background: 'var(--surface)', color: 'var(--text-strong)',
                border: '1px solid var(--border-strong)', borderRadius: 8, fontSize: 'var(--fs-body)' }}>
              {values.map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </label>
        ))}
        {!confirming && (
          <Button aria-label={`Start ${job.title}`} disabled={active} onClick={() => setConfirming(true)}>
            <Play size="1em" aria-hidden /> Start
          </Button>
        )}
        {confirming && (
          <>
            <Button aria-label={`Confirm start ${job.title}`} variant="danger" onClick={start}>Confirm start</Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>Not now</Button>
          </>
        )}
        {active && (
          <Button aria-label="Cancel run" variant="secondary" onClick={cancel}>
            <Ban size="1em" aria-hidden /> Cancel
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" style={{ margin: '12px 0 0', color: 'var(--loss)', fontSize: 'var(--fs-body)' }}>
          <TriangleAlert size="1em" aria-hidden /> {error}
        </p>
      )}
      {run && (
        <div style={{ marginTop: 'var(--space-12)' }}>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
            {run.status === 'running' && <Loader2 size="1em" aria-hidden />}
            <span>Status: {run.status}</span>
            {run.exit_code !== null && <span>exit {run.exit_code}</span>}
          </div>
          <pre aria-label={`${job.title} output`} style={{
            marginTop: 'var(--space-6)', padding: 'var(--space-12)', maxHeight: 280, overflow: 'auto', whiteSpace: 'pre-wrap',
            background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8,
            fontFamily: 'var(--font-mono, monospace)', fontSize: 'var(--fs-label)', color: 'var(--text)',
          }}>{run.output_tail}</pre>
        </div>
      )}
    </Card>
  );
};

const AdminJobsPanel: React.FC = () => {
  const user = useStore(selectUser);
  const allowed = !!user && isSuperAdmin(user.role);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed) return;
    adminJobsApi.list().then((r) => setJobs(r.data as Job[])).catch((e) => setError(errText(e)));
  }, [allowed]);

  if (!allowed) return null;
  return (
    <div>
      <SectionHeader title="Admin Jobs"
        description="Fixed, pre-written heavy jobs. Each start and finish is audit-logged. Super admin with 2FA only." />
      {error && <p role="alert" style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)' }}>{error}</p>}
      {!jobs && !error && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)' }}>Loading jobs…</p>}
      {jobs?.map((j) => <JobRow key={j.id} job={j} />)}
    </div>
  );
};

export default AdminJobsPanel;
