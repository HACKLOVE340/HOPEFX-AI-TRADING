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
import { HUBS, NAV_ITEMS } from '../components/sidebar/navConfig';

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
    expect(app).toMatch(/<Route path="\/ai"\s+element=\{<Navigate to="\/ai-core" replace \/>\} \/>/);
    expect(app).toMatch(/<Route path="\/ai-core"\s+element=\{wrap\(superAdminOnly\(<AICore \/>\)\)\} \/>/);
    expect(app).not.toMatch(/<Route path="\/ai"\s+element=\{wrap\(/);
  });

  it('mounts the presence only for a Super Admin', () => {
    const app = read('App.tsx');
    expect(app).toMatch(/\{isAuth && hubUser && isSuperAdmin\(hubUser\.role\) && <PresenceAnywhereMount \/>\}/);
  });

  it('the AI hub is flagged superAdminOnly in the nav config', () => {
    const hub = HUBS.find((h) => h.id === 'ai');
    expect(hub, 'the ai hub must still exist for the Super Admin').toBeDefined();
    expect(hub!.superAdminOnly).toBe(true);
  });

  it('the sidebar filters the AI hub by superAdminOnly, not only by route', () => {
    const sidebar = read('components/sidebar/Sidebar.tsx');
    // The column is built from HUBS; the hub's own flag must reach the filter.
    expect(sidebar).toMatch(/superAdminOnly:\s*h\.superAdminOnly/);
    expect(sidebar).toMatch(/if \(item\.superAdminOnly\)\s+return superAdmin;/);
  });

  it('nothing a trader or admin needs is parked on the AI hub', () => {
    // A trader tool left on a hub that only the Super Admin can open would be
    // unreachable by clicking for everyone who uses it. The AI hub may hold
    // only items that are themselves Super Admin only.
    const onAiHub = NAV_ITEMS.filter((i) => i.hub === 'ai');
    for (const item of onAiHub) {
      expect(item.superAdminOnly, `${item.label} is on the AI hub and open to fewer people than it should be`).toBe(true);
    }
  });

  it('moves each AI page to the place its audience can reach', () => {
    const where = (path: string) => {
      const item = NAV_ITEMS.find((i) => i.path === path);
      expect(item, `${path} is missing from the nav config`).toBeDefined();
      return item!.hub ?? 'column';
    };
    // Traders keep their AI assistant in the column, as before.
    expect(where('/ai-assistant')).toBe('column');
    // Trader AI tools move to Analytics, so a trader still reaches them in one click.
    for (const path of [
      '/ai-chart', '/ai-chart-dashboard', '/nuclear', '/strategy-builder',
      '/intelligence', '/ai-strategy', '/pattern-detector',
    ]) {
      expect(where(path), path).toBe('analytics');
    }
    // AI Core is an admin tool. Admins keep it on the Operations hub.
    expect(where('/ai-core')).toBe('operations');
    const operations = HUBS.find((h) => h.id === 'operations');
    expect(operations?.adminOnly).toBe(true);
  });
});
