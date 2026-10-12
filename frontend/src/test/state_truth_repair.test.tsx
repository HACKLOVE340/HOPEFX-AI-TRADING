import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';

const status = {
  daily_loss_pct: 0.01,
  daily_loss_limit: 0.05,
  max_drawdown_pct: 0.02,
  max_drawdown_limit: 0.1,
  profit_target_pct: 0.2,
  profit_target_amount: 200,
  profit_target_goal: 1000,
  trading_days_completed: 2,
  trading_days_required: 5,
  paused: false,
  kill_switch_active: false,
  ai_message: 'Monitoring',
  current_equity: 10_000,
  starting_equity: 10_000,
};

const breach = {
  alert_id: 'breach-1',
  alert_type: 'daily_loss',
  message: 'Daily loss is approaching the limit',
  severity: 'warning' as const,
  created_at: '2026-01-01T00:00:00Z',
  acknowledged: false,
};

const { propFirmExtApi, api } = vi.hoisted(() => ({
  propFirmExtApi: {
    status: vi.fn(),
    history: vi.fn(),
    dailyStats: vi.fn(),
    breachAlerts: vi.fn(),
    acknowledgeAlert: vi.fn(),
  },
  api: {
    get: vi.fn(),
    post: vi.fn(),
    delete: vi.fn(),
  },
}));

vi.mock('../hooks/useApi', () => ({ propFirmExtApi, api }));
vi.mock('../store', () => {
  const state = { isAuthenticated: true, triggeredAlerts: [], feedLive: true };
  const useStore = (selector: (value: typeof state) => unknown) => selector(state);
  return {
    useStore,
    selectIsAuth: (value: typeof state) => value.isAuthenticated,
    useHasHydrated: () => true,
    selectTriggeredAlerts: (value: typeof state) => value.triggeredAlerts,
    selectFeedLive: (value: typeof state) => value.feedLive,
  };
});

import PropFirmTracker from '../pages/PropFirmTracker';
import PriceAlerts from '../pages/PriceAlerts';

function renderWithQuery(ui: React.ReactElement) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  );
  return queryClient;
}

function setPropDefaults() {
  propFirmExtApi.status.mockResolvedValue({ data: status });
  propFirmExtApi.history.mockResolvedValue({ data: [] });
  propFirmExtApi.dailyStats.mockResolvedValue({ data: [] });
  propFirmExtApi.breachAlerts.mockResolvedValue({ data: [] });
  propFirmExtApi.acknowledgeAlert.mockResolvedValue({ data: {} });
}

describe('state truth repairs', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setPropDefaults();
    api.get.mockImplementation((path: string) => {
      if (path === '/alerts/') return Promise.resolve({ data: [] });
      return Promise.resolve({ data: [] });
    });
  });

  it('does not render a cold breach-alert failure as an empty all-clear result', async () => {
    propFirmExtApi.breachAlerts.mockRejectedValue(new Error('server unavailable'));
    renderWithQuery(<PropFirmTracker />);
    fireEvent.click(screen.getByRole('tab', { name: /^Alerts/ }));

    expect(await screen.findByText(/Breach alerts are unavailable/i)).toBeTruthy();
    expect(screen.queryByText(/All limits within bounds/i)).toBeNull();
  });

  it('keeps warm breach alerts visible but labels a failed refresh as stale', async () => {
    propFirmExtApi.breachAlerts
      .mockResolvedValueOnce({ data: [breach] })
      .mockRejectedValueOnce(new Error('refresh failed'));
    const queryClient = renderWithQuery(<PropFirmTracker />);
    fireEvent.click(screen.getByRole('tab', { name: /^Alerts/ }));
    expect(await screen.findByText(/Daily loss is approaching/i)).toBeTruthy();

    await act(async () => {
      await queryClient.refetchQueries({ queryKey: ['prop-firm-alerts'] });
    });
    expect(await screen.findByText(/last loaded breach alerts; they may be stale/i)).toBeTruthy();
    expect(screen.getByText(/Daily loss is approaching/i)).toBeTruthy();
  });

  it('distinguishes a successful empty breach-alert response from failure', async () => {
    propFirmExtApi.breachAlerts.mockResolvedValue({ data: [] });
    renderWithQuery(<PropFirmTracker />);
    fireEvent.click(screen.getByRole('tab', { name: /^Alerts/ }));

    expect(await screen.findByText(/No breach alerts were returned as of this check/i)).toBeTruthy();
    expect(screen.queryByText(/unavailable right now/i)).toBeNull();
  });

  it('shows a rejected acknowledgement as retryable and leaves the alert open', async () => {
    propFirmExtApi.breachAlerts.mockResolvedValue({ data: [breach] });
    propFirmExtApi.acknowledgeAlert.mockRejectedValue(new Error('permission denied'));
    renderWithQuery(<PropFirmTracker />);
    fireEvent.click(screen.getByRole('tab', { name: /^Alerts/ }));
    await screen.findByText(/Daily loss is approaching/i);

    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    expect(await screen.findByText(/Acknowledgement failed/i)).toBeTruthy();
    expect(screen.getByText(/This alert remains open/i)).toBeTruthy();
    expect(screen.getByRole('button', { name: /Retry acknowledgement/i })).toBeTruthy();
    expect(screen.queryByText(/Acknowledged by server/i)).toBeNull();
  });

  it('keeps trigger-history failure independent from a successful empty active-alert result', async () => {
    api.get.mockImplementation((path: string) => {
      if (path === '/alerts/') return Promise.resolve({ data: [] });
      return Promise.reject(new Error('history unavailable'));
    });
    renderWithQuery(<PriceAlerts />);
    fireEvent.click(screen.getByRole('button', { name: /Trigger History/i }));

    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/history unavailable/i));
    expect(screen.queryByText(/No triggers were returned/i)).toBeNull();
  });
});
