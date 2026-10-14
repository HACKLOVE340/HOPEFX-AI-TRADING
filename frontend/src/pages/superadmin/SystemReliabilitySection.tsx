// SystemReliabilitySection.tsx — Super Admin only
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { usePolling } from '../../hooks/usePolling';
import { superadminApi } from '../../hooks/useApi';
import { asArray, extractApiError } from '../../lib/utils';
import { Card, SectionHeader, Button } from '../settings/ui';
import { ActionBanner } from '../../components/ActionBanner';
import { Activity, AlertTriangle, BarChart3, Camera, Check, CheckCircle2, ClipboardList, FlaskConical, Globe, Globe2, Hospital, MapIcon, Microscope, Plug, RefreshCw, Scroll, Search, Settings, TrendingUp, Wrench, X, XCircle, Zap } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

interface Component {
  name: string;
  label: string;
  status: string;
  latency_ms: number;
  detail: string;
  extra: Record<string, unknown>;
  checked_at: string;
}

interface ReliabilityStatus {
  overall: string;
  components: Component[];
  checked_at: string;
  total_components: number;
  ok_count: number;
  warning_count: number;
  error_count: number;
  probe_duration_ms: number;
}

interface SelfTestResult {
  passed: number;
  failed: number;
  total: number;
  results: Array<{ test: string; passed: boolean; status: string; detail: string; duration_ms: number }>;
  duration_ms: number;
  ran_at: string;
}

interface TraceSpan {
  trace_id: string;
  span_id: string;
  name: string;
  timestamp: string;
  duration_ms: number;
  status_code: number;
  path: string;
  method: string;
}

// ── Status colour helper ──────────────────────────────────────────────────────

// Status colours are ROLE tokens, never fixed hexes. The fixed set this replaced
// held up only in the dark theme: on the light ground `#052e16` and `#431407`
// stayed dark while the text over them followed the theme, and the render pass
// read 56 elements on this page at ratios down to 1.1:1 (#23211c on #1e293b).
// Every value below moves with the theme, so the card, the chip and the ink in
// it are legible in both.
function statusColor(s: string): string {
  if (s === 'ok') return 'var(--gain)';
  if (s === 'warning') return 'var(--warn)';
  if (s === 'degraded') return 'var(--degraded)';
  return 'var(--loss)';
}

// A translucent wash composites over whatever the parent happens to be, so the
// same declaration renders one ratio inside a `--surface` card and another inside a
// `--raised` one. `rgb(var(--loss-rgb) / .12)` on the raised ground measured
// **4.16:1** on the rendered dark pass (the `UNKNOWN` chip this function's fallback
// paints) while the identical wash on `--surface` measures 4.49. Pinned to
// `--surface` and clamped to the cap the role's own ink survives in BOTH themes
// (11 % for --loss, 14 % for --gain/--warn; see
// `frontend/src/test/status_palette_tokens.test.ts`, which derives the same cap).
function statusBg(s: string): string {
  if (s === 'ok') return 'color-mix(in srgb, var(--gain) 14%, var(--surface))';
  if (s === 'warning') return 'color-mix(in srgb, var(--warn) 14%, var(--surface))';
  if (s === 'degraded') return 'color-mix(in srgb, var(--warn) 12%, var(--surface))';
  return 'color-mix(in srgb, var(--loss) 11%, var(--surface))';
}

// A token cannot carry a hex alpha suffix (`var(--gain) + '22'` is not a colour),
// so the washes are mixed the way CSS mixes them. A chip mixes onto `--surface`,
// not onto `transparent`: a translucent wash lets the PAGE ground show through, and
// the light page ground is dark enough that a 13% wash of the ink's own hue put the
// chip at 4.25:1 (measured) -- the role inks are already within a few percent of the
// AA floor on the light wells, so the chip must supply its own, lighter surface.
function statusWash(s: string, pct: number): string {
  return `color-mix(in srgb, ${statusColor(s)} ${pct}%, var(--surface))`;
}

function StatusIcon({ status }: { status: string }) {
  if (status === 'ok') return <CheckCircle2 size="1em" aria-hidden />;
  if (status === 'warning') return <AlertTriangle size="1em" aria-hidden />;
  return <XCircle size="1em" aria-hidden />;
}

// ── Component card ────────────────────────────────────────────────────────────

const ComponentCard: React.FC<{
  comp: Component;
  onProbe: (name: string) => void;
  probing: boolean;
}> = ({ comp, onProbe, probing }) => (
  <div style={{
    background: statusBg(comp.status),
    border: `1px solid ${statusWash(comp.status, 20)}`,
    borderRadius: 10,
    padding: '14px 16px',
    display: 'flex',
    flexDirection: 'column',
    gap: 6,
  }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <span style={{ fontWeight: 700, fontSize: 'var(--fs-body)', color: 'var(--text-strong)' }}>
        <StatusIcon status={comp.status} /> {comp.label}
      </span>
      <span style={{
        fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 8px', borderRadius: 6,
        background: statusWash(comp.status, 13), color: statusColor(comp.status),
        border: `1px solid ${statusWash(comp.status, 27)}`,
        textTransform: 'uppercase',
      }}>{comp.status}</span>
    </div>
    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{comp.detail}</div>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 }}>
      {/* F-126 addendum: this latency readout sits on `statusBg(comp.status)`, and for a
          warning component that tile is `color-mix(in srgb, var(--warn) 14%, var(--surface))`.
          `--text-muted` on it measures **4.49:1** in the dark theme (4.13:1 over `--raised`) —
          the rendered dark census caught it at 4.50 on /reliability and /system-reliability
          after the loss-on-loss row was fixed. `--text-dim` is the ink the detail line above
          already uses and reads 6.17:1 here. `--text-faint` measures 3.99:1 at 14 % warn and
          4.43:1 even at 9 %, so it can never be an ink for a role tile in this theme. */}
      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>{comp.latency_ms}ms</span>
      <button
        onClick={() => onProbe(comp.name)}
        disabled={probing}
        style={{
          fontSize: 'var(--fs-label)', padding: '3px 10px', borderRadius: 6, border: '1px solid var(--border-strong)',
          background: 'var(--raised)', color: 'var(--text-dim)', cursor: probing ? 'not-allowed' : 'pointer',
        }}
      >{probing ? '…' : 'Re-probe'}</button>
    </div>
  </div>
);

// ── Trace row ─────────────────────────────────────────────────────────────────

