import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Bot, CheckCircle2, Headphones, Radio, Save, Volume2, VolumeX, Zap, XCircle } from 'lucide-react';
import { aiCoreApi, type AiCoreJobCatalog, type AiCoreJobType } from '../../hooks/useApi';
import { useStore } from '../../store';
import { readPresentationForm, writePresentationForm, type PresentationForm, PRESENTATION_FORM_LABEL } from '../../hub/presentationForm';
import type { DefensiveIntelligenceData } from './DefensiveIntelligencePanel';
import { gateFor, runsAtOnce } from '../../hub/actionPolicy';
import { readVoicePreferences } from '../../hub/voicePrefs';
import { publishSpeech, SILENT } from '../../hub/speechBus';
import { claimVoicePlayback, stopVoicePlayback } from '../../hub/voicePlayback';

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

const EXPECTED_KITS = {
  report: { kit_id: 'report:v1.0.0', handler_sha256: '243adda9d14c65ba2073a0ddff2ab42605de7179dbf71009be610472c1976dde', contract_sha256: '43bb78b59f4a11bc29d3953d21fab18141a8640094a47e6b85c85a53664c63bd', artifact_name: 'report-result.json', parameters: { periods: 12 } },
  backtest: { kit_id: 'backtest:v1.0.0', handler_sha256: '98ad1dac0906d8ac782ebbf940507714f5a96988e64b79a91269b9a9cc2cfc45', contract_sha256: '477d46459eb4a3d8c055497f3f2b2eb8e7835e01b8dbf4a0db107f2d8b7061b9', artifact_name: 'backtest-result.json', parameters: { lookback: 3, fee_rate: 0.001 } },
  walk_forward: { kit_id: 'walk_forward:v1.0.0', handler_sha256: '918d147bdf24290e62658ad9c15d6ecfc06b75b2d0b816cae99ff295f0bcd6bc', contract_sha256: '01f78856d76aea589fd80ff7a93b8bf07d4ea9b563457feeb3021d951c1eae2b', artifact_name: 'walk-forward-result.json', parameters: { train_fraction: 0.6, folds: 3 } },
  monte_carlo: { kit_id: 'monte_carlo:v1.0.0', handler_sha256: 'a6f0885f0d3945dc4debc83b63d9ce8b889788ddd7062093b11257d8a487078c', contract_sha256: '0a7acac451fd45292b39574a8d4bdb5307ec7818a71221a948d30aca131c784c', artifact_name: 'monte-carlo-result.json', parameters: { runs: 200, seed: 42 } },
} as const;
const KIT_SOURCE_REVISION = '2412e62056a82a0048049c63861196cc15131621';
const KIT_SOURCE_TREE_SHA256 = 'bf916e61c0288b22dbe743955c3f6a816d9e0935130aad255058c8d77257976e';
const KIT_SNAPSHOT_SHA256 = 'ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578';
const EXPECTED_ALLOWLIST_SHA256 = 'bf0a45c36617448341065c4361bfc39ff46ec393f6579ae7da22786fb4afb827';
const RUNNER_COMMIT_PATTERN = /^[a-f0-9]{40}$/;
const KIT_JOB_TYPES = Object.keys(EXPECTED_KITS) as Array<keyof typeof EXPECTED_KITS>;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function hasExpectedParameters(actual: unknown, expected: Record<string, number>): boolean {
  if (!isRecord(actual)) return false;
  const keys = Object.keys(expected);
  return Object.keys(actual).length === keys.length && keys.every((key) => actual[key] === expected[key]);
}

