/**
 * Cross-tab voice ownership and device changes (Gate B, GATE_A_REPORT §1 "Missing" 3 and 5).
 *
 * The lease was a module singleton, so two tabs could speak at once. A claim
 * now announces itself on a BroadcastChannel, and a tab that hears another
 * tab claim stops its own voice. An output or input device change while the
 * presence is speaking stops the voice and is recorded, rather than carrying
 * on into a device the user did not choose.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

class FakeChannel {
  static all: FakeChannel[] = [];
  onmessage: ((e: { data: unknown }) => void) | null = null;
  constructor(public name: string) {
    FakeChannel.all.push(this);
  }
  postMessage(data: unknown) {
    for (const c of FakeChannel.all) if (c !== this && c.name === this.name) c.onmessage?.({ data });
  }
  close() {}
}

describe('one voice across tabs and devices', () => {
  beforeEach(() => {
    vi.resetModules();
    FakeChannel.all = [];
    vi.stubGlobal('BroadcastChannel', FakeChannel);
  });

  it('a claim in another tab stops this tab\'s voice', async () => {
    const vp = await import('../hub/voicePlayback');
    vp.resetVoicePlayback();
    const cancel = vi.fn();
    vp.claimVoicePlayback('here', cancel);
    // Another tab's module posts a claim on the same channel.
    const other = new FakeChannel('hopefx-voice');
    other.postMessage({ type: 'claim', tab: 'other-tab' });
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(vp.ownsVoicePlayback('here')).toBe(false);
    expect(vp.voicePlaybackEvents().slice(-1)[0]).toMatchObject({ kind: 'stopped_by_other_tab' });
  });

  it('this tab announces its own claims, and ignores its own echo', async () => {
    const vp = await import('../hub/voicePlayback');
    vp.resetVoicePlayback();
    const listener = new FakeChannel('hopefx-voice');
    const seen: unknown[] = [];
    listener.onmessage = (e) => seen.push(e.data);
    const cancel = vi.fn();
    vp.claimVoicePlayback('here', cancel);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toMatchObject({ type: 'claim' });
    expect(cancel).not.toHaveBeenCalled();
  });

  it('a device change while speaking stops the voice and is recorded', async () => {
    const listeners: Array<() => void> = [];
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: { addEventListener: (_t: string, fn: () => void) => listeners.push(fn), getUserMedia: vi.fn() },
    });
    const vp = await import('../hub/voicePlayback');
    vp.resetVoicePlayback();
    const cancel = vi.fn();
    vp.claimVoicePlayback('here', cancel);
    for (const fn of listeners) fn();
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(vp.voicePlaybackEvents().slice(-1)[0]).toMatchObject({ kind: 'stopped_by_device_change' });
  });

  it('without BroadcastChannel or mediaDevices nothing breaks', async () => {
    vi.stubGlobal('BroadcastChannel', undefined);
    const vp = await import('../hub/voicePlayback');
    vp.resetVoicePlayback();
    expect(() => vp.claimVoicePlayback('here', () => {})).not.toThrow();
  });
});
