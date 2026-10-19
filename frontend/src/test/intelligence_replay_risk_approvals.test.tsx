import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const { replayApi, tradingApi, safePlatformApi } = vi.hoisted(() => ({
  replayApi: {
    listSessions: vi.fn(),
    createSession: vi.fn(),
    runSession: vi.fn(),
    deleteSession: vi.fn(),
  },
  tradingApi: { riskMetrics: vi.fn(), riskLimits: vi.fn() },
  safePlatformApi: { proposals: vi.fn(), decideProposal: vi.fn() },
}));
vi.mock('../hooks/useApi', () => ({ replayApi, tradingApi, safePlatformApi }));

import { ReplayWorkspace, RiskWorkspace } from '../pages/intelligence/workspaces/GovernanceWorkspace';
import ApprovalsWorkspace from '../pages/intelligence/workspaces/ApprovalsWorkspace';

const safe = { status: 'ready' as const, data: { paper_mode: true }, updatedAt: Date.now() };
const session = { session_id: 'r-1', symbol: 'XAUUSD', timeframe: 'H1', start_date: '2024-01-01', end_date: '2024-06-30', current_bar: 4, total_bars: 20, current_price: 2050, pnl: 12, status: 'idle' };
const proposal = { id: 'p-1', title: 'Research change', kind: 'research', scope: 'model', reason: 'Measure a safer change', status: 'pending', created_by: 'operator', rollback_plan: 'restore checkpoint' };

function renderWorkspace(element: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{element}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.resetAllMocks();
  replayApi.listSessions.mockResolvedValue({ data: [] });
  tradingApi.riskMetrics.mockResolvedValue({ data: { open_risk_pct: 1.2 } });
  tradingApi.riskLimits.mockResolvedValue({ data: { max_open_risk_pct: 5 } });
  safePlatformApi.proposals.mockResolvedValue({ data: { items: [proposal], approval_required: true } });
  safePlatformApi.decideProposal.mockResolvedValue({ data: { message: 'Decision recorded' } });
});

describe('intelligence operational workspaces', () => {
  it('keeps replay empty distinct from initial loading and opens an in-place create action', async () => {
    const user = userEvent.setup();
    renderWorkspace(<ReplayWorkspace degraded={false} safe={safe} />);
    expect(await screen.findByText('No replay sessions')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Create the first session' }));
    expect(screen.getByRole('button', { name: 'Create session' })).toBeVisible();
    expect(screen.queryByText('Loading replay sessions…')).not.toBeInTheDocument();
  });

  it('reports replay read failure and retries in place, then reports an action result', async () => {
    replayApi.listSessions.mockRejectedValueOnce({ response: { status: 503, data: { detail: 'Replay store unavailable' } } }).mockResolvedValue({ data: [session] });
    replayApi.runSession.mockResolvedValue({ data: session });
    const user = userEvent.setup();
    renderWorkspace(<ReplayWorkspace degraded={false} safe={safe} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Replay store unavailable');
    await user.click(screen.getByRole('button', { name: 'Retry loading sessions' }));
    await user.click(await screen.findByRole('button', { name: /XAUUSD · H1/ }));
    await user.click(screen.getByRole('button', { name: /Run 10 bars/ }));
    await waitFor(() => expect(replayApi.runSession).toHaveBeenCalledWith('r-1', 10));
    expect(await screen.findByRole('status')).toHaveTextContent('Replay advanced by 10 bars');
  });

  it('marks denied risk readings explicitly and exposes a successful refresh result', async () => {
    tradingApi.riskMetrics.mockRejectedValueOnce({ response: { status: 403 } }).mockResolvedValue({ data: { open_risk_pct: 1.2 } });
    const user = userEvent.setup();
    renderWorkspace(<RiskWorkspace degraded={false} safe={safe} />);
    expect(await screen.findByText(/Access denied \(403\)/)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Refresh risk readings' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Risk readings refreshed');
  });

  it('loads the approval queue, inspects a proposal, and records the decision in place', async () => {
    const user = userEvent.setup();
    renderWorkspace(<ApprovalsWorkspace safe={safe} />);
    expect(await screen.findByRole('button', { name: /Research change/ })).toBeVisible();
    await user.click(screen.getByRole('button', { name: /Research change/ }));
    await user.type(screen.getByLabelText('Approval decision reason'), 'Reviewed evidence');
    await user.click(screen.getByRole('button', { name: /Approve/ }));
    await waitFor(() => expect(safePlatformApi.decideProposal).toHaveBeenCalledWith({ proposal_id: 'p-1', decision: 'approve', reason: 'Reviewed evidence' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Decision recorded');
  });
});
