import React, { useEffect, useRef, useState } from 'react'
import { tokenColor } from '../../lib/tokenColor';
import { api } from '../../hooks/useApi';
import { FrameSummary, FrameTriage } from '../../hub/frameTriage';
import { type CameraConsent, grantCameraConsent, readCameraConsent, revokeCameraConsent } from '../../lib/cameraConsent';
import { Camera, CheckCircle2, CircleDot, Eye, Pause, Play, RotateCcw, ScanLine, ShieldCheck, Sparkles, StopCircle, XCircle } from 'lucide-react';

type Tone = 'green' | 'amber' | 'red' | 'blue' | 'muted';
/** Resolved where drawn, not at import (theme switches must re-read). */
const toneColours = (): Record<Tone, string> => ({ green: tokenColor('--ok'), amber: tokenColor('--degraded'), red: tokenColor('--failed'), blue: tokenColor('--link'), muted: '#9aabc0' });
const panel: React.CSSProperties = { background: 'linear-gradient(145deg, rgba(16,25,42,.96), rgba(10,16,28,.96))', border: '1px solid #20304a', borderRadius: 12, boxShadow: '0 10px 30px rgba(0,0,0,.16)' };
const label: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: '.09em', textTransform: 'uppercase' };

const Badge = ({ children, tone = 'muted' }: { children: React.ReactNode; tone?: Tone }) => <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-5)', padding: '4px 7px', border: `1px solid ${toneColours()[tone]}55`, borderRadius: 5, color: toneColours()[tone], background: `${toneColours()[tone]}12`, fontSize: 'var(--fs-micro)', fontWeight: 800 }}>{children}</span>;

function summarizeFrame(canvas: HTMLCanvasElement): FrameSummary | null {
  const context = canvas.getContext('2d');
  if (!context) return null;
  try {
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
    let hash = 2166136261;
    let count = 0;
    let mean = 0;
    let squared = 0;
    for (let i = 0; i < pixels.length; i += 16) {
      const luminance = (0.299 * (pixels[i] ?? 0) + 0.587 * (pixels[i + 1] ?? 0) + 0.114 * (pixels[i + 2] ?? 0)) / 255;
      mean += luminance;
      squared += luminance * luminance;
      hash ^= pixels[i] ?? 0;
      hash = Math.imul(hash, 16777619);
      count += 1;
    }
    if (!count) return null;
    return {
      fingerprint: `${hash >>> 0}:${canvas.width}x${canvas.height}`,
      variance: Math.max(0, squared / count - (mean / count) ** 2),
      at: performance.now(),
    };
  } catch {
    return null;
  }
}

