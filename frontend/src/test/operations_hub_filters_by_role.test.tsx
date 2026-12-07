/**
 * Volume 01, V1-04 (owner decision 2026-11-23): the Operations hub filters its
 * cards by role. Hub.tsx filtered on plan only, so an admin saw AI Core,
 * Master Control and Reliability cards that each open into SuperAdminGuard.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hub/chatContext', () => ({ hubChatContext: () => ({}) }));

import Hub from '../pages/Hub';
import { useStore } from '../store';

function renderAs(role: string) {
  useStore.setState({ user: { id: 'u', username: role, role, plan: 'elite' } as never });
  return render(
    <MemoryRouter initialEntries={['/operations']}>
      <Hub />
    </MemoryRouter>,
  );
}

const SUPERADMIN_CARDS = ['Master Control', 'Reliability', 'AI Core'];

describe('Operations hub cards follow the role', () => {
  it('an admin sees admin cards and no superadmin-only card', () => {
    renderAs('admin');
    expect(screen.getByText('Admin Panel')).toBeTruthy();
    for (const label of SUPERADMIN_CARDS) expect(screen.queryByText(label), label).toBeNull();
  });

  it('a superadmin sees the superadmin cards', () => {
    renderAs('superadmin');
    for (const label of SUPERADMIN_CARDS) expect(screen.getAllByText(label).length, label).toBeGreaterThan(0);
  });

  it('the page count names what this role can see, not the whole hub', () => {
    renderAs('admin');
    expect(screen.queryByText(/13 pages/)).toBeNull();
  });
});
