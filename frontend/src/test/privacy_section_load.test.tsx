/**
 * The privacy section loads through useFetch. A failed load must say so and
 * must not show the form, because the form is where a save would write defaults
 * back over the operator's real data-sharing choices. A retry that succeeds
 * shows what the server actually holds.
 */
import { describe, expect, it, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { api } from '../hooks/useApi';
import PrivacySection from '../pages/settings/PrivacySection';

afterEach(() => vi.restoreAllMocks());

describe('the privacy section loads through useFetch', () => {
  it('refuses to show the form after a failed load, and says nothing was changed', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.spyOn(api, 'get').mockRejectedValue(Object.assign(new Error('boom'), { response: { status: 500 } }));
    render(<PrivacySection />);
    expect(await screen.findByText(/Couldn't load your privacy settings/i)).toBeTruthy();
    expect(screen.queryByText('Share performance stats')).toBeNull();
  });

  it('shows what the server holds after a retry succeeds', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const get = vi.spyOn(api, 'get')
      .mockRejectedValueOnce(Object.assign(new Error('boom'), { response: { status: 500 } }))
      .mockResolvedValueOnce({ data: { share_performance: true, share_trades: false, share_signals: false, allow_copy_trading: false } } as never);
    render(<PrivacySection />);
    fireEvent.click(await screen.findByRole('button', { name: /retry/i }));
    expect(await screen.findByText('Share performance stats')).toBeTruthy();
    await waitFor(() => expect(get.mock.calls.filter((c) => c[0] === '/settings/privacy')).toHaveLength(2));
  });
});
