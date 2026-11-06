import React from 'react';
import { Ban, CheckCircle2, Eye, ShieldCheck } from 'lucide-react';
import type { DefensiveIntelligenceData } from './DefensiveIntelligencePanel';

export const BoundedAgentTrace: React.FC<{ data?: DefensiveIntelligenceData }> = ({ data }) => {
  const stages = ['Perception', 'World model', 'Planner', 'Executor', 'Memory'];
  const tools = data?.agent.tools ?? [];
  return (
    <div style={{ display: 'grid', gap: 'var(--space-12)' }}>
      <div style={{ display: 'flex', gap: 'var(--space-10)', alignItems: 'flex-start', padding: 'var(--space-14)', borderRadius: 10, border: '1px solid var(--border)', background: 'color-mix(in srgb, var(--surface) 90%, transparent)' }}>
        <ShieldCheck size={20} color="var(--ok)" aria-hidden />
        <div><strong style={{ color: 'var(--text-strong)' }}>Bounded defensive agent</strong><div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>{data?.agent.scope ?? 'No live scope returned'} · human approval: {data?.agent.human_approval_required ? 'required' : 'not measured'}</div></div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, minmax(100px, 1fr))', gap: 'var(--space-8)' }}>
        {stages.map((stage, index) => <div key={stage} style={{ padding: 'var(--space-12)', border: '1px solid var(--border)', borderRadius: 8, minHeight: 72 }}><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>0{index + 1}</div><strong style={{ color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}>{stage}</strong><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 'var(--space-4)' }}>{stage === 'Executor' ? 'review task only' : stage === 'Memory' ? 'audit context' : 'read-only'}</div></div>)}
      </div>
      <div style={{ display: 'grid', gap: 'var(--space-8)', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <div style={{ padding: 'var(--space-12)', border: '1px solid var(--border)', borderRadius: 8 }}><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Allowed evidence tools</div>{tools.length ? tools.join(' · ') : 'unmeasured'}</div>
        <div style={{ padding: 'var(--space-12)', border: '1px solid var(--border)', borderRadius: 8 }}><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Boundaries</div><span style={{ color: 'var(--ok)' }}><Eye size={14} aria-hidden /> observe and correlate only</span></div>
        <div style={{ padding: 'var(--space-12)', border: '1px solid var(--border)', borderRadius: 8 }}><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>External execution</div><span style={{ color: 'var(--failed)' }}><Ban size={14} aria-hidden /> {data?.agent.external_execution ?? 'refused'}</span></div>
      </div>
      <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}><CheckCircle2 size={14} color="var(--ok)" aria-hidden /> Consequential actions remain behind the existing safe-agent platform, approvals, 2FA, and audit gates.</div>
    </div>
  );
};

export default BoundedAgentTrace;
