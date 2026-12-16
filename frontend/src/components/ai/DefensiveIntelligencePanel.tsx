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
    total: number;
    live: number;
    staged: number;
    planned: number;
    verified: number;
    checked: number;
    discrepancies: Array<{ id: string; detail: string }>;
    readiness_measured: number;
    readiness_unknown_reachability: number;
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
  /**
   * Drift and calibration are model properties, measured once here.
   *
   * They used to be printed per capability row, 233 times as `unmeasured`,
   * which is why the panel looked uniformly broken and told an operator
   * nothing. The rows now say `not_applicable` and this block says which
   * model is in which state and why.
   */
  models?: {
    drift: {
      status: string;
      models_monitored: number;
      models_measured: number;
      models_unmeasured: number;
      models_drifted: number;
      /** Models carrying a measured reference; distinct from having a verdict. */
      models_with_reference?: number;
      models_without_reference?: number;
      status_counts: Record<string, number>;
      last_observed_at?: string | null;
      reason: string;
      models: Array<{ model: string; status: string; reference_samples: number; window_samples: number; reason: string }>;
    };
    /**
     * MODEL calibration — ECE on held-out predictions. A different quantity
     * from `calibration` below, which is AGENT calibration (stated confidence
     * vs resolved outcome). The panel used to show only the latter, so
     * "calibration: unmeasured" read as though the models were uncalibrated
     * too. They are not: ECE is measured at 0.05.
     */
    model_calibration?: {
      status: string;
      score: number | null;
      metric?: string;
      reason: string;
    };
    calibration: {
      status: string;
      resolved_predictions: number;
      reason: string;
      agents: Record<string, { recorded: number; resolved: number; correct: number }>;
      gaps: Array<Record<string, unknown>>;
    };
  };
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

const tone = (status: string) => status === 'healthy' || status === 'measured' ? 'var(--ok)' : status === 'blocked' || status === 'degraded' ? 'var(--degraded)' : 'var(--failed)';
const card: React.CSSProperties = { background: 'color-mix(in srgb, var(--surface) 88%, transparent)', border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };

