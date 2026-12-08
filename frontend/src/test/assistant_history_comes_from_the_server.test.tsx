/**
 * The assistant's conversations are saved server-side (chat backend, merged
 * 2026-12-07; docs/ai/CHAT_CONTRACT.md). Until this change the page never read
 * them: it showed only what this browser's store remembered, so a cleared
 * browser, another device, or a reply that finished after the user left showed
 * nothing, and "Clear" left the saved messages in place.
 *
 * Each test starts with NO turns in the browser store, so anything on screen
 * came from GET /api/chat/conversations*.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';

const api = vi.hoisted(() => ({
  stream: vi.fn(),
  send: vi.fn(),
  clearHistory: vi.fn(async () => ({})),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
  conversations: vi.fn(),
  conversation: vi.fn(),
  createConversation: vi.fn(),
  renameConversation: vi.fn(async () => ({ data: {} })),
  deleteConversation: vi.fn(async () => ({ data: {} })),
}));
vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));

import { useStore } from '../store';
import { chatThreadKey } from '../lib/continuity';
import { useChatStream } from '../components/chat/core/useChatStream';
import ConversationList from '../components/chat/core/ConversationList';

const USER = { id: 'u-hist', email: 'h@example.com', role: 'trader' };
const LABEL = 'assistant';
const KEY = chatThreadKey(USER.id, 'user', LABEL);

const msg = (over: Record<string, unknown>) => ({
  message_id: 'm', role: 'assistant', content: '', status: 'complete', mode: 'model',
  provider: 'ollama', model: 'llama3', notice: null, tools: [], created_at: '2026-12-07T10:00:00+00:00',
  completed_at: '2026-12-07T10:00:05+00:00', ...over,
});
const conv = (id: string, messages: unknown[]) => ({
  data: { conversation_id: id, title: 't', profile: 'trader', created_at: null, updated_at: null, messages },
});
const thread = () => useStore.getState().chatThreads[KEY];
const seed = (serverConversationId: string | null) => {
  useStore.setState({
    user: USER as never,
    chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId } },
  } as never);
};
const hook = () => renderHook(() => useChatStream({
  profile: 'user', conversationId: LABEL, serverHistory: true, historyPollMs: 10,
}));

beforeEach(() => {
  for (const f of Object.values(api)) (f as ReturnType<typeof vi.fn>).mockReset?.();
  api.notices.mockResolvedValue({ data: { notices: [] } });
  api.renameConversation.mockResolvedValue({ data: {} });
  api.deleteConversation.mockResolvedValue({ data: {} });
});
afterEach(cleanup);

describe('server-side assistant history', () => {
  it('loads a remembered conversation from the server, with the model that answered', async () => {
    seed('c1');
    api.conversation.mockResolvedValue(conv('c1', [
      msg({ message_id: 'u1', role: 'user', content: 'what is my balance?', mode: null, provider: null, model: null }),
      msg({ message_id: 'a1', content: 'Your balance is 10,000.' }),
    ]));
    const { result } = hook();
    await waitFor(() => expect(result.current.turns.map(t => t.content)).toEqual([
      'what is my balance?', 'Your balance is 10,000.',
    ]));
    expect(api.conversation).toHaveBeenCalledWith('c1');
    expect(result.current.turns[1]?.servedBy).toBe('ollama · llama3');
  });

  it('fetches a reply that is still being answered again until it finishes', async () => {
    seed('c1');
    api.conversation
      .mockResolvedValueOnce(conv('c1', [msg({ message_id: 'u1', role: 'user', content: 'hi' }), msg({ message_id: 'a1', status: 'pending', content: '' })]))
      .mockResolvedValue(conv('c1', [msg({ message_id: 'u1', role: 'user', content: 'hi' }), msg({ message_id: 'a1', content: 'Hello.' })]));
    const { result } = hook();
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'Hello.')).toBe(true));
    expect(api.conversation.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it('sends the saved conversation id and remembers the one the server assigns', async () => {
    seed(null);
    api.stream.mockImplementation(async (_m: string, _s: unknown, _i: unknown, _g: unknown, onEvent: (e: unknown) => void) => {
      onEvent({ type: 'status', state: 'accepted', conversation_id: 'c9', user_message_id: 'u9', reply_message_id: 'a9', persisted: true });
      onEvent({ type: 'done', response: 'ok', mode: 'model', provider: 'p', model: 'm', conversation_id: 'c9' });
    });
    const { result } = hook();
    act(() => { result.current.send('first'); });
    await waitFor(() => expect(thread()?.serverConversationId).toBe('c9'));
    await waitFor(() => expect(result.current.sending).toBe(false));
    expect(api.stream.mock.calls[0]?.[7]).toBeUndefined();
    act(() => { result.current.send('second'); });
    await waitFor(() => expect(api.stream).toHaveBeenCalledTimes(2));
    expect(api.stream.mock.calls[1]?.[7]).toBe('c9');
  });

  it('forgets a conversation the server no longer has', async () => {
    seed('gone');
    api.conversation.mockRejectedValue({ response: { status: 404, data: { detail: 'Conversation not found.' } } });
    const { result } = hook();
    await waitFor(() => expect(thread()?.serverConversationId).toBeNull());
    expect(result.current.historyError).toMatch(/not found/i);
  });

  it('clear deletes the saved conversation and starts a new one', async () => {
    seed('c1');
    api.conversation.mockImplementation(async (id: string) => (
      id === 'c1' ? conv('c1', [msg({ message_id: 'a1', content: 'old' })]) : conv(id, [])));
    api.createConversation.mockResolvedValue({ data: { conversation_id: 'c2', title: '', profile: 'trader' } });
    const { result } = hook();
    await waitFor(() => expect(result.current.turns.length).toBe(1));
    await act(async () => { await result.current.clear(); });
    expect(api.deleteConversation).toHaveBeenCalledWith('c1');
    expect(thread()?.serverConversationId).toBe('c2');
    expect(result.current.turns).toEqual([]);
  });
});

describe('<ConversationList>', () => {
  it('lists saved conversations, resumes, renames and deletes them', async () => {
    api.conversations.mockResolvedValue({ data: { conversations: [
      { conversation_id: 'c1', title: 'Balance question', profile: 'trader', created_at: null, updated_at: null },
      { conversation_id: 'c2', title: 'Risk question', profile: 'trader', created_at: null, updated_at: null },
    ] } });
    const onSelect = vi.fn();
    render(<ConversationList activeId="c1" onSelect={onSelect} onNew={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Risk question' }));
    expect(onSelect).toHaveBeenCalledWith('c2');

    fireEvent.click(screen.getByRole('button', { name: 'Rename Balance question' }));
    fireEvent.change(screen.getByRole('textbox', { name: /new title/i }), { target: { value: 'Account balance' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save title' }));
    await waitFor(() => expect(api.renameConversation).toHaveBeenCalledWith('c1', 'Account balance'));

    fireEvent.click(screen.getByRole('button', { name: 'Delete Risk question' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete Risk question' }));
    await waitFor(() => expect(api.deleteConversation).toHaveBeenCalledWith('c2'));
  });
});
