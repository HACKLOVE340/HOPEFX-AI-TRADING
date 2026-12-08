/**
 * /admin/assistant (superadmin/AIAssistantSection.tsx) kept its conversation in
 * component state only: a reload, Back, or leaving the page lost it, though
 * every model turn was saved server-side. It now remembers the saved
 * conversation id (per user) and reads the conversation from the server.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { aiAssistantApi } from '../hooks/useApi';
import { useStore } from '../store';
import { chatThreadKey } from '../lib/continuity';
import AIAssistantSection, { ADMIN_ASSISTANT_THREAD } from '../pages/superadmin/AIAssistantSection';

const USER = { id: 'owner', role: 'superadmin', email: 'owner@example.test' };
const KEY = chatThreadKey(USER.id, 'superadmin', ADMIN_ASSISTANT_THREAD);

const renderChat = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AIAssistantSection />
  </QueryClientProvider>,
);

let stream: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({
    user: USER,
    chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: 'sa1' } },
  } as never);
  vi.spyOn(aiAssistantApi, 'conversations').mockResolvedValue({ data: { conversations: [] } } as never);
  vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue({ data: {
    conversation_id: 'sa1', title: 'Engine', profile: 'superadmin', created_at: null, updated_at: null,
    messages: [
      { message_id: 'u1', role: 'user', content: 'How is the engine?', status: 'complete', mode: null, provider: null, model: null, notice: null, tools: [], created_at: null, completed_at: null },
      { message_id: 'a1', role: 'assistant', content: 'The engine is idle.', status: 'complete', mode: 'model', provider: 'ollama', model: 'llama3', notice: null, tools: [], created_at: null, completed_at: null },
    ],
  } } as never);
  stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementation((async (
    _t: string, _s: string, _a: unknown, _b: unknown, onEvent: (e: unknown) => void,
  ) => {
    onEvent({ type: 'status', state: 'accepted', conversation_id: 'sa1', persisted: true });
    onEvent({ type: 'done', response: 'Answered.', provider: 'ollama', model: 'llama3' });
  }) as never) as never;
});

describe('/admin/assistant reads its saved conversation', () => {
  it('shows the saved messages and the model that answered after a reload', async () => {
    renderChat();
    expect(await screen.findByText('The engine is idle.')).toBeTruthy();
    expect(screen.getByText('How is the engine?')).toBeTruthy();
    expect(screen.getAllByText(/ollama · llama3/).length).toBeGreaterThan(0);
  });

  it('continues the saved conversation when it sends', async () => {
    renderChat();
    await screen.findByText('The engine is idle.');
    const box = screen.getByRole('textbox', { name: /message/i });
    await userEvent.type(box, 'and now?');
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(stream).toHaveBeenCalled());
    expect(stream.mock.calls[0]?.[7]).toBe('sa1');
  });
});
