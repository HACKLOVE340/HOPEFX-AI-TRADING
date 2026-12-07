/**
 * Second review of /admin/assistant's saved-conversation wiring (pull request
 * 433), each reproduced before it was fixed:
 *
 * - a send made while "New conversation" was still being created went to the
 *   old conversation, and the new one was never selected;
 * - a saved-history read replaced every message, wiping lookup results, which
 *   are made in the browser and never saved;
 * - "New conversation" cleared the transcript before creating; when creation
 *   failed the old conversation stayed selected but blank until a reload.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { aiAssistantApi, superadminApi } from '../hooks/useApi';
import { useStore } from '../store';
import { chatThreadKey } from '../lib/continuity';
import AIAssistantSection, { ADMIN_ASSISTANT_THREAD } from '../pages/superadmin/AIAssistantSection';

const USER = { id: 'owner-2r', role: 'superadmin', email: 'owner@example.test' };
const KEY = chatThreadKey(USER.id, 'superadmin', ADMIN_ASSISTANT_THREAD);

const renderChat = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AIAssistantSection />
  </QueryClientProvider>,
);

const m = (id: string, role: string, content: string) => ({
  message_id: id, role, content, status: 'complete', mode: role === 'user' ? null : 'model',
  provider: role === 'user' ? null : 'ollama', model: role === 'user' ? null : 'llama3',
  notice: null, tools: [], created_at: null, completed_at: null,
});
const saved = (id: string, messages: unknown[]) => ({ data: {
  conversation_id: id, title: 'Engine', profile: 'superadmin', created_at: null, updated_at: null, messages,
} });

const seed = (id: string | null) => useStore.setState({
  user: USER,
  chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: id } },
} as never);

const headerNew = () => {
  const b = screen.getAllByRole('button', { name: /new conversation/i }).find((x) => !x.closest('nav'));
  expect(b).toBeTruthy();
  return b as HTMLElement;
};

const ask = async (text: string) => {
  const box = screen.getByRole('textbox', { name: /message/i });
  await userEvent.type(box, text);
  await userEvent.keyboard('{Enter}');
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(aiAssistantApi, 'conversations').mockResolvedValue({ data: { conversations: [] } } as never);
});

describe('/admin/assistant: second review', () => {
  it('does not send into the old conversation while a new one is being created', async () => {
    seed('sa1');
    vi.spyOn(aiAssistantApi, 'conversation').mockImplementation((async (id: string) => saved(id, id === 'sa1' ? [m('a1', 'assistant', 'The engine is idle.')] : [])) as never);
    const stream = vi.spyOn(aiAssistantApi, 'stream').mockResolvedValue(undefined as never);
    let resolveCreate: (v: unknown) => void = () => {};
    vi.spyOn(aiAssistantApi, 'createConversation').mockReturnValue(new Promise((r) => { resolveCreate = r; }) as never);
    renderChat();
    await screen.findByText('The engine is idle.');
    await userEvent.click(headerNew());
    await ask('typed during creation');
    expect(stream.mock.calls.some((c) => c[7] === 'sa1')).toBe(false);
    await act(async () => { resolveCreate({ data: { conversation_id: 'sa2' } }); });
    await waitFor(() => expect(useStore.getState().chatThreads[KEY]?.serverConversationId).toBe('sa2'));
    expect(stream.mock.calls.some((c) => c[7] === 'sa1')).toBe(false);
  });

  it('keeps a lookup result when the saved conversation is read again', async () => {
    seed(null);
    vi.spyOn(superadminApi, 'engineStatus').mockResolvedValue({ data: { status: 'idle', kill_switch_active: false, running: false } } as never);
    vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue(saved('sa9', [
      m('u1', 'user', 'and the model?'), m('a1', 'assistant', 'Model answer.'),
    ]) as never);
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation((async (
      _t: string, _s: string, _a: unknown, _b: unknown, onEvent: (e: unknown) => void,
    ) => {
      onEvent({ type: 'status', state: 'accepted', conversation_id: 'sa9', user_message_id: 'u1', reply_message_id: 'a1', persisted: true });
      onEvent({ type: 'done', response: 'Model answer.', provider: 'ollama', model: 'llama3' });
    }) as never);
    renderChat();
    await ask('/status');
    expect(await screen.findByText(/Engine status: idle/)).toBeTruthy();
    await ask('and the model');
    await waitFor(() => expect(aiAssistantApi.conversation).toHaveBeenCalledWith('sa9'), { timeout: 6000 });
    // Give the read time to land, then the lookup result must still be there.
    await new Promise((r) => setTimeout(r, 3500));
    expect(screen.getByText(/Engine status: idle/)).toBeTruthy();
    expect(screen.getAllByText('Model answer.')).toHaveLength(1);
  }, 15000);

  it('keeps the transcript when the new conversation cannot be created', async () => {
    seed('sa1');
    vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue(saved('sa1', [m('a1', 'assistant', 'The engine is idle.')]) as never);
    vi.spyOn(aiAssistantApi, 'createConversation').mockRejectedValue({ response: { status: 503, data: { detail: 'Saved conversations are temporarily unavailable.' } } } as never);
    renderChat();
    await screen.findByText('The engine is idle.');
    await userEvent.click(headerNew());
    await screen.findByText(/new conversation could not be started/i);
    expect(screen.getByText('The engine is idle.')).toBeTruthy();
    expect(useStore.getState().chatThreads[KEY]?.serverConversationId).toBe('sa1');
  });
});
