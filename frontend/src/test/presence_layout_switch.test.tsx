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
  // Owner directive 49 (2026-11-30): the 3D presence world replaces the presence
  // page, so the default is the world; the stage stays one choice away.
  it('defaults to the world, reads the deep link first, then the stored choice', () => {
    expect(initialPresenceLayout('')).toBe('world');
    expect(initialPresenceLayout('?layout=world')).toBe('world');
    storePresenceLayout('command');
    expect(initialPresenceLayout('')).toBe('command');
    expect(initialPresenceLayout('?layout=stage')).toBe('stage');
    expect(initialPresenceLayout('?layout=bogus')).toBe('command');
  });

  it('falls back to the world when storage throws', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(readStoredPresenceLayout()).toBeNull();
    expect(initialPresenceLayout('')).toBe('world');
    spy.mockRestore();
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(() => storePresenceLayout('command')).not.toThrow();
    set.mockRestore();
  });
});

describe('AI Core Presence tab', () => {
  it('offers an accessible switch that renders CommandCenter and persists the choice', async () => {
    // Started from the stage explicitly: the world is the default now (directive 49).
    await renderCore('/ai-core?layout=stage');
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    const stage = within(group).getByRole('button', { name: 'Stage' });
    const command = within(group).getByRole('button', { name: 'Command center' });
    expect(stage).toHaveAttribute('aria-pressed', 'true');
    expect(command).toHaveAttribute('aria-pressed', 'false');
    expect(commandShown()).toBeNull();

    await act(async () => { fireEvent.click(command); });
    expect(commandShown()).not.toBeNull();
    expect(screen.getByRole('button', { name: 'Command center' })).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem(PRESENCE_LAYOUT_KEY)).toBe('command');
  });

  it('switches from the world (the default) to the stage and remembers it', async () => {
    await renderCore();
    const group = await screen.findByRole('group', { name: 'Presence layout' });
    expect(within(group).getByRole('button', { name: 'World' })).toHaveAttribute('aria-pressed', 'true');
    await act(async () => { fireEvent.click(within(group).getByRole('button', { name: 'Stage' })); });
    expect(await screen.findByRole('button', { name: 'Stage', pressed: true })).toBeTruthy();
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
