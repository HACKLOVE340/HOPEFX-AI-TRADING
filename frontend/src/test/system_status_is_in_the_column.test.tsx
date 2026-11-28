/**
 * Volume 01, V1-03 (owner decision 2026-11-23): System Status is visible to
 * every signed-in member, in the Core column.
 *
 * Its route has no guard, but it lived only in the Operations hub, which is
 * admin-only, so a member could reach it only through search, the palette or
 * the small footer link.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { topLevelItems, itemsInHub } from '../components/sidebar/navConfig';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar from '../components/sidebar/Sidebar';
import { useStore } from '../store';

describe('System Status for members', () => {
  it('is a column item, not hidden in the admin-only Operations hub', () => {
    expect(topLevelItems().map((i) => i.path)).toContain('/system-status');
    expect(itemsInHub('operations').map((i) => i.path)).not.toContain('/system-status');
  });

  it('a member sees a System Status row in the sidebar', () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
    useStore.setState({
      isAuthenticated: true,
      user: { id: 'u', username: 'm', role: 'user', plan: 'free' } as never,
      favorites: [], recentPaths: [],
    } as never);
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Sidebar collapsed={false} onToggle={() => {}} />
      </MemoryRouter>,
    );
    const rows = screen.getAllByRole('link', { name: /system status/i });
    expect(rows.some((a) => a.getAttribute('href') === '/system-status')).toBe(true);
  });
});
