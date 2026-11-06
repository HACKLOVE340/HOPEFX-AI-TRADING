/**
 * The arrangement an operator built comes back on the next visit, and a saved
 * workspace that cannot be read is said aloud in the conversation rather than
 * returned as an empty plane. Driven through the real PresencePanel, so a pass
 * means the store reaches the screen.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { WORKSPACE_STORAGE_KEY, persistSession, recallSession } from '../hub/workspaceStore';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
    speaking: false, listening: false, sttSupported: false, transcript: '', status: null,
  }),
}));

async function renderPresence() {
  const { useStore } = await import('../store');
  useStore.setState({ wsStatus: 'connected' });
  const { PresencePanel } = await import('../components/ai/PresencePanel');
  return render(<PresencePanel ready providersReachable={1} />);
}

beforeEach(() => {
  localStorage.clear();
  Object.defineProperty(window, 'innerWidth', { value: 1600, configurable: true, writable: true });
});

describe('the saved arrangement', () => {
  it('round-trips through storage with its focus and keys', () => {
    persistSession({
      surfaces: [{ id: 'a', kind: 'chart', intent: 'Gold price', priority: 'primary', span: 6, key: 'gold-chart' }],
      focus: 'a',
      layout: 'auto',
    });
    const recalled = recallSession();
    expect(recalled?.ok).toBe(true);
    expect(recalled?.session?.surfaces[0]).toMatchObject({ key: 'gold-chart', kind: 'chart' });
    expect(recalled?.session?.focus).toBe('a');
  });

  it('keeps the named layout the operator asked for', () => {
    persistSession({ surfaces: [], focus: null, layout: 'compare' });
    expect(recallSession()?.session?.layout).toBe('compare');
  });

  it('is null when nothing was ever saved', () => {
    expect(recallSession()).toBeNull();
  });

  it('is refused with a reason, not returned empty, when it cannot be read', () => {
    localStorage.setItem(WORKSPACE_STORAGE_KEY, '{not json');
    const recalled = recallSession();
    expect(recalled?.ok).toBe(false);
    expect(recalled?.reason).toMatch(/not valid JSON/);
  });

  it('brings the gold surface back on the next visit', async () => {
    persistSession({
      surfaces: [{ id: 'old-1', kind: 'chart', intent: 'Gold price', priority: 'primary', span: 6, key: 'gold-chart' }],
      focus: 'old-1',
      layout: 'auto',
    });
    await renderPresence();
    expect(await screen.findByRole('region', { name: /gold price/i })).toBeTruthy();
  });

  it('says in the conversation when the saved workspace cannot be read', async () => {
    localStorage.setItem(WORKSPACE_STORAGE_KEY, '{not json');
    await renderPresence();
    expect(await screen.findByText(/could not restore the saved workspace/i)).toBeTruthy();
  });
});