export const HologramPanel: React.FC<{ degraded?: boolean }> = ({ degraded = false }) => {
  const [state, setState] = useState<'ready' | 'analyzing' | 'approval' | 'degraded'>('ready');
  const [readinessNote, setReadinessNote] = useState('Listening for safe operator requests.');
  // "Analyze state" and "Explain decision" only called setState -- no request was
  // made, so the panel narrated an analysis that never happened. One button that
  // re-reads real readiness replaces two that described nothing.
  const refreshReadiness = () => {
    setState('analyzing');
    api.get('/safe-platform/overview')
      .then((response) => {
        const capabilities = response.data?.capabilities ?? {};
        setReadinessNote(
          capabilities.live_trading === false
            ? 'Supervisor is paper-safe. Consequential actions remain approval-gated.'
            : 'Readiness reported, but live trading is not disabled on this deployment.',
        );
        setState('ready');
      })
      .catch(() => {
        setReadinessNote('Safe platform readiness is unavailable; visual state is informational only.');
        setState('degraded');
      });
  };

  useEffect(() => { if (degraded) return; let active = true; api.get('/safe-platform/overview').then((response) => { if (!active) return; const capabilities = response.data?.capabilities ?? {}; if (capabilities.live_trading === false) setReadinessNote('Supervisor is paper-safe. Consequential actions remain approval-gated.'); }).catch(() => { if (active) { setState('degraded'); setReadinessNote('Safe platform readiness is unavailable; visual state is informational only.'); } }); return () => { active = false; }; }, [degraded]);
  const status = degraded ? 'degraded' : state;
  return <section aria-labelledby="hologram-title" style={{ ...panel, padding: 'var(--space-16)', overflow: 'hidden', position: 'relative' }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}><div><div style={label}>Active visual intelligence</div><h2 id="hologram-title" style={{ margin: '5px 0', color: 'var(--text)', fontSize: 'var(--fs-title)'}}>AI Hologram</h2><p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', margin: 0 }}>A readable system presence driven by readiness and agent state.</p></div><Badge tone={status === 'ready' ? 'green' : status === 'degraded' ? 'amber' : 'blue'}><CircleDot size={10} /> {status.toUpperCase()}</Badge></div><div className="ai-hologram-stage" aria-hidden="true"><div className="ai-hologram-ring ring-one" /><div className="ai-hologram-ring ring-two" /><div className="ai-hologram-core"><Sparkles size={28} /><span>{status === 'ready' ? 'READY' : status === 'analyzing' ? 'ANALYZING' : status === 'approval' ? 'REVIEW' : 'DEGRADED'}</span></div></div><div role="status" aria-live="polite" style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', minHeight: 26 }}>{status === 'ready' && <><CheckCircle2 size={14} color={toneColours().green} /> {readinessNote} No capital action is available from this surface.</>}{status === 'analyzing' && <><Eye size={14} color={toneColours().blue} /> Inspecting authoritative model, risk, and agent evidence.</>}{status === 'approval' && <><ShieldCheck size={14} color={toneColours().amber} /> Waiting for human approval before any permissioned workflow.</>}{status === 'degraded' && <><XCircle size={14} color={toneColours().amber} /> Visual state is available, but authoritative sources need attention.</>}</div><div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-7)', marginTop: 'var(--space-10)' }}><button type="button" onClick={refreshReadiness} style={buttonStyle('#162741')}>Refresh readiness</button><button type="button" onClick={() => setState('ready')} style={buttonStyle('var(--surface)')}>Reset visual</button></div></section>;
};

