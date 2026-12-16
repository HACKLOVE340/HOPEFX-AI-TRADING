/**
 * One sidebar entry is one real page (owner, 2026-12-07; standard:
 * docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md, section N).
 *
 * The sidebar used to show 14 rows; five of them opened a "hub" page whose
 * only content was cards linking to other pages. The owner rejected that:
 * clicking a sidebar entry must open the page that does the job, not an index
 * of more pages. So:
 *
 *  1. every destination a role may open is a row in the rendered sidebar,
 *     grouped and collapsible, with no intermediate landing page;
 *  2. every routed page is either a sidebar destination or on an explicit,
 *     reasoned list of routes that are reached another way (flow steps,
 *     detail records, public pages, redirects);
 *  3. no route renders a page whose only content is links to other routes —
 *     the four old hub paths redirect to a real page, and the Hub component
 *     is gone.
 *
 * Driven from App.tsx's routes, not from NAV_ITEMS, so a page routed but left
 * out of navigation fails here instead of quietly becoming unreachable.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { NAV_ITEMS, NAV_GROUPS } from '../components/sidebar/navConfig';

vi.mock('../hooks/useApi', () => ({
  notificationsApi: { list: vi.fn(async () => ({ data: { total: 0 } })) },
  authApi: { logout: vi.fn(async () => ({})) },
}));

import Sidebar from '../components/sidebar/Sidebar';
import { useStore } from '../store';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const APP = readFileSync(join(ROOT, 'App.tsx'), 'utf8');

/** Every <Route path="..."> in App.tsx, with whether it only redirects. */
const ROUTES = [...APP.matchAll(/<Route\s+path="(\/[^"]*)"\s+element=\{([^\n]*)/g)].map((m) => ({
  path: m[1]!,
  redirect: /^<Navigate\b|^<CanonicalRedirect\b|^<LegacyTab\b|^<AssistantRedirect\b/.test(m[2]!.trim()),
}));

/**
 * Routed pages that are deliberately NOT sidebar rows, each with the reason.
 * Adding to this list is a decision; write the reason.
 */
const NOT_IN_SIDEBAR: Record<string, string> = {
  '/': 'public landing page, outside the app shell',
  '/landing': 'public landing page alias',
  '/login': 'sign-in, outside the app shell',
  '/register': 'sign-up, outside the app shell',
  '/forgot-password': 'auth flow step', // pragma: allowlist secret
  '/reset-password': 'auth flow step', // pragma: allowlist secret
  '/onboarding': 'first-run flow step',
  '/privacy': 'legal document, linked from the footer',
  '/risk-disclosure': 'legal document, linked from the footer',
  '/terms': 'legal document, linked from the footer',
  '/pricing': 'public pricing page; the in-app page is /upgrade',
  '/checkout': 'payment flow step, reached from /upgrade',
  '/2fa-setup': 'security flow step, reached from /settings',
  '/workspace-prototype': 'development-only prototype',
  '/positioning': 'fragment of /portfolio — merge proposal M3 in the standard',
  '/dashboard/reliability': 'fragment of /reliability — merge proposal M4 in the standard',
};

const isDetail = (p: string) => p.includes('/:');

/** The sidebar's own <nav>, not the footer links under it. */
const navEl = () => document.querySelector('aside nav') as HTMLElement;

function signIn(role: string, plan = 'elite') {
  useStore.setState({
    isAuthenticated: true,
    user: { id: 'u', username: role, role, plan } as never,
    plan: plan as never,
    favorites: [], recentPaths: [], collapsedGroups: [],
  } as never);
}

function renderSidebar(at = '/dashboard') {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Sidebar collapsed={false} onToggle={() => {}} />
    </MemoryRouter>,
  );
}

function visibleTo(role: string) {
  const admin = role === 'admin' || role === 'superadmin';
  const superAdmin = role === 'superadmin';
  return NAV_ITEMS.filter((i) =>
    (!i.adminOnly || admin) && (!i.superAdminOnly || superAdmin) && (!i.hideForSuperAdmin || !superAdmin));
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })));
});

