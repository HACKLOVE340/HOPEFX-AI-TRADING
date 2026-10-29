import React, { useEffect, useMemo, useState } from 'react';
import { Activity, Bot, CheckCircle2, Headphones, Radio, Save, Volume2, VolumeX, Zap, XCircle } from 'lucide-react';
import { aiCoreApi } from '../../hooks/useApi';
import { useStore } from '../../store';
import { readPresentationForm, writePresentationForm, type PresentationForm, PRESENTATION_FORM_LABEL } from '../../hub/presentationForm';
import type { DefensiveIntelligenceData } from './DefensiveIntelligencePanel';
import { gateFor, runsAtOnce } from '../../hub/actionPolicy';

// Each action's tier (hub/actionPolicy.ts, the server's own tiers). Reading runs
// at once; anything that changes state asks first; a submitted job needs quorum.
// The UI only shows that; the server still enforces role, 2FA and quorum.
const TIER_FOR: Record<string, string> = {
  explain: 'view',
  task: 'propose',
  tool: 'view',
  decision: 'approve',
  job: 'execute',
  'cancel-job': 'approve',
};

const button: React.CSSProperties = { minHeight: 40, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--raised)', color: 'var(--text-strong)', padding: '0 12px', fontWeight: 800 };
const primary: React.CSSProperties = { ...button, borderColor: 'var(--accent)', background: 'var(--accent-soft)' };
const card: React.CSSProperties = { border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)', background: 'color-mix(in srgb, var(--surface) 88%, transparent)' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };

function errorText(error: unknown): string {
  const response = (error as { response?: { data?: { detail?: string } } } | null)?.response?.data?.detail;
  return response || 'The action was not completed; the current evidence remains unchanged.';
}

type ReviewTask = { id: string; title: string; status: string };
type SafeToolResult = { tool: string; allowed: boolean; reason_codes?: string[]; value?: unknown };
type JobArtifact = { name: string; sha256: string };
type GovernedJob = { job_id: string; job_type?: string; status: string; refusal_reason?: string; artifacts?: JobArtifact[]; output_tail?: string };
type PresenceCapabilities = { avatar?: { forms?: string[] }; speech?: { cloud_tts?: boolean } };

