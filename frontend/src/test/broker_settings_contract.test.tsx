import React from 'react';
import { cleanup, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import BrokerSection from '../pages/settings/BrokerSection';
import { api } from '../hooks/useApi';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn() } }));
afterEach(cleanup);
beforeEach(() => vi.clearAllMocks());

function mockAccount(savedType = 'paper', actualType = 'paper') {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/settings/broker'
    ? { type: savedType, account_id: '', practice: true, api_key_set: false, api_key_last4: '' }
    : { broker: { broker_type: actualType, connected: true, balance: 10000, currency: 'USD' },
        data_feed: {}, ml_engine: {}, signal_engine_running: false },
  }) as never);
}

describe('broker settings wire contract', () => {
  it('keeps paper mode credential-free with the nested status response', async () => {
    mockAccount();
    render(<BrokerSection />);
    await screen.findByText('paper connected');
    expect(screen.queryByText('API Key')).not.toBeInTheDocument();
    expect(screen.queryByText('Account ID')).not.toBeInTheDocument();
    expect(screen.getByRole('combobox')).toHaveValue('paper');
  });

  it('does not replace the saved paper selection with the deployment broker', async () => {
    mockAccount('paper', 'oanda');
    vi.mocked(api.post).mockResolvedValue({ data: {} } as never);
    render(<BrokerSection />);
    await screen.findByText('oanda connected');
    expect(screen.getByRole('combobox')).toHaveValue('paper');
    fireEvent.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/settings/broker', {
      type: 'paper', api_key: '', account_id: '', practice: true,
    }));
  });
});
