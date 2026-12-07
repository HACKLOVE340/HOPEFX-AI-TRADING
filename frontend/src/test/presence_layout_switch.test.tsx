/**
 * Owner decision 2026-11-09: the CommandCenter composition is a selectable
 * layout of the AI Core Presence tab, beside the approved stage.
 *
 * Before this change AICore never passed `composition`, so CommandCenter could
 * not render in the app. Each case below fails on that tree: there was no
 * "Presence layout" group, no `?layout=` handling and no stored choice.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

import { useStore } from '../store';
import {
  PRESENCE_LAYOUT_KEY, initialPresenceLayout, readStoredPresenceLayout, storePresenceLayout,
} from '../lib/presenceLayout';
import { CommandCenter } from '../hub/presence/CommandCenter';

vi.mock('../hub/PresenceCore', () => ({ PresenceCore: () => <div>figure</div> }));

async function renderCore(entry = '/ai-core') {
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u-owner', email: 'owner@example.test', role: 'superadmin', plan: 'enterprise' } as never,
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
  const { AICore } = await import('../pages/AICore');
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={qc}>
        <AICore />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

const commandShown = () => screen.queryByRole('button', { name: /summon into workspace/i });

beforeEach(() => window.localStorage.clear());
afterEach(() => window.localStorage.clear());

describe('layout preference', () => {
  // Owner correction 2026-12-01: there are exactly TWO layouts, Stage and
  // Command center. The 3D world IS the Stage layout; "world" was never a third
  // layout. A remembered or deep-linked "world" from the interim build opens Stage.
  it('defaults to stage, reads the deep link first, then the stored choice', () => {
    expect(initialPresenceLayout('')).toBe('stage');
    expect(initialPresenceLayout('?layout=world')).toBe('stage');
    storePresenceLayout('command');
    expect(initialPresenceLayout('')).toBe('command');
    expect(initialPresenceLayout('?layout=stage')).toBe('stage');
    expect(initialPresenceLayout('?layout=bogus')).toBe('command');
  });

  it('reads a stored legacy "world" as stage', () => {
    window.localStorage.setItem(PRESENCE_LAYOUT_KEY, 'world');
    expect(readStoredPresenceLayout()).toBe('stage');
  });

  it('falls back to stage when storage throws', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(readStoredPresenceLayout()).toBeNull();
    expect(initialPresenceLayout('')).toBe('stage');
    spy.mockRestore();
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(() => storePresenceLayout('command')).not.toThrow();
    set.mockRestore();
  });
});

describe('AI Core Presence tab', () => {
  it('the switch has exactly two options: Stage and Command center', async () => {
    await renderCore();
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    const names = within(group).getAllByRole('button').map((b) => b.textContent);
    expect(names).toEqual(['Stage', 'Command center']);
    expect(within(group).queryByRole('button', { name: 'World' })).toBeNull();
  });

  // Owner correction 2026-12-01 (ADR 0066): the owner's page is the whole
  // presence page; this switch belongs to the old presence, which is now its
  // fallback. jsdom has no WebGL, so these cases walk the fallback.
  it('without WebGL the owner page says why and the old Stage is the fallback', async () => {
    await renderCore();
    expect(await screen.findByText(/no WebGL, so the owner presence world cannot be drawn/)).toBeTruthy();
    expect(document.querySelector('iframe')).toBeNull();
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    expect(within(group).getByRole('button', { name: 'Stage' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('switches from Stage to CommandCenter and persists the choice', async () => {
    await renderCore('/ai-core?layout=stage');
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    const command = within(group).getByRole('button', { name: 'Command center' });
    expect(command).toHaveAttribute('aria-pressed', 'false');
    expect(commandShown()).toBeNull();
    await act(async () => { fireEvent.click(command); });
    expect(commandShown()).not.toBeNull();
    expect(screen.queryByTestId('presence-world')).toBeNull();
    expect(window.localStorage.getItem(PRESENCE_LAYOUT_KEY)).toBe('command');
  });

  it('switches back from Command center to the fallback Stage', async () => {
    await renderCore('/ai-core?layout=command');
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    await act(async () => { fireEvent.click(within(group).getByRole('button', { name: 'Stage' })); });
    const after = await screen.findByRole('group', { name: 'Presence layout' });
    expect(within(after).getByRole('button', { name: 'Stage' })).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem(PRESENCE_LAYOUT_KEY)).toBe('stage');
  });

  it('opens CommandCenter from the deep link ?layout=command', async () => {
    await renderCore('/ai-core?layout=command');
    expect(await screen.findByRole('button', { name: /summon into workspace/i })).toBeTruthy();
  });

  it('restores a stored choice on the next visit', async () => {
    storePresenceLayout('command');
    await renderCore();
    expect(await screen.findByRole('button', { name: /summon into workspace/i })).toBeTruthy();
  });
});

describe('every CommandCenter control does something', () => {
  const presence = { state: 'idle', tone: 'ok', headline: 'Standing by', detail: '', micOpen: false, visionLive: false } as never;

  it('Summon calls its handler, and is disabled when there is none', () => {
    const onSummon = vi.fn();
    const { unmount } = render(<CommandCenter presence={presence} onSummon={onSummon} />);
    const buttons = screen.getAllByRole('button');
    expect(buttons).toHaveLength(1);
    fireEvent.click(buttons[0]!);
    expect(onSummon).toHaveBeenCalledTimes(1);
    unmount();
    render(<CommandCenter presence={presence} />);
    expect(screen.getByRole('button', { name: /summon into workspace/i })).toBeDisabled();
  });

  it('claims no unmeasured state in its chrome', () => {
    render(<CommandCenter presence={presence} />);
    expect(screen.queryByText(/secure channel/i)).toBeNull();
    expect(screen.queryByText(/paper execution/i)).toBeNull();
  });

  it('summon focuses the ask field inside the live stage', async () => {
    await renderCore('/ai-core?layout=command');
    const summon = await screen.findByRole('button', { name: /summon into workspace/i });
    fireEvent.click(summon);
    expect(document.activeElement?.tagName).toBe('INPUT');
  });
});
