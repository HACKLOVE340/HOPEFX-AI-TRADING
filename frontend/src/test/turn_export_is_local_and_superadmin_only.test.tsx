import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { useStore } from '../store';
import { TurnExportButton } from '../hub/TurnExportButton';
import { markUserSpeechEnd, markReplyAudioStart, resetTurns } from '../hub/turnRecorder';

const as = (role: string) =>
  useStore.setState({ isAuthenticated: true, user: { id: 'u', email: 'u@example.test', role, plan: 'enterprise' } as never });

describe('turn export', () => {
  let created: Blob[];
  let fetchSpy: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    resetTurns();
    created = [];
    (URL as unknown as { createObjectURL: (b: Blob) => string }).createObjectURL = (b: Blob) => { created.push(b); return 'blob:x'; };
    (URL as unknown as { revokeObjectURL: (u: string) => void }).revokeObjectURL = () => {};
    fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('renders nothing for a non-superadmin', () => {
    as('professional');
    const { container } = render(<TurnExportButton />);
    expect(container.innerHTML).toBe('');
  });

  it('renders nothing when signed out', () => {
    useStore.setState({ isAuthenticated: false, user: null as never });
    const { container } = render(<TurnExportButton />);
    expect(container.innerHTML).toBe('');
  });

  it('saves the recorded turns as JSON locally and sends nothing', async () => {
    as('superadmin');
    markUserSpeechEnd(100);
    markReplyAudioStart(450);
    render(<TurnExportButton />);
    const btn = screen.getByRole('button', { name: /download recorded turns/i });
    fireEvent.click(btn);
    expect(created).toHaveLength(1);
    expect(created[0]!.type).toBe('application/json');
    const body = JSON.parse(await created[0]!.text());
    expect(body.turns).toEqual([{ kind: 'turn', user_end_ms: 100, reply_start_ms: 450, user_barged_in: false, presence_stopped: false }]);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('says so when there is nothing to save', () => {
    as('superadmin');
    render(<TurnExportButton />);
    const btn = screen.getByRole('button', { name: /download recorded turns/i });
    expect(btn).toHaveProperty('disabled', true);
    expect(screen.getByText(/0 turns/i)).toBeTruthy();
  });

  it('describes the button with the count and opens no live region of its own', () => {
    // PresenceCore owns the hub's one polite region (hub/a11yLiveRegion.ts).
    // The count only changes when turns are recorded, not when this is pressed,
    // so it is a description of the control, not an announcement.
    as('superadmin');
    const { container } = render(<TurnExportButton />);
    const btn = screen.getByRole('button', { name: /download recorded turns/i });
    expect(container.querySelector('[aria-live]')).toBeNull();
    const describedBy = btn.getAttribute('aria-describedby');
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy!)?.textContent).toMatch(/0 turns, saved on this device only/);
  });
});
