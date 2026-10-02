/**
 * Tier 3.2: the assistant speaks first. When the account's drawdown crosses
 * the risk manager's own amber early-warning level (60% of the limit), or
 * trading halts, the server queues a notice (`GET /api/chat/notices`) and
 * pushes it live on the private `alerts` WebSocket channel (`type: 'ai_notice'`).
 *
 * The chat shows unseen notices as messages from the assistant — labelled as
 * raised unprompted, with where they came from — fetches again when one
 * arrives live, and marks a notice seen for this user when it is dismissed.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';

const notices = vi.fn();
const noticesSeen = vi.fn();
vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: {
    send: vi.fn(),
    clearHistory: vi.fn().mockResolvedValue({}),
    status: vi.fn().mockResolvedValue({ data: {} }),
    notices: (...a: unknown[]) => notices(...a),
    noticesSeen: (...a: unknown[]) => noticesSeen(...a),
  },
}));
vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    sttSupported: false, ttsSupported: false, listening: false, transcript: '',
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
  }),
}));
vi.mock('../hub/presenceSummons', () => ({ summonPresence: vi.fn(), dismissPresence: vi.fn() }));

import AIChat from '../components/ai/AIChat';
import { AI_NOTICE_EVENT } from '../components/ai/proactiveNotices';

Element.prototype.scrollIntoView = vi.fn();

const AMBER = {
  id: 'n1', at: '2026-10-02T10:00:00+00:00', source: 'risk_manager', level: 'amber',
  title: 'Drawdown passed the early-warning level',
  text: "Heads up: the account's drawdown has reached 6.5%, past the 6.0% early-warning level.",
};

describe('AIChat speaks first about risk', () => {
  beforeEach(() => { notices.mockReset(); noticesSeen.mockReset(); noticesSeen.mockResolvedValue({ data: { marked: 1 } }); });

  it('shows an unseen notice as the assistant, saying it was raised unprompted', async () => {
    notices.mockResolvedValue({ data: { notices: [AMBER] } });
    render(<AIChat sessionId="t" />);
    expect(await screen.findByText(/drawdown has reached 6\.5%/)).toBeTruthy();
    expect(screen.getByText(/raised this without being asked/i)).toBeTruthy();
  });

  it('marks a dismissed notice seen', async () => {
    notices.mockResolvedValue({ data: { notices: [AMBER] } });
    render(<AIChat sessionId="t" />);
    fireEvent.click(await screen.findByRole('button', { name: /dismiss/i }));
    await waitFor(() => expect(noticesSeen).toHaveBeenCalledWith(['n1']));
    await waitFor(() => expect(screen.queryByText(/drawdown has reached 6\.5%/)).toBeNull());
  });

  it('fetches again when a notice arrives live', async () => {
    notices.mockResolvedValueOnce({ data: { notices: [] } }).mockResolvedValue({ data: { notices: [AMBER] } });
    render(<AIChat sessionId="t" />);
    await waitFor(() => expect(notices).toHaveBeenCalledTimes(1));
    window.dispatchEvent(new CustomEvent(AI_NOTICE_EVENT, { detail: AMBER }));
    expect(await screen.findByText(/drawdown has reached 6\.5%/)).toBeTruthy();
  });

  it('a failed fetch is quiet: the chat still works', async () => {
    notices.mockRejectedValue(new Error('offline'));
    render(<AIChat sessionId="t" />);
    await waitFor(() => expect(notices).toHaveBeenCalled());
    expect(screen.getByLabelText('Message')).toBeTruthy();
  });
});
