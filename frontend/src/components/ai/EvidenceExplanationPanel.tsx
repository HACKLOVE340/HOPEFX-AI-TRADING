import React, { useMemo, useState } from 'react';
import { AlertTriangle, ArrowLeft, ArrowRight, Ban, CheckCircle2, Eye, HelpCircle, ShieldCheck } from 'lucide-react';
import type { DefensiveIntelligenceData } from './DefensiveIntelligencePanel';

type Step = 'observed' | 'conclusion' | 'why' | 'unknowns' | 'next';

const STEPS: readonly Step[] = ['observed', 'conclusion', 'why', 'unknowns', 'next'];
const LABELS: Record<Step, string> = { observed: 'Observed', conclusion: 'Conclusion', why: 'Why this follows', unknowns: 'Unknowns', next: 'Next safe step' };
const card: React.CSSProperties = { background: 'color-mix(in srgb, var(--surface) 88%, transparent)', border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };

// `null` is not a zero: a count the registry did not answer renders as an em dash.
const count = (n: number | null | undefined) => (n == null ? '—' : String(n));

function stateTone(status: DefensiveIntelligenceData['status']): string {
  return status === 'measured' ? 'var(--ok)' : status === 'degraded' ? 'var(--degraded)' : 'var(--failed)';
}

function evidenceFor(data: DefensiveIntelligenceData, step: Step): { title: string; body: React.ReactNode; icon: React.ElementType } {
  const tone = stateTone(data.status);
  if (step === 'observed') return { title: 'What arrived', icon: Eye, body: <><p style={{ margin: 0, color: 'var(--text-strong)', lineHeight: 1.55 }}>The AI Core received <strong>{data.evidence.source}</strong> evidence with <strong>{data.evidence.status}</strong> status and freshness <strong>{data.evidence.freshness}</strong>.</p><p style={{ margin: '8px 0 0', color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Digest: <code>{data.evidence.digest ?? 'not measured'}</code> · confidence: {data.evidence.confidence}</p></> };
  if (step === 'conclusion') return { title: 'What can be said', icon: data.status === 'measured' ? CheckCircle2 : AlertTriangle, body: <p style={{ margin: 0, color: tone, lineHeight: 1.6, fontWeight: 750 }}>{data.status === 'measured' ? 'The defensive intelligence path is measured enough to report its current detector and capability state.' : data.status === 'degraded' ? 'The path is usable, but one or more supporting measurements are degraded. Conclusions must stay bounded by those gaps.' : 'There is not enough evidence to make a reliable claim. Unknown is being preserved as unknown, not converted to zero or healthy.'}</p> };
  if (step === 'why') return { title: 'Supporting evidence', icon: ShieldCheck, body: <div style={{ display: 'grid', gap: 7, color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}><div><strong style={{ color: 'var(--text-strong)' }}>{data.detectors.length}</strong> detector rows were returned; {data.detectors.filter((item) => item.status === 'healthy' || item.status === 'measured').length} are measured healthy.</div><div><strong style={{ color: 'var(--text-strong)' }}>{count(data.capabilities.verified)}</strong> of {count(data.capabilities.checked)} capability checks are verified; {data.capabilities.readiness_unknown_reachability == null ? 'reachability is not measured' : `${data.capabilities.readiness_unknown_reachability} reachability values remain unknown`}.</div><div>Proof classes: automated {data.proof.automated.length}, static {data.proof.static.length}, runtime {data.proof.runtime.length}.</div></div> };
  if (step === 'unknowns') return { title: 'What is not known', icon: HelpCircle, body: data.unmeasured.length ? <ul style={{ margin: 0, paddingLeft: 18, color: 'var(--degraded)', lineHeight: 1.55 }}>{data.unmeasured.slice(0, 6).map((item) => <li key={`${item.metric}-${item.reason}`}><strong>{item.metric}:</strong> {item.reason}</li>)}</ul> : <p style={{ margin: 0, color: 'var(--ok)' }}>No unmeasured values were returned in this response.</p> };
  return { title: 'What happens next', icon: Ban, body: <><p style={{ margin: 0, color: 'var(--text-strong)', lineHeight: 1.55 }}>The safe next step is to review the evidence and its provenance in Governance. The AI does not execute against external targets.</p><p style={{ margin: '8px 0 0', color: 'var(--failed)', fontSize: 'var(--fs-label)' }}>Boundary: {data.agent.external_execution || data.decisions.refusal_boundary || 'external execution refused'}. Human approval: {data.agent.human_approval_required ? 'required' : 'not measured'}.</p></> };
}

export const EvidenceExplanationPanel: React.FC<{ data?: DefensiveIntelligenceData; onOpenGovernance?: () => void }> = ({ data, onOpenGovernance }) => {
  const [stepIndex, setStepIndex] = useState(0);
  const step = STEPS[stepIndex] ?? 'observed';
  const explanation = useMemo(() => data ? evidenceFor(data, step) : null, [data, step]);
  if (!data || !explanation) return <div style={card}><div style={label}>Evidence explanation</div><p style={{ margin: '8px 0 0', color: 'var(--text-faint)' }}>No defensive evidence is available, so no explanation is generated.</p></div>;
  const Icon = explanation.icon;
  return <section aria-label="Evidence explanation ledger" style={{ display: 'grid', gap: 10 }}>
    <div style={{ ...card, borderColor: stateTone(data.status) }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}><div><div style={label}>Evidence explanation · not hidden chain-of-thought</div><h3 style={{ margin: '5px 0 0', color: 'var(--text-strong)' }}>{explanation.title}</h3></div><span style={{ color: stateTone(data.status), fontWeight: 850 }}>{data.status}</span></div>
      <div style={{ height: 5, background: 'var(--border)', borderRadius: 99, margin: '12px 0' }}><div style={{ height: '100%', width: `${((stepIndex + 1) / STEPS.length) * 100}%`, background: stateTone(data.status), borderRadius: 99 }} /></div>
      <div style={{ display: 'flex', gap: 9, alignItems: 'flex-start' }}><Icon size={19} color={stateTone(data.status)} aria-hidden /><div style={{ flex: 1 }}>{explanation.body}</div></div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 7, marginTop: 14 }}>{STEPS.map((name, index) => <button key={name} type="button" aria-label={`Go to ${LABELS[name]}`} aria-current={index === stepIndex ? 'step' : undefined} onClick={() => setStepIndex(index)} style={{ minHeight: 36, borderRadius: 7, border: `1px solid ${index === stepIndex ? stateTone(data.status) : 'var(--border)'}`, background: index === stepIndex ? 'var(--accent-soft)' : 'var(--raised)', color: 'var(--text-strong)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>{index + 1}. {LABELS[name]}</button>)}</div>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginTop: 11 }}><button type="button" disabled={stepIndex === 0} onClick={() => setStepIndex((current) => Math.max(0, current - 1))} style={{ minHeight: 40, borderRadius: 7, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}><ArrowLeft size={14} aria-hidden /> Previous</button><button type="button" disabled={stepIndex === STEPS.length - 1} onClick={() => setStepIndex((current) => Math.min(STEPS.length - 1, current + 1))} style={{ minHeight: 40, borderRadius: 7, border: '1px solid var(--accent)', background: 'var(--accent-soft)', color: 'var(--link)', fontWeight: 800 }}>Next <ArrowRight size={14} aria-hidden /></button></div>
      {step === 'next' && <button type="button" onClick={onOpenGovernance} style={{ minHeight: 42, borderRadius: 8, border: '1px solid var(--accent)', background: 'var(--accent-soft)', color: 'var(--link)', fontWeight: 800 }}>Open Governance review</button>}
    </div>
  </section>;
};

export default EvidenceExplanationPanel;
