/**
 * Gate B item c: the presence's voice says it is the presence.
 *
 * `/api/voice/tts|stt` refuse `surface="presence"` below PRESENCE_ROLE
 * (api/voice.py, 2026-11-29). The frontend never sent the field, so the
 * presence's voice was indistinguishable from chat voice and the role gate
 * never applied to it. `useVoice(lang, { surface: 'presence' })` now sends it.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';

vi.mock('../hooks/useApi', () => ({
  voiceApi: {
    status: vi.fn().mockResolvedValue({ data: { tts_available: true, stt_available: false } }),
    tts: vi.fn(() => new Promise(() => {})),
    stt: vi.fn(),
  },
}));

import { voiceApi } from '../hooks/useApi';
import { useVoice } from '../hooks/useVoice';
import { resetVoicePlayback } from '../hub/voicePlayback';

async function speakWith(options?: { surface?: 'chat' | 'presence' }) {
  vi.stubGlobal('Audio', class {});
  const { result } = renderHook(() => useVoice('en-US', options));
  await act(async () => {
    result.current.speak('hello');
    await Promise.resolve();
    await Promise.resolve();
  });
  return vi.mocked(voiceApi.tts).mock.calls.slice(-1)[0];
}

describe('presence voice declares its surface', () => {
  beforeEach(() => {
    resetVoicePlayback();
    vi.mocked(voiceApi.tts).mockClear();
  });

  it('the presence sends surface="presence"', async () => {
    const call = await speakWith({ surface: 'presence' });
    expect((call?.[2] as { surface?: string } | undefined)?.surface).toBe('presence');
  });

  it('every other caller stays chat voice', async () => {
    const call = await speakWith();
    expect((call?.[2] as { surface?: string } | undefined)?.surface ?? 'chat').toBe('chat');
  });

  it('the presence panel asks for the presence surface', async () => {
    const fs = await import('node:fs');
    const path = await import('node:path');
    const src = fs.readFileSync(path.resolve(__dirname, '../components/ai/PresencePanel.tsx'), 'utf8');
    expect(src).toMatch(/useVoice\([^)]*surface:\s*'presence'/);
  });
});
