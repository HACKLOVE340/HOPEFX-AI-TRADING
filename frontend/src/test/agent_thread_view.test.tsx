import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { AgentThreadView } from '../components/ai/AgentThreadView';
import { aiCoreApi, type AgentThread } from '../hooks/useApi';

const row = {
  message_id: 'm-1',
  task_id: 'task-1',
  correlation_id: 'c-1',
  sender: 'risk_compliance',
  recipient: 'markets_execution',
  topic: 'markets_execution',
  priority: 'secondary',
  status: 'queued',
  confidence: 0.7,
  evidence: ['audit:call-9'],
  recommended_action: 'reduce exposure by 10%',
  timestamp: 1_700_000_000,
  delivered: 1,
  failed: [],
  fanout: 'in-process only: …',
};

const thread: AgentThread = {
  operator: 'operator-7',
  limit: 25,
  scope: 'in-process',
  count: 1,
  messages: [row],
};

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('the agent thread view', () => {
  it('shows who handed what to whom, and that it arrived', async () => {
    vi.spyOn(aiCoreApi, 'agentThread').mockResolvedValue({ data: thread } as never);
    render(<AgentThreadView />);

    expect(await screen.findByText('risk_compliance')).toBeTruthy();
    expect(screen.getByText('markets_execution')).toBeTruthy();
    expect(screen.getByText('reduce exposure by 10%')).toBeTruthy();
    expect(screen.getByText(/received by 1/)).toBeTruthy();
    expect(screen.getByText(/audit:call-9/)).toBeTruthy();
  });

  it('says nobody received a handoff rather than calling it delivered', async () => {
    vi.spyOn(aiCoreApi, 'agentThread').mockResolvedValue({
      data: { ...thread, count: 2, messages: [{ ...row, delivered: 0, failed: ['spy'] }] },
    } as never);
    render(<AgentThreadView />);

    expect(await screen.findByText(/no subscriber received this/)).toBeTruthy();
    expect(screen.getByText(/failed: spy/)).toBeTruthy();
  });

  it('reports an empty thread as empty, not as a failure', async () => {
    vi.spyOn(aiCoreApi, 'agentThread').mockResolvedValue({
      data: { operator: 'operator-7', limit: 25, scope: 'in-process', count: 0, messages: [] },
    } as never);
    render(<AgentThreadView />);

    expect(await screen.findByText(/No hand-offs yet/)).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('shows a refused read as a refusal with a reason', async () => {
    vi.spyOn(aiCoreApi, 'agentThread').mockRejectedValue(new Error('403'));
    render(<AgentThreadView />);

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('could not be read');
    expect(screen.queryByText(/No hand-offs yet/)).toBeNull();
  });

  it('says so when the API is not in this build', async () => {
    const original = aiCoreApi.agentThread;
    // A build that predates the endpoint: the method is absent, not throwing.
    delete (aiCoreApi as { agentThread?: unknown }).agentThread;
    render(<AgentThreadView />);

    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('unavailable'));
    (aiCoreApi as { agentThread?: unknown }).agentThread = original;
  });
});
