import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { PresencePanel } from '../components/ai/PresencePanel';
import { useStore } from '../store';

// A controllable stand-in for the recognizer: startListening records the
// engagement, and stopListening ends capture WITHOUT delivering a final
// phrase — the silence case the Talk unwind lives in. A real phrase would
// reach the panel through the onFinal callback instead (see hub_media_workflow
// and the useVoice contract: "onFinal fires with the final transcript when
// the user stops", and onend promotes the last heard phrase only if one
// existed — errors never promote an interim).
const voice = {
  speak: vi.fn(),
  cancelSpeak: vi.fn(),
  startListening: vi.fn((onFinal?: (text: string) => void) => {
    voice.deliver = onFinal;
    voice.listening = true;
  }),
  stopListening: vi.fn(() => {
    voice.listening = false;
  }),
  speaking: false,
  listening: false,
  sttSupported: true,
  transcript: '',
  spokenText: '',
  speechProgress: null,
  microphoneStatus: '',
  deliver: undefined as ((text: string) => void) | undefined,
};

vi.mock('../hooks/useVoice', () => ({ useVoice: () => voice }));

beforeEach(() => {
  vi.clearAllMocks();
  voice.listening = false;
  voice.deliver = undefined;
  useStore.setState({ wsStatus: 'connected', feedStale: false, aiJobs: {} });
});

describe('a Talk stop that never delivered a phrase still unwinds the turn', () => {
  it('reopens the microphone on the next Talk click after a silent stop', () => {
    render(<PresencePanel ready providersReachable={1} />);

    fireEvent.click(screen.getByRole('button', { name: /^talk$/i }));
    expect(voice.startListening).toHaveBeenCalledTimes(1);

    // Stop on silence: capture ends, no final result is delivered.
    fireEvent.click(screen.getByRole('button', { name: /stop listening/i }));
    expect(voice.stopListening).toHaveBeenCalled();

    // The next Talk click must reopen the microphone. The gate's press()
    // no-ops while it still considers itself held, so this is the assertion
    // that fails while the turn was never told the operator stopped.
    fireEvent.click(screen.getByRole('button', { name: /^talk$/i }));
    expect(voice.startListening).toHaveBeenCalledTimes(2);
  });

  it('a delivered phrase ends the turn; the next Talk opens a fresh one', () => {
    const { container } = render(<PresencePanel ready providersReachable={1} />);

    fireEvent.click(screen.getByRole('button', { name: /^talk$/i }));
    // The recognizer delivers a final phrase — the same route a real result
    // takes (the panel wires startListening's onFinal into onCommand).
    act(() => voice.deliver?.('show video https://example.com/gold.mp4'));
    // The phrase committed: the local media command opened the video.
    expect(container.querySelector('video[src="https://example.com/gold.mp4"]')).toBeTruthy();

    // The turn ended with the delivery, so the control reads Talk again, and
    // clicking it opens a fresh listening session rather than leaking the
    // phantom one.
    fireEvent.click(screen.getByRole('button', { name: /^talk$/i }));
    expect(voice.startListening).toHaveBeenCalledTimes(2);
  });
});
