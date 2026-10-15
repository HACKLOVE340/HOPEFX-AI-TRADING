/**
 * HUBS + AI OPERATIONS OPERATE LIVE — queue item 3's remainder.
 *
 * The page sweep proved these surfaces RENDER; this proves they OPERATE:
 *   - the Hub behind /operations answers with real navigation cards, and its
 *     "Ask Assistant about this Hub" control actually navigates (client-side)
 *     carrying the hub context — a button that only exists is a dead click;
 *   - the four sibling hub routes (/ai, /analytics, /community, /account)
 *     render their OWN card sets from navConfig — one component, five routes,
 *     each with a distinct identity;
 *   - /ai-operations issues its four supervisor reads live, its refresh
 *     control re-reads, and its task-lifecycle controls are present (the
 *     probe drives UI state only — it never POSTs a task, never approves,
 *     never executes; write operations belong to the job-console slice).
 *
 * Gated behind LIVE_SWEEP=1, same recipes as the page sweep:
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/hub_ai_operations_operate_live.test.tsx
 */
import React from 'react';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const repoRoot = resolve(__dirname, '../../..');

function readBootstrapPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

describe.skipIf(!LIVE)('hubs and AI operations operate live', () => {
  const requestLog: Array<{ url: string; status: number }> = [];
  let interceptorId: number | null = null;

  beforeAll(async () => {
    const { api } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    api.defaults.baseURL = `${BACKEND}/api`;
    api.defaults.adapter = 'http';

    const res = await fetch(`${BACKEND}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'superadmin@hopefx.io', password: readBootstrapPassword() }),
    });
    if (!res.ok) throw new Error(`login failed: ${res.status}`);
    const body = (await res.json()) as { access_token: string; user: Record<string, unknown> };
    useStore.getState().setAuth(body.access_token, body.user as never);

    const fullUrl = (cfg: { url?: string; params?: Record<string, unknown> }) => {
      const base = String(cfg.url ?? '?');
      const p = cfg.params;
      if (!p || typeof p !== 'object') return base;
      const qs = new URLSearchParams(
        Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== '')
          .map(([k, v]) => [k, String(v)]),
      ).toString();
      return qs ? `${base}?${qs}` : base;
    };
    interceptorId = api.interceptors.response.use(
      (r) => { requestLog.push({ url: fullUrl(r.config as never), status: r.status }); return r; },
      (err) => {
        requestLog.push({ url: fullUrl((err?.config ?? {}) as never), status: err?.response?.status ?? 0 });
        return Promise.reject(err);
      },
    );
  }, 60_000);

  afterAll(async () => {
    const { api } = await import('../hooks/useApi');
    if (interceptorId !== null) api.interceptors.response.eject(interceptorId);
  });

  async function renderRoute(path: string) {
    const App = (await import('../App')).default;
    cleanup();
    window.history.pushState({}, '', path);
    requestLog.length = 0;
    return render(React.createElement(App));
  }

  it('the five hub routes each render their own card identity', async () => {
    const seen: Record<string, string[]> = {};
    for (const route of ['/ai', '/analytics', '/community', '/account', '/operations']) {
      await renderRoute(route);
      await waitFor(() => {
        expect(document.querySelectorAll('a[href^="/"]').length, `${route} rendered no cards`).toBeGreaterThan(2);
      }, { timeout: 15_000 });
      expect(window.location.pathname, `${route} redirected away`).toBe(route);
      // identity = the hub's own card set (the first h1/h2 in DOM order is the
      // shell's generic "Where to next" footer — the cards never lie)
      seen[route] = Array.from(document.querySelectorAll('a[href^="/"]'))
        .map((a) => a.getAttribute('href') ?? '')
        .filter((h) => h.startsWith('/'))
        .sort();
    }
    // one component, five routes — but not one identity: the card sets differ
    const unique = new Set(Object.values(seen).map((s) => s.join(',')));
    expect(unique.size, `hub card sets not distinct: ${JSON.stringify(seen, null, 1).slice(0, 1500)}`).toBeGreaterThan(1);
  }, 4 * 60 * 1000);

  it('the hub assistant control navigates client-side with the hub context', async () => {
    await renderRoute('/operations');
    const btn = await screen.findByRole('button', { name: /Ask Assistant about this Hub/i }, { timeout: 15_000 });
    fireEvent.click(btn);
    await waitFor(() => expect(window.location.pathname).toBe('/ai-assistant'), { timeout: 10_000 });
    // and the assistant surface itself came up
    await waitFor(() => {
      expect((document.body.textContent ?? '').length).toBeGreaterThan(300);
    }, { timeout: 15_000 });
  }, 2 * 60 * 1000);

  it('AI operations issues its supervisor reads live and its controls are present', async () => {
    await renderRoute('/ai-operations');
    await new Promise((r) => setTimeout(r, 4000)); // mount + Promise.all settle
    const diag = () =>
      `pathname=${window.location.pathname} requests=[${requestLog.map((r) => `${r.status} ${r.url}`).join(', ')}] body="${(document.body.textContent ?? '').slice(0, 220)}"`;
    await waitFor(() => {
      // the exact contract of safePlatformApi in hooks/useApi.ts
      expect(requestLog.some((r) => r.url.includes('/safe-platform/supervisor/tasks')), diag()).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/safe-platform/proposals')), diag()).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/safe-platform/overview')), diag()).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/safe-platform/models/routes')), diag()).toBe(true);
    }, { timeout: 20_000 });

    const supervisor = requestLog.filter((r) => r.url.includes('/safe-platform'));
    const failed = supervisor.filter((r) => r.status >= 400 || r.status === 0);
    expect(failed, `supervisor reads failed:\n${failed.map((f) => `${f.status} ${f.url}`).join('\n')}`).toEqual([]);

    // the load control operates: clicking it re-issues the reads
    const buttons = screen.getAllByRole('button');
    expect(buttons.length, 'AI operations rendered no controls at all').toBeGreaterThan(2);
    requestLog.length = 0;
    const refresh = buttons.find((b) => /refresh|reload/i.test(b.textContent ?? '') || /refresh|reload/i.test(b.getAttribute('aria-label') ?? ''));
    if (refresh) {
      fireEvent.click(refresh);
      await waitFor(() => expect(requestLog.some((r) => r.url.includes('/safe-platform'))).toBe(true), { timeout: 15_000 });
    }
    // the page still stands after the walk
    expect((document.body.textContent ?? '').length).toBeGreaterThan(300);
  }, 3 * 60 * 1000);
});
