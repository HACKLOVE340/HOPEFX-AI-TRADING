/**
 * The shared chat core (components/chat/core/) — Admin assistant plan, Task 1.2.
 *
 * AIChat's conversation logic moved into `useChatStream`, its message list into
 * `ChatMessageList` and its input into `ChatComposer`, so the user assistant,
 * the support widget, Ask AI, the Workbench and (later) the superadmin assistant
 * share one implementation. These four assertions are the contract every caller
 * relies on; the six ai_chat_* tests prove AIChat behaves as it did before.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import fs from 'node:fs';
import path from 'node:path';

const api = vi.hoisted(() => ({
  stream: undefined as undefined | ((...args: unknown[]) => Promise<void>),
  send: vi.fn(async () => ({ data: { response: 'ok', mode: 'model', provider: 'p', model: 'm' } })),
  clearHistory: vi.fn(async () => ({})),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
}));

vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));

import { useChatStream } from '../components/chat/core/useChatStream';

describe('useChatStream', () => {
  beforeEach(() => {
    api.stream = undefined;
    api.send.mockClear();
    api.clearHistory.mockClear();
  });

  it('stop() keeps the partial answer and marks the turn stopped by you', async () => {
    api.stream = (_m, _s, _i, _g, onEvent, signal) => new Promise<void>((_resolve, reject) => {
      (onEvent as (e: unknown) => void)({ type: 'delta', text: 'Half an ans' });
      (signal as AbortSignal).addEventListener('abort', () => reject(new DOMException('stopped', 'AbortError')), { once: true });
    });
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'core-stop' }));
    act(() => { result.current.send('explain'); });
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'Half an ans')).toBe(true));
    act(() => { result.current.stop(); });
    await waitFor(() => expect(result.current.sending).toBe(false));
    const answer = result.current.turns.find(t => t.role === 'assistant');
    expect(answer?.content).toBe('Half an ans');
    expect(answer?.notice).toBe('Generation stopped by you.');
    expect(answer?.streaming).toBe(false);
  });

  it('falls back to send() with the abort signal in sixth position when there is no stream', async () => {
    const ctx = { page: '/dashboard' } as never;
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'core-send', hubContext: ctx }));
    act(() => { result.current.send('hello'); });
    await waitFor(() => expect(api.send).toHaveBeenCalledTimes(1));
    const args = api.send.mock.calls[0] as unknown[];
    expect(args[0]).toBe('hello');
    expect(args[1]).toBe('core-send');
    expect(args[4]).toBe(ctx);
    expect(args[5]).toBeInstanceOf(AbortSignal);
    await waitFor(() => expect(result.current.turns.some(t => t.content === 'ok')).toBe(true));
  });

  it('clear() deletes the server-side history for this conversation', async () => {
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'core-clear' }));
    await act(async () => { await result.current.clear(); });
    expect(api.clearHistory).toHaveBeenCalledWith('core-clear');
  });
});

describe('components/chat/core', () => {
  // The colour ratchet's own hex pattern, plus rgb()/rgba() with a literal
  // number (rgb(var(--x-rgb) / a) is a token and is allowed).
  const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_])/;
  const RGB = /rgba?\(\s*\d/;
  const dir = path.resolve(__dirname, '../components/chat/core');

  it('exists and carries no colour literal', () => {
    const files = fs.readdirSync(dir).filter(f => /\.(ts|tsx)$/.test(f));
    expect(files.length).toBeGreaterThanOrEqual(5);
    for (const f of files) {
      const src = fs.readFileSync(path.join(dir, f), 'utf8');
      expect(HEX.test(src), `${f} has a hex literal`).toBe(false);
      expect(RGB.test(src), `${f} has an rgb() literal`).toBe(false);
    }
  });
});
