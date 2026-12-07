/**
 * Review findings on the server-history wiring (pull request 433), each
 * reproduced against the hook and the store before it was fixed:
 *
 * - a history poll that lands while this page is sending stopped polling, so a
 *   reply pending from another device stayed "pending" until a reload;
 * - Clear deleted the saved conversation, then kept its id when creating the
 *   replacement failed, so the next send went to a deleted conversation (404);
 * - the full server transcript was copied into the persisted browser store,
 *   although only the conversation id is meant to be kept there: a reload must
 *   read the conversation from the server, not from browser storage.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';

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

const USER = { id: 'u-review', email: 'r@example.com', role: 'trader' };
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
const hook = () => renderHook(() => useChatStream({
  profile: 'user', conversationId: LABEL, serverHistory: true, historyPollMs: 10,
}));

beforeEach(() => {
  for (const f of Object.values(api)) (f as ReturnType<typeof vi.fn>).mockReset?.();
  api.notices.mockResolvedValue({ data: { notices: [] } });
  api.deleteConversation.mockResolvedValue({ data: {} });
});
afterEach(cleanup);

describe('server history: review fixes', () => {
  it('keeps polling a pending reply when a poll lands during a local send', async () => {
    // The thread is busy sending when the first poll lands.
    useStore.setState({
      user: USER as never,
      chatThreads: { [KEY]: { turns: [], sending: true, serverConversationId: 'c1' } },
    } as never);
    const pending = conv('c1', [msg({ message_id: 'u1', role: 'user', content: 'hi' }), msg({ message_id: 'a1', status: 'pending' })]);
    const done = conv('c1', [msg({ message_id: 'u1', role: 'user', content: 'hi' }), msg({ message_id: 'a1', content: 'Answered elsewhere.' })]);
    api.conversation.mockResolvedValueOnce(pending).mockResolvedValueOnce(pending).mockResolvedValue(done);
    const { result } = hook();
    await waitFor(() => expect(api.conversation).toHaveBeenCalledTimes(1));
    // The local send settles.
    act(() => { useStore.getState().updateChatThread(KEY, (t) => ({ ...t, sending: false })); });
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'Answered elsewhere.')).toBe(true));
  });

  it('forgets the deleted conversation even when its replacement cannot be created', async () => {
    useStore.setState({
      user: USER as never,
      chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: 'c1' } },
    } as never);
    api.conversation.mockResolvedValue(conv('c1', [msg({ message_id: 'a1', content: 'old' })]));
    api.createConversation.mockRejectedValue({ response: { status: 503, data: { detail: 'Saved conversations are temporarily unavailable.' } } });
    const { result } = hook();
    await waitFor(() => expect(result.current.turns.length).toBe(1));
    await act(async () => { await result.current.clear(); });
    expect(api.deleteConversation).toHaveBeenCalledWith('c1');
    expect(thread()?.serverConversationId ?? null).toBeNull();
    expect(result.current.turns).toEqual([]);
    expect(result.current.clearError ?? result.current.historyError).toMatch(/new conversation|could not/i);
  });
});

describe('what the store persists for a server-backed conversation', () => {
  it('keeps only the conversation id, not the transcript', () => {
    const turn = { id: 's-a1', serverMessageId: 'a1', role: 'assistant' as const, content: 'saved on the server', ts: 1 };
    const localTurn = { id: 'a-x', role: 'assistant' as const, content: 'a thread with no saved conversation', ts: 1 };
    const OTHER = chatThreadKey(USER.id, 'user', 'workbench');
    useStore.setState({
      user: USER as never,
      chatThreads: {
        [KEY]: { turns: [turn], sending: false, serverConversationId: 'c1' },
        [OTHER]: { turns: [localTurn], sending: false },
      },
    } as never);
    const persisted = JSON.parse(localStorage.getItem('hopefx-store') ?? '{}') as {
      state?: { chatThreads?: Record<string, { turns: unknown[]; serverConversationId?: string }> };
    };
    const saved = persisted.state?.chatThreads?.[KEY];
    expect(saved?.serverConversationId).toBe('c1');
    expect(saved?.turns).toEqual([]);
    expect(JSON.stringify(persisted)).not.toContain('saved on the server');
    // A thread with no saved conversation still keeps its turns locally.
    expect(persisted.state?.chatThreads?.[OTHER]?.turns).toHaveLength(1);
  });
});
