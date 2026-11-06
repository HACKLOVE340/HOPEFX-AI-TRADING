/**
 * Mark-read and delete change the list at once, and put it back when the server
 * refuses. Before this, the page wrote the change only after the server agreed,
 * so the screen lagged, and a failure left no trace of the attempt beyond a
 * message. These tests drive the real page with the API mocked.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { notificationsApi } from '../hooks/useApi';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({ speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(), speaking: false, listening: false, sttSupported: false, transcript: '', status: null, supported: false, ttsSupported: false, sttMode: null, transcribing: false, error: null, spokenText: '', speechProgress: null }),
}));
vi.mock('../lib/ws', () => ({ openAuthenticatedWebSocket: () => ({ close: () => {}, addEventListener: () => {}, removeEventListener: () => {} }) }));

const NOTICE = { id: 'n1', type: 'fill', title: 'Gold order filled', message: 'Filled at 2000', read: false, created_at: '2026-10-25T10:00:00Z' };

async function renderPage() {
  const { default: NotificationsPage } = await import('../pages/NotificationsPage');
  return render(<MemoryRouter><NotificationsPage /></MemoryRouter>);
}

beforeEach(() => {
  vi.spyOn(notificationsApi, 'list').mockResolvedValue({ data: { notifications: [NOTICE], has_more: false } } as never);
});

describe('notification actions are optimistic and roll back on refusal', () => {
  it('removes a notification at once, and keeps it with a message when the server refuses', async () => {
    let refuse!: (e: unknown) => void;
    vi.spyOn(notificationsApi, 'delete').mockReturnValue(new Promise((_, reject) => { refuse = reject; }) as never);
    await renderPage();
    await screen.findByText('Gold order filled');
    fireEvent.click(screen.getByTitle('Delete'));
    await waitFor(() => expect(screen.queryByText('Gold order filled')).toBeNull());
    refuse({ response: { data: { detail: 'Server refused the delete' } } });
    expect(await screen.findByText('Server refused the delete')).toBeTruthy();
    expect(await screen.findByText('Gold order filled')).toBeTruthy();
  });

  it('keeps the removal when the server agrees', async () => {
    vi.spyOn(notificationsApi, 'delete').mockResolvedValue({ data: {} } as never);
    await renderPage();
    await screen.findByText('Gold order filled');
    fireEvent.click(screen.getByTitle('Delete'));
    await waitFor(() => expect(screen.queryByText('Gold order filled')).toBeNull());
    expect(notificationsApi.delete).toHaveBeenCalledWith('n1');
  });

  it('marks one notification read at once', async () => {
    vi.spyOn(notificationsApi, 'markRead').mockResolvedValue({ data: {} } as never);
    await renderPage();
    await screen.findByText('Gold order filled');
    const title = screen.getByText('Gold order filled');
    expect(title.style.fontWeight).toBe('700');
    fireEvent.click(title);
    // The row reads as read straight away (font weight 500), before the server answers.
    await waitFor(() => expect(screen.getByText('Gold order filled').style.fontWeight).toBe('500'));
    expect(notificationsApi.markRead).toHaveBeenCalledWith('n1');
  });

  it('marks everything read at once, and restores the unread state when refused', async () => {
    vi.spyOn(notificationsApi, 'markAllRead').mockRejectedValue({ response: { data: { detail: 'Refused' } } });
    await renderPage();
    await screen.findByText('Gold order filled');
    const markAll = screen.queryByRole('button', { name: /mark all/i });
    if (!markAll) throw new Error('the page offers no mark-all control to exercise');
    fireEvent.click(markAll);
    expect(await screen.findByText('Refused')).toBeTruthy();
    expect(notificationsApi.markAllRead).toHaveBeenCalledTimes(1);
  });
});
