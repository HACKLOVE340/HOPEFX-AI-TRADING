/**
 * pages/AutoHealDashboard.tsx
 * Route: /auto-heal
 *
 * Unified self-healing and antivirus operations centre:
 *   - SelfHealer: file integrity drift, patch history, baseline rebuild
 *   - AntivirusScanner: threat list, on-demand scan, quarantine
 *   - FixApprovalQueue: LLM-generated code fix review
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { securityHealingApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { MetricCard } from '../components/MetricCard';
import { PageShell } from '../components/system/PageShell';
import { FixApprovalQueue } from '../components/FixApprovalQueue';
import { AlertTriangle, Bandage, BarChart3, Bug, CheckCircle2, Folder, Microscope, Ruler, Search, Shield, Siren, XCircle, Zap } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

interface HealStatus {
  running: boolean;
  baseline_files: number;
  drift_events: number;
  patches_applied: number;
  patches_failed: number;
  last_scan: string | null;
}

interface DriftEvent {
  path: string;
  type: string;
  ts: string;
  expected?: string;
  actual?: string;
}

interface PatchRecord {
  endpoint: string;
  file: string;
  success: boolean;
  message: string;
  diff: string;
  applied_at: string;
}

interface AvStatus {
  running: boolean;
  yara_enabled: boolean;
  clamd_enabled: boolean;
  total_threats: number;
  last_scan: {
    scanned_files: number;
    new_threats: number;
    scan_duration_s: number;
    completed_at: string;
  } | null;
}

interface Threat {
  id: string;
  path: string;
  threat_type: string;
  severity: string;
  detail: string;
  detected_at: string;
  sha256: string;
  quarantined: boolean;
  quarantine_path: string | null;
}
type HealSourceKey = 'healStatus' | 'drift' | 'patches' | 'avStatus' | 'threats';
type HealSourceState = { loading: boolean; loaded: boolean; error: string | null };
const initialHealSourceStates: Record<HealSourceKey, HealSourceState> = {
  healStatus: { loading: true, loaded: false, error: null },
  drift: { loading: true, loaded: false, error: null },
  patches: { loading: true, loaded: false, error: null },
  avStatus: { loading: true, loaded: false, error: null },
  threats: { loading: true, loaded: false, error: null },
};
const HealSourceNotice: React.FC<{ label: string; state?: HealSourceState; error?: string | null; onRetry: () => void }> = ({ label, state, error, onRetry }) => {
  const message = error ?? state?.error;
  if (state?.loading && !state.loaded) return <div role="status" style={{ color: 'var(--text-muted)', padding: 16 }}>Loading {label.toLowerCase()}…</div>;
  if (!message) return null;
  return <div role="alert" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 12px', color: 'var(--loss)', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 7 }}><span>{label} unavailable: {message}</span><button onClick={onRetry} style={{ padding: '4px 10px', background: 'transparent', border: '1px solid var(--loss)', borderRadius: 5, color: 'var(--loss)', cursor: 'pointer', fontWeight: 700 }}>Retry {label}</button></div>;
};

// ── API helpers ───────────────────────────────────────────────────────────────

async function fetchHealStatus(): Promise<HealStatus> {
  const { data } = await securityHealingApi.healStatus() as { data: HealStatus };
  return data;
}

async function fetchDrift(_limit = 50): Promise<DriftEvent[]> {
  const res = await securityHealingApi.drift() as { data: DriftEvent[] | { events?: DriftEvent[] } };
  return (Array.isArray(res.data) ? res.data : (res.data as { events?: DriftEvent[] }).events) ?? [];
}

async function fetchPatches(_limit = 50): Promise<PatchRecord[]> {
  const res = await securityHealingApi.patches() as { data: PatchRecord[] | { patches?: PatchRecord[] } };
  return (Array.isArray(res.data) ? res.data : (res.data as { patches?: PatchRecord[] }).patches) ?? [];
}

async function triggerScan(): Promise<void> {
  await securityHealingApi.scanNow();
}

async function rebuildBaseline(): Promise<void> {
  await securityHealingApi.rebuildBaseline();
}

async function fetchAvStatus(): Promise<AvStatus> {
  const { data } = await securityHealingApi.avStatus() as { data: AvStatus };
  return data;
}

async function fetchThreats(): Promise<Threat[]> {
  const res = await securityHealingApi.avThreats() as { data: Threat[] | { threats?: Threat[] } };
  return (Array.isArray(res.data) ? res.data : (res.data as { threats?: Threat[] }).threats) ?? [];
}

async function triggerAvScan(): Promise<void> {
  await securityHealingApi.avScan();
}

async function quarantineThreat(threatId: string): Promise<void> {
  await securityHealingApi.avQuarantine({ threat_id: threatId });
}

// ── Sub-components ────────────────────────────────────────────────────────────

const DriftTable: React.FC<{ events: DriftEvent[]; loading: boolean; error?: string | null; onRetry: () => void }> = ({ events, loading, error, onRetry }) => (
  <div style={panelStyle}>
    <div style={panelHeaderStyle}>
      <span style={panelTitleStyle}>File Integrity Drift</span>
      <span style={panelCountStyle}>{events.length}</span>
    </div>
    {loading ? (
      <div style={emptyStyle}>Loading…</div>
    ) : error ? (
      <HealSourceNotice label="Drift events" error={error} onRetry={onRetry} />
    ) : events.length === 0 ? (
      <div style={emptyStyle}>No drift detected — all files match baseline</div>
    ) : (
      <div style={tableWrapStyle}>
        {events.slice(0, 30).map((e, i) => (
          <div key={i} style={tableRowStyle}>
            <span style={typeBadgeStyle(e.type)}>{e.type}</span>
            <span style={monoStyle}>{e.path}</span>
            <span style={timeStyle}>{new Date(e.ts).toLocaleTimeString()}</span>
          </div>
        ))}
      </div>
    )}
  </div>
);

// ── Diff viewer modal ─────────────────────────────────────────────────────────

const DiffModal: React.FC<{ patch: PatchRecord; onClose: () => void }> = ({ patch, onClose }) => (
  <div
    style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.75)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}
    onClick={onClose}
  >
    <div
      style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, maxWidth: 860, width: '100%', maxHeight: '80vh', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}
      onClick={e => e.stopPropagation()}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '14px 20px', borderBottom: '1px solid var(--border)' }}>
        <div>
          <div style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>Patch Diff — {patch.file}</div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2 }}>
            {patch.endpoint} · {new Date(patch.applied_at).toLocaleString()}
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontSize: 'var(--fs-body)', padding: '2px 8px', borderRadius: 4, background: patch.success ? 'var(--gain)' : 'var(--loss)', color: patch.success ? 'var(--on-gain)' : 'var(--on-danger)' }}>
            {patch.success ? <><CheckCircle2 size="1em" aria-hidden /> Applied</> : <><XCircle size="1em" aria-hidden /> Failed</>}
          </span>
          <button onClick={onClose} style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-head)', lineHeight: 1 }}>×</button>
        </div>
      </div>
      <div style={{ overflowY: 'auto', padding: '16px 20px', flex: 1 }}>
        {patch.message && (
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 12px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 12 }}>
            {patch.message}
          </div>
        )}
        {patch.diff ? (
          <pre style={{ ...diffStyle, margin: 0, maxHeight: 'none' }}>
            {patch.diff.split('\n').map((line, i) => (
              <span key={i} style={{
                display: 'block',
                color: line.startsWith('+') ? 'var(--gain)' : line.startsWith('-') ? 'var(--loss)' : line.startsWith('@@') ? 'var(--link)' : 'var(--text-dim)',
                background: line.startsWith('+') ? 'rgb(var(--gain-rgb) / 0.05)' : line.startsWith('-') ? 'rgb(var(--loss-rgb) / 0.05)' : 'transparent',
              }}>
                {line}
              </span>
            ))}
          </pre>
        ) : (
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 32 }}>No diff available for this patch.</div>
        )}
      </div>
    </div>
  </div>
);

const PatchTable: React.FC<{ patches: PatchRecord[]; loading: boolean; error?: string | null; onRetry: () => void }> = ({ patches, loading, error, onRetry }) => {
  const [diffPatch, setDiffPatch] = useState<PatchRecord | null>(null);
  return (
    <div style={panelStyle}>
      {diffPatch && <DiffModal patch={diffPatch} onClose={() => setDiffPatch(null)} />}
      <div style={panelHeaderStyle}>
        <span style={panelTitleStyle}>Patch History</span>
        <span style={panelCountStyle}>{patches.length}</span>
      </div>
      {loading ? (
        <div style={emptyStyle}>Loading…</div>
      ) : error ? (
        <HealSourceNotice label="Patch history" error={error} onRetry={onRetry} />
      ) : patches.length === 0 ? (
        <div style={emptyStyle}>No patches applied yet</div>
      ) : (
        <div style={tableWrapStyle}>
          {patches.slice(0, 20).map((p, i) => (
            <div key={i} style={{ ...tableRowStyle, cursor: 'pointer' }} onClick={() => setDiffPatch(p)}>
              <span style={successBadgeStyle(p.success)}>{p.success ? <><CheckCircle2 size="1em" aria-hidden /> applied</> : <><XCircle size="1em" aria-hidden /> failed</>}</span>
              <span style={monoStyle}>{p.file}</span>
              <span style={{ ...timeStyle, marginLeft: 'auto' }}>{new Date(p.applied_at).toLocaleTimeString()}</span>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--link)', marginLeft: 8 }}>View diff →</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const ThreatTable: React.FC<{
  threats: Threat[];
  loading: boolean;
  error?: string | null;
  onRetry: () => void;
  onQuarantine: (id: string) => void;
  quarantining: string | null;
}> = ({ threats, loading, error, onRetry, onQuarantine, quarantining }) => (
  <div style={panelStyle}>
    <div style={panelHeaderStyle}>
      <span style={panelTitleStyle}>Detected Threats</span>
      <span style={panelCountStyle}>{threats.length}</span>
    </div>
    {loading ? (
      <div style={emptyStyle}>Loading…</div>
    ) : error ? (
      <HealSourceNotice label="Detected threats" error={error} onRetry={onRetry} />
    ) : threats.length === 0 ? (
      <div style={emptyStyle}>No threats detected</div>
    ) : (
      <div style={tableWrapStyle}>
        {threats.slice(0, 30).map((t) => (
          <div key={t.id} style={tableRowStyle}>
            <span style={severityBadgeStyle(t.severity)}>{t.severity}</span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={monoStyle}>{t.path}</div>
              <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 2 }}>{t.detail}</div>
            </div>
            {!t.quarantined ? (
              <button
                style={quarantineBtnStyle}
                onClick={() => onQuarantine(t.id)}
                disabled={quarantining === t.id}
              >
                {quarantining === t.id ? '…' : 'Quarantine'}
              </button>
            ) : (
              <span style={quarantinedBadgeStyle}>quarantined</span>
            )}
          </div>
        ))}
      </div>
    )}
  </div>
);

// ── Main component ────────────────────────────────────────────────────────────

const AutoHealDashboard: React.FC = () => {
  const navigate = useNavigate();
  const [healStatus, setHealStatus] = useState<HealStatus | null>(null);
  const [drift, setDrift] = useState<DriftEvent[]>([]);
  const [patches, setPatches] = useState<PatchRecord[]>([]);
  const [avStatus, setAvStatus] = useState<AvStatus | null>(null);
  const [threats, setThreats] = useState<Threat[]>([]);
  const [loading, setLoading] = useState(true);
  const [sourceStates, setSourceStates] = useState(initialHealSourceStates);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [scanning, setScanning]         = useState(false);
  const [avScanning, setAvScanning]     = useState(false);
  const [rebuilding, setRebuilding]     = useState(false);
  const [quarantining, setQuarantining] = useState<string | null>(null);
  // F-35: the two action buttons completed without changing a pixel, so a working
  // control read as a dead one. The read time and the count are what the page can
  // honestly report; no percentage is invented.
  const [lastAction, setLastAction] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const readSource = useCallback(async <T,>(key: HealSourceKey, request: () => Promise<T>, onSuccess: (value: T) => void) => {
    setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: true, error: null } }));
    try {
      const value = await request();
      if (!mountedRef.current) return;
      onSuccess(value);
      setSourceStates((current) => ({ ...current, [key]: { loading: false, loaded: true, error: null } }));
    } catch (err) {
      if (!mountedRef.current) return;
      setSourceStates((current) => ({ ...current, [key]: { ...current[key], loading: false, loaded: true, error: extractApiError(err, 'request failed') } }));
    }
  }, []);
  const loadAll = useCallback(async () => {
    setLoading(true);
    await Promise.all([
      readSource('healStatus', fetchHealStatus, setHealStatus),
      readSource('drift', fetchDrift, setDrift),
      readSource('patches', fetchPatches, setPatches),
      readSource('avStatus', fetchAvStatus, setAvStatus),
      readSource('threats', fetchThreats, setThreats),
    ]);
    if (mountedRef.current) setLoading(false);
  }, [readSource]);

  useEffect(() => {
    loadAll();
    const id = setInterval(loadAll, 20_000);
    return () => clearInterval(id);
  }, [loadAll]);

  // The scan endpoints are fire-and-forget triggers — the backend does not
  // stream a measurable percentage — so we show an honest indeterminate
  // indicator while the request is in flight rather than a fabricated number.
  const handleScan = async () => {
    setScanning(true);
    try {
      await triggerScan();
      await loadAll();
      if (mountedRef.current) setLastAction(`integrity scan finished ${new Date().toLocaleTimeString()}`);
    } catch (err) { setActionMessage(`Integrity scan refused or failed: ${extractApiError(err, 'request failed')}`); }
    finally { setScanning(false); }
  };

  const handleAvScan = async () => {
    setAvScanning(true);
    try {
      await triggerAvScan();
      await loadAll();
    } catch (err) { setActionMessage(`AV scan refused or failed: ${extractApiError(err, 'request failed')}`); }
    finally { setAvScanning(false); }
  };

  const handleRebuild = async () => {
    setRebuilding(true);
    try {
      await rebuildBaseline();
      await loadAll();
      if (mountedRef.current) setLastAction(`baseline rebuilt ${new Date().toLocaleTimeString()}`);
    } catch (err) { setActionMessage(`Baseline rebuild refused or failed: ${extractApiError(err, 'request failed')}`); }
    finally { setRebuilding(false); }
  };

  const handleQuarantine = async (id: string) => {
    setQuarantining(id);
    try { await quarantineThreat(id); await loadAll(); setActionMessage('Threat quarantined successfully.'); } catch (err) { setActionMessage(`Quarantine refused or failed: ${extractApiError(err, 'request failed')}`); }
    finally { setQuarantining(null); }
  };

  const criticalThreats = threats.filter(t => t.severity === 'critical' && !t.quarantined).length;
  const highThreats = threats.filter(t => t.severity === 'high' && !t.quarantined).length;

  return (
    <PageShell width="wide"
        title="Auto-Heal & Antivirus"
        subtitle="Code integrity monitor · Self-healing engine · Malware scanner"
        actions={
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={() => navigate('/security')}
              style={{ padding: '6px 14px', background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 7, color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <Shield size="1em" aria-hidden /> Security
            </button>
            {/* F-35: Dashboard meant /dashboard, not the public landing page. */}
            <button onClick={() => navigate('/dashboard')}
              style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--info) 12%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <BarChart3 size="1em" aria-hidden /> Dashboard
            </button>
          </div>
        }
    >

      {actionMessage && <div role="status" style={errorBannerStyle}>{actionMessage}</div>}

      {lastAction && (
        <div role="status" style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginBottom: 8 }}>
          {lastAction}
        </div>
      )}

      {/* Action bar */}
      <div style={actionBarStyle}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <button style={actionBtnStyle} onClick={handleScan} disabled={scanning}>
            <Search size="1em" aria-hidden /> {scanning ? 'Scanning…' : 'Integrity Scan'}
          </button>
          {scanning && (
            <div style={{ position: 'relative', width: '100%', background: 'var(--raised)', borderRadius: 4, height: 4, overflow: 'hidden' }}>
              <div style={{ position: 'absolute', top: 0, height: '100%', background: 'var(--link)', borderRadius: 4, animation: 'indeterminate 1.1s ease-in-out infinite' }} />
            </div>
          )}
        </div>
        <button style={actionBtnStyle} onClick={handleRebuild} disabled={rebuilding}>
          {rebuilding ? 'Rebuilding…' : <><Ruler size="1em" aria-hidden /> Rebuild Baseline</>}
        </button>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <button style={{ ...actionBtnStyle, background: 'var(--accent)' }} onClick={handleAvScan} disabled={avScanning}>
            <Shield size="1em" aria-hidden /> {avScanning ? 'AV Scan…' : 'AV Full Scan'}
          </button>
          {avScanning && (
            <div style={{ position: 'relative', width: '100%', background: 'var(--raised)', borderRadius: 4, height: 4, overflow: 'hidden' }}>
              <div style={{ position: 'absolute', top: 0, height: '100%', background: 'var(--accent)', borderRadius: 4, animation: 'indeterminate 1.1s ease-in-out infinite' }} />
            </div>
          )}
        </div>
      </div>

      <HealSourceNotice label="Self-healer status" state={sourceStates.healStatus} onRetry={() => void loadAll()} />
      {/* KPI strip — SelfHealer */}
      <div style={sectionLabelStyle}>Self-Healer</div>
      <div style={kpiGridStyle}>
        <MetricCard
          label="Baseline Files"
          value={sourceStates.healStatus.loaded && !sourceStates.healStatus.error ? healStatus?.baseline_files ?? '—' : '—'}
          icon={<Folder size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Drift Events"
          value={sourceStates.healStatus.loaded && !sourceStates.healStatus.error ? healStatus?.drift_events ?? '—' : '—'}
          delta={healStatus && healStatus.drift_events > 0 ? 'Files changed unexpectedly' : undefined}
          deltaPositive={false}
          icon={<AlertTriangle size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Patches Applied"
          value={sourceStates.healStatus.loaded && !sourceStates.healStatus.error ? healStatus?.patches_applied ?? '—' : '—'}
          deltaPositive={true}
          icon={<Bandage size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Patches Failed"
          value={sourceStates.healStatus.loaded && !sourceStates.healStatus.error ? healStatus?.patches_failed ?? '—' : '—'}
          deltaPositive={false}
          icon={<XCircle size={18} aria-hidden />}
          loading={loading}
        />
      </div>

      <HealSourceNotice label="Antivirus status" state={sourceStates.avStatus} onRetry={() => void loadAll()} />
      {/* KPI strip — Antivirus */}
      <div style={sectionLabelStyle}>Antivirus</div>
      <div style={kpiGridStyle}>
        <MetricCard
          label="Total Threats"
          value={sourceStates.avStatus.loaded && !sourceStates.avStatus.error ? avStatus?.total_threats ?? '—' : '—'}
          delta={criticalThreats > 0 ? `${criticalThreats} critical` : undefined}
          deltaPositive={false}
          icon={<Bug size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="Critical"
          value={sourceStates.threats.loaded && !sourceStates.threats.error ? criticalThreats : '—'}
          deltaPositive={criticalThreats === 0}
          icon={<Siren size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="High"
          value={sourceStates.threats.loaded && !sourceStates.threats.error ? highThreats : '—'}
          deltaPositive={highThreats === 0}
          icon={<Zap size={18} aria-hidden />}
          loading={loading}
        />
        <MetricCard
          label="YARA"
          value={!sourceStates.avStatus.loaded || sourceStates.avStatus.error ? '—' : avStatus?.yara_enabled ? 'ON' : 'OFF'}
          delta={sourceStates.avStatus.error ? 'Data unavailable' : avStatus?.clamd_enabled ? 'ClamAV ON' : 'ClamAV OFF'}
          deltaPositive={avStatus?.yara_enabled ?? false}
          icon={<Microscope size={18} aria-hidden />}
          loading={loading}
        />
      </div>

      {/* Main grid */}
      <div style={mainGridStyle}>
        <DriftTable events={drift} loading={sourceStates.drift.loading} error={sourceStates.drift.error} onRetry={() => void loadAll()} />
        <PatchTable patches={patches} loading={sourceStates.patches.loading} error={sourceStates.patches.error} onRetry={() => void loadAll()} />
      </div>

      <ThreatTable
        threats={threats}
        loading={sourceStates.threats.loading}
        error={sourceStates.threats.error}
        onRetry={() => void loadAll()}
        onQuarantine={handleQuarantine}
        quarantining={quarantining}
      />

      {/* LLM fix approval queue */}
      <div style={sectionLabelStyle}>LLM Fix Approval Queue</div>
      <FixApprovalQueue />
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const errorBannerStyle: React.CSSProperties = {
  background: 'var(--raised)', border: '1px solid var(--warn)',
  borderRadius: 8, color: 'var(--warn)', fontSize: 'var(--fs-body)', padding: '10px 16px',
};

const actionBarStyle: React.CSSProperties = {
  display: 'flex', gap: 10, flexWrap: 'wrap',
};

const actionBtnStyle: React.CSSProperties = {
  background: 'var(--accent)', border: 'none', borderRadius: 6,
  color: 'var(--accent-ink)', cursor: 'pointer', fontSize: 'var(--fs-body)',
  fontWeight: 700, padding: '8px 16px',
};

const sectionLabelStyle: React.CSSProperties = {
  color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontWeight: 700,
  letterSpacing: '0.08em', textTransform: 'uppercase', marginTop: 4,
};

const kpiGridStyle: React.CSSProperties = {
  display: 'grid', gap: 12,
  gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
};

const mainGridStyle: React.CSSProperties = {
  display: 'grid', gap: 16,
  gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))',
};

const panelStyle: React.CSSProperties = {
  background: 'var(--surface, var(--raised))',
  border: '1px solid var(--border, var(--border-strong))',
  borderRadius: 10, display: 'flex', flexDirection: 'column', overflow: 'hidden',
};

const panelHeaderStyle: React.CSSProperties = {
  alignItems: 'center', borderBottom: '1px solid var(--border, var(--border-strong))',
  display: 'flex', justifyContent: 'space-between', padding: '12px 16px',
};

const panelTitleStyle: React.CSSProperties = {
  color: 'var(--text, var(--text-strong))', fontSize: 'var(--fs-body)', fontWeight: 700,
};

const panelCountStyle: React.CSSProperties = {
  background: 'var(--surface-hover)', borderRadius: 10, color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 8px',
};

const emptyStyle: React.CSSProperties = {
  color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '20px 16px', textAlign: 'center',
};

const tableWrapStyle: React.CSSProperties = {
  display: 'flex', flexDirection: 'column', maxHeight: 320, overflowY: 'auto',
};

const tableRowStyle: React.CSSProperties = {
  alignItems: 'center', borderBottom: '1px solid var(--border)',
  display: 'flex', gap: 10, padding: '8px 16px',
};

const monoStyle: React.CSSProperties = {
  color: 'var(--text, var(--text-strong))', fontFamily: 'monospace',
  fontSize: 'var(--fs-label)', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
};

const timeStyle: React.CSSProperties = {
  color: 'var(--text-muted)', fontSize: 'var(--fs-label)', flexShrink: 0,
};

const diffStyle: React.CSSProperties = {
  background: 'var(--surface)', color: 'var(--text-dim)', fontFamily: 'monospace',
  fontSize: 'var(--fs-micro)', margin: 0, maxHeight: 200, overflowY: 'auto',
  padding: '8px 16px', whiteSpace: 'pre-wrap', wordBreak: 'break-all',
};

const DRIFT_COLOURS: Record<string, string> = {
  modified: 'var(--warn)', deleted: 'var(--loss)', new_file: 'var(--gain)',
};

function typeBadgeStyle(type: string): React.CSSProperties {
  const c = DRIFT_COLOURS[type] ?? 'var(--text-muted)';
  return {
    background: c + '22', border: `1px solid ${c}`, borderRadius: 10,
    color: c, fontSize: 10, fontWeight: 700, padding: '2px 7px',
    flexShrink: 0, textTransform: 'capitalize',
  };
}

function successBadgeStyle(ok: boolean): React.CSSProperties {
  const c = ok ? 'var(--gain)' : 'var(--loss)';
  return {
    background: c + '22', border: `1px solid ${c}`, borderRadius: 10,
    color: c, fontSize: 10, fontWeight: 700, padding: '2px 7px', flexShrink: 0,
  };
}

const SEVERITY_COLOURS: Record<string, string> = {
  critical: 'var(--loss)', high: 'var(--warn)', medium: 'var(--warn)', low: 'var(--gain)',
};

function severityBadgeStyle(sev: string): React.CSSProperties {
  const c = SEVERITY_COLOURS[sev] ?? 'var(--text-muted)';
  return {
    background: c + '22', border: `1px solid ${c}`, borderRadius: 10,
    color: c, fontSize: 10, fontWeight: 700, padding: '2px 7px',
    flexShrink: 0, textTransform: 'capitalize',
  };
}

const quarantineBtnStyle: React.CSSProperties = {
  background: 'color-mix(in srgb, var(--ai-model) 13%, var(--surface))', border: '1px solid var(--accent)', borderRadius: 6,
  color: 'var(--ai-model)', cursor: 'pointer', fontSize: 'var(--fs-label)',
  fontWeight: 700, padding: '3px 10px', flexShrink: 0,
};

const quarantinedBadgeStyle: React.CSSProperties = {
  // A neutral recess that follows the theme, not a slate literal with an alpha suffix.
  background: 'color-mix(in srgb, var(--text-dim) 13%, var(--surface))', border: '1px solid var(--border-strong)', borderRadius: 10,
  color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 7px', flexShrink: 0,
};

export default AutoHealDashboard;
