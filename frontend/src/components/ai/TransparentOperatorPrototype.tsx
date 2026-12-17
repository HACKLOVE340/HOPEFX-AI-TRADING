import { Link } from 'react-router-dom';
import React, { useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, Bot, Check, CircleAlert, Eye, Hand, Pause, Play, RotateCcw, ShieldCheck, UserRound, X } from 'lucide-react';

type EvidenceState = 'measured' | 'degraded' | 'refused' | 'unmeasured' | 'unavailable';
type Form = 'robot' | 'human' | 'neutral';
type Decision = 'undecided' | 'approved' | 'revise' | 'rejected';

const STATES: Record<EvidenceState, { label: string; tone: string; conclusion: string; observed: string; why: string[]; missing: string; refusal: string; next: string }> = {
  measured: { label: 'Measured', tone: 'var(--ok)', conclusion: 'The primary model is reachable and the evidence path is intact.', observed: 'Provider reachability, call record, and capability readiness are present.', why: ['The primary leg answered the request.', 'The evidence digest matches the observed response.', 'No policy refusal was raised.'], missing: 'Nothing required for this explanation is currently unmeasured.', refusal: 'No refusal applies to this read-only explanation.', next: 'Compare with the previous measured snapshot.' },
  degraded: { label: 'Degraded', tone: 'var(--degraded)', conclusion: 'The AI can explain the current state, but one or more supporting measurements are weakened.', observed: 'A dependency is reachable, but freshness, fallback, or readiness evidence is incomplete.', why: ['The primary surface is available.', 'A supporting measurement is stale or missing.', 'The conclusion is bounded by that gap.'], missing: 'Calibration or live drift is not available for this fixture.', refusal: 'No external action is available from this state.', next: 'Open the missing-measurement explanation and create a review task.' },
  refused: { label: 'Refused', tone: 'var(--failed)', conclusion: 'The request was declined because it crosses a safety or permission boundary.', observed: 'The policy gate returned a refusal with a reason.', why: ['The requested action is outside the read-only scope.', 'The refusal is recorded as a decision, not an error.', 'The AI will not retry around the boundary.'], missing: 'The refusal does not imply that the underlying measurement is zero.', refusal: 'External execution, target control, and credential access are refused.', next: 'Review the policy reason or return to a safe explanation.' },
  unmeasured: { label: 'Unmeasured', tone: 'var(--degraded)', conclusion: 'There is not enough evidence to make a reliable claim yet.', observed: 'The requested metric has no current measurement or source owner.', why: ['No valid reading arrived.', 'Absence is not the same as zero.', 'The AI is holding the conclusion open.'], missing: 'The sequence calibration reading is unmeasured because no owning telemetry source returned it.', refusal: 'No action is proposed while the evidence is unmeasured.', next: 'Refresh the source or ask a human reviewer to inspect the gap.' },
  unavailable: { label: 'Unavailable', tone: 'var(--failed)', conclusion: 'The panel or source is unavailable, so the AI will not pretend to follow it.', observed: 'The requested generated layer could not be reached in this fixture.', why: ['The target surface has no measured position.', 'A failed request cannot imply a healthy value.', 'The explanation remains available in text.'], missing: 'Target coordinates and source details are unavailable.', refusal: 'Movement is refused because the target position is not measured.', next: 'Retry the source or return to the Overview tab.' },
};

const STEPS = ['Observed', 'Conclusion', 'Why', 'Missing', 'Next safe step'];
const TARGETS = ['Defensive intelligence', 'Model chain', 'Calls', 'Governance'];

