/**
 * Agents & Teams — generation slots, supervisor tasks, team directory.
 *
 * The generation pool is a measured queue (`running of max_concurrent`), the
 * supervisor task list is the stored lifecycle, and the team directory reports
 * its own source status rather than assuming a team exists.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { aiCoreApi } from '../../../hooks/useApi';
import { panel, label } from '../console';
import type { GenerationJob } from '../../../components/ai/GenerationWorkbench';
import type { useAICommandCenter } from '../../../hooks/useAICommandCenter';

// ── Agents & Teams: unchanged real wiring (generation jobs + supervisor tasks) ──

const AgentsWorkspace: React.FC<{ teams: ReturnType<typeof useAICommandCenter>['sources']['teams'] }> = ({ teams }) => {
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

export default AgentsWorkspace;
