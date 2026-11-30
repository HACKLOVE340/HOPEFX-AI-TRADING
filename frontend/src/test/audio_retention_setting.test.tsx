import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { api } from '../hooks/useApi';
import AudioRetentionSetting from '../components/privacy/AudioRetentionSetting';

const body = (policy: string) => ({
  data: { audio_retention: { policy, retention_days: policy === 'none' ? 0 : 30, options: ['none', '30_days', '1_year'],
    privacy_note: 'With None only turn timing is recorded and no audio is written.', changed_by: null, changed_at: null } },
});

beforeEach(() => vi.restoreAllMocks());

describe('Audio retention setting', () => {
  it('shows the three options with None selected by default and the privacy note', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(body('none') as never);
    render(<AudioRetentionSetting />);
    const none = await screen.findByRole('radio', { name: /none/i });
    expect(none).toBeChecked();
    expect(screen.getByRole('radio', { name: /30 days/i })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: /1 year/i })).toBeInTheDocument();
    expect(screen.getByText(/no audio is written/i)).toBeInTheDocument();
  });

  it('saves a change through the server and shows what the server stored', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(body('none') as never);
    const put = vi.spyOn(api, 'put').mockResolvedValue({ data: { policy: '30_days', retention_days: 30 } } as never);
    render(<AudioRetentionSetting />);
    fireEvent.click(await screen.findByRole('radio', { name: /30 days/i }));
    await waitFor(() => expect(put).toHaveBeenCalledWith('/privacy/consent/audio-retention', { policy: '30_days' }));
    expect(screen.getByRole('radio', { name: /30 days/i })).toBeChecked();
  });

  it('keeps the stored value and says so when a save fails', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(body('none') as never);
    vi.spyOn(api, 'put').mockRejectedValue(new Error('503'));
    render(<AudioRetentionSetting />);
    fireEvent.click(await screen.findByRole('radio', { name: /1 year/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/not saved/i);
    expect(screen.getByRole('radio', { name: /none/i })).toBeChecked();
  });

  it('renders nothing for someone the server does not let read it', async () => {
    vi.spyOn(api, 'get').mockRejectedValue({ response: { status: 403 } });
    const { container } = render(<AudioRetentionSetting />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});
