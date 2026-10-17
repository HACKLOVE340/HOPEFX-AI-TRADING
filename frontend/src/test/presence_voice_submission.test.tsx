import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PresencePanel } from '../components/ai/PresencePanel';
import { aiAssistantApi } from '../hooks/useApi';
import { useStore } from '../store';

const voice = vi.hoisted(() => ({ startListening: vi.fn(), stopListening: vi.fn(), speak: vi.fn(), cancelSpeak: vi.fn() }));
vi.mock('../hooks/useVoice', () => ({ useVoice: () => ({ ...voice, speaking: false,
  listening: false, sttSupported: true, transcript: '', spokenText: '', speechProgress: null }) }));

beforeEach(() => { vi.clearAllMocks(); useStore.setState({ wsStatus: 'connected', feedStale: false, aiJobs: {} }); });

describe('spoken Presence input reaches the existing command path', () => {
  it('stops current speech when the panel is muted', () => {
    render(<PresencePanel ready providersReachable={1} />);
    expect(voice.speak).toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Aloud' }));

    expect(voice.cancelSpeak).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Muted' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('submits a final spoken question to the authenticated gateway and reads the answer', async () => {
    const stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementation(async (_q, _s, _i, _g, callback) => {
      await callback({ type: 'done', response: 'Gold risk is unavailable.', mode: 'model', provider: 'ollama', model: 'local' });
    });
    render(<PresencePanel ready providersReachable={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Talk' }));
    const submit = voice.startListening.mock.calls[0]?.[0];
    expect(submit).toBeTypeOf('function');
    act(() => submit('What is my account balance?'));
    await waitFor(() => expect(stream).toHaveBeenCalledTimes(1));
    expect(stream.mock.calls[0]?.[0]).toBe('What is my account balance?');
    await waitFor(() => expect(voice.speak).toHaveBeenCalledWith(expect.stringContaining('Gold risk is unavailable.')));
  });
  it('discards late microphone callbacks after Stop', () => {
    const stream = vi.spyOn(aiAssistantApi, 'stream');
    render(<PresencePanel ready providersReachable={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Talk' }));
    const submit = voice.startListening.mock.calls[0]?.[0];
    expect(submit).toBeTypeOf('function');
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    act(() => submit('What is my account balance?'));
    expect(stream).not.toHaveBeenCalled();
  });
});
