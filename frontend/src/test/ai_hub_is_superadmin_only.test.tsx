/**
 * The AI Hub is Super Admin only (owner decision, 2026-10-18; AI_HUB_DECISIONS D5).
 *
 * Two kinds of evidence, because either alone can pass while the feature is open:
 *
 * 1. Behaviour — mount the presence as a trader and as a superadmin, and watch
 *    what it does. A trader must see nothing and must make NO request: the
 *    presence reads `/api/ai-core/capabilities/app` and two data feeds, and a
 *    request that is never sent cannot leak.
 * 2. Wiring — the route, the mount in App.tsx, the hub's nav flag and the
 *    sidebar's filter are read from source. A UI that hides the Hub while the
 *    route still serves it is the defect shape this repository keeps finding.
 */
import React from 'react';
import { act, render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { PresenceAnywhereMount } from '../hub/PresenceAnywhereMount';
import { dismissPresence } from '../hub/presenceSummons';
import { useStore } from '../store';
import { NAV_ITEMS } from '../components/sidebar/navConfig';

const SRC = resolve(__dirname, '..');
const read = (relative: string) => readFileSync(resolve(SRC, relative), 'utf8');

const asRole = (role: 'user' | 'trader' | 'admin' | 'superadmin') => {
  useStore.setState({
    isAuthenticated: true,
    user: { id: `u-${role}`, email: `${role}@example.test`, role, plan: 'enterprise' } as never,
  });
};

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ capabilities: [] }) }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  dismissPresence();
  useStore.setState({ isAuthenticated: false, user: null });
});

const mount = async () => {
  let view: ReturnType<typeof render> | undefined;
  await act(async () => {
    view = render(
      <MemoryRouter>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
  });
  return view!;
};

describe('the presence refuses everyone who is not Super Admin', () => {
  it.each(['user', 'trader', 'admin'] as const)('%s: renders nothing and sends no request', async (role) => {
    asRole(role);
    const { container } = await mount();
    expect(container.firstChild).toBeNull();
    // The presence reads the capability surface and two feeds. None of them
    // may be requested on behalf of an account the Hub is closed to.
    expect(vi.mocked(fetch)).not.toHaveBeenCalled();
  });

  it('superadmin: the presence does request its inputs', async () => {
    asRole('superadmin');
    await mount();
    const urls = vi.mocked(fetch).mock.calls.map((call) => String(call[0]));
    expect(urls).toContain('/api/ai-core/capabilities/app');
  });
});

describe('wiring: the route, the mount and the nav flag agree', () => {
  it('/ai redirects to AI Core, which is the only Super Admin AI surface', () => {
    const app = read('App.tsx');
    // The separate Hub page is retired: its capabilities live in AI Core.
    expect(app).toMatch(/<Route path="\/ai"\s+element=\{<CanonicalRedirect to="\/ai-core" \/>\} \/>/);
    expect(app).toMatch(/<Route path="\/ai-core"\s+element=\{wrap\(superAdminOnly\(<AICore \/>\)\)\} \/>/);
    expect(app).not.toMatch(/<Route path="\/ai"\s+element=\{wrap\(/);
  });

  it('mounts the presence only for a Super Admin', () => {
    const app = read('App.tsx');
    expect(app).toMatch(/\{isAuth && hubUser && isSuperAdmin\(hubUser\.role\) && <PresenceAnywhereMount \/>\}/);
  });

  it('AI Core is flagged superAdminOnly in the nav config', () => {
    const item = NAV_ITEMS.find((i) => i.path === '/ai-core');
    expect(item?.superAdminOnly).toBe(true);
  });

  it('the sidebar filters rows through the role predicate', () => {
    const sidebar = read('components/sidebar/Sidebar.tsx');
    expect(sidebar).toMatch(/itemVisibleToRole\(i, admin, superAdmin\)/);
  });

  it('puts each AI page where its audience can reach it in one click', () => {
    const item = (path: string) => {
      const found = NAV_ITEMS.find((i) => i.path === path);
      expect(found, `${path} is missing from the nav config`).toBeDefined();
      return found!;
    };
    // Trader AI pages are member rows in the AI group.
    for (const path of ['/assistant', '/ai-workspace', '/nuclear', '/intelligence']) {
      expect(item(path).group, path).toBe('ai');
      expect(item(path).adminOnly ?? false).toBe(false);
      expect(item(path).superAdminOnly ?? false).toBe(false);
    }
    // AI Core is the Super Admin's.
    expect(item('/ai-core').group).toBe('superadmin');
  });
});
