/** Unknown head questions use the same authenticated gateway as AI Assistant. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { aiAssistantApi } from '../hooks/useApi';
import { useStore } from '../store';
import { PresencePanel } from '../components/ai/PresencePanel';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
    speaking: false, listening: false, sttSupported: false, transcript: '', status: null,
  }),
}));

function ask(question: string) {
  const input = screen.getByLabelText(/^ask$/i);
  fireEvent.change(input, { target: { value: question } });
  fireEvent.submit(input.closest('form')!);
}

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({ wsStatus: 'connected', feedStale: false, aiJobs: {} });
});

describe('the head answers beyond local plane commands', () => {
  it('calls the authenticated chat gateway and identifies the model', async () => {
    const stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (_message, _session, _images, _generation, onEvent) => {
      await onEvent({ response: 'The account balance is unavailable.', type: 'done', mode: 'model', provider: 'ollama', model: 'local' });
    });
    render(<PresencePanel ready providersReachable={1} />);
    ask('What is my account balance?');
    await waitFor(() => expect(stream).toHaveBeenCalledWith('What is my account balance?', 'presence', undefined, undefined, expect.any(Function), expect.any(AbortSignal)));
    expect(await screen.findByText(/Answered by ollama local/i)).toBeTruthy();
  });

  it('labels an offline platform answer instead of claiming a model replied', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (_message, _session, _images, _generation, onEvent) => {
      await onEvent({ response: 'I cannot access a model.', type: 'done', mode: 'offline', notice: 'No provider configured.' });
    });
    render(<PresencePanel ready providersReachable={0} />);
    ask('What is my account balance?');
    expect(await screen.findByText(/No model answered; this is the platform reference/i)).toBeTruthy();
    // The stage must not also speak the server's fix-it notice: the answer
    // already carries its own offline caveat, and the workspace chat renders
    // the notice separately — saying it twice was the duplicated wall of
    // guidance in the 2026-11-06 screenshot.
    expect(screen.queryByText(/No provider configured/)).toBeNull();
  });

  it('keeps layout commands local and free of model calls', async () => {
    const stream = vi.spyOn(aiAssistantApi, 'stream');
    render(<PresencePanel ready providersReachable={1} />);
    ask('show me everything affecting gold');
    await screen.findByRole('region', { name: /gold price/i });
    expect(stream).not.toHaveBeenCalled();
  });

  it('reports denied model access instead of a generic network error', async () => {
    vi.spyOn(aiAssistantApi, 'stream').mockRejectedValue({ response: { status: 403 } });
    render(<PresencePanel ready providersReachable={1} />);
    ask('Explain the difference between a comet and an asteroid.');
    expect(await screen.findByText(/does not have permission to use the assistant/i)).toBeTruthy();
  });

  it('aborts the active stream when Stop is pressed', async () => {
    let observedSignal: AbortSignal | undefined;
    const stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementationOnce(
      async (_message, _session, _images, _generation, _onEvent, signal) => {
        observedSignal = signal;
        await new Promise<void>((_resolve, reject) => {
          signal?.addEventListener('abort', () => reject(new DOMException('stopped', 'AbortError')), { once: true });
        });
      },
    );
    render(<PresencePanel ready providersReachable={1} />);
    ask('Explain the difference between a comet and an asteroid.');
    await waitFor(() => expect(stream).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: /^stop$/i }));
    expect(observedSignal?.aborted).toBe(true);
    await waitFor(() => expect(stream).toHaveBeenCalledWith('Explain the difference between a comet and an asteroid.', 'presence', undefined, undefined, expect.any(Function), expect.any(AbortSignal)));
  });
});

describe('the presence talks through the shared chat core (plan Task 1.5)', () => {
  it('PresencePanel imports useChatStream and has no direct aiAssistantApi.stream call', async () => {
    const { readFileSync } = await import('node:fs');
    const { join, dirname } = await import('node:path');
    const { fileURLToPath } = await import('node:url');
    const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'components/ai/PresencePanel.tsx'), 'utf8');
    expect(src).toMatch(/from '\.\.\/chat\/core\/useChatStream'/);
    expect(src).not.toMatch(/aiAssistantApi\.stream\(/);
  });
});