describe('every page a role may open is a row in its sidebar', () => {
  it.each(['user', 'admin', 'superadmin'])('%s: one row per destination, no hub rows', (role) => {
    signIn(role);
    renderSidebar();
    const nav = navEl();
    const hrefs = new Set(within(nav).getAllByRole('link').map((a) => a.getAttribute('href')));
    const missing = visibleTo(role).map((i) => i.path).filter((p) => !hrefs.has(p));
    expect(missing, `${role} cannot reach these by clicking the sidebar`).toEqual([]);
    for (const old of ['/analytics', '/community', '/account', '/operations']) {
      expect(hrefs.has(old), `${old} was a hub of links, not a page`).toBe(false);
    }
  });

  it('a member never sees an admin or superadmin row', () => {
    signIn('user', 'free');
    renderSidebar();
    const nav = navEl();
    const names = within(nav).getAllByRole('link').map((a) => a.textContent ?? '');
    for (const item of NAV_ITEMS.filter((i) => i.adminOnly || i.superAdminOnly)) {
      expect(names.some((n) => n.includes(item.label)), `${item.label} leaked to a member`).toBe(false);
    }
  });

  it('a locked row still sends the member to the one upgrade page', () => {
    signIn('user', 'free');
    renderSidebar();
    const nav = navEl();
    const backtest = within(nav).getAllByRole('link').find((a) => a.textContent?.includes('Backtest'));
    expect(backtest?.getAttribute('href')).toBe('/upgrade');
  });

  it('groups are labelled and every item belongs to a rendered group', () => {
    const groups = new Set(NAV_GROUPS.map((g) => g.id));
    for (const item of NAV_ITEMS) expect(groups.has(item.group), `${item.path} → ${item.group}`).toBe(true);
    signIn('superadmin');
    renderSidebar();
    for (const g of NAV_GROUPS) {
      expect(screen.getByRole('button', { name: new RegExp(`^${g.label}$`, 'i') })).toBeTruthy();
    }
  });

  it('a collapsed group still opens when the current page is inside it', () => {
    signIn('user');
    useStore.setState({ collapsedGroups: ['strategy'] } as never);
    renderSidebar('/backtest');
    const nav = navEl();
    expect(within(nav).getAllByRole('link').some((a) => a.getAttribute('href') === '/backtest')).toBe(true);
  });
});

describe('nothing was deleted to make the sidebar shorter', () => {
  it('still knows about every destination it ever had', () => {
    // 61 items before the hubs went; the trader assistant got its own route.
    // If this falls, an item was deleted rather than moved, and the commit
    // that did it should say so.
    expect(NAV_ITEMS.length).toBeGreaterThanOrEqual(62);
  });

  it('describes every destination, because a label alone was the old problem', () => {
    const descriptions = readFileSync(join(ROOT, 'components/sidebar/navDescriptions.ts'), 'utf8');
    const described = new Set([...descriptions.matchAll(/'(\/[a-z0-9/-]+)':\s*'/g)].map((m) => m[1]!));
    expect(NAV_ITEMS.filter((i) => !described.has(i.path)).map((i) => i.path)).toEqual([]);
  });

  it('an admin sees Operations rows and no Super Admin row', () => {
    signIn('admin');
    renderSidebar();
    const hrefs = within(navEl()).getAllByRole('link').map((a) => a.getAttribute('href'));
    expect(hrefs).toContain('/admin');
    for (const item of NAV_ITEMS.filter((i) => i.superAdminOnly)) expect(hrefs).not.toContain(item.path);
  });
});

describe('every routed page is reachable or reasoned', () => {
  it('each static, non-redirect route is a sidebar destination or on the reasoned list', () => {
    const nav = new Set(NAV_ITEMS.map((i) => i.path));
    const orphans = ROUTES
      .filter((r) => !r.redirect && !isDetail(r.path) && r.path !== '/*')
      .map((r) => r.path)
      .filter((p) => !nav.has(p) && !(p in NOT_IN_SIDEBAR));
    expect(orphans, 'routed pages that no click can reach').toEqual([]);
  });

  it('every sidebar destination has a route', () => {
    const routed = new Set(ROUTES.map((r) => r.path));
    expect(NAV_ITEMS.map((i) => i.path).filter((p) => !routed.has(p))).toEqual([]);
  });
});

describe('no page is only links to other pages', () => {
  it('the Hub component is gone and nothing routes to it', () => {
    expect(existsSync(join(ROOT, 'pages/Hub.tsx'))).toBe(false);
    expect(APP).not.toMatch(/<Hub\s*\/>/);
  });

  it.each(['/analytics', '/community', '/account', '/operations'])('%s redirects to a real page', (path) => {
    const route = ROUTES.find((r) => r.path === path);
    expect(route?.redirect, `${path} must redirect, not render`).toBe(true);
    const target = APP.match(new RegExp(`path="${path}"\\s+element=\\{<(?:Navigate|CanonicalRedirect) to="([^"]+)"`))?.[1];
    expect(NAV_ITEMS.map((i) => i.path)).toContain(target);
  });

  it('navConfig carries no hub nesting', () => {
    const src = readFileSync(join(ROOT, 'components/sidebar/navConfig.ts'), 'utf8');
    expect(src).not.toMatch(/\bhub\s*:/);
    expect(src).not.toMatch(/export const HUBS\b/);
  });
});