const TraceRow: React.FC<{ span: TraceSpan }> = ({ span }) => (
  <div style={{
    display: 'grid', gridTemplateColumns: '1fr 80px 60px 80px',
    gap: 8, padding: '8px 12px', borderBottom: '1px solid var(--border)',
    fontSize: 'var(--fs-body)', color: 'var(--text-dim)',
  }}>
    <span style={{ color: 'var(--text)', fontFamily: 'monospace', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
      {span.name}
    </span>
    <span style={{ color: span.status_code >= 400 ? 'var(--loss)' : 'var(--gain)' }}>{span.status_code}</span>
    <span>{span.duration_ms}ms</span>
    <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)'}}>{new Date(span.timestamp).toLocaleTimeString()}</span>
  </div>
);

// ── Health Engine Panel ───────────────────────────────────────────────────────

interface HeProbe { name: string; label: string; status: string; latency_ms: number; detail: string; extra?: Record<string, unknown>; checked_at?: string; }
interface HeReport { overall: string; components: HeProbe[]; checked_at: string; probe_duration_ms: number; total_components: number; ok_count: number; warning_count: number; error_count: number; }

const HealthEnginePanel: React.FC = () => {
  const [report, setReport]       = useState<HeReport | null>(null);
  const [history, setHistory]     = useState<HeReport[]>([]);
  const [probes, setProbes]       = useState<string[]>([]);
  const [loading, setLoading]     = useState(false);
  const [probing, setProbing]     = useState<string | null>(null);
  const [probeResult, setProbeResult] = useState<HeProbe | null>(null);
  const [tab, setTab]             = useState<'report' | 'history' | 'probes'>('report');
  const [customUrl, setCustomUrl] = useState('');
  const [customName, setCustomName] = useState('');
  const [registerMsg, setRegisterMsg] = useState('');
  // Operator actions on this panel used to fail silently: the spinner stopped and
  // nothing else happened, which reads as success.
  const [panelMsg, setPanelMsg] = useState('');
  const [panelOk, setPanelOk]   = useState(true);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [r, p, h] = await Promise.allSettled([
        superadminApi.healthEngineStatus(),
        superadminApi.healthEngineProbes(),
        superadminApi.healthEngineHistory(5),
      ]);
      if (!mountedRef.current) return;
      if (r.status === 'fulfilled') setReport(r.value.data as HeReport);
      if (p.status === 'fulfilled') setProbes((p.value.data as { probes: string[] }).probes ?? []);
      if (h.status === 'fulfilled') setHistory((h.value.data as { entries: HeReport[] }).entries ?? []);
      // allSettled never rejects, so a failed sub-fetch would otherwise leave the
      // panel showing stale or empty data as though it were current.
      if (r.status === 'rejected' || p.status === 'rejected' || h.status === 'rejected') {
        setPanelOk(false);
        setPanelMsg('Some health data could not be loaded — this view may be incomplete.');
      } else {
        setPanelMsg('');
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setPanelOk(false);
      setPanelMsg(extractApiError(err, 'Could not load health engine status.'));
    }
    finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const runProbe = async (name: string) => {
    setProbing(name); setProbeResult(null);
    try {
      const res = await superadminApi.healthEngineRunProbe(name);
      setProbeResult(res.data as HeProbe);
      setPanelMsg('');
    } catch (err) {
      setPanelOk(false);
      setPanelMsg(extractApiError(err, `Probe "${name}" did not run.`));
    }
    finally { setProbing(null); }
  };

  const runAllProbes = async () => {
    setLoading(true);
    try {
      await superadminApi.healthEngineRun([]);
      await load();
    } catch (err) {
      setPanelOk(false);
      setPanelMsg(extractApiError(err, 'Probes did not run — results below are unchanged.'));
    }
    finally { setLoading(false); }
  };

  const registerProbe = async () => {
    if (!customName.trim() || !customUrl.trim()) return;
    setRegisterMsg('');
    try {
      await superadminApi.healthEngineRegister({ name: customName.trim(), label: customName.trim(), url: customUrl.trim() });
      setRegisterMsg(`Probe "${customName}" registered`);
      setCustomName(''); setCustomUrl('');
      load();
    } catch (err) {
      setPanelOk(false);
      setRegisterMsg(extractApiError(err, 'Registration failed'));
    }
  };

  const statusColor = (s: string) =>
    s === 'ok' ? 'var(--gain)' : s === 'warning' || s === 'degraded' ? 'var(--warn)' : 'var(--loss)';

  const overallColor = report ? statusColor(report.overall) : 'var(--text-muted)';

  const HTABS = [
    { id: 'report',  label: 'Live Report', icon: BarChart3 },
    { id: 'history', label: 'History', icon: Scroll },
    { id: 'probes',  label: 'Probes', icon: Settings },
  ] as const;

  return (
    <Card>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16, flexWrap: 'wrap', gap: 10 }}>
        <div>
          <SectionHeader icon={<Hospital size={18} aria-hidden />} title="Auto-Discovering Health Engine" />
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 4 }}>
            {report ? `${report.total_components} components probed in ${report.probe_duration_ms}ms` : 'Probes all registered components concurrently'}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {report && (
            <div style={{ padding: '6px 14px', borderRadius: 20, background: overallColor + '22', border: `1px solid ${overallColor}44`, fontSize: 'var(--fs-body)', fontWeight: 700, color: overallColor }}>
              {report.overall.toUpperCase()}
            </div>
          )}
          <Button onClick={runAllProbes} disabled={loading} size="sm" variant="primary">{loading ? '…' : '▶ Run All Probes'}</Button>
          <Button onClick={load} disabled={loading} size="sm" variant="secondary">{loading ? '…' : '↻ Refresh'}</Button>
        </div>
      </div>

      {/* KPI row */}
      {report && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, marginBottom: 16 }}>
          {[
            { label: 'Total', value: report.total_components, color: 'var(--text-muted)' },
            { label: 'OK', value: report.ok_count, color: 'var(--gain)' },
            { label: 'Warnings', value: report.warning_count, color: 'var(--warn)' },
            { label: 'Errors', value: report.error_count, color: 'var(--loss)' },
          ].map(m => (
            <div key={m.label} style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 0', textAlign: 'center' }}>
              <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: m.color }}>{m.value}</div>
              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', marginTop: 2 }}>{m.label}</div>
            </div>
          ))}
        </div>
      )}

      {/* Sub-tabs */}
      <div style={{ display: 'flex', gap: 6, marginBottom: 16, flexWrap: 'wrap' }}>
        {HTABS.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)} style={{
            padding: '5px 12px', borderRadius: 6, border: 'none', cursor: 'pointer', fontSize: 'var(--fs-body)',
            fontWeight: tab === t.id ? 700 : 500,
            background: tab === t.id ? 'var(--accent-soft)' : 'var(--raised)',
            color: tab === t.id ? 'var(--link)' : 'var(--text-dim)',
          }}><t.icon size="1em" aria-hidden /> {t.label}</button>
        ))}
      </div>

      {/* Live Report */}
      {tab === 'report' && report && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {report.components.map(c => (
            <div key={c.name} style={{
              display: 'flex', alignItems: 'center', gap: 12, padding: '9px 14px', borderRadius: 8,
              background: 'var(--surface)', border: `1px solid ${statusColor(c.status)}22`,
            }}>
              <div style={{ width: 8, height: 8, borderRadius: '50%', background: statusColor(c.status), flexShrink: 0 }} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{c.label}</span>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{c.latency_ms}ms</span>
                    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: statusColor(c.status), textTransform: 'uppercase' }}>{c.status}</span>
                    <Button onClick={() => runProbe(c.name)} disabled={probing === c.name} size="sm" variant="secondary" style={{ padding: '2px 8px', fontSize: 'var(--fs-label)'}}>
                      {probing === c.name ? '…' : '▶'}
                    </Button>
                  </div>
                </div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.detail}</div>
              </div>
            </div>
          ))}
          {probeResult && (
            <div style={{ marginTop: 8, padding: '12px 14px', borderRadius: 8, background: 'var(--surface)', border: `1px solid ${statusColor(probeResult.status)}44` }}>
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--link)', marginBottom: 6 }}>Single probe result: {probeResult.label}</div>
              <div style={{ fontSize: 'var(--fs-body)', color: statusColor(probeResult.status), fontWeight: 700 }}>{probeResult.status.toUpperCase()} — {probeResult.detail}</div>
              {probeResult.extra && Object.keys(probeResult.extra).length > 0 && (
                <pre style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 6, overflow: 'auto', maxHeight: 120 }}>
                  {JSON.stringify(probeResult.extra, null, 2)}
                </pre>
              )}
            </div>
          )}
        </div>
      )}

      {/* History */}
      {tab === 'history' && (
        <>
          {history.length === 0 && <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No history yet. Run the health engine first.</div>}
          {history.map((h, i) => (
            <div key={i} style={{ padding: '10px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)', marginBottom: 6 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: statusColor(h.overall) }}>{h.overall.toUpperCase()}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{h.checked_at}</span>
              </div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 4 }}>
                {h.total_components} components — <CheckCircle2 size="1em" aria-hidden /> {h.ok_count} OK / <AlertTriangle size="1em" aria-hidden /> {h.warning_count} warn / <XCircle size="1em" aria-hidden /> {h.error_count} err — {h.probe_duration_ms}ms
              </div>
            </div>
          ))}
        </>
      )}

      {/* Probes management */}
      {tab === 'probes' && (
        <>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 12 }}>
            {probes.length} probes registered. Add a custom HTTP probe below.
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 16 }}>
            {probes.map(p => (
              <span key={p} style={{ fontSize: 'var(--fs-label)', padding: '3px 8px', borderRadius: 4, background: 'var(--raised)', color: 'var(--text-dim)', fontFamily: 'monospace' }}>{p}</span>
            ))}
          </div>
          <div style={{ padding: '14px 16px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border-strong)' }}>
            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 10 }}>Register Custom HTTP Probe</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
              <input type="text" value={customName} onChange={e => setCustomName(e.target.value)}
                aria-label="Probe name" placeholder="probe-name"
                style={{ flex: 1, minWidth: 120, padding: '7px 10px', background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}} />
              <input type="text" value={customUrl} onChange={e => setCustomUrl(e.target.value)}
                aria-label="Probe health-check URL" placeholder="https://service/health"
                style={{ flex: 2, minWidth: 200, padding: '7px 10px', background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}} />
              <Button onClick={registerProbe} disabled={!customName.trim() || !customUrl.trim()} size="sm">Register</Button>
            </div>
            {registerMsg && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{registerMsg}</div>}
            <ActionBanner message={panelMsg} ok={panelOk} onDismiss={() => setPanelMsg('')} />
          </div>
        </>
      )}
    </Card>
  );
};

