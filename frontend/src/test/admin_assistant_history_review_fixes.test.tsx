/**
 * Review findings on /admin/assistant's saved-conversation wiring (pull
 * request 433), each reproduced before it was fixed:
 *
 * - after a stream error, the buffered retry posted without the selected
 *   conversation id, so it could land in the conversation the session label
 *   maps to instead of the one on screen; and once the server had accepted the
 *   turn (it finishes a turn even if the client leaves), a retry duplicated it;
 * - "New conversation" while a reply was arriving cancelled it, but the busy
 *   flag was still set when the new conversation was requested, so nothing was
 *   created and the next prompt continued the old conversation.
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

const USER = { id: 'owner-r', role: 'superadmin', email: 'owner@example.test' };
const KEY = chatThreadKey(USER.id, 'superadmin', ADMIN_ASSISTANT_THREAD);

const renderChat = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AIAssistantSection />
  </QueryClientProvider>,
);

const saved = {
  conversation_id: 'sa1', title: 'Engine', profile: 'superadmin', created_at: null, updated_at: null,
  messages: [
    { message_id: 'a1', role: 'assistant', content: 'The engine is idle.', status: 'complete', mode: 'model', provider: 'ollama', model: 'llama3', notice: null, tools: [], created_at: null, completed_at: null },
  ],
};

let conversation: ReturnType<typeof vi.fn>;
let send: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({
    user: USER,
    chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: 'sa1' } },
  } as never);
  vi.spyOn(aiAssistantApi, 'conversations').mockResolvedValue({ data: { conversations: [] } } as never);
  conversation = vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue({ data: saved } as never) as never;
  send = vi.spyOn(aiAssistantApi, 'send').mockResolvedValue({ data: { response: 'Buffered answer.' } } as never) as never;
});

const ask = async (text: string) => {
  const box = screen.getByRole('textbox', { name: /message/i });
  await userEvent.type(box, text);
  await userEvent.keyboard('{Enter}');
};

describe('/admin/assistant review fixes', () => {
  it('the buffered retry after a stream error stays in the selected conversation', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockRejectedValue(new Error('network dropped') as never);
    renderChat();
    await screen.findByText('The engine is idle.');
    await ask('and now?');
    await waitFor(() => expect(send).toHaveBeenCalled());
    expect(send.mock.calls[0]?.[6]).toBe('sa1');
  });

  it('does not re-send a turn the server already accepted; it reads the saved conversation instead', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation((async (
      _t: string, _s: string, _a: unknown, _b: unknown, onEvent: (e: unknown) => void,
    ) => {
      onEvent({ type: 'status', state: 'accepted', conversation_id: 'sa1', user_message_id: 'u2', reply_message_id: 'a2', persisted: true });
      throw new Error('network dropped');
    }) as never);
    renderChat();
    await screen.findByText('The engine is idle.');
    const before = conversation.mock.calls.length;
    await ask('and now?');
    await waitFor(() => expect(conversation.mock.calls.length).toBeGreaterThan(before));
    expect(send).not.toHaveBeenCalled();
  });

  it('"New conversation" while a reply is arriving starts a new conversation', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation(((
      _t: string, _s: string, _a: unknown, _b: unknown, _e: unknown, signal: AbortSignal,
    ) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    })) as never);
    const create = vi.spyOn(aiAssistantApi, 'createConversation').mockResolvedValue({ data: { conversation_id: 'sa2' } } as never);
    renderChat();
    await screen.findByText('The engine is idle.');
    await ask('a long question');
    await screen.findByText('Streaming');
    // The header action, not the one in the saved-conversation list.
    const header = screen.getAllByRole('button', { name: /new conversation/i })
      .find((b) => !b.closest('nav'));
    expect(header).toBeTruthy();
    await userEvent.click(header as HTMLElement);
    await waitFor(() => expect(create).toHaveBeenCalled());
    await waitFor(() => expect(useStore.getState().chatThreads[KEY]?.serverConversationId).toBe('sa2'));
  });
});
