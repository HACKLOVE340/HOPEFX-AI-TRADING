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

describe('defensive intelligence panel', () => {
  it('shows provenance and never paints an unmeasured detector healthy', () => {
    render(<DefensiveIntelligencePanel data={DATA} isLoading={false} isError={false} onRetry={() => undefined} />);
    expect(screen.getByText('ai-core-live-read-surface')).toBeTruthy();
    expect(screen.getByText('unmeasured')).toBeTruthy();
    expect(screen.queryByText('healthy')).toBeNull();
    expect(screen.getByText(/sequence calibration/i)).toBeTruthy();
  });
});
