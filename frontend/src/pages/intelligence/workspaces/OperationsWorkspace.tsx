/**
 * Operations — the supervisor task lifecycle as stored by the safe platform.
 *
 * No reenactment: the timeline prints stored statuses and their execution
 * arithmetic, or says the source is unavailable.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Check, ExternalLink, Timer, X } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { StatusBadge, panel, label } from '../console';
import type { Tone } from '../console';

const OperationsWorkspace: React.FC = () => {
  const tasks = useQuery<{ items: Array<{ id: string; prompt: string; status: string; updated_at?: string; created_at?: string; last_execution?: { graph?: { succeeded?: number; failed?: number; timed_out?: number } } }> }>({
    queryKey: ['ai-core', 'supervisor-tasks'],
    queryFn: async () => (await aiCoreApi.supervisorTasks()).data,
    refetchInterval: 10_000,
  });
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>Operations</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Operations timeline — real lifecycle events</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6 }}>Supervisor task lifecycle as stored by the safe platform. Assessments, repairs, and broker events live on their own surfaces; nothing here is a reenactment.</p>
    {tasks.isError ? <p role="alert" style={{ color: 'var(--degraded)' }}>Supervisor task source unavailable — the timeline prints no invented events.</p>
      : !tasks.data ? <PanelSkeleton rows={4} />
      : tasks.data.items.length ? <div style={{ ...panel, marginTop: 14, padding: 12 }}>
        {tasks.data.items.slice(0, 8).map((task) => {
          const graph = task.last_execution?.graph;
          const statusTone: Tone = task.status === 'succeeded' || task.status === 'completed' ? 'green' : task.status === 'failed' || task.status === 'timed_out' ? 'red' : task.status === 'running' || task.status === 'executing' ? 'blue' : 'amber';
          return <div key={task.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '9px 0', borderBottom: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
            <span><strong style={{ color: 'var(--text)' }}>{task.prompt.slice(0, 60) || task.id.slice(0, 8)}</strong>{graph
              // Icons, not glyphs: a tick character cannot inherit currentColor,
              // so it ignores hover, disabled and the theme, and a screen reader
              // reads it aloud. The three outcomes are named for the same reason.
              ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: 9, marginLeft: 8 }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: 'var(--ok)' }}><Check size={12} aria-hidden /> {graph.succeeded ?? 0}<span style={{ color: 'var(--text-muted)' }}>succeeded</span></span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: 'var(--failed)' }}><X size={12} aria-hidden /> {graph.failed ?? 0}<span style={{ color: 'var(--text-muted)' }}>failed</span></span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: 'var(--degraded)' }}><Timer size={12} aria-hidden /> {graph.timed_out ?? 0}<span style={{ color: 'var(--text-muted)' }}>timed out</span></span>
              </span>
              : <span style={{ color: 'var(--text-muted)' }}> · no execution recorded</span>}</span>
            <StatusBadge status={statusTone}>{task.status.replace(/_/g, ' ').toUpperCase()}</StatusBadge>
          </div>;
        })}
      </div>
      : <EmptyState icon="·" title="No lifecycle events stored" description="No supervisor tasks have run. Create one on AI Operations — the timeline fills with real events." links={[]} />}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      <Link to="/observability" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Observability<ExternalLink size={12} /></Link>
      <Link to="/auto-heal" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Auto-heal<ExternalLink size={12} /></Link>
      <Link to="/audit" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Audit trail<ExternalLink size={12} /></Link>
    </div>
  </section>;
};

export default OperationsWorkspace;
