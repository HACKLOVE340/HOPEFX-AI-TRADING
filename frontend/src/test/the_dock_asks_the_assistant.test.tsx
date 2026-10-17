/**
 * The dock asks for real, and the head knows when it is listening.
 *
 * Two defects are pinned here, both recorded by the Hub capability inventory on 2026-10-17:
 *
 *  1. The overlay's only conversation control was labelled **"Ask about this page"** and opened a
 *     list of what the page exposes. No request was sent, so no answer could arrive. `PresenceAsk`
 *     now sends one turn through `POST /api/chat` — the same client, policy and provider chain as
 *     the chat page — with the page as `hub_context`.
 *  2. The microphone's state was the literal `false` at both places the presence reads it, so the
 *     head could not show that it was listening. `useVoice` publishes the real state on `micBus`,
 *     and the mount and the overlay read it.
 *
 * The assertions are about what leaves the client and what the operator sees: the request body
 * carries the page rather than the page's payload, an offline reply is labelled as reference, a
 * refusal is shown as a refusal, and an unmount aborts the turn.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { micIsOpen, publishMic, resetMicBus, subscribeMic } from '../hub/micBus';
import { askPresence, askSequence, resetSummons, subscribeSummons } from '../hub/presenceSummons';
import { PresenceAsk } from '../hub/PresenceAsk';
import { aiAssistantApi } from '../hooks/useApi';
import type { PageContext } from '../hub/pageContext';

const PAGE = {
  label: 'Wallet',
  area: 'account',
  known: true,
  inspected: true,
  reason: 'The wallet lists balances and payment methods.',
  path: '/wallet',
  title: 'Wallet',
  landmarks: [],
  problems: [],
} as unknown as PageContext;

vi.mock('../hooks/useVoice', () => ({
  default: () => ({
    supported: false,
    sttSupported: false,
    ttsSupported: false,
    listening: false,
    speaking: false,
    transcript: '',
    startListening: vi.fn(),
    stopListening: vi.fn(),
    speak: vi.fn(),
    cancelSpeak: vi.fn(),
    spokenText: '',
    speechProgress: null,
  }),
}));

describe('micBus', () => {
  beforeEach(() => resetMicBus());

  it('carries the real state and notifies only on a change', () => {
    const listener = vi.fn();
    const off = subscribeMic(listener);
    publishMic(true);
    publishMic(true);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(micIsOpen()).toBe(true);
    publishMic(false);
    expect(listener).toHaveBeenCalledTimes(2);
    expect(micIsOpen()).toBe(false);
    off();
    publishMic(true);
    expect(listener).toHaveBeenCalledTimes(2);
  });
});

describe('askPresence', () => {
  beforeEach(() => resetSummons());

  it('summons the dock and counts the ask, so a panel mounting later opens', () => {
    const listener = vi.fn();
    const off = subscribeSummons(listener);
    expect(askSequence()).toBe(0);
    askPresence('test: command palette');
    expect(askSequence()).toBe(1);
    expect(listener).toHaveBeenCalledTimes(1);
    askPresence('test: shortcut');
    expect(askSequence()).toBe(2);
    expect(listener).toHaveBeenCalledTimes(2);
    off();
  });
});

describe('PresenceAsk', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });
  afterEach(() => vi.restoreAllMocks());

  it('streams the answer as it arrives, names who served it, and sends the page', async () => {
    const stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (...args: unknown[]) => {
      const onEvent = args[4] as (e: { type: string; text?: string }) => void;
      onEvent({ type: 'delta', text: 'Your balance is ' });
      onEvent({ type: 'delta', text: '1,234.00.' });
      (args[4] as (e: unknown) => void)({
        type: 'done', response: 'Your balance is 1,234.00.', provider: 'local', model: 'qwen',
      });
    });

    render(<PresenceAsk page={PAGE} />);
    fireEvent.change(screen.getByTestId('presence-ask-input'), { target: { value: 'What is on this page?' } });
    fireEvent.click(screen.getByTestId('presence-ask-submit'));

    await waitFor(() => expect(screen.getByTestId('presence-ask-answer')).toHaveTextContent('Your balance is 1,234.00.'));
    expect(screen.getByTestId('presence-ask-answer')).toHaveTextContent('local · qwen');
    // The hub keeps exactly ONE polite live region (PresenceCore's), so the answer
    // must not open a second. It is announced by focus instead: when the turn
    // settles, the answer itself takes focus, which a screen reader reads without
    // a live region and which puts the reading position at the text.
    const answer = screen.getByTestId('presence-ask-answer');
    expect(answer).not.toHaveAttribute('aria-live');
    expect(answer).toHaveAttribute('tabindex', '-1');
    expect(answer).toHaveFocus();

    expect(stream).toHaveBeenCalledTimes(1);
    const [message, session, images, generation, , signal, context] = stream.mock.calls[0] as unknown as [
      string, string, unknown, unknown, unknown, AbortSignal,
      { page?: { label?: string; area?: string }; workspace?: { surfaces?: unknown[] } },
    ];
    expect(message).toBe('What is on this page?');
    expect(session).toBe('presence');
    expect(images).toBeUndefined();
    expect(generation).toBeUndefined();
    expect(signal).toBeInstanceOf(AbortSignal);
    expect(Object.keys(context.page ?? {}).sort()).toEqual(['area', 'inspected', 'known', 'label', 'reason']);
    expect(context.page?.label).toBe('Wallet');
    expect(context.workspace).toEqual({ surfaces: [] });
    expect(JSON.stringify(context)).not.toMatch(/payload|data_b64|response/i);
  });

  it('keeps a partial answer and says the stream ended early', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (...args: unknown[]) => {
      const onEvent = args[4] as (e: unknown) => void;
      onEvent({ type: 'delta', text: 'The wallet holds ' });
      onEvent({ type: 'error', message: 'The response stream ended early.' });
    });
    render(<PresenceAsk page={PAGE} />);
    fireEvent.change(screen.getByTestId('presence-ask-input'), { target: { value: 'hello' } });
    fireEvent.click(screen.getByTestId('presence-ask-submit'));
    await waitFor(() => expect(screen.getByTestId('presence-ask-answer')).toHaveTextContent('The wallet holds'));
    expect(screen.getByTestId('presence-ask-status')).toHaveTextContent('ended early');
  });

  it('labels an offline reference reply as reference rather than as a model answer', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (...args: unknown[]) => {
      (args[4] as (e: unknown) => void)({ type: 'done', response: 'The wallet page lists settled balances.', mode: 'offline' });
    });
    render(<PresenceAsk page={PAGE} />);
    fireEvent.change(screen.getByTestId('presence-ask-input'), { target: { value: 'hello' } });
    fireEvent.click(screen.getByTestId('presence-ask-submit'));
    await waitFor(() => expect(screen.getByTestId('presence-ask-answer')).toHaveTextContent('offline — platform reference'));
  });

  it('shows a refusal as a refusal, with the server sentence', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockRejectedValue({
      response: { status: 503, data: { detail: 'No model provider is configured.' } },
    });
    render(<PresenceAsk page={PAGE} />);
    fireEvent.change(screen.getByTestId('presence-ask-input'), { target: { value: 'hello' } });
    fireEvent.click(screen.getByTestId('presence-ask-submit'));
    const status = await screen.findByTestId('presence-ask-status');
    expect(status).toHaveTextContent('No model provider is configured.');
    expect(screen.queryByTestId('presence-ask-answer')).toBeNull();
  });

  it('aborts the turn when the panel goes away, and says so only if it was stopped', async () => {
    let seen: AbortSignal | undefined;
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation(((...args: unknown[]) => {
      seen = args[5] as AbortSignal;
      return new Promise((_resolve, reject) => {
        seen?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
      });
    }) as never);

    const view = render(<PresenceAsk page={PAGE} />);
    fireEvent.change(screen.getByTestId('presence-ask-input'), { target: { value: 'slow question' } });
    fireEvent.click(screen.getByTestId('presence-ask-submit'));
    await waitFor(() => expect(seen).toBeInstanceOf(AbortSignal));
    expect(seen?.aborted).toBe(false);
    act(() => view.unmount());
    await waitFor(() => expect(seen?.aborted).toBe(true));
  });
});
