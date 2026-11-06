import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';

const GUIDANCE = 'Run a local model with Ollama or set a vendor key.';

const stream = vi.fn(async (
  _message: string,
  _session: string | undefined,
  _images: unknown,
  _generation: string | undefined,
  onEvent: (event: unknown) => void,
) => {
  onEvent({
    type: 'done',
    response: `Reference answer.\n\n_(Offline answer from the platform's own reference — no AI model answered. ${GUIDANCE})_`,
    mode: 'offline',
    notice: GUIDANCE,
  });
});

vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: {
    stream: (...args: Parameters<typeof stream>) => stream(...args),
    send: vi.fn(),
    clearHistory: vi.fn().mockResolvedValue({}),
    notices: vi.fn().mockResolvedValue({ data: { notices: [] } }),
    noticesSeen: vi.fn().mockResolvedValue({}),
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

Element.prototype.scrollIntoView = vi.fn();

describe('an offline answer says its caveat exactly once', () => {
  it('the fix-it guidance is not rendered twice', async () => {
    render(<AIChat sessionId="assistant" />);
    const input = screen.getByRole('textbox');
    fireEvent.change(input, { target: { value: 'What is my balance?' } });
    fireEvent.click(screen.getByRole('button', { name: /send/i }));
    await screen.findByText(/Reference answer/);
    // The guidance appears once — inside the answer's own caveat — and the
    // separate notice block stays silent for offline turns.
    expect(screen.getAllByText(new RegExp(GUIDANCE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).length).toBe(1);
  });
});