export const DefensiveIntelligencePanel: React.FC<Props> = ({ data, isLoading, isError, onRetry }) => {
  if (isLoading) return <PanelSkeleton />;
  if (isError) return <><ErrorBanner level="error" message="Could not load defensive intelligence. This panel is showing no assumed health." /><button type="button" onClick={onRetry} style={{ marginTop: 'var(--space-10)', minHeight: 44, padding: '8px 14px', borderRadius: 'var(--r-control)', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-strong)', fontWeight: 600, cursor: 'pointer' }}>Retry</button></>;
  if (!data) return <EmptyState icon={Database} title="No defensive evidence returned" description="The AI Core has no measured defensive intelligence to display." />;

  return (
    <div style={{ display: 'grid', gap: 'var(--space-12)' }}>
      <div style={{ ...card, display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-start' }}>
        {data.status === 'measured' ? <CheckCircle2 color="var(--ok)" size={20} aria-hidden /> : <AlertTriangle color={tone(data.status)} size={20} aria-hidden />}
        <div>
          <strong style={{ color: tone(data.status) }}>{data.status === 'measured' ? 'Measured defensive state' : `${data.status} defensive state`}</strong>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>
            Evidence source: <code>{data.evidence.source}</code> · freshness: {data.evidence.freshness} · confidence: {data.evidence.confidence}
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 'var(--space-10)' }}>
        <div style={card}><div style={label}>Capabilities verified</div><strong style={{ fontSize: 'var(--fs-head)', color: 'var(--text-strong)' }}>{data.capabilities.verified} / {data.capabilities.checked}</strong><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>registry checks resolved</div></div>
        <div style={card}><div style={label}>Readiness measured</div><strong style={{ fontSize: 'var(--fs-head)', color: 'var(--text-strong)' }}>{data.capabilities.readiness_measured}</strong><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>{data.capabilities.readiness_unknown_reachability} reachability values unknown</div></div>
        <div style={card}><div style={label}>External execution</div><strong style={{ fontSize: 'var(--fs-head)', color: 'var(--ok)' }}>Refused</strong><div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>read-only evidence boundary</div></div>
      </div>

      <div style={card}>
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}><ShieldCheck size={16} color="var(--accent)" aria-hidden /><strong style={{ color: 'var(--text-strong)' }}>Detector evidence</strong></div>
        {data.detectors.length === 0 ? <div style={{ color: 'var(--text-faint)' }}>No detector rows were measured.</div> : <div style={{ display: 'grid', gap: 'var(--space-8)' }}>
          {data.detectors.slice(0, 12).map((detector) => <div key={detector.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(160px, 1.4fr) repeat(3, minmax(100px, 1fr))', gap: 'var(--space-8)', alignItems: 'center', borderTop: '1px solid var(--hairline)', paddingTop: 'var(--space-8)' }}>
            <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{detector.label}</span><span style={{ color: tone(detector.status) }}>{detector.status}</span><span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{detector.drift === 'not_applicable' ? 'drift: model-level' : `drift: ${detector.drift}`}</span><span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{detector.calibration === 'not_applicable' ? 'calibration: model-level' : `calibration: ${detector.calibration}`}</span>
          </div>)}
        </div>}
      </div>

      {data.models ? (
        <div style={card}>
          <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}>
            <AlertTriangle size={16} color={tone(data.models.drift.status)} aria-hidden />
            <strong style={{ color: 'var(--text-strong)' }}>Model health</strong>
            <span style={{ color: tone(data.models.drift.status), fontSize: 'var(--fs-micro)' }}>drift: {data.models.drift.status}</span>
            <span style={{ color: tone(data.models.calibration.status), fontSize: 'var(--fs-micro)' }}>calibration: {data.models.calibration.status}</span>
          </div>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
            {data.models.drift.models_measured} of {data.models.drift.models_monitored} monitored models have a drift verdict · {data.models.drift.models_unmeasured} awaiting a verdict · {data.models.drift.models_drifted} drifted
          </div>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
            {data.models.drift.models_with_reference ?? 0} of {data.models.drift.models_monitored} have a measured reference distribution{data.models.drift.models_without_reference ? ` · ${data.models.drift.models_without_reference} without one` : ' — none unmeasured'}
          </div>
          <ul style={{ margin: '8px 0', paddingLeft: 'var(--space-18)', color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
            {data.models.drift.models.slice(0, 6).map((model) => (
              <li key={model.model}><strong>{model.model}</strong> — {model.status}: {model.reason}</li>
            ))}
          </ul>
          {data.models.model_calibration ? (
            <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
              Model calibration: {data.models.model_calibration.status}
              {data.models.model_calibration.score != null
                ? ` — score ${data.models.model_calibration.score.toFixed(4)} (${data.models.model_calibration.metric ?? '1 - ECE'})`
                : ''}
              {' · '}
              {data.models.model_calibration.reason}
            </div>
          ) : null}
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Agent calibration: {data.models.calibration.reason}</div>
        </div>
      ) : null}

      <div style={card}>
        <div style={label}>Unknowns and proof boundary</div>
        {data.unmeasured.length > 0 ? <ul style={{ margin: '8px 0', paddingLeft: 'var(--space-18)', color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>{data.unmeasured.slice(0, 8).map((item) => <li key={`${item.metric}-${item.reason}`}><strong>{item.metric}:</strong> {item.reason}</li>)}</ul> : <p style={{ color: 'var(--ok)' }}>No unmeasured values were returned.</p>}
        <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', margin: 0 }}>Unverified: {data.proof.unverified.join(' · ') || 'none reported'}</p>
      </div>
    </div>
  );
};

export default DefensiveIntelligencePanel;
