import React, { useEffect, useMemo, useState } from 'react';
import { Activity, Bot, CheckCircle2, Headphones, Radio, Save, ShieldCheck, Volume2, VolumeX, Zap } from 'lucide-react';
import { aiCoreApi } from '../../hooks/useApi';
import { readPresentationForm, writePresentationForm, type PresentationForm, PRESENTATION_FORM_LABEL } from '../../hub/presentationForm';
import type { DefensiveIntelligenceData } from './DefensiveIntelligencePanel';

const button: React.CSSProperties = { minHeight: 40, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--raised)', color: 'var(--text-strong)', padding: '0 12px', fontWeight: 800 };
const primary: React.CSSProperties = { ...button, borderColor: 'var(--accent)', background: 'var(--accent-soft)' };
const card: React.CSSProperties = { border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)', background: 'color-mix(in srgb, var(--surface) 88%, transparent)' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };

function errorText(error: unknown): string {
  const response = (error as { response?: { data?: { detail?: string } } } | null)?.response?.data?.detail;
  return response || 'The action was not completed; the current evidence remains unchanged.';
}

export const GovernedActionPanel: React.FC<{ data?: DefensiveIntelligenceData }> = ({ data }) => {
  const [explanation, setExplanation] = useState<{ text: string; provider?: string; model?: string } | null>(null);
  const [task, setTask] = useState<any>(null);
  const [tool, setTool] = useState<any>(null);
  const [presence, setPresence] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [speak, setSpeak] = useState(false);
  const [haptics, setHaptics] = useState(false);
  const [form, setForm] = useState<PresentationForm>(() => readPresentationForm());
  const rationale = useMemo(() => data ? `Review ${data.status} defensive evidence with ${data.unmeasured.length} unmeasured value(s).` : 'Review the latest defensive evidence.', [data]);

  useEffect(() => {
    // Older page fixtures intentionally provide only the read-surface methods.
    // Treat the optional capability probe as absent rather than making the
    // whole AI Core page fail to render.
    if (typeof aiCoreApi.presenceCapabilities !== 'function') return;
    void aiCoreApi.presenceCapabilities().then((response) => setPresence(response.data)).catch(() => setPresence(null));
  }, []);

  const pulse = () => { if (haptics && 'vibrate' in navigator) navigator.vibrate?.(18); };
  const speakText = (text: string) => {
    if (!speak || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text.slice(0, 1200)));
  };
  const run = async (name: string, action: () => Promise<void>) => { setBusy(name); setError(''); try { await action(); pulse(); } catch (cause) { setError(errorText(cause)); } finally { setBusy(null); } };

  return <div style={{ display: 'grid', gap: 10 }}>
    <div style={card}>
      <div style={label}>Governed actions · bounded writes</div>
      <p style={{ margin: '7px 0 12px', color: 'var(--text-dim)', lineHeight: 1.5 }}>These controls can explain evidence, create a local review task, record a human decision, or invoke a fixed read-only ToolBus action. They cannot trade, scan, or execute against external targets.</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <button type="button" style={primary} disabled={busy !== null} onClick={() => void run('explain', async () => { const response = await aiCoreApi.explanation({ focus: 'overall' }); const value = response.data; setExplanation(value); speakText(value.text); })}>{busy === 'explain' ? 'Generating…' : 'Generate explanation'}</button>
        <button type="button" style={button} disabled={busy !== null || !data} onClick={() => void run('task', async () => { const response = await aiCoreApi.createReviewTask({ title: 'Review AI Core defensive evidence', rationale, source: 'AI Core governed action panel', evidence_digest: data?.evidence.digest }); setTask(response.data.task); })}><Save size={15} aria-hidden /> Create review task</button>
        <button type="button" style={button} disabled={busy !== null} onClick={() => void run('tool', async () => { const response = await aiCoreApi.safeTool('system_ops.service_health'); setTool(response.data); })}><Activity size={15} aria-hidden /> Run service-health tool</button>
      </div>
      {error && <p role="alert" style={{ color: 'var(--failed)', margin: '10px 0 0' }}>{error}</p>}
    </div>

    {explanation && <div style={card} aria-label="Model-generated explanation"><div style={label}>Model-generated explanation</div><p style={{ whiteSpace: 'pre-wrap', color: 'var(--text-strong)', lineHeight: 1.6 }}>{explanation.text}</p><small style={{ color: 'var(--text-faint)' }}>Attributed to {explanation.provider || 'model'} / {explanation.model || 'unreported'} · grounded on the current allowlisted evidence projection · not hidden chain-of-thought</small><div style={{ display: 'flex', gap: 8, marginTop: 10 }}><button type="button" style={button} onClick={() => speakText(explanation.text)}><Volume2 size={15} aria-hidden /> Speak once</button><button type="button" style={button} onClick={() => { window.speechSynthesis?.cancel(); setSpeak(false); }}><VolumeX size={15} aria-hidden /> Stop speech</button></div></div>}

    {task && <div style={card} aria-label="Review task"><div style={label}>Review task created · {task.status}</div><p style={{ margin: '7px 0', color: 'var(--text-strong)' }}>{task.title}</p><div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'accepted', note: 'Reviewed in AI Core.' }); setTask(response.data.task); })}><CheckCircle2 size={15} aria-hidden /> Accept review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'deferred', note: 'Need more evidence.' }); setTask(response.data.task); })}>Defer review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'rejected', note: 'Not actionable with current evidence.' }); setTask(response.data.task); })}>Reject review</button></div></div>}

    {tool && <div style={card} aria-label="Tool result"><div style={label}>ToolBus result · {tool.tool}</div><p style={{ margin: '7px 0', color: tool.allowed ? 'var(--ok)' : 'var(--failed)' }}>{tool.allowed ? 'Permission granted; read-only result returned.' : `Refused: ${(tool.reason_codes || []).join(', ')}`}</p><pre style={{ maxHeight: 180, overflow: 'auto', color: 'var(--text-dim)', whiteSpace: 'pre-wrap' }}>{JSON.stringify(tool.value ?? tool, null, 2)}</pre></div>}

    <div style={card}>
      <div style={label}>Presence behavior</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', gap: 10, marginTop: 9 }}>
        <label style={{ color: 'var(--text-dim)' }}>Presentation form<select value={form} onChange={(event) => { const value = event.target.value as PresentationForm; setForm(value); writePresentationForm(value); }} style={{ display: 'block', width: '100%', marginTop: 5, minHeight: 38, background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7 }}><option value="robot">{PRESENTATION_FORM_LABEL.robot}</option><option value="human">{PRESENTATION_FORM_LABEL.human}</option><option value="neutral">{PRESENTATION_FORM_LABEL.neutral}</option></select></label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" checked={speak} onChange={(event) => setSpeak(event.target.checked)} /> Speak only when requested</label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" checked={haptics} onChange={(event) => setHaptics(event.target.checked)} /> Haptic cue on completed action</label>
      </div>
      <p style={{ margin: '10px 0 0', color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}><Bot size={14} aria-hidden /> {presence?.avatar?.forms?.length || 3} local forms · <Headphones size={14} aria-hidden /> {presence?.speech?.cloud_tts ? 'cloud TTS available' : 'browser speech fallback'} · <Radio size={14} aria-hidden /> auto-start off · <Zap size={14} aria-hidden /> haptics opt-in</p>
    </div>
  </div>;
};

export default GovernedActionPanel;