export const TransparentOperatorPrototype: React.FC = () => {
  const [state, setState] = useState<EvidenceState>('measured');
  const [form, setForm] = useState<Form>('robot');
  const [step, setStep] = useState(0);
  const [target, setTarget] = useState(0);
  const [follow, setFollow] = useState(true);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [playing, setPlaying] = useState(true);
  const [decision, setDecision] = useState<Decision>('undecided');
  const [note, setNote] = useState('');
  const current = STATES[state];
  const stepText = useMemo(() => [current.observed, current.conclusion, current.why.join(' '), current.missing, current.next][step], [current, step]);
  const stepLabel = STEPS[step] ?? 'Evidence';
  const formLabel = form === 'robot' ? 'Robot operator' : form === 'human' ? 'Human guide' : 'Neutral text';

  const moveStep = (delta: number) => {
    setStep((value) => Math.max(0, Math.min(STEPS.length - 1, value + delta)));
    setPlaying(true);
  };

  return <section aria-label="Transparent operator prototype" data-prototype="transparent-operator" style={{ display: 'grid', gap: 'var(--space-14)' }}>
    <div style={{ border: '1px solid var(--accent)', background: 'color-mix(in srgb, var(--accent-soft) 65%, transparent)', borderRadius: 10, padding: 'var(--space-14)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 'var(--space-12)', flexWrap: 'wrap', alignItems: 'center' }}>
        <div><strong style={{ color: 'var(--text-strong)' }}>Prototype · transparent operator</strong><div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>Local fixture only. No backend action, mutation, speech provider, or external tool is connected.</div></div>
        <Link to="/ai-core" style={{ color: 'var(--accent)', fontWeight: 800 }}>Exit prototype</Link>
      </div>
    </div>

    <div className="transparent-operator-grid" style={{ display: 'grid', gridTemplateColumns: 'minmax(240px, .8fr) minmax(320px, 1.2fr)', gap: 'var(--space-14)', alignItems: 'start' }}>
      <div style={{ display: 'grid', gap: 'var(--space-12)' }}>
        <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-16)', background: 'var(--raised)', minHeight: 270 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--space-8)' }}><span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', textTransform: 'uppercase', letterSpacing: '.08em' }}>Presence · {formLabel}</span><span aria-label={`${current.label} state`} style={{ color: current.tone, fontWeight: 850 }}>{current.label}</span></div>
          <div style={{ display: 'grid', placeItems: 'center', minHeight: 185, position: 'relative' }}>
            <div aria-hidden style={{ width: 132, height: 132, borderRadius: form === 'robot' ? 18 : '50%', border: `2px solid ${current.tone}`, boxShadow: `0 0 0 ${follow ? 9 : 3}px color-mix(in srgb, ${current.tone} 16%, transparent)`, display: 'grid', placeItems: 'center', transition: reducedMotion ? 'none' : 'transform 240ms ease, box-shadow 240ms ease', transform: follow ? `translateX(${target * 8}px)` : 'none', color: current.tone }}>{form === 'robot' ? <Bot size={56} /> : form === 'human' ? <UserRound size={56} /> : <Eye size={56} />}</div>
            <div role="status" aria-live="polite" style={{ position: 'absolute', bottom: 0, width: '100%', textAlign: 'center', color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{playing ? `Explaining ${stepLabel.toLowerCase()}…` : 'Paused — explanation is still available in text.'}</div>
          </div>
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', textAlign: 'center' }}>Derived from selected fixture state; expression is not a claim of emotion.</div>
        </div>
        <div style={{ display: 'grid', gap: 'var(--space-8)', gridTemplateColumns: 'repeat(3, 1fr)' }}>
          {(['robot', 'human', 'neutral'] as Form[]).map((value) => <button key={value} type="button" aria-pressed={form === value} onClick={() => setForm(value)} style={{ minHeight: 44, borderRadius: 8, border: `1px solid ${form === value ? 'var(--accent)' : 'var(--border)'}`, background: form === value ? 'var(--accent-soft)' : 'var(--raised)', color: 'var(--text-strong)', fontWeight: 800 }}>{value === 'robot' ? <Bot size={15} aria-hidden /> : value === 'human' ? <UserRound size={15} aria-hidden /> : <Eye size={15} aria-hidden />} {value}</button>)}
        </div>
      </div>

      <div style={{ display: 'grid', gap: 'var(--space-12)' }}>
        <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-16)', background: 'var(--surface)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--space-10)', flexWrap: 'wrap' }}><div><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', textTransform: 'uppercase', letterSpacing: '.08em' }}>Evidence explanation</div><h3 style={{ margin: '4px 0 0', color: 'var(--text-strong)' }}>{STEPS[step]}</h3></div><span style={{ color: current.tone, fontWeight: 850 }}>{step + 1} / {STEPS.length}</span></div>
          <div style={{ height: 5, background: 'var(--border)', borderRadius: 99, margin: '12px 0 14px' }}><div style={{ width: `${((step + 1) / STEPS.length) * 100}%`, height: '100%', background: current.tone, borderRadius: 99, transition: reducedMotion ? 'none' : 'width 220ms ease' }} /></div>
          <p style={{ color: 'var(--text-dim)', lineHeight: 1.65, minHeight: 72, margin: 0 }}>{stepText}</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)', marginTop: 'var(--space-16)' }}><button type="button" onClick={() => moveStep(-1)} disabled={step === 0} aria-label="Previous evidence step" style={{ minHeight: 44, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}><ArrowLeft size={15} aria-hidden /> Previous</button><button type="button" onClick={() => moveStep(1)} disabled={step === STEPS.length - 1} aria-label="Next evidence step" style={{ minHeight: 44, borderRadius: 8, border: '1px solid var(--accent)', background: 'var(--accent-soft)', color: 'var(--text-strong)', fontWeight: 800 }}>Next <ArrowRight size={15} aria-hidden /></button><button type="button" onClick={() => setPlaying((value) => !value)} aria-label={playing ? 'Pause explanation' : 'Resume explanation'} style={{ minHeight: 44, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}>{playing ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />} {playing ? 'Pause' : 'Resume'}</button></div>
        </div>
        <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-14)', background: 'var(--raised)' }}><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', textTransform: 'uppercase', letterSpacing: '.08em', marginBottom: 'var(--space-8)' }}>Generated layer being explained</div><div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>{TARGETS.map((name, index) => <button key={name} type="button" aria-pressed={target === index} onClick={() => setTarget(index)} style={{ minHeight: 40, borderRadius: 8, border: `1px solid ${target === index ? 'var(--accent)' : 'var(--border)'}`, background: target === index ? 'var(--accent-soft)' : 'transparent', color: 'var(--text-strong)' }}><Eye size={14} aria-hidden /> {name}</button>)}</div><p style={{ margin: '10px 0 0', color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{follow ? `Presence follows the measured focus target: ${TARGETS[target]}.` : 'Follow is off; explanation remains available without movement.'}</p></div>
      </div>
    </div>

    <div style={{ display: 'grid', gap: 'var(--space-12)', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
      <fieldset style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-14)' }}><legend style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Developer state controls</legend><div style={{ display: 'flex', gap: 'var(--space-7)', flexWrap: 'wrap' }}>{(Object.keys(STATES) as EvidenceState[]).map((value) => <button key={value} type="button" aria-pressed={state === value} onClick={() => { setState(value); setStep(0); }} style={{ minHeight: 40, borderRadius: 8, border: `1px solid ${state === value ? STATES[value].tone : 'var(--border)'}`, background: state === value ? 'var(--accent-soft)' : 'var(--raised)', color: 'var(--text-strong)', fontWeight: 800 }}>{value}</button>)}</div></fieldset>
      <fieldset style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-14)' }}><legend style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Accessibility and interruption</legend><div style={{ display: 'grid', gap: 'var(--space-8)' }}><button type="button" aria-pressed={follow} onClick={() => setFollow((value) => !value)} style={{ minHeight: 40, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}><Hand size={14} aria-hidden /> Follow target: {follow ? 'on' : 'off'}</button><button type="button" aria-pressed={reducedMotion} onClick={() => setReducedMotion((value) => !value)} style={{ minHeight: 40, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}>{reducedMotion ? 'Reduced motion: on' : 'Reduced motion: off'}</button><button type="button" onClick={() => { setStep(0); setPlaying(true); }} style={{ minHeight: 40, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--raised)', color: 'var(--text-strong)' }}><RotateCcw size={14} aria-hidden /> Restart explanation</button></div></fieldset>
      <fieldset style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-14)' }}><legend style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>Review decision</legend><div style={{ display: 'flex', gap: 'var(--space-7)', flexWrap: 'wrap' }}>{(['approved', 'revise', 'rejected'] as Decision[]).map((value) => <button key={value} type="button" aria-pressed={decision === value} onClick={() => setDecision(value)} style={{ minHeight: 40, borderRadius: 8, border: `1px solid ${decision === value ? 'var(--accent)' : 'var(--border)'}`, background: decision === value ? 'var(--accent-soft)' : 'var(--raised)', color: 'var(--text-strong)', fontWeight: 800 }}>{value === 'approved' ? <Check size={14} aria-hidden /> : value === 'rejected' ? <X size={14} aria-hidden /> : <CircleAlert size={14} aria-hidden />} {value}</button>)}</div><label style={{ display: 'grid', gap: 'var(--space-5)', color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-10)' }}>Notes<textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} aria-label="Review notes" placeholder="What should change before production?" style={{ width: '100%', boxSizing: 'border-box', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-strong)', padding: 'var(--space-8)' }} /></label><div role="status" style={{ color: decision === 'approved' ? 'var(--ok)' : 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 'var(--space-7)' }}>{decision === 'undecided' ? 'No decision recorded.' : `Local prototype decision: ${decision}${note ? ' · note captured' : ''}`}</div></fieldset>
    </div>
    <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-start', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}><ShieldCheck size={15} color="var(--ok)" aria-hidden /><span>Review boundary: all values are deterministic fixtures. The prototype proves interaction intent only; native speech, haptics, backend calls, panel coordinates, and production performance remain unverified.</span></div>
  </section>;
};

export default TransparentOperatorPrototype;
