/**
 * Ordinary AI chat renders tokens as the stream delivers them instead of
 * waiting for a complete buffered response.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';

const stream = vi.fn(async (
  _message: string,
  _session: string | undefined,
  _images: unknown,
  _generation: string | undefined,
  onEvent: (event: unknown) => void,
) => {
  onEvent({ type: 'delta', text: 'Hello ' });
  await Promise.resolve();
  onEvent({ type: 'delta', text: 'world' });
  onEvent({ type: 'done', response: 'Hello world', mode: 'model', provider: 'ollama', model: 'qwen' });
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

describe('AIChat streaming', () => {
  it('uses the stream and renders the accumulated answer with attribution', async () => {
    render(<AIChat sessionId="assistant" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    expect(await screen.findByText('Hello world')).toBeTruthy();
    expect(await screen.findByText(/ollama · qwen/i)).toBeTruthy();
    expect(stream).toHaveBeenCalledTimes(1);
  });
});


it('aborts an in-flight streamed answer from the stop control', async () => {
  let observedSignal: AbortSignal | undefined;
  stream.mockImplementationOnce((
    _message: string,
    _session: string | undefined,
    _images: unknown,
    _generation: string | undefined,
    _onEvent: (event: unknown) => void,
    signal?: AbortSignal,
  ) => new Promise<void>((_resolve, reject) => {
    observedSignal = signal;
    signal?.addEventListener('abort', () => reject(new DOMException('stopped', 'AbortError')), { once: true });
  }));

  render(<AIChat sessionId="assistant-stop" />);
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'long answer' } });
  fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

  const stop = await screen.findByRole('button', { name: /stop generating/i });
  fireEvent.click(stop);

  expect(observedSignal?.aborted).toBe(true);
  expect(await screen.findByText('Response stopped.')).toBeTruthy();
});
