/**
 * Volume 01 (owner, 2026-11-23): "add a top bar with trading mode,
 * notifications (bell + unread count), user menu and command search."
 * Before this, desktop had no persistent top bar at all — only a mobile
 * hamburger bar (App.tsx MobileTopBar). This proves the real TopBar.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 3 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

const openPaletteSpy = vi.fn();
vi.mock('../components/CommandPalette', () => ({
  openCommandPalette: () => openPaletteSpy(),
}));

import TopBar from '../components/sidebar/TopBar';
import { useStore } from '../store';

function renderTopBar(role = 'trader') {
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u', username: 'mary', role, plan: 'elite' } as never,
  } as never);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/dashboard']}>
        <TopBar />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  openPaletteSpy.mockClear();
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
});

describe('TopBar', () => {
  it('shows the trading-mode badge', () => {
    renderTopBar();
    expect(screen.getByRole('status', { name: /trading mode/i })).toBeTruthy();
  });

  it('shows a notifications bell with the unread count and links to /notifications', async () => {
    renderTopBar();
    const bell = await screen.findByRole('link', { name: /notifications.*3 unread/i });
    expect(bell.getAttribute('href')).toBe('/notifications');
  });

  it('opens the command palette from the search button instead of duplicating search logic', () => {
    renderTopBar();
    fireEvent.click(screen.getByRole('button', { name: /search/i }));
    expect(openPaletteSpy).toHaveBeenCalledTimes(1);
  });

  it('the user menu lists Profile, Settings, Plan and Sign out', () => {
    renderTopBar();
    fireEvent.click(screen.getByRole('button', { name: /user menu/i }));
    const menu = screen.getByRole('menu');
    expect(within(menu).getByRole('menuitem', { name: /profile/i })).toBeTruthy();
    expect(within(menu).getByRole('menuitem', { name: /settings/i })).toBeTruthy();
    expect(within(menu).getByRole('menuitem', { name: /plan/i })).toBeTruthy();
    expect(within(menu).getByRole('menuitem', { name: /sign out/i })).toBeTruthy();
  });
});