// ── Diagnostics Panel ─────────────────────────────────────────────────────────

const DiagnosticsPanel: React.FC = () => {
  const [summary, setSummary] = useState<Record<string, unknown> | null>(null);
  const [report, setReport]   = useState<Record<string, unknown> | null>(null);
  const [checks, setChecks]   = useState<Array<{ name: string; description: string }>>([]);
  const [remLog, setRemLog]   = useState<Array<Record<string, unknown>>>([]);
  const [latestResults, setLatestResults] = useState<Record<string, unknown>[]>([]);
  const [running, setRunning] = useState(false);
  const [remediating, setRemediating] = useState(false);
  const [runningCheck, setRunningCheck] = useState<string | null>(null);
  const [checkResult, setCheckResult] = useState<Record<string, unknown> | null>(null);
  const [msg, setMsg]         = useState('');
  // Outcome tracked explicitly — this banner rendered the same neutral grey for a
  // completed remediation and a failed one.
  const [msgOk, setMsgOk]     = useState(true);
  const [tab, setTab]         = useState<'summary' | 'report' | 'checks' | 'results' | 'remediation'>('summary');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    try {
      const [s, c, r, results] = await Promise.allSettled([
        superadminApi.diagnosticsSummary(),
        superadminApi.diagnosticsChecks(),
        superadminApi.diagnosticsRemediationLog(20),
        superadminApi.diagnosticsResults(),
      ]);
      if (!mountedRef.current) return;
      if (s.status === 'fulfilled') setSummary(s.value.data);
      if (c.status === 'fulfilled') setChecks(c.value.data.checks ?? []);
      if (r.status === 'fulfilled') setRemLog(r.value.data.entries ?? []);
      if (results.status === 'fulfilled') {
        const d = results.value.data as { results?: Record<string, unknown>[] } | Record<string, unknown>[];
        setLatestResults(Array.isArray(d) ? d : (d as { results?: Record<string, unknown>[] }).results ?? []);
      }
      if ([s, c, r, results].some((x) => x.status === 'rejected')) {
        setMsgOk(false);
        setMsg('Some diagnostics could not be loaded — this view may be incomplete.');
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setMsgOk(false);
      setMsg(extractApiError(err, 'Could not load diagnostics.'));
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const runFull = async () => {
    setRunning(true); setMsg(''); setMsgOk(true);
    try {
      await superadminApi.diagnosticsRun();
      setMsgOk(true);
      setMsg('Diagnostic run started — fetching results in 5s…');
      setTimeout(async () => {
        const res = await superadminApi.diagnosticsReport();
        setReport(res.data);
        load();
        setMsg('');
      }, 5000);
    } catch (err) {
      setMsgOk(false);
      setMsg(extractApiError(err, 'Failed to start diagnostic run'));
    }
    finally { setRunning(false); }
  };

  const remediate = async () => {
    setRemediating(true); setMsg(''); setMsgOk(true);
    try {
      const res = await superadminApi.diagnosticsRemediate();
      setMsgOk(true);
      setMsg(`Remediation complete — ${res.data.actions_taken} action(s) taken`);
      load();
    } catch (err) {
      setMsgOk(false);
      setMsg(extractApiError(err, 'Remediation failed — no actions were taken.'));
    }
    finally { setRemediating(false); }
  };

  const runCheck = async (name: string) => {
    setRunningCheck(name); setCheckResult(null);
    try {
      const res = await superadminApi.diagnosticsRunCheck(name);
      setCheckResult(res.data);
      setMsgOk(true);
    } catch (err) {
      setMsgOk(false);
      setMsg(extractApiError(err, `Check "${name}" did not run.`));
    }
    finally { setRunningCheck(null); }
  };

  const score = summary ? Number(summary.health_score ?? 0) : null;
  const scoreColor = score === null ? 'var(--text-muted)' : score >= 90 ? 'var(--gain)' : score >= 70 ? 'var(--warn)' : 'var(--loss)';

  const DTABS = [
    { id: 'summary',     label: 'Summary', icon: BarChart3 },
    { id: 'report',      label: 'Report', icon: ClipboardList },
    { id: 'results',     label: 'Results', icon: Search },
    { id: 'checks',      label: 'Run Check', icon: Search },
    { id: 'remediation', label: 'Remediation Log', icon: Wrench },
  ] as const;

  return (
    <Card>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16, flexWrap: 'wrap', gap: 10 }}>
        <SectionHeader icon={<Microscope size={18} aria-hidden />} title="Platform Diagnostics Engine" />
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Button onClick={runFull} disabled={running} size="sm">{running ? 'Running…' : '▶ Run All Checks'}</Button>
          <Button onClick={remediate} disabled={remediating} variant="secondary" size="sm">{remediating ? 'Remediating…' : <><Wrench size="1em" aria-hidden /> Auto-Remediate</>}</Button>
          <Button onClick={load} variant="secondary" size="sm">↻</Button>
        </div>
      </div>

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      {/* Sub-tabs */}
      <div style={{ display: 'flex', gap: 6, marginBottom: 16, flexWrap: 'wrap' }}>
        {DTABS.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)} style={{
            padding: '5px 12px', borderRadius: 6, border: 'none', cursor: 'pointer', fontSize: 'var(--fs-body)',
            fontWeight: tab === t.id ? 700 : 500,
            background: tab === t.id ? 'var(--accent-soft)' : 'var(--raised)',
            color: tab === t.id ? 'var(--link)' : 'var(--text-dim)',
          }}><t.icon size="1em" aria-hidden /> {t.label}</button>
        ))}
      </div>

      {tab === 'summary' && summary && (
        <>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
            {[
              { label: 'Health Score', value: score !== null ? `${score}%` : '—', color: scoreColor },
              { label: 'Total Checks', value: String(summary.total_checks ?? 0), color: 'var(--text-muted)' },
              { label: 'OK', value: String((summary.counts as Record<string,number>)?.ok ?? 0), color: 'var(--gain)' },
              { label: 'Warnings', value: String((summary.counts as Record<string,number>)?.warning ?? 0), color: 'var(--warn)' },
              { label: 'Errors', value: String((summary.counts as Record<string,number>)?.error ?? 0), color: 'var(--loss)' },
              { label: 'Critical', value: String((summary.counts as Record<string,number>)?.critical ?? 0), color: 'var(--loss)' },
              { label: 'Healer Running', value: summary.healer_running ? 'YES' : 'NO', color: summary.healer_running ? 'var(--gain)' : 'var(--loss)' },
              { label: 'Drift Events', value: String(summary.healer_drift_events ?? 0), color: 'var(--warn)' },
              { label: 'Patches Applied', value: String(summary.healer_patches_applied ?? 0), color: 'var(--focus)' },
            ].map(m => (
              <div key={m.label} style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: m.color }}>{m.value}</div>
                <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 2, textTransform: 'uppercase' }}>{m.label}</div>
              </div>
            ))}
          </div>
          {Array.isArray(summary.top_issues) && summary.top_issues.length > 0 && (
            <div>
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: 8 }}>Top Issues</div>
              {(summary.top_issues as Array<Record<string,string>>).map((issue, i) => (
                <div key={i} style={{ padding: '10px 14px', borderRadius: 8, background: 'var(--raised)', border: '1px solid var(--loss)', marginBottom: 6 }}>
                  <div style={{ fontWeight: 600, fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>{issue.check_name}</div>
                  <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 4 }}>{issue.message}</div>
                  {issue.remediation && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 4 }}>Fix: {issue.remediation}</div>}
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'report' && (
        <>
          {!report && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>No report loaded. Run diagnostics first.</div>}
          {report && (
            <>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 12 }}>Completed: {String(report.completed_at ?? 'N/A')}</div>
              {(report.results as Array<Record<string,string>> ?? []).map((r, i) => (
                <div key={i} style={{
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  padding: '8px 12px', borderRadius: 6, marginBottom: 4,
                  background: r.status === 'ok' ? 'var(--gain)' : r.status === 'warning' ? 'color-mix(in srgb, var(--warn) 12%, var(--surface))' : 'var(--loss)',
                  border: `1px solid ${r.status === 'ok' ? 'color-mix(in srgb, var(--gain) 14%, var(--surface))' : r.status === 'warning' ? 'rgb(var(--warn-rgb) / 0.2)' : 'color-mix(in srgb, var(--loss) 11%, var(--surface))'}`,
                }}>
                  <div>
                    <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{r.check_name}</span>
                    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{r.message}</div>
                    {r.remediation && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Fix: {r.remediation}</div>}
                  </div>
                  <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase', flexShrink: 0, marginLeft: 12,
                    color: r.status === 'ok' ? 'var(--gain)' : r.status === 'warning' ? 'var(--warn)' : 'var(--loss)' }}>
                    {r.status}
                  </span>
                </div>
              ))}
            </>
          )}
        </>
      )}

      {tab === 'results' && (
        <>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 12 }}>
            Latest diagnostic run results from the backend store ({latestResults.length} entries).
          </div>
          {latestResults.length === 0 && (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No results available. Run diagnostics first.</div>
          )}
          {latestResults.map((r, i) => {
            const status = String(r.status ?? r.result ?? 'unknown');
            const statusColor = status === 'ok' || status === 'pass' ? 'var(--gain)'
              : status === 'warning' || status === 'warn' ? 'var(--warn)' : 'var(--loss)';
            return (
              <div key={i} style={{
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                padding: '8px 12px', borderRadius: 6, marginBottom: 4,
                background: 'var(--raised)', border: `1px solid ${statusColor}22`,
              }}>
                <div>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>
                    {String(r.check_name ?? r.name ?? `Check ${i + 1}`)}
                  </span>
                  {Boolean(r.message) && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{String(r.message as string)}</div>}
                  {Boolean(r.duration_ms) && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Duration: {String(r.duration_ms as number)}ms</div>}
                </div>
                <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase', flexShrink: 0, marginLeft: 12, color: statusColor }}>
                  {status}
                </span>
              </div>
            );
          })}
        </>
      )}

      {tab === 'checks' && (
        <>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 12 }}>Run a single diagnostic check and see results immediately.</div>
          {checkResult && (
            <div style={{ padding: '12px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border-strong)', marginBottom: 12 }}>
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--link)', marginBottom: 8 }}>Result: {String(checkResult.check_name)}</div>
              {(checkResult.results as Array<Record<string,string>> ?? []).map((r, i) => (
                <div key={i} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 4 }}>
                  <span style={{ fontWeight: 700, color: r.status === 'ok' ? 'var(--gain)' : r.status === 'warning' ? 'var(--warn)' : 'var(--loss)' }}>[{r.status}]</span>
                  {' '}{r.message}
                </div>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {checks.map(c => (
              <div key={c.name} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)' }}>
                <div>
                  <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)', fontFamily: 'monospace' }}>{c.name}</div>
                  <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{c.description}</div>
                </div>
                <Button onClick={() => runCheck(c.name)} disabled={runningCheck === c.name} size="sm" variant="secondary">
                  {runningCheck === c.name ? '…' : '▶ Run'}
                </Button>
              </div>
            ))}
          </div>
        </>
      )}

      {tab === 'remediation' && (
        <>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 12 }}>Auto-remediation actions taken by the diagnostics engine.</div>
          {remLog.length === 0 && <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No remediation actions recorded yet.</div>}
          {remLog.map((entry, i) => (
            <div key={i} style={{ padding: '10px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)', marginBottom: 6 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{String(entry.action ?? entry.type ?? 'action')}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{String(entry.timestamp ?? entry.taken_at ?? '')}</span>
              </div>
              {entry.detail != null && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 4 }}>{String(entry.detail)}</div>}
              {entry.check_name != null && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>Check: {String(entry.check_name)}</div>}
            </div>
          ))}
        </>
      )}
    </Card>
  );
};

