/**
 * Volume 01 sidebar defects, each proven against the real Sidebar.
 *
 * V1-08: a hub row shows the pin button, but pins were resolved only against
 *        NAV_ITEMS, so a pinned hub (/analytics, /community, /account,
 *        /operations) was stored and never shown under Favorites.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar from '../components/sidebar/Sidebar';
import { useStore } from '../store';

function renderSidebar(path: string, favorites: string[] = []) {
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u', username: 'm', role: 'user', plan: 'elite' } as never,
    favorites,
    recentPaths: [],
  } as never);
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Sidebar collapsed={false} onToggle={() => {}} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
});

describe('V1-08: a pinned hub appears under Favorites', () => {
  it('shows /analytics in Favorites once pinned', () => {
    renderSidebar('/dashboard', ['/analytics']);
    const favourites = screen.getByText('Favorites').parentElement as HTMLElement;
    expect(within(favourites).getByRole('link', { name: /analytics/i }).getAttribute('href')).toBe('/analytics');
  });
});
