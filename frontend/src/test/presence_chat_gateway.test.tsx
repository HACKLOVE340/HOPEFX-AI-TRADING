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
    const send = vi.spyOn(aiAssistantApi, 'send').mockResolvedValue({
      data: { response: 'The account balance is unavailable.', mode: 'model', provider: 'ollama', model: 'local' },
    } as Awaited<ReturnType<typeof aiAssistantApi.send>>);
    render(<PresencePanel ready providersReachable={1} />);
    ask('What is my account balance?');
    await waitFor(() => expect(send).toHaveBeenCalledWith('What is my account balance?', 'presence', undefined, undefined, expect.any(AbortSignal)));
    expect(await screen.findByText(/Answered by ollama local/i)).toBeTruthy();
  });

  it('labels an offline platform answer instead of claiming a model replied', async () => {
    vi.spyOn(aiAssistantApi, 'send').mockResolvedValue({
      data: { response: 'I cannot access a model.', mode: 'offline', notice: 'No provider configured.' },
    } as Awaited<ReturnType<typeof aiAssistantApi.send>>);
    render(<PresencePanel ready providersReachable={0} />);
    ask('What is my account balance?');
    expect(await screen.findByText(/No model answered; this is the platform reference/i)).toBeTruthy();
  });

  it('keeps layout commands local and free of model calls', async () => {
    const send = vi.spyOn(aiAssistantApi, 'send');
    render(<PresencePanel ready providersReachable={1} />);
    ask('show me everything affecting gold');
    await screen.findByRole('region', { name: /gold price/i });
    expect(send).not.toHaveBeenCalled();
  });

  it('reports denied model access instead of a generic network error', async () => {
    vi.spyOn(aiAssistantApi, 'send').mockRejectedValue({ response: { status: 403 } });
    render(<PresencePanel ready providersReachable={1} />);
    ask('Explain this position');
    expect(await screen.findByText(/does not have permission to use the assistant/i)).toBeTruthy();
  });
});