function isMatchingCatalog(value: unknown): value is AiCoreJobCatalog {
  if (!isRecord(value) || !Array.isArray(value.jobs) || !Array.isArray(value.execution_kits)) return false;
  if (!isRecord(value.runtime) || typeof value.runtime.configured !== 'boolean' || typeof value.runtime.available !== 'boolean') return false;
  if (value.runtime.available && !value.runtime.configured) return false;
  if (!isRecord(value.trust_root) || value.trust_root.type !== 'runner_commit_pinned_digest_allowlist' || value.trust_root.version !== 1 || value.trust_root.allowlist_sha256 !== EXPECTED_ALLOWLIST_SHA256) return false;
  const runnerCommit = value.trust_root.runner_commit;
  if (value.runtime.configured === false ? runnerCommit !== null : typeof runnerCommit !== 'string' || !RUNNER_COMMIT_PATTERN.test(runnerCommit)) return false;
  if (value.execution_kits.length !== KIT_JOB_TYPES.length) return false;
  const seen = new Set<string>();
  return value.execution_kits.every((candidate) => {
    if (!isRecord(candidate) || typeof candidate.job_type !== 'string' || !KIT_JOB_TYPES.includes(candidate.job_type as keyof typeof EXPECTED_KITS) || seen.has(candidate.job_type)) return false;
    const jobType = candidate.job_type as keyof typeof EXPECTED_KITS;
    const expected = EXPECTED_KITS[jobType];
    seen.add(jobType);
    return candidate.kit_id === expected.kit_id && candidate.source_revision === KIT_SOURCE_REVISION &&
      candidate.source_tree_sha256 === KIT_SOURCE_TREE_SHA256 && candidate.snapshot_sha256 === KIT_SNAPSHOT_SHA256 &&
      candidate.handler_sha256 === expected.handler_sha256 && candidate.contract_sha256 === expected.contract_sha256 &&
      candidate.artifact_name === expected.artifact_name && candidate.snapshot_id === 'synthetic-demo-v1' &&
      candidate.classification === 'synthetic' && hasExpectedParameters(candidate.parameters, expected.parameters);
  }) && seen.size === KIT_JOB_TYPES.length;
}

function readRuntime(value: unknown): { configured: boolean; available: boolean } | null {
  if (!isRecord(value) || !isRecord(value.runtime) || typeof value.runtime.configured !== 'boolean' || typeof value.runtime.available !== 'boolean') return null;
  return { configured: value.runtime.configured, available: value.runtime.available };
}

