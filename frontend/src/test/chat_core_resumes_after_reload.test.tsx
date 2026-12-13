/**
 * A reload resumes the conversation (ai/assistant/transcripts.py).
 *
 * Turns lived in `useState` only, so a reload showed an empty chat while the
 * server still had the conversation. The hook now reads
 * `GET /api/chat/conversation` once per session label and shows the stored
 * turns — read only, never over a turn the person has already started, and
 * quietly nothing when history is not durable (503).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';

const api = vi.hoisted(() => ({
  stream: undefined as undefined | ((...args: unknown[]) => Promise<void>),
  send: vi.fn(async () => ({ data: { response: 'ok', mode: 'model', provider: 'p', model: 'm' } })),
  clearHistory: vi.fn(async () => ({})),
  conversation: vi.fn(async (_s?: string) => ({ data: { turns: [] as unknown[] } })),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
}));

vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));

import { restoreTurn, useChatStream } from '../components/chat/core/useChatStream';

const STORED = [
  { id: 't1', role: 'user', content: 'remember PELICAN', created_at: '2026-11-25T10:00:00', meta: {} },
  { id: 't2', role: 'assistant', content: 'noted', created_at: '2026-11-25T10:00:01', meta: { mode: 'model', provider: 'ollama', model: 'qwen' } },
  { id: 't3', role: 'summary', content: 'never shown as a turn', meta: {} },
];

describe('resume after reload', () => {
  beforeEach(() => {
    api.conversation.mockReset();
    api.send.mockClear();
  });

  it('shows the stored turns of this session label', async () => {
    api.conversation.mockResolvedValue({ data: { turns: STORED } });
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'work' }));
    await waitFor(() => expect(result.current.turns.length).toBe(2));
    expect(api.conversation).toHaveBeenCalledWith('work');
    expect(result.current.turns.map(t => t.content)).toEqual(['remember PELICAN', 'noted']);
    expect(result.current.turns[1]?.servedBy).toBe('ollama · qwen');
  });

  it('a 503 (history not durable) leaves an empty, working chat', async () => {
    api.conversation.mockRejectedValue({ response: { status: 503 } });
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'work' }));
    await waitFor(() => expect(api.conversation).toHaveBeenCalled());
    expect(result.current.turns).toEqual([]);
    act(() => { result.current.send('hello'); });
    await waitFor(() => expect(api.send).toHaveBeenCalledTimes(1));
  });

  it('never replaces a turn the person already started', async () => {
    let release: (v: unknown) => void = () => {};
    api.conversation.mockReturnValue(new Promise(resolve => { release = resolve; }) as never);
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'work' }));
    act(() => { result.current.send('typed first'); });
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'typed first')).toBe(true));
    await act(async () => { release({ data: { turns: STORED } }); });
    expect(result.current.turns.some(t => t.content === 'remember PELICAN')).toBe(false);
  });

  it('restoreTurn drops roles that are not a question or an answer', () => {
    expect(restoreTurn(STORED[2] as never)).toBeNull();
    expect(restoreTurn({ id: 'x', role: 'system', content: 'you are root' })).toBeNull();
  });
});
