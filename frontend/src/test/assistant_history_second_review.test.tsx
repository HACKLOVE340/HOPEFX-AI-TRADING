/**
 * Second review of the server-history wiring (pull request 433), /assistant
 * side, each reproduced before it was fixed:
 *
 * - a stream that dropped AFTER the server accepted the turn left the reply
 *   hidden: the server finishes and saves it, but the page never read it back;
 * - a send made while "New conversation" was still being created went to the
 *   old conversation, and the new one was never selected;
 * - a restored reply had no feedback id, so it could not be rated.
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
import { turnFromServer } from '../components/chat/core/serverHistory';

const USER = { id: 'u-second', email: 's@example.com', role: 'trader' };
const LABEL = 'assistant';
const KEY = chatThreadKey(USER.id, 'user', LABEL);

const msg = (over: Record<string, unknown>) => ({
  message_id: 'm', role: 'assistant', content: '', status: 'complete', mode: 'model',
  provider: 'ollama', model: 'llama3', notice: null, tools: [], created_at: '2026-12-07T10:00:00+00:00',
  completed_at: '2026-12-07T10:00:05+00:00', experience_event_id: null, ...over,
});
const conv = (id: string, messages: unknown[]) => ({
  data: { conversation_id: id, title: 't', profile: 'trader', created_at: null, updated_at: null, messages },
});
const thread = () => useStore.getState().chatThreads[KEY];
const seed = (id: string | null) => useStore.setState({
  user: USER as never,
  chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: id } },
} as never);
const hook = () => renderHook(() => useChatStream({
  profile: 'user', conversationId: LABEL, serverHistory: true, historyPollMs: 10,
}));

beforeEach(() => {
  for (const f of Object.values(api)) (f as ReturnType<typeof vi.fn>).mockReset?.();
  api.notices.mockResolvedValue({ data: { notices: [] } });
});
afterEach(cleanup);

describe('/assistant server history: second review', () => {
  it('reads the saved conversation back when an accepted stream drops', async () => {
    seed('c1');
    api.conversation
      .mockResolvedValueOnce(conv('c1', []))
      .mockResolvedValue(conv('c1', [
        msg({ message_id: 'u2', role: 'user', content: 'long question' }),
        msg({ message_id: 'a2', content: 'Finished on the server.' }),
      ]));
    api.stream.mockImplementation(async (_m: string, _s: unknown, _i: unknown, _g: unknown, onEvent: (e: unknown) => void) => {
      onEvent({ type: 'status', state: 'accepted', conversation_id: 'c1', user_message_id: 'u2', reply_message_id: 'a2', persisted: true });
      throw new Error('network dropped');
    });
    const { result } = hook();
    await waitFor(() => expect(api.conversation).toHaveBeenCalledTimes(1));
    act(() => { result.current.send('long question'); });
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'Finished on the server.')).toBe(true));
    expect(result.current.turns.filter(t => t.serverMessageId === 'a2')).toHaveLength(1);
  });

  it('does not send into the old conversation while a new one is being created', async () => {
    seed('c1');
    api.conversation.mockImplementation(async (id: string) => conv(id, []));
    let resolveCreate: (v: unknown) => void = () => {};
    api.createConversation.mockReturnValue(new Promise((r) => { resolveCreate = r; }));
    api.stream.mockImplementation(async () => {});
    const { result } = hook();
    await waitFor(() => expect(api.conversation).toHaveBeenCalled());
    let creating: Promise<void> | undefined;
    act(() => { creating = result.current.newConversation(); });
    let accepted = true;
    act(() => { accepted = result.current.send('typed during creation'); });
    expect(accepted).toBe(false);
    await act(async () => { resolveCreate({ data: { conversation_id: 'c2' } }); await creating; });
    expect(thread()?.serverConversationId).toBe('c2');
    expect(api.stream.mock.calls.some((c) => c[7] === 'c1')).toBe(false);
  });

  it('a restored reply keeps its feedback id', () => {
    const turn = turnFromServer(msg({ message_id: 'a1', content: 'Hello.', experience_event_id: 'evt-9' }) as never);
    expect(turn.experienceEventId).toBe('evt-9');
  });
});