export const VisionScanner: React.FC = () => {
  const videoRef = useRef<HTMLVideoElement>(null); const streamRef = useRef<MediaStream | null>(null); const [status, setStatus] = useState<'idle' | 'requesting' | 'ready' | 'captured' | 'processing' | 'denied'>('idle'); const [result, setResult] = useState('');
  const triageRef = useRef(new FrameTriage());
  // The stored, revocable record (api/privacy_consent.py), read on mount and
  // after every change. Null until read; unreadable reads as not granted.
  const [consent, setConsent] = useState<CameraConsent | null>(null);
  const refreshConsent = () => { void readCameraConsent().then(setConsent); };
  useEffect(refreshConsent, []);
  const changeConsent = async (grant: boolean) => {
    try {
      if (grant) await grantCameraConsent('session');
      else await revokeCameraConsent();
    } catch {
      setResult(grant ? 'Camera consent could not be recorded, so it is not given.' : 'Withdrawal could not be confirmed; reload to check the stored state.');
    }
    refreshConsent();
  };
  const frameSummaryRef = useRef<FrameSummary | null>(null);
  // The captured frame as base64 JPEG. A ref rather than state: it is not
  // rendered, and putting a megabyte of image data in state would re-render the
  // panel for no reason. Cleared on stop so a frame from a previous session can
  // never be sent against a later scan.
  const frameRef = useRef<string>('');
  const stop = () => { streamRef.current?.getTracks().forEach((track) => track.stop()); streamRef.current = null; if (videoRef.current) videoRef.current.srcObject = null; frameRef.current = ''; frameSummaryRef.current = null; setStatus('idle'); };
  useEffect(() => () => stop(), []);
  const start = async () => { if (!navigator.mediaDevices?.getUserMedia) { setStatus('denied'); return; } setStatus('requesting'); try { const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false }); streamRef.current = stream; if (videoRef.current) { videoRef.current.srcObject = stream; await videoRef.current.play(); } setStatus('ready'); } catch { setStatus('denied'); } };
  // The longest edge we send. A phone hands back a 4K frame; reading a chart
  // off one costs several times the tokens of a downscaled copy and gives the
  // model no detail it can use. Downscaled here, at the edge, so the bytes are
  // never carried across the wire in the first place.
  const MAX_EDGE = 1280;

  /**
   * Capture the frame AND keep it.
   *
   * This previously drew to a `const canvas` that nothing ever read, so the
   * frame was discarded the instant it was taken and `scan()` posted
   * `{ source: 'camera_frame' }` with no image at all. Re-encoding as JPEG
   * rather than PNG also drops the EXIF block a camera would otherwise attach,
   * which carries GPS.
   */
  const capture = () => {
    const video = videoRef.current;
    if (!video) return;
    const srcW = video.videoWidth || 640;
    const srcH = video.videoHeight || 360;
    const scale = Math.min(1, MAX_EDGE / Math.max(srcW, srcH));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(srcW * scale));
    canvas.height = Math.max(1, Math.round(srcH * scale));
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height);
    // `toDataURL` returns `data:image/jpeg;base64,<payload>`. The API wants the
    // payload only — sending the prefix would corrupt the base64 the vendor
    // decodes.
    //
    // It can also throw: a canvas the browser considers tainted refuses to be
    // read back. That must leave the panel usable and honest rather than stuck,
    // so the capture still completes and `scan()` reports that there is no
    // frame — the same shape as every other "we could not do it" path here.
    try {
      const dataUrl = canvas.toDataURL('image/jpeg', 0.8);
      frameRef.current = dataUrl.includes(',') ? dataUrl.slice(dataUrl.indexOf(',') + 1) : '';
      frameSummaryRef.current = summarizeFrame(canvas);
    } catch {
      frameRef.current = '';
      frameSummaryRef.current = null;
    }
    setStatus('captured');
    setResult(
      frameRef.current
        ? 'Frame captured in memory only. Nothing has been uploaded or persisted.'
        : 'The frame could not be read back from the camera. Nothing has been captured.',
    );
  };
  // Two defects lived here (audit D6). The result string was fabricated: the
  // function slept 650ms and declared an interpretation ready, having analysed
  // nothing. And it never ran -- `status` was captured by the closure at render
  // time, so after setStatus('processing') the awaited guard still read the
  // previous value and returned early, jamming the panel on "Processing" with a
  // disabled button for ever.
  //
  // There is no vision analysis backend yet (AI Core plan, Task 13/18). The
  // honest behaviour is to say so rather than to describe a reading nobody took.
  const scan = async () => {
    // Nothing to interpret: don't spend a paid model call to be told so. The
    // server answers `no_frame_supplied` for this case anyway, but the round
    // trip is pure waste and the operator gets the same sentence sooner.
    if (!frameRef.current) {
      setResult('There is no captured frame to scan. Take one first.');
      setStatus('captured');
      return;
    }
    const summary = frameSummaryRef.current;
    if (!summary) {
      setResult('The frame could not be triaged locally, so it was not uploaded.');
      setStatus('captured');
      return;
    }
    // Consent is the stored record, read from the server, not assumed by the
    // button press. The server checks it again before decoding the frame.
    const decision = triageRef.current.consider(summary, { consented: consent?.granted === true });
    if (!decision.send) {
      setResult(`Local triage kept this frame on the device: ${decision.reason}.`);
      setStatus('captured');
      return;
    }
    setStatus('processing');
    try {
      const response = await api.post('/safe-platform/vision/interpret', {
        source: 'camera_frame',
        image_b64: frameRef.current,
        media_type: 'image/jpeg',
      });
      const interpretation = response.data?.interpretation;
      setResult(
        interpretation
          ? `${interpretation} Provenance: camera frame, operator initiated, paper-safe, no trade action.`
          : 'The vision service returned no interpretation. Nothing is inferred from the frame.',
      );
    } catch (error) {
      setResult(describeScanFailure(error));
    } finally {
      setStatus('captured');
    }
  };
  return <section aria-labelledby="scanner-title" style={{ ...panel, padding: 'var(--space-16)' }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}><div><div style={label}>Permission-gated vision</div><h2 id="scanner-title" style={{ margin: '5px 0', color: 'var(--text)', fontSize: 'var(--fs-title)'}}>Camera Scanner</h2><p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', margin: 0 }}>Scan a chart or incident surface for review. Camera frames stay in memory unless explicitly processed.</p></div><Badge tone={status === 'denied' ? 'amber' : status === 'ready' ? 'green' : 'muted'}><Camera size={11} /> {status.toUpperCase()}</Badge></div><div style={{ marginTop: 'var(--space-14)', aspectRatio: '16 / 9', background: 'color-mix(in srgb, var(--info) 1%, var(--bg))', border: '1px solid #273752', borderRadius: 8, overflow: 'hidden', display: 'grid', placeItems: 'center', position: 'relative' }}>{status === 'idle' || status === 'denied' ? <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 'var(--space-20)' }}><ScanLine size={26} /><div style={{ marginTop: 'var(--space-8)' }}>{status === 'denied' ? 'Camera permission denied or unavailable.' : 'Camera is off until you explicitly start it.'}</div></div> : <video ref={videoRef} muted playsInline aria-label="Live camera preview" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />}{status === 'ready' && <div style={{ position: 'absolute', inset: 12, border: '1px solid #42d39288', pointerEvents: 'none' }} />}</div><div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-7)', marginTop: 'var(--space-10)' }}>{(status === 'idle' || status === 'denied') && <button type="button" onClick={start} style={buttonStyle('#162741')}><Play size={13} /> Start camera</button>}{status === 'ready' && <button type="button" onClick={capture} style={buttonStyle('#162741')}><Camera size={13} /> Capture frame</button>}{status === 'captured' && <><button type="button" onClick={scan} style={buttonStyle('#162741')}><Eye size={13} /> Scan captured frame</button><button type="button" onClick={start} style={buttonStyle('var(--surface)')}><RotateCcw size={13} /> Retake</button></>}{status === 'processing' && <button type="button" disabled style={buttonStyle('var(--surface)')}><Pause size={13} /> Processing</button>}{status !== 'idle' && <button type="button" onClick={stop} style={buttonStyle('var(--surface)')}><StopCircle size={13} /> Stop camera</button>}</div>{result && <div role="status" style={{ marginTop: 'var(--space-10)', padding: 'var(--space-10)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.5 }}>{result}</div>}<div aria-label="Camera consent" style={{ marginTop: 'var(--space-10)', padding: 'var(--space-10)', borderRadius: 7, border: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.5 }}><div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-7)', flexWrap: 'wrap' }}><ShieldCheck size={13} aria-hidden="true" /><span>{consent === null ? 'Reading your camera consent…' : consent.granted ? 'Camera consent: given for this session.' : `Camera consent: not given (${consent.reason || 'not recorded'}).`}</span>{consent !== null && (consent.granted ? <button type="button" onClick={() => void changeConsent(false)} style={buttonStyle('var(--surface)')}><XCircle size={13} /> Withdraw consent</button> : <button type="button" onClick={() => void changeConsent(true)} style={buttonStyle('var(--surface)')}><CheckCircle2 size={13} /> Give consent for this session</button>)}</div>{consent?.privacyNote ? <p style={{ margin: 'var(--space-6) 0 0' }}>{consent.privacyNote}</p> : null}</div><div style={{ marginTop: 'var(--space-10)', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>Safety boundary: scan results can explain or document a visual state, but cannot place, modify, or approve trades.</div></section>;
};