export const GovernedActionPanel: React.FC<{ data?: DefensiveIntelligenceData }> = ({ data }) => {
  const [explanation, setExplanation] = useState<{ text: string; provider?: string; model?: string } | null>(null);
  const [task, setTask] = useState<ReviewTask | null>(null);
  const [tool, setTool] = useState<SafeToolResult | null>(null);
  const [job, setJob] = useState<GovernedJob | null>(null);
  const [jobType, setJobType] = useState<AiCoreJobType>('report');
  const [approvalRef, setApprovalRef] = useState('');
  const [catalog, setCatalog] = useState<unknown>(null);
  const [runtime, setRuntime] = useState<{ configured: boolean; available: boolean } | null>(null);
  const [catalogLoaded, setCatalogLoaded] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [presence, setPresence] = useState<PresenceCapabilities | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pending, setPending] = useState<{ name: string; reason: string; action: () => Promise<void> } | null>(null);
  const [error, setError] = useState('');
  const [speak, setSpeak] = useState(false);
  const [speechError, setSpeechError] = useState('');
  const speechOwner = useRef<symbol>(Symbol('GovernedActionPanel'));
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
    if (typeof aiCoreApi.jobCatalog !== 'function') {
      setCatalogError('The job catalog API is unavailable; submissions are disabled.');
      setCatalogLoaded(true);
      return;
    }
    void aiCoreApi.jobCatalog().then((response) => {
      setCatalog(response.data);
      setRuntime(readRuntime(response.data));
    }).catch(() => {
      setCatalogError('The job catalog could not be loaded; submissions are disabled.');
    }).finally(() => setCatalogLoaded(true));
  }, []);
  useEffect(() => {
    if (!job?.job_id || !['queued', 'running'].includes(job.status) || typeof aiCoreApi.getJob !== 'function') return;
    const timer = window.setInterval(() => { void aiCoreApi.getJob(job.job_id).then((response) => setJob(response.data)).catch(() => undefined); }, 4000);
    return () => window.clearInterval(timer);
  }, [job?.job_id, job?.status]);

  useEffect(() => () => { stopVoicePlayback(speechOwner.current); }, []);

  const pulse = () => { if (haptics && 'vibrate' in navigator) navigator.vibrate?.(18); };
  const browserSpeechAvailable = typeof window !== 'undefined' && 'speechSynthesis' in window &&
    typeof window.speechSynthesis !== 'undefined' && typeof SpeechSynthesisUtterance !== 'undefined';
  const speakText = (text: string, explicitlyRequested = false) => {
    if (!speak && !explicitlyRequested) return;
    if (!browserSpeechAvailable) {
      setSpeechError('Browser speech is unavailable on this device.');
      return;
    }
    setSpeechError('');
    const spoken = text.slice(0, 1200).trim();
    if (!spoken) return;
    const owner = speechOwner.current;
    const lease = claimVoicePlayback(owner, () => {
      try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
      // The speech bus goes silent by itself when this lease ends (R-91).
    });
    try {
      const utterance = new SpeechSynthesisUtterance(spoken);
      const prefs = readVoicePreferences();
      utterance.rate = prefs.rate;
      utterance.pitch = prefs.pitch;
      if (prefs.voice) {
        const voice = window.speechSynthesis.getVoices().find((candidate) => candidate.name === prefs.voice || candidate.lang === prefs.voice);
        if (voice) utterance.voice = voice;
      }
      const finish = () => {
        if (!lease.isCurrent()) return;
        publishSpeech(SILENT, lease);
        lease.release();
      };
      utterance.onboundary = (event: SpeechSynthesisEvent) => {
        if (!lease.isCurrent() || typeof event.charIndex !== 'number') return;
        publishSpeech({ utterance: spoken, progress: Math.max(0, Math.min(1, event.charIndex / spoken.length)), speaking: true }, lease);
      };
      utterance.onend = finish;
      utterance.onerror = () => {
        if (!lease.isCurrent()) return;
        setSpeechError('Browser speech playback failed.');
        finish();
      };
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utterance);
      publishSpeech({ utterance: spoken, progress: null, speaking: true }, lease);
    } catch {
      if (lease.isCurrent()) {
        setSpeechError('Browser speech playback could not start.');
        publishSpeech(SILENT, lease);
        lease.release();
      }
    }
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
  const catalogMatches = isMatchingCatalog(catalog);
  const isKitJob = KIT_JOB_TYPES.includes(jobType as keyof typeof EXPECTED_KITS);
  const selectedKit = catalogMatches && isKitJob
    ? catalog.execution_kits.find((kit) => kit.job_type === jobType)
    : undefined;
  const selectedTrustRoot = catalogMatches ? catalog.trust_root : undefined;
  const runnerReady = runtime?.configured === true && runtime.available === true;
  const runnerCommitLabel = runtime?.available === true
    ? 'Verified live runner commit'
    : selectedTrustRoot?.runner_commit ? 'Configured expected runner commit' : 'Expected runner commit';
  const submitDisabled = !approvalRef.trim() || !operatorId || busy !== null || typeof aiCoreApi.submitJob !== 'function' ||
    !catalogLoaded || Boolean(catalogError) || !catalogMatches || !runnerReady;
  const unavailableReason = catalogError || (!catalogLoaded ? 'Loading the job catalog; submissions are disabled.' :
    !catalogMatches ? 'The job catalog does not match the approved fixed-kit identity; submissions are disabled.' :
      runtime?.configured === false ? 'The runner is not configured; submissions are disabled.' :
        runtime?.available === false ? 'The runner is configured but unavailable; submissions are disabled.' :
          !runtime ? 'Runner availability is unknown; submissions are disabled.' : '');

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

    {explanation && <div style={card} aria-label="Model-generated explanation"><div style={label}>Model-generated explanation</div><p style={{ whiteSpace: 'pre-wrap', color: 'var(--text-strong)', lineHeight: 1.6 }}>{explanation.text}</p>{speechError && <p role="alert" style={{ color: 'var(--failed)' }}>{speechError}</p>}<small style={{ color: 'var(--text-faint)' }}>Attributed to {explanation.provider || 'model'} / {explanation.model || 'unreported'} · grounded on the current allowlisted evidence projection · not hidden chain-of-thought</small><div style={{ display: 'flex', gap: 'var(--space-8)', marginTop: 'var(--space-10)' }}><button type="button" style={button} disabled={!browserSpeechAvailable} onClick={() => speakText(explanation.text, true)}><Volume2 size={15} aria-hidden /> Speak once</button><button type="button" style={button} disabled={!browserSpeechAvailable} onClick={() => { stopVoicePlayback(speechOwner.current); setSpeak(false); }}><VolumeX size={15} aria-hidden /> Stop speech</button></div></div>}

    {task && <div style={card} aria-label="Review task"><div style={label}>Review task created · {task.status}</div><p style={{ margin: '7px 0', color: 'var(--text-strong)' }}>{task.title}</p><div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)' }}><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'accepted', note: 'Reviewed in AI Core.' }); setTask(response.data.task); })}><CheckCircle2 size={15} aria-hidden /> Accept review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'deferred', note: 'Need more evidence.' }); setTask(response.data.task); })}>Defer review</button><button type="button" style={button} onClick={() => void run('decision', async () => { const response = await aiCoreApi.decideReviewTask(task.id, { decision: 'rejected', note: 'Not actionable with current evidence.' }); setTask(response.data.task); })}>Reject review</button></div></div>}

    {tool && <div style={card} aria-label="Tool result"><div style={label}>ToolBus result · {tool.tool}</div><p style={{ margin: '7px 0', color: tool.allowed ? 'var(--ok)' : 'var(--failed)' }}>{tool.allowed ? 'Permission granted; read-only result returned.' : `Refused: ${(tool.reason_codes || []).join(', ')}`}</p><pre style={{ maxHeight: 180, overflow: 'auto', color: 'var(--text-dim)', whiteSpace: 'pre-wrap' }}>{JSON.stringify(tool.value ?? tool, null, 2)}</pre></div>}

    <div style={card} aria-label="Large job console">
      <div style={label}>Large job console · fixed catalog</div>
      <p style={{ margin: '7px 0 12px', color: 'var(--text-dim)', lineHeight: 1.5 }}>Choose a fixed catalog job and provide an operator-scoped reference. The reference is opaque and is not independently validated. This is not a terminal: there is no command input, arbitrary argument field, credential access, or live broker action.</p>
      <p role="status" style={{ margin: '0 0 10px', color: 'var(--text-dim)' }}>
        Runner configured: {runtime ? (runtime.configured ? 'Yes' : 'No') : 'Unknown'} · Runner available: {runtime ? (runtime.available ? 'Yes' : 'No') : 'Unknown'}
      </p>
      {catalogMatches && selectedTrustRoot && <p style={{ margin: '0 0 10px', color: 'var(--text-dim)', overflowWrap: 'anywhere' }}>{runnerCommitLabel}: {selectedTrustRoot.runner_commit ?? 'Not configured'} · Allowlist SHA-256: {selectedTrustRoot.allowlist_sha256}</p>}
      {catalogError && <p role="alert" style={{ color: 'var(--failed)', margin: '0 0 10px' }}>{catalogError}</p>}
      {!catalogError && catalogLoaded && !catalogMatches && <p role="alert" style={{ color: 'var(--failed)', margin: '0 0 10px' }}>The job catalog is unavailable or does not match the approved fixed-kit identity; submissions are disabled.</p>}
      {!catalogError && catalogLoaded && catalogMatches && !runnerReady && <p role="alert" style={{ color: 'var(--failed)', margin: '0 0 10px' }}>{unavailableReason}</p>}
      {isKitJob && selectedKit && <section aria-label="Selected execution kit" style={{ margin: '0 0 12px', padding: 10, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--raised)' }}>
        <strong style={{ color: 'var(--text-strong)' }}>Selected kit: {selectedKit.kit_id}</strong>
        <div style={{ color: 'var(--text-dim)', overflowWrap: 'anywhere' }}>Source revision: {selectedKit.source_revision}</div>
        <div style={{ color: 'var(--text-dim)' }}>Fixed parameter preset:</div>
        <pre style={{ margin: '4px 0 8px', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', color: 'var(--text-strong)' }}>{JSON.stringify(selectedKit.parameters)}</pre>
        <div style={{ color: 'var(--text-dim)' }}>Fixture: {selectedKit.snapshot_id} · Classification: {selectedKit.classification}</div>
        <p role="note" style={{ margin: '8px 0', color: 'var(--failed)', fontWeight: 800 }}>Synthetic-only demo fixture. Results are not market evidence; no real market data is permitted.</p>
        <details>
          <summary style={{ cursor: 'pointer', color: 'var(--text-strong)' }}>Full kit identity and digests</summary>
          <dl style={{ margin: '8px 0 0', display: 'grid', gridTemplateColumns: 'max-content minmax(0,1fr)', gap: '4px 10px', color: 'var(--text-dim)' }}>
            <dt>Kit ID</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.kit_id}</dd>
            <dt>Source revision</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.source_revision}</dd>
            <dt>Source tree SHA-256</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.source_tree_sha256}</dd>
            <dt>Runner commit</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedTrustRoot?.runner_commit ?? 'Not configured'}</dd>
            <dt>Allowlist SHA-256</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedTrustRoot?.allowlist_sha256}</dd>
            <dt>Handler SHA-256</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.handler_sha256}</dd>
            <dt>Contract SHA-256</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.contract_sha256}</dd>
            <dt>Normalized snapshot SHA-256</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.snapshot_sha256}</dd>
            <dt>Artifact</dt><dd style={{ margin: 0, overflowWrap: 'anywhere' }}>{selectedKit.artifact_name}</dd>
          </dl>
        </details>
      </section>}
      {!isKitJob && <p style={{ margin: '0 0 12px', color: 'var(--text-dim)' }}><strong>{jobType}</strong> is a legacy non-kit job; no execution-kit identity or synthetic fixture is attached.</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'end' }}>
        <label style={{ color: 'var(--text-dim)' }}>Job<select aria-label="Job" value={jobType} onChange={(event) => setJobType(event.target.value as AiCoreJobType)} style={{ display: 'block', minHeight: 38, marginTop: 5, background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7 }}><option value="report">Report</option><option value="backtest">Paper backtest</option><option value="walk_forward">Walk-forward</option><option value="monte_carlo">Monte Carlo</option><option value="test_suite">Test suite</option><option value="docs_check">Docs check</option></select></label>
        <label style={{ color: 'var(--text-dim)' }}>Operator-scoped reference<input value={approvalRef} onChange={(event) => setApprovalRef(event.target.value)} placeholder="reference-…" aria-label="Operator-scoped reference" style={{ display: 'block', minHeight: 36, marginTop: 5, background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7, padding: '0 8px' }} /></label>
        <button type="button" style={primary} disabled={submitDisabled} onClick={() => void run('job', async () => { const response = await aiCoreApi.submitJob({ job_type: jobType, approval_ref: approvalRef, requested_by: operatorId }); setJob(response.data); })}>Submit job</button>
        {unavailableReason && <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>{unavailableReason}</span>}
        {job?.job_id && <button type="button" style={button} disabled={busy !== null || typeof aiCoreApi.cancelJob !== 'function'} onClick={() => void run('cancel-job', async () => { const response = await aiCoreApi.cancelJob(job.job_id); setJob({ ...job, ...response.data, status: response.data.cancelled ? 'cancelled' : job.status }); })}><XCircle size={15} aria-hidden /> Cancel</button>}
      </div>
      {job && <div style={{ marginTop: 'var(--space-12)', padding: 'var(--space-10)', borderRadius: 8, background: 'var(--raised)', color: 'var(--text-dim)' }}><strong style={{ color: 'var(--text-strong)' }}>{job.job_type || 'job'} · {job.status}</strong><div>Job ID: {job.job_id}</div>{job.refusal_reason && <div style={{ color: 'var(--failed)' }}>Refused: {job.refusal_reason}</div>}{job.artifacts && job.artifacts.length > 0 && <div>Artifacts: {job.artifacts.map((item: JobArtifact) => `${item.name} (${item.sha256.slice(0, 12)}…)`).join(', ')}</div>}{job.output_tail && <pre style={{ maxHeight: 120, overflow: 'auto', whiteSpace: 'pre-wrap' }}>{job.output_tail}</pre>}</div>}
    </div>

    <div style={card}>
      <div style={label}>Presence behavior</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', gap: 'var(--space-10)', marginTop: 'var(--space-9)' }}>
        <label style={{ color: 'var(--text-dim)' }}>Presentation form<select value={form} onChange={(event) => { const value = event.target.value as PresentationForm; setForm(value); writePresentationForm(value); }} style={{ display: 'block', width: '100%', marginTop: 'var(--space-5)', minHeight: 38, background: 'var(--raised)', color: 'var(--text-strong)', border: '1px solid var(--border)', borderRadius: 7 }}><option value="robot">{PRESENTATION_FORM_LABEL.robot}</option><option value="human">{PRESENTATION_FORM_LABEL.human}</option><option value="neutral">{PRESENTATION_FORM_LABEL.neutral}</option></select></label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" aria-label="Speak only when requested" checked={speak} disabled={!browserSpeechAvailable} onChange={(event) => setSpeak(event.target.checked)} /> Speak only when requested</label>
        <label style={{ color: 'var(--text-dim)' }}><input type="checkbox" aria-label="Haptic cue on completed action" checked={haptics} onChange={(event) => setHaptics(event.target.checked)} /> Haptic cue on completed action</label>
      </div>
      <p style={{ margin: '10px 0 0', color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}><Bot size={14} aria-hidden /> {presence?.avatar?.forms?.length || 3} local forms · <Headphones size={14} aria-hidden /> {presence?.speech?.cloud_tts ? 'cloud TTS available' : browserSpeechAvailable ? 'browser speech available' : 'browser speech unavailable'} · <Radio size={14} aria-hidden /> auto-start off · <Zap size={14} aria-hidden /> haptics opt-in</p>
    </div>
  </div>;
};

export default GovernedActionPanel;
