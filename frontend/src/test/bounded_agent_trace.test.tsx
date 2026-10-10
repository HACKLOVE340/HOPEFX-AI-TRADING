import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { BoundedAgentTrace } from '../components/ai/BoundedAgentTrace';
import { DefenderContextPanel } from '../components/ai/DefenderContextPanel';

describe('bounded AI Core defensive surfaces', () => {
  it('shows the execution refusal and the five bounded stages', () => {
    render(<BoundedAgentTrace data={{ agent: { scope: 'read-only', tools: ['inspect_evidence'], external_execution: 'refused', human_approval_required: true, max_steps: null, timeout_s: null, limits_status: 'unmeasured' } } as any} />);
    expect(screen.getByText('Perception')).toBeTruthy();
    expect(screen.getByText('Executor')).toBeTruthy();
    expect(screen.getByText(/refused/i)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /execute|scan target|contain/i })).toBeNull();
  });
  it('keeps references defensive and linked to guarded existing routes', () => {
    render(<DefenderContextPanel />);
    expect(screen.getByText('MITRE ATT&CK')).toBeTruthy();
    expect(screen.getByText(/not operational instructions/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: /NIST CSF 2.0/i })).toHaveAttribute('href', '/transparency');
  });
});