// ── Routes Panel ──────────────────────────────────────────────────────────────

const RoutesPanel: React.FC = () => {
  const [routes, setRoutes] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter]   = useState('');
  // An empty route list and an unreachable endpoint looked identical.
  const [loadErr, setLoadErr] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await superadminApi.reliabilityRoutes();
      if (!mountedRef.current) return;
      setLoadErr('');
      setRoutes(asArray(res.data, 'routes'));
    } catch (err) {
      if (!mountedRef.current) return;
      setLoadErr(extractApiError(err, 'Could not load the route inventory.'));
    }
    finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const filtered = routes.filter(r =>
    !filter || String(r.path ?? '').toLowerCase().includes(filter.toLowerCase()) ||
    String(r.methods ?? '').toLowerCase().includes(filter.toLowerCase())
  );

  const methodColor = (m: string) => {
    const upper = m.toUpperCase();
    if (upper === 'GET')    return 'var(--gain)';
    if (upper === 'POST')   return 'var(--link)';
    if (upper === 'PUT' || upper === 'PATCH') return 'var(--warn)';
    if (upper === 'DELETE') return 'var(--loss)';
    return 'var(--text-muted)';
  };

  return (
    <Card>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <SectionHeader icon={<MapIcon size={18} aria-hidden />} title="API Route Inventory" />
        <Button onClick={load} disabled={loading} variant="secondary" size="sm">{loading ? '…' : '↻'}</Button>
      </div>
      <ActionBanner message={loadErr} ok={false} onDismiss={() => setLoadErr('')} />
      <div style={{ marginBottom: 12 }}>
        <input aria-label="Filter by path or method"
          type="text" value={filter} onChange={e => setFilter(e.target.value)}
          placeholder="Filter by path or method…"
          style={{ width: '100%', padding: '8px 12px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' }}
        />
      </div>
      <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 8 }}>{filtered.length} routes{filter ? ` matching "${filter}"` : ''}</div>
      <div style={{ maxHeight: 500, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 4 }}>
        {filtered.map((r, i) => (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 12px', borderRadius: 6, background: 'var(--surface)', border: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
              {(Array.isArray(r.methods) ? r.methods : [String(r.methods ?? 'GET')]).map((m: string) => (
                <span key={m} style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 6px', borderRadius: 4, background: methodColor(m) + '22', color: methodColor(m), border: `1px solid ${methodColor(m)}44` }}>
                  {m}
                </span>
              ))}
            </div>
            <span style={{ fontFamily: 'monospace', fontSize: 'var(--fs-body)', color: 'var(--text)', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {String(r.path ?? '')}
            </span>
            {r.tags != null && (
              <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', flexShrink: 0 }}>{String(r.tags)}</span>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
};

// ── Validate Panel ────────────────────────────────────────────────────────────

const ValidatePanel: React.FC = () => {
  const [key, setKey]           = useState('');
  const [result, setResult]     = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading]   = useState(false);
  const [toggleKey, setToggleKey]       = useState('');
  const [toggleExpected, setToggleExpected] = useState('');
  const [toggleResult, setToggleResult] = useState<Record<string, unknown> | null>(null);
  const [toggleLoading, setToggleLoading] = useState(false);
  // A failed validation returned no result and no message, which reads as "no
  // problems found" on a panel whose whole job is to report problems.
  const [validateErr, setValidateErr] = useState('');

  const validate = async () => {
    if (!key.trim()) return;
    setLoading(true); setResult(null);
    try {
      const res = await superadminApi.reliabilityValidate(key.trim());
      setResult(res.data);
      setValidateErr('');
    } catch (err) {
      setValidateErr(extractApiError(err, `Could not validate "${key.trim()}" — no result was returned.`));
    }
    finally { setLoading(false); }
  };

  const validateToggle = async () => {
    if (!toggleKey.trim()) return;
    setToggleLoading(true); setToggleResult(null);
    try {
      let parsed: unknown = toggleExpected;
      try { parsed = JSON.parse(toggleExpected); } catch { /* keep as string */ }
      const res = await superadminApi.reliabilityValidateToggle(toggleKey.trim(), parsed);
      setToggleResult(res.data);
      setValidateErr('');
    } catch (err) {
      setValidateErr(extractApiError(err, `Could not validate toggle "${toggleKey.trim()}".`));
    }
    finally { setToggleLoading(false); }
  };

  const layerColor = (layer: Record<string, unknown>) => {
    if (layer.error) return 'var(--loss)';
    if (layer.match) return 'var(--gain)';
    if (layer.found) return 'var(--warn)';
    return 'var(--text-muted)';
  };

  return (
    <>
      <Card>
        <SectionHeader icon={<CheckCircle2 size={18} aria-hidden />} title="Setting Persistence Validator" />
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>
          Verify that a config key is correctly persisted across Redis, config store, and app state.
        </p>
        <ActionBanner message={validateErr} ok={false} onDismiss={() => setValidateErr('')} />
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
          <div style={{ flex: 1, minWidth: 200 }}>
            <label id="superadmin-systemreliabilitysect-config-key-label" htmlFor="superadmin-systemreliabilitysect-config-key" style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>Config Key</label>
            <input id="superadmin-systemreliabilitysect-config-key" aria-labelledby="superadmin-systemreliabilitysect-config-key-label" type="text" value={key} onChange={e => setKey(e.target.value)} placeholder="e.g. maintenance_mode"
              style={{ width: '100%', padding: '8px 12px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' }} />
          </div>
          <div style={{ alignSelf: 'flex-end' }}>
            <Button onClick={validate} disabled={loading || !key.trim()} size="sm">{loading ? '…' : <><Search size="1em" aria-hidden /> Validate</>}</Button>
          </div>
        </div>
        {result && (
          <div style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '14px 16px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
              <span style={{ fontWeight: 700, fontSize: 'var(--fs-body)', color: 'var(--text-strong)' }}>Key: <code style={{ color: 'var(--link)' }}>{String(result.key)}</code></span>
              <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: result.consistent ? 'var(--gain)' : 'var(--loss)' }}>
                {result.consistent ? <><CheckCircle2 size="1em" aria-hidden /> Consistent</> : <><XCircle size="1em" aria-hidden /> Inconsistent</>}
              </span>
            </div>
            {Object.entries(result.layers as Record<string, Record<string, unknown>> ?? {}).map(([layer, info]) => (
              <div key={layer} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 10px', borderRadius: 6, background: 'var(--raised)', marginBottom: 4 }}>
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', fontFamily: 'monospace' }}>{layer}</span>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  {info.error ? (
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)' }}>Error: {String(info.error)}</span>
                  ) : (
                    <>
                      <span style={{ fontSize: 'var(--fs-label)', color: info.found ? 'var(--gain)' : 'var(--text-muted)' }}>{info.found ? 'Found' : 'Not found'}</span>
                      {info.found && <span style={{ fontSize: 'var(--fs-label)', color: layerColor(info) }}>{info.match ? <><Check size="1em" aria-hidden /> Match</> : <><X size="1em" aria-hidden /> Mismatch</>}</span>}
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card>
        <SectionHeader icon={<RefreshCw size={18} aria-hidden />} title="Toggle End-to-End Validator" />
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>
          After changing a toggle or setting, verify the new value is correctly persisted end-to-end.
        </p>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
          <div style={{ flex: 1, minWidth: 160 }}>
            <label id="superadmin-systemreliabilitysect-config-key-2-label" htmlFor="superadmin-systemreliabilitysect-config-key-2" style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>Config Key</label>
            <input id="superadmin-systemreliabilitysect-config-key-2" aria-labelledby="superadmin-systemreliabilitysect-config-key-2-label" type="text" value={toggleKey} onChange={e => setToggleKey(e.target.value)} placeholder="e.g. maintenance_mode"
              style={{ width: '100%', padding: '8px 12px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' }} />
          </div>
          <div style={{ flex: 1, minWidth: 120 }}>
            <label id="superadmin-systemreliabilitysect-expected-value-label" htmlFor="superadmin-systemreliabilitysect-expected-value" style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>Expected Value</label>
            <input id="superadmin-systemreliabilitysect-expected-value" aria-labelledby="superadmin-systemreliabilitysect-expected-value-label" type="text" value={toggleExpected} onChange={e => setToggleExpected(e.target.value)} placeholder="true / false / 42"
              style={{ width: '100%', padding: '8px 12px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' }} />
          </div>
          <div style={{ alignSelf: 'flex-end' }}>
            <Button onClick={validateToggle} disabled={toggleLoading || !toggleKey.trim()} size="sm">{toggleLoading ? '…' : <><CheckCircle2 size="1em" aria-hidden /> Verify</>}</Button>
          </div>
        </div>
        {toggleResult && (
          <div style={{ background: 'var(--surface)', border: `1px solid ${toggleResult.consistent ? 'var(--gain)' : 'var(--loss)'}44`, borderRadius: 8, padding: '14px 16px' }}>
            <div style={{ fontWeight: 700, fontSize: 'var(--fs-body)', color: toggleResult.consistent ? 'var(--gain)' : 'var(--loss)', marginBottom: 8 }}>
              {toggleResult.consistent ? <><CheckCircle2 size="1em" aria-hidden /> Value persisted correctly across all layers</> : <><XCircle size="1em" aria-hidden /> Inconsistency detected — value may not have saved</>}
            </div>
            {Object.entries(toggleResult.layers as Record<string, Record<string, unknown>> ?? {}).map(([layer, info]) => (
              <div key={layer} style={{ display: 'flex', justifyContent: 'space-between', padding: '5px 10px', borderRadius: 6, background: 'var(--raised)', marginBottom: 4 }}>
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', fontFamily: 'monospace' }}>{layer}</span>
                <span style={{ fontSize: 'var(--fs-label)', color: info.match ? 'var(--gain)' : info.error ? 'var(--loss)' : 'var(--warn)' }}>
                  {info.error ? `Error: ${String(info.error)}` : info.match ? <><Check size="1em" aria-hidden /> {JSON.stringify(info.value)}</> : <><X size="1em" aria-hidden /> got {JSON.stringify(info.value)}</>}
                </span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </>
  );
};

// ── Main component ────────────────────────────────────────────────────────────

const SystemReliabilitySection: React.FC = () => {
  const [status, setStatus] = useState<ReliabilityStatus | null>(null);
  const [components, setComponents] = useState<Record<string, unknown>[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [probingComp, setProbingComp] = useState<string | null>(null);
  const [selfTest, setSelfTest] = useState<SelfTestResult | null>(null);
  const [selfTestRunning, setSelfTestRunning] = useState(false);
  const [traces, setTraces] = useState<TraceSpan[]>([]);
  const [tracesLoading, setTracesLoading] = useState(false);
  const [traceTestRunning, setTraceTestRunning] = useState(false);
  const [traceTestResult, setTraceTestResult] = useState<Record<string, unknown> | null>(null);
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null);
  const [envAudit, setEnvAudit] = useState<Record<string, unknown> | null>(null);
  const [statusHistory, setStatusHistory] = useState<Record<string, unknown>[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  // Load failures are kept per-panel: an empty list because the fetch failed must
  // never render as an empty list because there is nothing to show.
  const [tracesErr, setTracesErr] = useState('');
  const [metricsErr, setMetricsErr] = useState('');
  const [envErr, setEnvErr] = useState('');
  const [historyErr, setHistoryErr] = useState('');
  const [activeTab, setActiveTab] = useState<'components' | 'health-engine' | 'traces' | 'selftest' | 'env' | 'metrics' | 'diagnostics' | 'routes' | 'validate' | 'history'>('components');
  const [error, setError] = useState<string | null>(null);
  const [lastRefresh, setLastRefresh] = useState<string | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const fetchStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statusRes, compRes] = await Promise.allSettled([
        superadminApi.reliabilityStatus(),
        superadminApi.reliabilityComponents(),
      ]);
      if (!mountedRef.current) return;
      if (statusRes.status === 'fulfilled') {
        setStatus(statusRes.value.data);
        setLastRefresh(new Date().toLocaleTimeString());
      } else {
        setError(extractApiError(statusRes.reason, 'Failed to fetch reliability status'));
      }
      if (compRes.status === 'fulfilled') {
        const d = compRes.value.data as { components?: Record<string, unknown>[] } | Record<string, unknown>[];
        setComponents(Array.isArray(d) ? d : (d as { components?: Record<string, unknown>[] }).components ?? []);
      }
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  const fetchTraces = useCallback(async () => {
    setTracesLoading(true);
    try {
      const res = await superadminApi.reliabilityTraces(50);
      if (!mountedRef.current) return;
      setTraces(res.data.spans || []);
      setTracesErr('');
    } catch (e) {
      if (mountedRef.current) setTracesErr(extractApiError(e, 'Failed to load trace spans'));
    } finally {
      if (mountedRef.current) setTracesLoading(false);
    }
  }, []);

  const fetchMetrics = useCallback(async () => {
    try {
      const res = await superadminApi.reliabilityMetrics();
      if (!mountedRef.current) return;
      setMetrics(res.data);
      setMetricsErr('');
    } catch (e) {
      if (mountedRef.current) setMetricsErr(extractApiError(e, 'Failed to load metrics'));
    }
  }, []);

  const fetchEnv = useCallback(async () => {
    try {
      const res = await superadminApi.reliabilityEnv();
      if (!mountedRef.current) return;
      setEnvAudit(res.data);
      setEnvErr('');
    } catch (e) {
      if (mountedRef.current) setEnvErr(extractApiError(e, 'Failed to load environment audit'));
    }
  }, []);

  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const res = await superadminApi.reliabilityHistory(100);
      if (!mountedRef.current) return;
      setStatusHistory(res.data.history || []);
      setHistoryErr('');
    } catch (e) {
      if (mountedRef.current) setHistoryErr(extractApiError(e, 'Failed to load status history'));
    } finally {
      if (mountedRef.current) setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchStatus();
    fetchTraces();
    fetchMetrics();
    fetchEnv();
    fetchHistory();
  }, [fetchStatus, fetchTraces, fetchMetrics, fetchEnv, fetchHistory]);

  // Refresh live data every 30s — pauses when tab is hidden
  usePolling(() => {
    fetchStatus();
    fetchTraces();
    fetchMetrics();
    fetchHistory();
  }, 30_000);

  const handleProbe = async (component: string) => {
    setProbingComp(component);
    try {
      const res = await superadminApi.reliabilityProbe(component);
      setStatus((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          components: prev.components.map((c) =>
            c.name === component
              ? { ...c, status: res.data.status, latency_ms: res.data.latency_ms, detail: res.data.detail }
              : c
          ),
        };
      });
    } catch {
      // non-fatal
    } finally {
      setProbingComp(null);
    }
  };

  const handleSelfTest = async () => {
    setSelfTestRunning(true);
    setSelfTest(null);
    try {
      const res = await superadminApi.reliabilitySelfTest();
      setSelfTest(res.data);
    } catch (e: unknown) {
      setError(extractApiError(e, 'Self-test failed'));
    } finally {
      setSelfTestRunning(false);
    }
  };

  const handleTraceTest = async () => {
    setTraceTestRunning(true);
    setTraceTestResult(null);
    try {
      const res = await superadminApi.reliabilityTraceTest();
      setTraceTestResult(res.data);
      await fetchTraces();
    } catch (e: unknown) {
      setError(extractApiError(e, 'Trace test failed'));
    } finally {
      setTraceTestRunning(false);
    }
  };

  const TABS = [
    { id: 'components',    label: 'Components', icon: Plug },
    { id: 'health-engine', label: 'Health Engine', icon: Activity },
    { id: 'history',       label: 'Status History', icon: TrendingUp },
    { id: 'traces',        label: 'Traces', icon: Search },
    { id: 'selftest',      label: 'Self-Test', icon: FlaskConical },
    { id: 'diagnostics',   label: 'Diagnostics', icon: Microscope },
    { id: 'routes',        label: 'Routes', icon: MapIcon },
    { id: 'validate',      label: 'Validate', icon: CheckCircle2 },
    { id: 'env',           label: 'Env Audit', icon: Globe },
    { id: 'metrics',       label: 'Metrics', icon: BarChart3 },
  ] as const;

  const overall = status?.overall ?? 'unknown';

  return (
    <div style={{ color: 'var(--text-strong)', fontFamily: 'Inter, system-ui, sans-serif' }}>
      {/* Header */}
      <Card>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <SectionHeader icon={<Microscope size={18} aria-hidden />} title="System Reliability Dashboard" />
            <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '4px 0 0' }}>
              Real-time connectivity status for every platform component. Auto-refreshes every 30s.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {lastRefresh && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Last: {lastRefresh}</span>}
            <div style={{
              padding: '6px 16px', borderRadius: 8, fontWeight: 700, fontSize: 'var(--fs-body)',
              background: statusBg(overall), color: statusColor(overall),
              border: `1px solid ${statusColor(overall)}44`,
            }}>
              <StatusIcon status={overall} /> {overall.toUpperCase()}
            </div>
            <Button onClick={fetchStatus} disabled={loading} variant="secondary">
              {loading ? 'Refreshing…' : '↻ Refresh'}
            </Button>
          </div>
        </div>

        {/* Summary counters */}
        {status && (
          <div style={{ display: 'flex', gap: 16, marginTop: 16, flexWrap: 'wrap' }}>
            {[
              { label: 'Total', value: status.total_components, color: 'var(--text-muted)' },
              { label: 'Healthy', value: status.ok_count, color: 'var(--gain)' },
              { label: 'Warning', value: status.warning_count, color: 'var(--warn)' },
              { label: 'Error', value: status.error_count, color: 'var(--loss)' },
              { label: 'Probe Time', value: `${status.probe_duration_ms}ms`, color: 'var(--focus)' },
            ].map((m) => (
              <div key={m.label} style={{
                background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8,
                padding: '10px 16px', textAlign: 'center', minWidth: 80,
              }}>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: m.color }}>{m.value}</div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 2 }}>{m.label}</div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {error && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: '10px 16px', marginBottom: 12, fontSize: 'var(--fs-body)', color: 'var(--loss)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <span><XCircle size="1em" aria-hidden /> {error}</span>
          <button
            onClick={fetchStatus}
            style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid var(--loss)', background: 'transparent', color: 'var(--loss)', cursor: 'pointer', fontSize: 'var(--fs-body)', flexShrink: 0 }}
          >
            Retry
          </button>
        </div>
      )}

      {/* Tab bar */}
      <div style={{ display: 'flex', gap: 6, marginBottom: 16, flexWrap: 'wrap' }}>
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setActiveTab(t.id)} style={{
            padding: '7px 14px', borderRadius: 8, border: 'none', cursor: 'pointer',
            fontSize: 'var(--fs-body)', fontWeight: activeTab === t.id ? 700 : 500,
            background: activeTab === t.id ? 'var(--accent-soft)' : 'var(--raised)',
            color: activeTab === t.id ? 'var(--link)' : 'var(--text-dim)',
          }}><t.icon size="1em" aria-hidden /> {t.label}</button>
        ))}
      </div>

      {/* Components tab */}
      {activeTab === 'components' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12 }}>
          {loading && !status && (
            <div style={{ gridColumn: '1/-1', textAlign: 'center', color: 'var(--text-muted)', padding: 32 }}>
              Loading component status…
            </div>
          )}
          {/* Prefer reliabilityComponents endpoint data; fall back to status.components */}
          {(components ?? status?.components ?? []).map((comp) => (
            <ComponentCard
              key={String((comp as { name?: string }).name ?? JSON.stringify(comp))}
              comp={comp as Component}
              onProbe={handleProbe}
              probing={probingComp === String((comp as { name?: string }).name)}
            />
          ))}
          {!(components ?? status?.components)?.length && !loading && (
            <div style={{ gridColumn: '1/-1', color: 'var(--text-faint)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
              No components registered. Ensure the reliability engine is running.
            </div>
          )}
        </div>
      )}

      {/* Traces tab */}
      {activeTab === 'traces' && (
        <Card>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <SectionHeader icon={<Search size={18} aria-hidden />} title="Recent OTel Spans" />
            <div style={{ display: 'flex', gap: 8 }}>
              <Button onClick={handleTraceTest} disabled={traceTestRunning} variant="secondary">
                {traceTestRunning ? 'Emitting…' : <><Zap size="1em" aria-hidden /> Emit Test Trace</>}
              </Button>
              <Button onClick={fetchTraces} disabled={tracesLoading} variant="secondary">
                {tracesLoading ? '…' : '↻'}
              </Button>
            </div>
          </div>
          {tracesErr && <ActionBanner message={tracesErr} ok={false} onDismiss={() => setTracesErr('')} />}
          {traceTestResult && (
            <div style={{ background: 'var(--gain)', border: '1px solid var(--gain)', borderRadius: 8, padding: '10px 14px', marginBottom: 12, fontSize: 'var(--fs-body)'}}>
              <CheckCircle2 size="1em" aria-hidden /> Test trace emitted — trace_id: <code style={{ color: 'var(--gain)' }}>{String(traceTestResult.trace_id)}</code>
              {' | '}DB: <strong>{String((traceTestResult.probes as Record<string,string>)?.database)}</strong>
              {' | '}Redis: <strong>{String((traceTestResult.probes as Record<string,string>)?.redis)}</strong>
              {' | '}Broker: <strong>{String((traceTestResult.probes as Record<string,string>)?.broker)}</strong>
            </div>
          )}
          <div style={{ background: 'var(--surface)', borderRadius: 8, overflow: 'hidden', border: '1px solid var(--border)' }}>
            <div style={{
              display: 'grid', gridTemplateColumns: '1fr 80px 60px 80px',
              gap: 8, padding: '8px 12px', borderBottom: '1px solid var(--border-strong)',
              fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
            }}>
              <span>Span Name</span><span>Status</span><span>Duration</span><span>Time</span>
            </div>
            {traces.length === 0 && !tracesErr && (
              <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>
                No spans recorded yet. Emit a test trace or make API calls.
              </div>
            )}
            {traces.map((span, i) => <TraceRow key={i} span={span} />)}
          </div>
        </Card>
      )}

      {/* Self-test tab */}
      {activeTab === 'selftest' && (
        <Card>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <SectionHeader icon={<FlaskConical size={18} aria-hidden />} title="End-to-End Self-Test Suite" />
            <Button onClick={handleSelfTest} disabled={selfTestRunning}>
              {selfTestRunning ? 'Running tests…' : '▶ Run All Tests'}
            </Button>
          </div>
          {selfTest && (
            <>
              <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
                {[
                  { label: 'Passed', value: selfTest.passed, color: 'var(--gain)' },
                  { label: 'Failed', value: selfTest.failed, color: 'var(--loss)' },
                  { label: 'Total', value: selfTest.total, color: 'var(--text-muted)' },
                  { label: 'Duration', value: `${selfTest.duration_ms}ms`, color: 'var(--focus)' },
                ].map((m) => (
                  <div key={m.label} style={{
                    background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8,
                    padding: '10px 16px', textAlign: 'center',
                  }}>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: m.color }}>{m.value}</div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{m.label}</div>
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {selfTest.results.map((r) => (
                  <div key={r.test} style={{
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    padding: '10px 14px', borderRadius: 8,
                    background: r.passed ? 'var(--gain)' : 'var(--loss)',
                    border: `1px solid ${r.passed ? 'var(--gain)' : 'var(--loss)'}33`,
                  }}>
                    <div>
                      <span style={{ fontWeight: 600, fontSize: 'var(--fs-body)', color: 'var(--text-strong)' }}>
                        {r.passed ? <CheckCircle2 size="1em" aria-hidden /> : <XCircle size="1em" aria-hidden />} {r.test}
                      </span>
                      <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 2 }}>{r.detail}</div>
                    </div>
                    <div style={{ textAlign: 'right', flexShrink: 0, marginLeft: 12 }}>
                      <div style={{ fontSize: 'var(--fs-label)', color: statusColor(r.status), fontWeight: 700 }}>{r.status}</div>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{r.duration_ms}ms</div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
          {!selfTest && !selfTestRunning && (
            <div style={{ textAlign: 'center', color: 'var(--text-faint)', padding: '32px 0', fontSize: 'var(--fs-body)'}}>
              Click "Run All Tests" to execute the full end-to-end connectivity suite.
            </div>
          )}
        </Card>
      )}

      {/* Status history tab */}
      {activeTab === 'history' && (
        <Card>
          <SectionHeader icon={<TrendingUp size={18} aria-hidden />} title="Status History" desc="Last 100 reliability snapshots — auto-recorded on every status poll" />
          <div style={{ display: 'flex', gap: 10, marginBottom: 16 }}>
            <Button onClick={fetchHistory} disabled={historyLoading} size="sm">
              {historyLoading ? '…' : <><RefreshCw size="1em" aria-hidden /> Refresh</>}
            </Button>
            <Button
              onClick={async () => {
                try {
                  await superadminApi.reliabilityHistoryRecord();
                  setHistoryErr('');
                  await fetchHistory();
                } catch (e) {
                  setHistoryErr(extractApiError(e, 'Failed to record a status snapshot'));
                }
              }}
              size="sm"
              variant="secondary"
            >
              <Camera size="1em" aria-hidden /> Snapshot Now
            </Button>
          </div>
          {historyErr && <ActionBanner message={historyErr} ok={false} onDismiss={() => setHistoryErr('')} />}
          {statusHistory.length === 0 && !historyLoading && !historyErr && (
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
              No history yet. Trigger a status poll or click "Snapshot Now".
            </div>
          )}
          {historyLoading && (
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading history…</div>
          )}
          {statusHistory.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {/* Summary sparkline row */}
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 8 }}>
                {statusHistory.slice(0, 60).map((snap, i) => {
                  const overall = snap.overall as string;
                  const color = overall === 'ok' ? 'var(--gain)' : overall === 'warning' ? 'var(--warn)' : 'var(--loss)';
                  return (
                    <div
                      key={i}
                      title={`${snap.checked_at as string} — ${overall} (${snap.ok_count as number} ok / ${snap.warning_count as number} warn / ${snap.error_count as number} err)`}
                      style={{ width: 10, height: 28, background: color, borderRadius: 2, opacity: 0.85, cursor: 'default' }}
                    />
                  );
                })}
              </div>
              {/* Table */}
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--text-muted)' }}>
                      <th style={{ textAlign: 'left', padding: '6px 10px' }}>Timestamp</th>
                      <th style={{ textAlign: 'left', padding: '6px 10px' }}>Overall</th>
                      <th style={{ textAlign: 'right', padding: '6px 10px' }}><CheckCircle2 size="1em" aria-hidden /> OK</th>
                      <th style={{ textAlign: 'right', padding: '6px 10px' }}><AlertTriangle size="1em" aria-hidden /> Warn</th>
                      <th style={{ textAlign: 'right', padding: '6px 10px' }}><XCircle size="1em" aria-hidden /> Error</th>
                      <th style={{ textAlign: 'right', padding: '6px 10px' }}>Probe ms</th>
                    </tr>
                  </thead>
                  <tbody>
                    {statusHistory.map((snap, i) => {
                      const overall = snap.overall as string;
                      const color = overall === 'ok' ? 'var(--gain)' : overall === 'warning' ? 'var(--warn)' : 'var(--loss)';
                      return (
                        <tr key={i} style={{ borderBottom: '1px solid var(--hairline)' }}>
                          <td style={{ padding: '5px 10px', color: 'var(--text-dim)', fontFamily: 'monospace' }}>
                            {String(snap.checked_at ?? '').replace('T', ' ').slice(0, 19)}
                          </td>
                          <td style={{ padding: '5px 10px' }}>
                            <span style={{ color, fontWeight: 600 }}>{overall.toUpperCase()}</span>
                          </td>
                          <td style={{ padding: '5px 10px', textAlign: 'right', color: 'var(--gain)' }}>{String(snap.ok_count ?? 0)}</td>
                          <td style={{ padding: '5px 10px', textAlign: 'right', color: 'var(--warn)' }}>{String(snap.warning_count ?? 0)}</td>
                          <td style={{ padding: '5px 10px', textAlign: 'right', color: 'var(--loss)' }}>{String(snap.error_count ?? 0)}</td>
                          <td style={{ padding: '5px 10px', textAlign: 'right', color: 'var(--text-muted)' }}>{String(snap.probe_duration_ms ?? '—')}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Card>
      )}

      {/* Env audit tab */}
      {activeTab === 'env' && (
        <Card>
          <SectionHeader icon={<Globe2 size={18} aria-hidden />} title="Environment Variable Audit" />
          <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>
            Shows presence/absence of environment variables. Values are never exposed.
          </p>
          {envErr && <ActionBanner message={envErr} ok={false} onDismiss={() => setEnvErr('')} />}
          {envAudit && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              {/* `effect` and `severity` are new. An unset variable with a working
                  default is not a fault, but every one of them rendered as a red
                  "MISSING" — SECRET_KEY and DB_MAX_OVERFLOW did so on a healthy
                  deployment, which reads as two broken settings. The label now
                  reflects what actually happens when the variable is absent. */}
              {Object.entries((envAudit.groups ?? {}) as Record<string, Record<string, { set: boolean; required: boolean; severity?: string; effect?: string }>>).map(([group, vars]) => (
                <div key={group}>
                  <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 8 }}>
                    {group}
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {Object.entries(vars).map(([key, info]) => (
                      <div key={key} style={{
                        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                        padding: '8px 12px', borderRadius: 6,
                        background: info.set ? 'var(--gain)' : (info.required ? 'var(--loss)' : 'var(--raised)'),
                        border: `1px solid ${info.set ? 'color-mix(in srgb, var(--gain) 14%, var(--surface))' : (info.required ? 'color-mix(in srgb, var(--loss) 11%, var(--surface))' : 'var(--border-strong)')}`,
                      }}>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
                          <span style={{ fontFamily: 'monospace', fontSize: 'var(--fs-body)', color: 'var(--text)' }}>{key}</span>
                          {!info.set && info.effect && (
                            <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>{info.effect}</span>
                          )}
                        </div>
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                          {info.required && (
                            <span style={{ fontSize: 'var(--fs-micro)', padding: '2px 6px', borderRadius: 4, background: 'var(--accent-soft)', color: 'var(--link)' }}>REQUIRED</span>
                          )}
                          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: info.set ? 'var(--gain)' : (info.required ? 'var(--loss)' : 'var(--text-muted)') }}>
                            {info.set ? <><Check size="1em" aria-hidden /> SET</> : (info.required ? <><X size="1em" aria-hidden /> MISSING</> : '— not set')}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* Diagnostics tab */}
      {activeTab === 'health-engine' && (
        <HealthEnginePanel />
      )}

      {activeTab === 'diagnostics' && (
        <DiagnosticsPanel />
      )}

      {/* Routes tab */}
      {activeTab === 'routes' && (
        <RoutesPanel />
      )}

      {/* Validate tab */}
      {activeTab === 'validate' && (
        <ValidatePanel />
      )}

      {/* Metrics tab */}
      {activeTab === 'metrics' && (
        <Card>
          <SectionHeader icon={<BarChart3 size={18} aria-hidden />} title="System Metrics" />
          {metricsErr && <ActionBanner message={metricsErr} ok={false} onDismiss={() => setMetricsErr('')} />}
          {metrics && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 12, marginTop: 12 }}>
              {Object.entries(metrics.system as Record<string, number> ?? {}).map(([key, val]) => (
                <div key={key} style={{
                  background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '12px 16px',
                }}>
                  <div style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: 'var(--link)' }}>
                    {typeof val === 'number' ? (Number.isFinite(val) ? (key.includes('pct') ? `${val}%` : val) : '—') : String(val)}
                  </div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 4, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                    {key.replace(/_/g, ' ')}
                  </div>
                </div>
              ))}
              {Object.entries(metrics.redis as Record<string, number> ?? {}).map(([key, val]) => (
                <div key={`redis_${key}`} style={{
                  background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '12px 16px',
                }}>
                  <div style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: 'var(--ai-model)' }}>
                    {typeof val === 'number' ? (Number.isFinite(val) ? val.toLocaleString() : '—') : String(val)}
                  </div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 4, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                    Redis: {key.replace(/_/g, ' ')}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div style={{ marginTop: 16 }}>
            <Button onClick={fetchMetrics} variant="secondary">↻ Refresh Metrics</Button>
          </div>
        </Card>
      )}
    </div>
  );
};

export default SystemReliabilitySection;