/**
 * Accurate copy for a failed scan. By the time this runs the request was
 * attempted, so "nothing has been uploaded" is never said here: it is only
 * true on the paths above that return before `api.post` is called.
 */
export function describeScanFailure(error: unknown): string {
  const response = (error as { response?: { status?: number; data?: { detail?: unknown } } } | null)?.response;
  const status = response?.status;
  const notInterpreted = 'This frame has not been interpreted, and nothing is inferred from it.';
  if (status === undefined) {
    return (
      'The vision service is unavailable from this browser: the request got no response, so it is not known ' +
      `whether the frame reached the server. ${notInterpreted}`
    );
  }
  if (status === 403) {
    return (
      'Camera consent has not been granted for your account, so the server refused the frame before reading it. ' +
      notInterpreted
    );
  }
  if (status === 422) {
    return (
      'The frame was sent to the vision service, but its reading was refused as unreliable, so no reading is ' +
      `reported. ${notInterpreted}`
    );
  }
  if (status === 429) {
    return `Too many vision requests in a short time; the server rate-limited this one. Try again shortly. ${notInterpreted}`;
  }
  if (status === 503) {
    return (
      'The frame was sent, but the vision service is unavailable right now, so it could not be read. ' +
      notInterpreted
    );
  }
  if (status === 400) {
    return `The server could not decode the captured image. ${notInterpreted}`;
  }
  return `The scan request failed (HTTP ${status}). ${notInterpreted}`;
}

