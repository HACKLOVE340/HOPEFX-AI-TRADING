/**
 * Volume 01 sidebar defects, each proven against the real Sidebar.
 *
 * V1-08: a hub row shows the pin button, but pins were resolved only against
 *        NAV_ITEMS, so a pinned hub (/analytics, /community, /account,
 *        /operations) was stored and never shown under Favorites.
 * V1-10: active state and Recent matched by string prefix, so
 *        /support-console lit Support and was recorded as a visit to it.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar, { pathMatches } from '../components/sidebar/Sidebar';
import { useStore } from '../store';

function renderSidebar(path: string, favorites: string[] = [], role = 'user') {
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u', username: 'm', role, plan: 'elite' } as never,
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

describe('V1-10: matching is by whole path segments', () => {
  it('pathMatches', () => {
    expect(pathMatches('/support', '/support-console')).toBe(false);
    expect(pathMatches('/support', '/support')).toBe(true);
    expect(pathMatches('/dashboard', '/dashboard/reliability')).toBe(true);
  });

  it('/support-console records itself as Recent, not Support', () => {
    renderSidebar('/support-console', [], 'admin');
    expect(useStore.getState().recentPaths[0]).toBe('/support-console');
  });

  it('/support-console does not light the Support row', () => {
    renderSidebar('/support-console', ['/support'], 'admin');
    const favourites = screen.getByText('Favorites').parentElement as HTMLElement;
    const row = within(favourites).getByRole('link', { name: /^support$/i });
    expect(row.getAttribute('data-active')).toBeNull();
    // The visible highlight, read from the style the row actually paints.
    expect(row.getAttribute('style') ?? '').not.toMatch(/3px solid var\(--link\)/);
  });

  it('the Support row is lit on /support itself (positive control)', () => {
    renderSidebar('/support', ['/support'], 'admin');
    const favourites = screen.getByText('Favorites').parentElement as HTMLElement;
    const row = within(favourites).getByRole('link', { name: /^support$/i });
    expect(row.getAttribute('style') ?? '').toMatch(/3px solid var\(--link\)/);
  });
});
