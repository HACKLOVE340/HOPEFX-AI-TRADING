/**
 * Volume 01, V1-11 (sidebar part): keyboard and screen-reader gaps.
 *
 * - The pin <button> was nested inside the row's <a>: invalid interactive
 *   nesting, so a screen reader announced one control inside another and the
 *   button's activation also hit the link.
 * - The pin was opacity:0 until hover with no :focus-visible rule, so a
 *   keyboard user tabbed onto an invisible control.
 * - The sidebar rows had no focus-visible style at all.
 * - The collapse button did not say whether the sidebar is expanded.
 * - Group headers had aria-expanded but no aria-controls naming their list.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar from '../components/sidebar/Sidebar';
import { useStore } from '../store';

function renderSidebar(collapsed = false) {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u', username: 'm', role: 'user', plan: 'elite' } as never,
    favorites: ['/dashboard'], recentPaths: [],
  } as never);
  return render(
    <MemoryRouter initialEntries={['/portfolio']}>
      <Sidebar collapsed={collapsed} onToggle={() => {}} />
    </MemoryRouter>,
  );
}

describe('sidebar keyboard access', () => {
  it('no button is nested inside a link', () => {
    const { container } = renderSidebar();
    expect(container.querySelectorAll('a button').length).toBe(0);
    expect(screen.getAllByRole('button', { name: /pin to favorites|unpin from favorites/i }).length).toBeGreaterThan(0);
  });

  it('the pin and the rows have a focus-visible style', () => {
    const { container } = renderSidebar();
    const css = Array.from(container.querySelectorAll('style')).map((s) => s.textContent ?? '').join('\n');
    expect(css).toMatch(/\.hopefx-pin:focus-visible/);
    expect(css).toMatch(/\.hopefx-navrow:focus-visible/);
  });

  it('the collapse button says whether the sidebar is expanded', () => {
    renderSidebar(false);
    expect(screen.getByRole('button', { name: 'Collapse sidebar' }).getAttribute('aria-expanded')).toBe('true');
  });

  it('each group header controls a list that exists', () => {
    const { container } = renderSidebar(false);
    const headers = Array.from(container.querySelectorAll('button[aria-expanded]')).filter((b) => b.textContent && b.getAttribute('aria-label') === null);
    expect(headers.length).toBeGreaterThan(0);
    for (const h of headers) {
      const id = h.getAttribute('aria-controls');
      expect(id, h.textContent ?? '').toBeTruthy();
      expect(container.querySelector(`#${id}`), id ?? '').toBeTruthy();
    }
  });
});
