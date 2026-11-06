import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useVoice } from '../hooks/useVoice';

vi.mock('../hooks/useApi', () => ({ voiceApi: { status: vi.fn().mockResolvedValue({ data: { tts_available: false } }) } }));

class Recognition {
  static instances: Recognition[] = [];
  lang = ''; continuous = false; interimResults = false;
  start = vi.fn(); stop = vi.fn(); abort = vi.fn();
  onresult: ((e: { resultIndex: number; results: { length: number; [index: number]: { 0: { transcript: string }; isFinal: boolean } } }) => void) | null = null;
  onend: (() => void) | null = null;
  onerror: ((e: { error?: string }) => void) | null = null;
  constructor() { Recognition.instances.push(this); }
}

const stopTrack = vi.fn();
const track = { kind: 'audio', readyState: 'live', stop: stopTrack,
  getSettings: () => ({ noiseSuppression: true, echoCancellation: true, autoGainControl: true }) };
const stream = { getAudioTracks: () => [track], getTracks: () => [track] };
const getUserMedia = vi.fn();

beforeEach(() => {
  Recognition.instances = []; vi.clearAllMocks();
  vi.stubGlobal('SpeechRecognition', Recognition);
  vi.stubGlobal('navigator', {
    mediaDevices: { getUserMedia }, userAgent: 'Mozilla/5.0 Chrome/153.0.0.0 Safari/537.36',
  });
  getUserMedia.mockResolvedValue(stream);
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe('filtered microphone capture', () => {
  it('passes the actual constrained audio track to recognition and reports measured settings', async () => {
    const { result } = renderHook(() => useVoice('en-US', { filteredInput: true }));
    act(() => result.current.startListening());
    await waitFor(() => expect(Recognition.instances[0]?.start).toHaveBeenCalledWith(track));
    expect(getUserMedia).toHaveBeenCalledWith({ audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true } });
    expect(result.current.microphoneStatus).toContain('noise suppression on');
    expect(result.current.microphoneStatus).toContain('echo cancellation on');
    act(() => result.current.stopListening(true));
    expect(stopTrack).toHaveBeenCalled();
    expect(result.current.microphoneStatus).toBe('Microphone stopped.');
  });
  it('delivers a final transcript only once and releases capture when recognition ends', async () => {
    const final = vi.fn();
    const { result } = renderHook(() => useVoice('en-US', { filteredInput: true }));
    act(() => result.current.startListening(final));
    await waitFor(() => expect(result.current.listening).toBe(true));
    const rec = Recognition.instances[0]!;
    const event = { resultIndex: 0, results: [{ 0: { transcript: 'Hello' }, isFinal: true }] };
    act(() => { rec.onresult?.(event); rec.onresult?.(event); rec.onend?.(); });
    expect(final).toHaveBeenCalledTimes(1);
    expect(final).toHaveBeenCalledWith('Hello');
    expect(stopTrack).toHaveBeenCalled();
  });
  it('does not reacquire or submit after permission resolves following cancellation', async () => {
    let resolve!: (value: typeof stream) => void;
    getUserMedia.mockReturnValue(new Promise(r => { resolve = r; }));
    const final = vi.fn();
    const { result } = renderHook(() => useVoice('en-US', { filteredInput: true }));
    act(() => result.current.startListening(final));
    act(() => result.current.stopListening(true));
    await act(async () => resolve(stream));
    expect(Recognition.instances[0]?.start).not.toHaveBeenCalled();
    expect(stopTrack).toHaveBeenCalled();
    expect(final).not.toHaveBeenCalled();
  });
  it('does not fall back around microphone permission denial', async () => {
    getUserMedia.mockRejectedValue(new DOMException('denied', 'NotAllowedError'));
    const { result } = renderHook(() => useVoice('en-US', { filteredInput: true }));
    act(() => result.current.startListening());
    await waitFor(() => expect(result.current.microphoneStatus).toContain('access denied'));
    expect(Recognition.instances[0]?.start).not.toHaveBeenCalled();
  });
  it('leaves iOS recognition browser-managed without claiming filtering', () => {
    vi.stubGlobal('navigator', { userAgent: 'Mozilla/5.0 iPhone AppleWebKit/605.1.15 CriOS/153.0 Mobile Safari/604.1', mediaDevices: { getUserMedia } });
    const { result } = renderHook(() => useVoice('en-US', { filteredInput: true }));
    act(() => result.current.startListening());
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(result.current.microphoneStatus).toContain('noise filtering is not verified');
    expect(Recognition.instances[0]?.start).toHaveBeenCalledOnce();
  });
});