export const VisualizationsPanel: React.FC = () => {
  const [active, setActive] = useState('Startup graph');
  const [status, setStatus] = useState<'idle' | 'generating' | 'ready' | 'degraded'>('idle');
  const [sourceNote, setSourceNote] = useState('Select a view to generate from live state.');
  const visualizations = ['Agent topology', 'Risk heatmap', 'Decision trace', 'Model comparison', 'Startup graph', 'Replay timeline'];
  const generate = async (name: string) => { setActive(name); setStatus('generating'); if (name === 'Startup graph') { try { const response = await api.get('/safe-platform/diagnostics/graph'); const nodeCount = response.data?.nodes?.length ?? 0; setSourceNote(`Live diagnostics graph loaded with ${nodeCount} observable nodes. No mutations were performed.`); setStatus('ready'); } catch { setSourceNote('Diagnostics graph unavailable. Showing no generated substitute.'); setStatus('degraded'); } return; } window.setTimeout(() => { setSourceNote(`${name} is a presentation surface; authoritative data source is not connected yet.`); setStatus('degraded'); }, 500); };
  return <section aria-labelledby="visualizations-title" style={{ ...panel, padding: 'var(--space-16)' }}><div style={label}>Generative visual workspace</div><h2 id="visualizations-title" style={{ margin: '5px 0', color: 'var(--text)', fontSize: 'var(--fs-title)'}}>System Visualizations</h2><p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}>Generate readable views from current authoritative data. Unavailable sources remain explicit.</p><div role="status" aria-live="polite" style={{ marginTop: 'var(--space-10)', color: status === 'ready' ? toneColours().green : status === 'degraded' ? toneColours().amber : toneColours().blue, fontSize: 'var(--fs-label)'}}>{status === 'generating' ? `Loading ${active}…` : sourceNote}</div><div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 'var(--space-8)', marginTop: 'var(--space-14)' }}>{visualizations.map((name, index) => <button key={name} type="button" onClick={() => generate(name)} aria-pressed={active === name} style={{ ...buttonStyle(active === name ? '#162f50' : 'var(--surface)'), textAlign: 'left', minHeight: 70 }}><div style={{ color: 'var(--link)', fontWeight: 800 }}>{name}</div><div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 'var(--space-5)' }}>{index === 4 ? 'Live readiness graph' : 'Generate from live state'}</div></button>)}</div></section>;
};

function buttonStyle(background: string): React.CSSProperties { return { display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '8px 10px', border: '1px solid #2c4c7a', borderRadius: 7, background, color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800, cursor: 'pointer' }; }
