/**
 * A slow local model is silent through its whole prefill (measured on the owner's
 * CPU box: minutes). The server sends a `waiting` status frame every few seconds
 * and a measured `timing` on `done`; the chat must show both, and a partial
 * answer cut off by the deadline must keep the words already received.
 */
import { describe, it, expect, vi } from 'vitest';
import { act, renderHook, waitFor, render, screen } from '@testing-library/react';
import fs from 'node:fs';
import path from 'node:path';

const api = vi.hoisted(() => ({
  stream: undefined as undefined | ((...args: unknown[]) => Promise<void>),
  send: vi.fn(),
  clearHistory: vi.fn(async () => ({})),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
}));
vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));

import { useChatStream } from '../components/chat/core/useChatStream';
import ChatMessageList from '../components/chat/core/ChatMessageList';
import { describeTiming, waitingText } from '../lib/chatLatency';

describe('lib/chatLatency', () => {
  it('prints only what the server measured', () => {
    expect(describeTiming(undefined)).toBeUndefined();
    expect(describeTiming({})).toBeUndefined();
    expect(describeTiming({ first_token_ms: 12_400, prompt_tokens: 1050, profile: 'local' }))
      .toBe('first words 12 s · 1,050 prompt tokens · compact prompt for a local model');
    expect(describeTiming({ first_token_ms: 800 })).toBe('first words 0.8 s');
    // A missing prompt count is absent, never "0 prompt tokens".
    expect(describeTiming({ first_token_ms: 800, prompt_tokens: null })).not.toContain('prompt tokens');
  });

  it('says how long the model has been silent', () => {
    expect(waitingText(undefined)).toBe('Thinking…');
    expect(waitingText(45.2)).toContain('45 s');
  });
});

describe('the chat while the model is still reading', () => {
  it('shows the waiting seconds, then the measured timing under the answer', async () => {
    api.stream = async (_m, _s, _i, _g, onEvent) => {
      const emit = onEvent as (e: unknown) => void;
      emit({ type: 'status', state: 'accepted' });
      emit({ type: 'status', state: 'waiting', elapsed_s: 20 });
      await new Promise((r) => setTimeout(r, 30));
      emit({ type: 'delta', text: 'Hello' });
      emit({
        type: 'done', response: 'Hello', provider: 'ollama', model: 'llama3.2:1b', mode: 'model',
        timing: { first_token_ms: 21_000, prompt_tokens: 1050, profile: 'local' },
      });
    };
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'latency-1' }));
    act(() => { result.current.send('hi there'); });
    await waitFor(() => expect(result.current.waitingS).toBe(20));
    await waitFor(() => expect(result.current.sending).toBe(false));
    expect(result.current.waitingS).toBeUndefined();
    const answer = result.current.turns.find(t => t.role === 'assistant');
    expect(answer?.timingText).toContain('first words 21 s');
    expect(answer?.timingText).toContain('1,050 prompt tokens');
  });

  it('keeps the words received when the deadline cuts the answer', async () => {
    api.stream = async (_m, _s, _i, _g, onEvent) => {
      const emit = onEvent as (e: unknown) => void;
      emit({ type: 'delta', text: 'Two-factor is turned on under' });
      emit({ type: 'error', partial: true, message: 'The model stream stopped before it completed within 90s.' });
    };
    const { result } = renderHook(() => useChatStream({ profile: 'user', conversationId: 'latency-2' }));
    act(() => { result.current.send('how do I enable 2fa'); });
    await waitFor(() => expect(result.current.sending).toBe(false));
    const answer = result.current.turns.find(t => t.role === 'assistant');
    expect(answer?.content).toBe('Two-factor is turned on under');
    expect(answer?.notice).toContain('within 90s');
  });

  it('renders the waiting line in the list', () => {
    // jsdom has no layout, so no scrollIntoView.
    Element.prototype.scrollIntoView = vi.fn();
    render(<ChatMessageList turns={[]} onFeedback={() => {}} sending waitingS={33} />);
    expect(screen.getByText(/Still reading your question… 33 s/)).toBeTruthy();
  });
});

describe('the SuperAdmin assistant shows the same', () => {
  const source = fs.readFileSync(path.resolve(__dirname, '../pages/superadmin/AIAssistantSection.tsx'), 'utf8');
  it('handles waiting frames and timing, and does not overwrite a partial answer with the error', () => {
    expect(source).toContain("event.state === 'waiting'");
    expect(source).toContain('describeTiming(');
    expect(source).toMatch(/event\.partial && m\.content/);
  });
});
