/**
 * SuperAdminGuard must not confirm that a superadmin page exists.
 *
 * Audit §4.4: the guard used to render "SUPERADMIN ONLY / Access denied" to every
 * non-superadmin, which told a trader the page is there. Now a non-superadmin
 * gets the same NotFound page an unknown URL gets. These tests run the guard
 * as each role and check the text it renders.
 */
import React from 'react';
import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { useStore } from '../store';
import SuperAdminGuard from '../components/SuperAdminGuard';

const asRole = (role: string | null) =>
  useStore.setState({
    isAuthenticated: role !== null,
    user: role === null ? null : ({ id: 'u', email: 'u@example.test', role, plan: 'enterprise' } as never),
  });

const renderGuard = () =>
  render(
    <MemoryRouter>
      <SuperAdminGuard>
        <div>SECRET PAGE CONTENT</div>
      </SuperAdminGuard>
    </MemoryRouter>,
  );

describe('SuperAdminGuard does not disclose the route', () => {
  beforeEach(() => asRole(null));

  it.each(['trader', 'user', 'starter', 'admin'])('shows no content and no notice to %s', (role) => {
    asRole(role);
    const { container } = renderGuard();
    expect(screen.queryByText('SECRET PAGE CONTENT')).toBeNull();
    expect(container.textContent ?? '').not.toMatch(/superadmin only/i);
    expect(container.textContent ?? '').not.toMatch(/access denied/i);
    expect(container.textContent ?? '').not.toMatch(/insufficient privilege/i);
  });

  it('renders exactly the not-found page an unknown URL gets', async () => {
    const NotFound = (await import('../pages/NotFound')).default;
    asRole('trader');
    const guarded = renderGuard().container.textContent ?? '';
    const unknown = render(
      <MemoryRouter>
        <NotFound />
      </MemoryRouter>,
    ).container.textContent ?? '';
    expect(guarded.length).toBeGreaterThan(0);
    expect(guarded).toBe(unknown);
  });

  it('still renders the page for the superadmin', () => {
    asRole('superadmin');
    renderGuard();
    expect(screen.getByText('SECRET PAGE CONTENT')).toBeTruthy();
  });
});
