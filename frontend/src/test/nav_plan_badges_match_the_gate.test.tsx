/**
 * Volume 01, V1-05: a lock badge states the plan the gate actually requires.
 *
 * The sidebar printed `item.plan` as the badge, while whether the row was
 * locked came from `PLAN_FEATURES[item.featureKey]`. They disagreed: /terminal
 * said STARTER but needs Professional (a Starter user saw a locked row badged
 * with their own plan), /pnl said starter but is free, and four featureKeys
 * were missing from PLAN_FEATURES and fell back to free silently.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { NAV_ITEMS } from '../components/sidebar/navConfig';
import { PLAN_FEATURES } from '../lib/subscription';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar from '../components/sidebar/Sidebar';
import { useStore } from '../store';

describe('nav plan metadata agrees with the gate', () => {
  it.each(NAV_ITEMS.filter((i) => i.featureKey).map((i) => [i.path, i]))(
    '%s: its featureKey is declared in PLAN_FEATURES',
    (_path, item) => {
      expect(Object.prototype.hasOwnProperty.call(PLAN_FEATURES, item.featureKey!)).toBe(true);
    },
  );

  it.each(NAV_ITEMS.filter((i) => i.featureKey && i.plan).map((i) => [i.path, i]))(
    '%s: its nav plan is the plan its gate requires',
    (_path, item) => {
      expect(item.plan).toBe(PLAN_FEATURES[item.featureKey!]);
    },
  );
});

describe('the badge a Starter user sees on /terminal', () => {
  it('names Professional, the plan that unlocks it', () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
    useStore.setState({
      isAuthenticated: true,
      user: { id: 'u', username: 's', role: 'user', plan: 'starter' } as never,
      plan: 'starter',
      favorites: ['/terminal'],
      recentPaths: [],
    } as never);
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Sidebar collapsed={false} onToggle={() => {}} />
      </MemoryRouter>,
    );
    const row = screen.getAllByRole('link').find((a) => a.textContent?.includes('Terminal') && a.getAttribute('href') === '/upgrade');
    expect(row, 'the locked Terminal row').toBeTruthy();
    expect(row!.textContent).toMatch(/professional/i);
    expect(row!.textContent).not.toMatch(/starter/i);
  });
});