export const GovernedActionPanel: React.FC<{ data?: DefensiveIntelligenceData }> = ({ data }) => {
  const [explanation, setExplanation] = useState<{ text: string; provider?: string; model?: string } | null>(null);
  const [task, setTask] = useState<ReviewTask | null>(null);
  const [tool, setTool] = useState<SafeToolResult | null>(null);
  const [job, setJob] = useState<GovernedJob | null>(null);
  const [jobType, setJobType] = useState<'report' | 'backtest' | 'walk_forward' | 'monte_carlo' | 'test_suite' | 'docs_check'>('report');
  const [approvalRef, setApprovalRef] = useState('');
  const [presence, setPresence] = useState<PresenceCapabilities | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pending, setPending] = useState<{ name: string; reason: string; action: () => Promise<void> } | null>(null);
  const [error, setError] = useState('');
  const [speak, setSpeak] = useState(false);
  const [haptics, setHaptics] = useState(false);
  const [form, setForm] = useState<PresentationForm>(() => readPresentationForm());
  const operatorId = useStore((state) => state.user?.id ?? '');
  const rationale = useMemo(() => data ? `Review ${data.status} defensive evidence with ${data.unmeasured.length} unmeasured value(s).` : 'Review the latest defensive evidence.', [data]);

  useEffect(() => {
    // Older page fixtures intentionally provide only the read-surface methods.
    // Treat the optional capability probe as absent rather than making the
    // whole AI Core page fail to render.
    if (typeof aiCoreApi.presenceCapabilities !== 'function') return;
    void aiCoreApi.presenceCapabilities().then((response) => setPresence(response.data)).catch(() => setPresence(null));
  }, []);
  useEffect(() => {
    if (!job?.job_id || !['queued', 'running'].includes(job.status) || typeof aiCoreApi.getJob !== 'function') return;
    const timer = window.setInterval(() => { void aiCoreApi.getJob(job.job_id).then((response) => setJob(response.data)).catch(() => undefined); }, 4000);
    return () => window.clearInterval(timer);
  }, [job?.job_id, job?.status]);

  const pulse = () => { if (haptics && 'vibrate' in navigator) navigator.vibrate?.(18); };
  const speakText = (text: string) => {
    if (!speak || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text.slice(0, 1200)));
  };
  const execute = async (name: string, action: () => Promise<void>) => { setBusy(name); setError(''); try { await action(); pulse(); } catch (cause) { setError(errorText(cause)); } finally { setBusy(null); } };
  const run = async (name: string, action: () => Promise<void>) => {
    const tier = TIER_FOR[name] ?? 'unclassified';
    const gate = gateFor(tier);
    if (gate.kind === 'denied') { setError(gate.reason); return; }
    if (!runsAtOnce(tier)) {
      const reason = gate.kind === 'confirm' || gate.kind === 'quorum' ? gate.reason : '';
      setPending({ name, reason: `${reason} The server checks this again on every call.`, action });
      return;
    }
    await execute(name, action);
  };
  const confirmPending = () => { const next = pending; setPending(null); if (next) void execute(next.name, next.action); };

  return <div style={{ display: 'grid', gap: 'var(--space-10)' }}>
    {pending && <div role="alertdialog" aria-label="Confirm action" style={card}>
      <div style={label}>Confirm before this runs</div>
      <p style={{ margin: '7px 0 10px', color: 'var(--text-strong)', lineHeight: 1.5 }}>{pending.reason}</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)' }}>
        <button type="button" style={primary} onClick={confirmPending}>Do it</button>
        <button type="button" style={button} onClick={() => setPending(null)}>Cancel</button>
      </div>
    </div>}
    <div style={card}>
      <div style={label}>Governed actions · bounded writes</div>
      <p style={{ margin: '7px 0 12px', color: 'var(--text-dim)', lineHeight: 1.5 }}>These controls can explain evidence, create a local review task, record a human decision, or invoke a fixed read-only ToolBus action. They cannot trade, scan, or execute against external targets.</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)' }}>
        <button type="button" style={primary} disabled={busy !== null} onClick={() => void run('explain', async () => { const response = await aiCoreApi.explanation({ focus: 'overall' }); const value = response.data; setExplanation(value); speakText(value.text); })}>{busy === 'explain' ? 'Generating…' : 'Generate explanation'}</button>
        <button type="button" style={button} disabled={busy !== null || !data} onClick={() => void run('task', async () => { const response = await aiCoreApi.createReviewTask({ title: 'Review AI Core defensive evidence', rationale, source: 'AI Core governed action panel', evidence_digest: data?.evidence.digest }); setTask(response.data.task); })}><Save size={15} aria-hidden /> Create review task</button>
        <button type="button" style={button} disabled={busy !== null} onClick={() => void run('tool', async () => { const response = await aiCoreApi.safeTool('system_ops.service_health'); setTool(response.data); })}><Activity size={15} aria-hidden /> Run service-health tool</button>
      </div>
      {error && <p role="alert" style={{ color: 'var(--failed)', margin: '10px 0 0' }}>{error}</p>}
    </div>

    {explanation && <div style={card} aria-label="Model-generated explanation"><div style={label}>Model-generated explanation</div><p style={{ whiteSpace: 'pre-wrap', color: 'var(--text-strong)', lineHeight: 1.6 }}>{explanation.text}</p><small style={{ color: 'var(--text-faint)' }}>Attributed to {explanation.provider || 'model'} / {explanation.model || 'unreported'} · grounded on the current allowlisted evidence projection · not hidden chain-of-thought</small><div style={{ display: 'flex', gap: 'var(--space-8)', marginTop: 'var(--space-10)' }}><button type="button" style={button} onClick={() => speakText(explanation.text)}><Volume2 size={15} aria-hidden /> Speak once</button><button type="button" style={button} onClick={() => { window.speechSynthesis?.cancel(); setSpeak(false); }}><VolumeX size={15} aria-hidden /> Stop speech</button></div></div>}

    {task && <div style={card} aria-label="Review task"><div style={label}>Review task created · {task.status}</div><p style={{ margin: '7px 0', color: 'var(--text-strong)' }}>{task.title}</p><div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)' }}><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'accepted', note: 'Reviewed in AI Core.' }); setTask(response.data.task); })}><CheckCircle2 size={15} aria-hidden /> Accept review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'deferred', note: 'Need more evidence.' }); setTask(response.data.task); })}>Defer review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'rejected', note: 'Not actionable with current evidence.' }); setTask(response.data.task); })}>Reject review</button></div></div>}

    {tool && <div style={card} aria-label="Tool result"><div style={label}>ToolBus result · {tool.tool}</div><p style={{ margin: '7px 0', color: tool.allowed ? 'var(--ok)' : 'var(--failed)' }}>{tool.allowed ? 'Permission granted; read-only result returned.' : `Refused: ${(tool.reason_codes || []).join(', ')}`}</p><pre style={{ maxHeight: 180, overflow: 'auto', color: 'var(--text-dim)', whiteSpace: 'pre-wrap' }}>{JSON.stringify(tool.value ?? tool, null, 2)}</pre></div>}

    <div style={card} aria-label="Large job console">
      <div style={label}>Large job console · fixed catalog</div>
      <p style={{ margin: '7px 0 12px', color: 'var(--text-dim)', lineHeight: 1.5 }}>Submit a signed, approved job to the private runner. This is a catalog, not a terminal: there is no command input, arbitrary argument field, credential access, or live broker action.</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)', alignItems: 'end' }}>
        <label style={{ color: 'var(--text-dim)' }}>Job<select value={jobType} onChange={(event) => setJobType(event.target.value as typeof jobType)} style={{ display: 'block', minHeight: 38, marginTop: 'var(--space-5)', background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7 }}><option value="report">Report</option><option value="backtest">Paper backtest</option><option value="walk_forward">Walk-forward</option><option value="monte_carlo">Monte Carlo</option><option value="test_suite">Test suite</option><option value="docs_check">Docs check</option></select></label>
        <label style={{ color: 'var(--text-dim)' }}>Approval reference<input value={approvalRef} onChange={(event) => setApprovalRef(event.target.value)} placeholder="approval-…" aria-label="Approval reference" style={{ display: 'block', minHeight: 36, marginTop: 'var(--space-5)', background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7, padding: '0 8px' }} /></label>
        <button type="button" style={primary} disabled={!approvalRef || !operatorId || busy !== null || typeof aiCoreApi.submitJob !== 'function'} onClick={() => void run('job', async () => { const response = await aiCoreApi.submitJob({ job_type: jobType, approval_ref: approvalRef, requested_by: operatorId, profile: 'smoke' }); setJob(response.data); })}>Submit approved job</button>
        {job?.job_id && <button type="button" style={button} disabled={busy !== null || typeof aiCoreApi.cancelJob !== 'function'} onClick={() => void run('cancel-job', async () => { const response = await aiCoreApi.cancelJob(job.job_id); setJob({ ...job, ...response.data, status: response.data.cancelled ? 'cancelled' : job.status }); })}><XCircle size={15} aria-hidden /> Cancel</button>}
      </div>
      {job && <div style={{ marginTop: 'var(--space-12)', padding: 'var(--space-10)', borderRadius: 8, background: 'var(--raised)', color: 'var(--text-dim)' }}><strong style={{ color: 'var(--text-strong)' }}>{job.job_type || 'job'} · {job.status}</strong><div>Job ID: {job.job_id}</div>{job.refusal_reason && <div style={{ color: 'var(--failed)' }}>Refused: {job.refusal_reason}</div>}{job.artifacts && job.artifacts.length > 0 && <div>Artifacts: {job.artifacts.map((item: JobArtifact) => `${item.name} (${item.sha256.slice(0, 12)}…)`).join(', ')}</div>}{job.output_tail && <pre style={{ maxHeight: 120, overflow: 'auto', whiteSpace: 'pre-wrap' }}>{job.output_tail}</pre>}</div>}
    </div>

    <div style={card}>
      <div style={label}>Presence behavior</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', gap: 'var(--space-10)', marginTop: 'var(--space-9)' }}>
        <label style={{ color: 'var(--text-dim)' }}>Presentation form<select value={form} onChange={(event) => { const value = event.target.value as PresentationForm; setForm(value); writePresentationForm(value); }} style={{ display: 'block', width: '100%', marginTop: 'var(--space-5)', minHeight: 38, background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7 }}><option value="robot">{PRESENTATION_FORM_LABEL.robot}</option><option value="human">{PRESENTATION_FORM_LABEL.human}</option><option value="neutral">{PRESENTATION_FORM_LABEL.neutral}</option></select></label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" aria-label="Speak only when requested" checked={speak} onChange={(event) => setSpeak(event.target.checked)} /> Speak only when requested</label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" aria-label="Haptic cue on completed action" checked={haptics} onChange={(event) => setHaptics(event.target.checked)} /> Haptic cue on completed action</label>
      </div>
      <p style={{ margin: '10px 0 0', color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}><Bot size={14} aria-hidden /> {presence?.avatar?.forms?.length || 3} local forms · <Headphones size={14} aria-hidden /> {presence?.speech?.cloud_tts ? 'cloud TTS available' : 'browser speech fallback'} · <Radio size={14} aria-hidden /> auto-start off · <Zap size={14} aria-hidden /> haptics opt-in</p>
    </div>
  </div>;
};

export default GovernedActionPanel;
