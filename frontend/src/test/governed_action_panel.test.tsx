import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { GovernedActionPanel } from '../components/ai/GovernedActionPanel';
import { aiCoreApi } from '../hooks/useApi';
import type { DefensiveIntelligenceData } from '../components/ai/DefensiveIntelligencePanel';

const data = {
  status: 'degraded', evidence: { source: 'ai-core-live-read-surface', observed_at: 1, retrieved_at: 1, freshness: 'request-time', confidence: 'bounded', status: 'degraded', digest: null },
  detectors: [], capabilities: { total: 1, live: 0, staged: 1, planned: 0, verified: 0, checked: 1, discrepancies: [], readiness_measured: 0, readiness_unknown_reachability: 1 },
  agent: { scope: 'defensive', tools: ['inspect_evidence'], external_execution: 'refused', human_approval_required: true, max_steps: 3, timeout_s: 30, limits_status: 'measured' }, decisions: { side_effects: 'none', promotion: 'gated', refusal_boundary: 'no external target execution' }, unmeasured: [{ metric: 'calibration', reason: 'no window' }], proof: { automated: [], static: [], runtime: [], unverified: [] },
} as DefensiveIntelligenceData;

describe('governed AI Core action panel', () => {
  it('generates an attributed explanation and creates a review task', async () => {
    const user = userEvent.setup();
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot', 'human', 'neutral'] }, speech: { cloud_tts: false } } } as never);
    vi.spyOn(aiCoreApi, 'explanation').mockResolvedValue({ data: { text: 'The evidence is degraded; calibration is unknown.', provider: 'local', model: 'safe-model' } } as never);
    vi.spyOn(aiCoreApi, 'createReviewTask').mockResolvedValue({ data: { task: { id: 'task-1', title: 'Review AI Core defensive evidence', status: 'open' } } } as never);
    render(<GovernedActionPanel data={data} />);
    await user.click(screen.getByRole('button', { name: /Generate explanation/i }));
    expect(await screen.findByText(/calibration is unknown/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Create review task/i }));
    // Creating a task changes state, so it waits for an explicit "Do it".
    expect(screen.getByRole('alertdialog', { name: /Confirm action/i })).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Do it/i }));
    expect(await screen.findByText(/Review task created/i)).toBeTruthy();
    expect(screen.getByText(/execute against external targets/i)).toBeTruthy();
  });

  it('exposes opt-in presentation controls without auto-starting speech', async () => {
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot', 'human', 'neutral'] }, speech: { cloud_tts: false } } } as never);
    render(<GovernedActionPanel data={data} />);
    expect(screen.getByText(/auto-start off/i)).toBeTruthy();
    expect(screen.getByLabelText(/Speak only when requested/i)).not.toBeChecked();
    expect(screen.getByLabelText(/Haptic cue on completed action/i)).not.toBeChecked();
  });

  it('runs a read-only action at once, and asks before one that changes state', async () => {
    const user = userEvent.setup();
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot'] }, speech: { cloud_tts: false } } } as never);
    const tool = vi.spyOn(aiCoreApi, 'safeTool').mockResolvedValue({ data: { tool: 'system_ops.service_health', allowed: true, value: {} } } as never);
    const createTask = vi.spyOn(aiCoreApi, 'createReviewTask').mockResolvedValue({ data: { task: { id: 't', title: 'x', status: 'open' } } } as never);
    // The spy is shared with the test above, so start from a clean count.
    tool.mockClear();
    createTask.mockClear();
    render(<GovernedActionPanel data={data} />);
    await user.click(screen.getByRole('button', { name: /Run service-health tool/i }));
    expect(tool).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: /Create review task/i }));
    expect(createTask).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /Cancel/i }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(createTask).not.toHaveBeenCalled();
  });
});
