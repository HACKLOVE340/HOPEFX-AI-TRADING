/**
 * Agents & Teams — generation slots, supervisor tasks, team directory.
 *
 * The generation pool is a measured queue (`running of max_concurrent`), the
 * supervisor task list is the stored lifecycle, and the team directory reports
 * its own source status rather than assuming a team exists.
 *
 * Both lists drill down: a generation job opens its measured state (elapsed,
 * progress notes, and whatever the model reported about itself) and a supervisor
 * task opens its last execution's counts. Selecting a row is local state, so the
 * page stays one request per list and no detail is invented for rows that were
 * never fetched.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { aiCoreApi } from '../../../hooks/useApi';
import { DetailPanel, DetailRow, panel, label, useSelection } from '../console';
import type { GenerationJob } from '../../../components/ai/GenerationWorkbench';
import type { useAICommandCenter } from '../../../hooks/useAICommandCenter';

// ── Agents & Teams: unchanged real wiring (generation jobs + supervisor tasks) ──

interface SupervisorTask {
  id: string;
  prompt: string;
  status: string;
  last_execution?: { graph?: { succeeded?: number; failed?: number; timed_out?: number } };
}

const AgentsWorkspace: React.FC<{ teams: ReturnType<typeof useAICommandCenter>['sources']['teams'] }> = ({ teams }) => {
  const job = useSelection<GenerationJob>();
  const task = useSelection<SupervisorTask>();
  const tasks = useQuery<{ items: SupervisorTask[] }>({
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
  const activeJobs = snapshot?.jobs.filter(j => j.state === 'running' || j.state === 'queued') ?? [];
  return <section style={{ ...panel, padding: 16 }}>
    <div style={label}>Agent control plane</div>
    <h2 style={{ color: 'var(--text)', margin: '5px 0 12px' }}>Operator work</h2>
    <p role="status" style={{ color: 'var(--text-dim)' }}>
      {jobs.isError ? 'Generation status unavailable. Capacity and activity cannot be verified.'
        : !snapshot ? 'Loading operator job status…'
        : `Generations: ${snapshot.running} running of ${snapshot.max_concurrent} configured slots · ${snapshot.queued} waiting of ${snapshot.max_queued} queue slots`}
    </p>
    {activeJobs.length ? <div style={{ display: 'grid', gap: 8 }}>
      {activeJobs.map(active => <div key={active.id} style={{ display: 'grid', gap: 4 }}>
        <DetailRow onClick={() => job.select(job.selected?.id === active.id ? null : active)} open={job.selected?.id === active.id}>
          <strong style={{ color: 'var(--text)' }}>{active.state === 'queued' ? 'Waiting' : 'Running'}</strong>
          <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{active.prompt}</span>
        </DetailRow>
        {job.selected?.id === active.id && <DetailPanel
          title={`Generation ${active.id}`}
          onClose={() => job.select(null)}
          facts={[
            ['State', active.state],
            ['Elapsed', `${Math.round(active.elapsed_s)}s`],
            ['Progress notes', String(active.progress?.length ?? 0)],
            ['Provider', active.result?.provider ?? 'not reported yet'],
            ['Model', active.result?.model ?? 'not reported yet'],
            ['Cost', typeof active.result?.cost_usd === 'number' ? `$${active.result.cost_usd.toFixed(4)}` : 'not reported yet'],
          ]}>
          <div>{active.prompt}</div>
          {active.error ? <p role="alert" style={{ color: 'var(--degraded)', margin: '6px 0 0' }}>{active.error}</p> : null}
          {active.progress?.length ? <ol style={{ margin: '6px 0 0', paddingLeft: 18 }}>
            {active.progress.slice(-5).map((note, index) => <li key={index}>{note}</li>)}
          </ol> : null}
        </DetailPanel>}
      </div>)}
    </div> : snapshot && <p style={{ color: 'var(--text-muted)' }}>No active generation jobs for this operator.</p>}
    <h3 style={{ color: 'var(--text)', margin: '18px 0 8px' }}>Stored supervisor task status</h3>
    {tasks.isError ? <p role="alert" style={{ color: 'var(--degraded)' }}>Supervisor task status unavailable.</p>
      : !tasks.data ? <p style={{ color: 'var(--text-muted)' }}>Loading supervisor tasks…</p>
      : tasks.data.items.length ? <div style={{ display: 'grid', gap: 8 }}>
        {tasks.data.items.slice(0, 10).map(row => <div key={row.id} style={{ display: 'grid', gap: 4 }}>
          <DetailRow onClick={() => task.select(task.selected?.id === row.id ? null : row)} open={task.selected?.id === row.id}>
            <strong style={{ color: 'var(--text)' }}>{row.status.replace(/_/g, ' ')}</strong>
            <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{row.prompt}</span>
            {row.last_execution?.graph && <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: 5 }}>
              {row.last_execution.graph.succeeded ?? 'unmeasured'} succeeded · {row.last_execution.graph.failed ?? 'unmeasured'} failed · {row.last_execution.graph.timed_out ?? 'unmeasured'} timed out
            </small>}
          </DetailRow>
          {task.selected?.id === row.id && <DetailPanel
            title={`Supervisor task ${row.id}`}
            onClose={() => task.select(null)}
            facts={[
              ['Status', row.status.replace(/_/g, ' ')],
              ['Succeeded', String(row.last_execution?.graph?.succeeded ?? 'unmeasured')],
              ['Failed', String(row.last_execution?.graph?.failed ?? 'unmeasured')],
              ['Timed out', String(row.last_execution?.graph?.timed_out ?? 'unmeasured')],
            ]}>
            <div>{row.prompt}</div>
            <p style={{ margin: '6px 0 0' }}>
              Counts are the last stored execution for this task. A task with no execution record has never run, which is
              different from having run and succeeded zero times.
            </p>
          </DetailPanel>}
        </div>)}
      </div> : <p style={{ color: 'var(--text-muted)' }}>No supervisor tasks for this operator.</p>}
    <p style={{ color: 'var(--text-muted)' }}>Team directory: {teams.status}. Supervisor tasks run only after approval; generation slots and read-only task slots are separate pools.</p>
    <Link to="/ai-core" style={{ color: 'var(--text)' }}>Open AI Core workbench</Link>
  </section>;
};

export default AgentsWorkspace;
