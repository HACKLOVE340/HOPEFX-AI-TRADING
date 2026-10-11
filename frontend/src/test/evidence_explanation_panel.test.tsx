import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EvidenceExplanationPanel } from '../components/ai/EvidenceExplanationPanel';
import type { DefensiveIntelligenceData } from '../components/ai/DefensiveIntelligencePanel';

const base: DefensiveIntelligenceData = {
  status: 'measured',
  evidence: { source: 'ai.telemetry.snapshot', observed_at: 1, retrieved_at: 2, freshness: '2m', digest: 'sha256:test', confidence: 'high', status: 'measured' },
  detectors: [{ id: 'sequence', label: 'Sequence detector', status: 'measured', quality_gate: 'pass', drift: 'not measured', calibration: 'not measured', served: true, reason: null }],
  capabilities: { total: 5, live: 3, staged: 1, planned: 1, verified: 3, checked: 4, discrepancies: [], readiness_measured: 3, readiness_unknown_reachability: 1 },
  agent: { scope: 'defensive read-only', tools: ['inspect_evidence'], external_execution: 'refused', human_approval_required: true, max_steps: 3, timeout_s: 85, limits_status: 'measured' },
  decisions: { side_effects: 'refused', promotion: 'refused without evidence', refusal_boundary: 'no external execution' },
  unmeasured: [],
  proof: { automated: ['contract'], static: ['policy'], runtime: ['test'], unverified: [] },
};

describe('evidence explanation ledger', () => {
  it('walks through observed evidence and never exposes an executable action', async () => {
    const user = userEvent.setup();
    render(<EvidenceExplanationPanel data={base} onOpenGovernance={vi.fn()} />);
    expect(screen.getByText(/ai\.telemetry\.snapshot/i)).toBeTruthy();
    expect(screen.getByText(/sha256:test/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Go to Why this follows/i }));
    expect(screen.getByText(/detector rows were returned/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Go to Next safe step/i }));
    expect(screen.getByText(/external targets/i)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /execute|scan|contain|target/i })).toBeNull();
    expect(screen.queryByText(/chain-of-thought/i)).toBeTruthy();
  });

  it('preserves unknowns instead of turning them into healthy values', async () => {
    const user = userEvent.setup();
    const degraded = { ...base, status: 'degraded' as const, unmeasured: [{ metric: 'calibration', reason: 'no calibration window' }] };
    render(<EvidenceExplanationPanel data={degraded} />);
    await user.click(screen.getByRole('button', { name: /Go to Unknowns/i }));
    expect(screen.getByText(/calibration:/i)).toBeTruthy();
    expect(screen.getByText(/no calibration window/i)).toBeTruthy();
    expect(screen.queryByText(/healthy value/i)).toBeNull();
  });
});
