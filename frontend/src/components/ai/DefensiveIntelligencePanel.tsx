import React from 'react';
import { AlertTriangle, CheckCircle2, Database, ShieldCheck } from 'lucide-react';
import { EmptyState, ErrorBanner } from '../../components';
import { PanelSkeleton } from '../ui/Skeleton';

export interface DefensiveIntelligenceData {
  status: 'measured' | 'degraded' | 'unmeasured';
  evidence: {
    source: string;
    observed_at: number;
    retrieved_at: number;
    freshness: string;
    digest: string | null;
    confidence: string;
    status: string;
  };
  detectors: Array<{
    id: string;
    label: string;
    status: string;
    quality_gate: string | null;
    drift: string;
    calibration: string;
    served: boolean;
    reason: string | null;
  }>;
  capabilities: {
    total: number | null;
    live: number | null;
    staged: number | null;
    planned: number | null;
    verified: number | null;
    checked: number | null;
    discrepancies: Array<{ id: string; detail: string }>;
    readiness_measured: number | null;
    readiness_unknown_reachability: number | null;
  };
  agent: {
    scope: string;
    tools: string[];
    external_execution: string;
    human_approval_required: boolean;
    max_steps: number | null;
    timeout_s: number | null;
    limits_status: string;
  };
  decisions: {
    side_effects: string;
    promotion: string;
    refusal_boundary: string;
  };
  unmeasured: Array<{ metric: string; reason: string }>;
  proof: {
    automated: string[];
    static: string[];
    runtime: string[];
    unverified: string[];
  };
}

type Props = {
  data?: DefensiveIntelligenceData;
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
};

// `null` is not a zero. A count nobody measured renders as an em dash (the F-225 rule).
const count = (n: number | null | undefined) => (n == null ? '—' : String(n));

// `unmeasured` is not a failure. It used to fall through to `--failed`, so every detector the
// registry had not reached was painted the same red as one that had failed its gate. Unknown is
// its own state and keeps a neutral tone (the rule the rest of this programme applies to figures).
const tone = (status: string): string => {
  const key = status.toLowerCase();
  if (key === 'healthy' || key === 'measured' || key === 'pass') return 'var(--ok)';
  if (key === 'blocked' || key === 'degraded' || key === 'fail') return 'var(--degraded)';
  if (key === 'unmeasured' || key === 'unknown' || key === '') return 'var(--text-dim)';
  return 'var(--failed)';
};
const card: React.CSSProperties = { background: 'color-mix(in srgb, var(--surface) 88%, transparent)', border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };

// The payload's own vocabulary. Anything unrecognised is reported verbatim rather than mapped to a
// comfortable word, so a new policy value cannot arrive disguised as "Refused".
const executionLabel = (value: string | undefined): string => {
  if (!value) return '—';
  const known: Record<string, string> = { refused: 'Refused', permitted: 'Permitted', gated: 'Gated' };
  return known[value.toLowerCase()] ?? value;
};

export const DefensiveIntelligencePanel: React.FC<Props> = ({ data, isLoading, isError, onRetry }) => {
  if (isLoading) return <PanelSkeleton />;
  if (isError) return <><ErrorBanner level="error" message="Could not load defensive intelligence. This panel is showing no assumed health." /><button type="button" onClick={onRetry} style={{ marginTop: 10, minHeight: 44 }}>Retry</button></>;
  if (!data) return <EmptyState icon={Database} title="No defensive evidence returned" description="The AI Core has no measured defensive intelligence to display." />;

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div style={{ ...card, display: 'flex', gap: 12, alignItems: 'flex-start' }}>
        {data.status === 'measured' ? <CheckCircle2 color="var(--ok)" size={20} aria-hidden /> : <AlertTriangle color={tone(data.status)} size={20} aria-hidden />}
        <div>
          <strong style={{ color: tone(data.status) }}>{data.status === 'measured' ? 'Measured defensive state' : `${data.status} defensive state`}</strong>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 4 }}>
            Evidence source: <code>{data.evidence.source}</code> · freshness: {data.evidence.freshness} · confidence: {data.evidence.confidence}
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
        <div style={card}>
          <div style={label}>Capabilities verified</div>
          <strong style={{ fontSize: 'var(--fs-head)', color: 'var(--text-strong)' }}>{count(data.capabilities.verified)} / {count(data.capabilities.checked)}</strong>
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
            {data.capabilities.checked == null ? 'the capability registry did not answer' : 'registry checks resolved'}
          </div>
        </div>
        <div style={card}>
          <div style={label}>Readiness measured</div>
          <strong style={{ fontSize: 'var(--fs-head)', color: 'var(--text-strong)' }}>{count(data.capabilities.readiness_measured)}</strong>
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
            {data.capabilities.readiness_unknown_reachability == null
              ? 'not measured'
              : `${data.capabilities.readiness_unknown_reachability} reachability values unknown`}
          </div>
        </div>
        <div style={card}>
          <div style={label}>External execution</div>
          {/* Derived from the policy value the server returned, not a literal. A constant here
              would keep saying "Refused" on the day the boundary changed. */}
          <strong style={{ fontSize: 'var(--fs-head)', color: data.agent.external_execution === 'refused' ? 'var(--ok)' : 'var(--degraded)' }}>
            {executionLabel(data.agent.external_execution)}
          </strong>
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>read-only evidence boundary</div>
        </div>
      </div>

      <div style={card}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}><ShieldCheck size={16} color="var(--accent)" aria-hidden /><strong style={{ color: 'var(--text-strong)' }}>Detector evidence</strong></div>
        {data.detectors.length === 0 ? <div style={{ color: 'var(--text-faint)' }}>No detector rows were measured.</div> : <div style={{ display: 'grid', gap: 8 }}>
          {data.detectors.slice(0, 12).map((detector) => <div key={detector.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(160px, 1.4fr) repeat(3, minmax(100px, 1fr))', gap: 8, alignItems: 'center', borderTop: '1px solid var(--hairline)', paddingTop: 8 }}>
            <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{detector.label}</span><span style={{ color: tone(detector.status) }}>{detector.status}</span><span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>drift: {detector.drift}</span><span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>calibration: {detector.calibration}</span>
          </div>)}
        </div>}
      </div>

      <div style={card}>
        <div style={label}>Unknowns and proof boundary</div>
        {data.unmeasured.length > 0 ? <ul style={{ margin: '8px 0', paddingLeft: 18, color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>{data.unmeasured.slice(0, 8).map((item) => <li key={`${item.metric}-${item.reason}`}><strong>{item.metric}:</strong> {item.reason}</li>)}</ul> : <p style={{ color: 'var(--ok)' }}>No unmeasured values were returned.</p>}
        <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', margin: 0 }}>Unverified: {data.proof.unverified.join(' · ') || 'none reported'}</p>
      </div>
    </div>
  );
};

export default DefensiveIntelligencePanel;
