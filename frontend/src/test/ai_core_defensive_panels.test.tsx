import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { DefensiveIntelligencePanel } from '../components/ai/DefensiveIntelligencePanel';

const DATA = {
  status: 'degraded' as const,
  evidence: { source: 'ai-core-live-read-surface', observed_at: 0, retrieved_at: 0, freshness: 'request-time', digest: null, confidence: 'bounded', status: 'degraded' },
  detectors: [{ id: 'sequence', label: 'sequence', status: 'unmeasured', quality_gate: 'pass', drift: 'unmeasured', calibration: 'unmeasured', served: false, reason: 'consumer evidence is not registered' }],
  capabilities: { total: 3, live: 1, staged: 1, planned: 1, verified: 1, checked: 2, discrepancies: [], readiness_measured: 1, readiness_unknown_reachability: 2 },
  agent: { scope: 'read-only AI Core evidence', tools: ['inspect_evidence'], external_execution: 'refused', human_approval_required: true, max_steps: null, timeout_s: null, limits_status: 'unmeasured' },
  decisions: { side_effects: 'none', promotion: 'separate gated workflow', refusal_boundary: 'no external target execution' },
  unmeasured: [{ metric: 'sequence calibration', reason: 'consumer evidence is not registered' }],
  proof: { automated: ['readiness_vectors'], static: ['admin_viewer_gate'], runtime: [], unverified: ['detector usefulness in production traffic'] },
};

const MODELS = {
  drift: {
    status: 'reference_insufficient',
    models_monitored: 2,
    models_measured: 0,
    models_unmeasured: 2,
    models_drifted: 0,
    status_counts: { reference_insufficient: 2 },
    reason: 'every monitored model reports a drift state of its own',
    models: [
      { model: 'lstm_signal', status: 'reference_insufficient', reference_samples: 0, window_samples: 0, reason: '0 measured out-of-sample probabilities against the 100 needed' },
      { model: 'rl_ppo', status: 'reference_insufficient', reference_samples: 0, window_samples: 0, reason: '0 measured out-of-sample probabilities against the 100 needed' },
    ],
  },
  calibration: {
    status: 'unmeasured',
    resolved_predictions: 0,
    reason: 'no agent has resolved a stated prediction against an outcome yet',
    agents: {},
    gaps: [],
  },
};

describe('defensive intelligence panel', () => {
  it('shows provenance and never paints an unmeasured detector healthy', () => {
    render(<DefensiveIntelligencePanel data={DATA} isLoading={false} isError={false} onRetry={() => undefined} />);
    expect(screen.getByText('ai-core-live-read-surface')).toBeTruthy();
    expect(screen.getByText('unmeasured')).toBeTruthy();
    expect(screen.queryByText('healthy')).toBeNull();
    expect(screen.getByText(/sequence calibration/i)).toBeTruthy();
  });

  it('reports drift and calibration once, per model, instead of per capability row', () => {
    const data = { ...DATA, detectors: [{ ...DATA.detectors[0]!, drift: 'not_applicable', calibration: 'not_applicable' }], models: MODELS };
    render(<DefensiveIntelligencePanel data={data} isLoading={false} isError={false} onRetry={() => undefined} />);

    // The row points at the measurement rather than repeating an unknown.
    expect(screen.getByText('drift: model-level')).toBeTruthy();
    expect(screen.getByText('calibration: model-level')).toBeTruthy();
    // And the measurement itself is on the panel, with the number that would change it.
    expect(screen.getByText(/drift: reference_insufficient/i)).toBeTruthy();
    expect(screen.getByText(/0 of 2 monitored models have a drift verdict/i)).toBeTruthy();
    expect(screen.getAllByText(/0 measured out-of-sample probabilities against the 100 needed/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/no agent has resolved a stated prediction/i)).toBeTruthy();
    // A model with no reference is never painted as a clean bill of health.
    expect(screen.queryByText(/drift: stable/i)).toBeNull();
  });

  it('omits the model block when the endpoint returns none', () => {
    render(<DefensiveIntelligencePanel data={DATA} isLoading={false} isError={false} onRetry={() => undefined} />);
    expect(screen.queryByText(/Model health/i)).toBeNull();
  });
});
