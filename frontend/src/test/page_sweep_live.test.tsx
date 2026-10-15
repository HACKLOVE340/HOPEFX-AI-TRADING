/**
 * LIVE PAGE SWEEP — owner directive 2026-10-15 ("every page operational").
 *
 * Renders the REAL <App/> at every routed path in App.tsx against the LIVE
 * backend on 127.0.0.1:8000 with a real superadmin session, and classifies
 * what each page does:
 *
 *   CRASH     — ErrorBoundary fired (console marker) or render threw
 *   BLANK     — page produced < 120 characters of visible text
 *   REDIRECT  — landed somewhere other than the requested path (alias routes
 *               are expected and listed in EXPECTED_REDIRECTS)
 *   HTTP_FAIL — the page's own GETs came back 404/500 (wiring rot)
 *   OK        — rendered, stayed put, no failed requests
 *
 * This test NEVER runs in the normal suite — it needs a live backend and
 * credentials. Run it explicitly:
 *
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/page_sweep_live.test.tsx
 *
 * Credentials come from the repo .env (BOOTSTRAP_SUPERADMIN_PASSWORD); the
 * password is never written to the report. The report lands at
 * logs/page_sweep_report.json for triage (logs/ is gitignored).
 *
 * Read-only by design: the sweep renders pages and lets mount-time GETs run.
 * It clicks nothing and submits nothing.
 */
import React from 'react';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const LIMIT = Number(process.env.LIVE_SWEEP_LIMIT ?? 0); // 0 = all routes

const repoRoot = resolve(__dirname, '../../..'); // src/test → frontend → repo root

/** Alias routes whose whole job is to redirect — a redirect here is correct. */
const EXPECTED_REDIRECTS: Record<string, string> = {};

/**
 * Failures that ARE the honest behaviour in this environment. Each entry
 * carries its reason; a sweep that flagged these would train the next reader
 * to ignore the report. Anything not listed here fails the sweep.
 */
const HONEST_FAILURES: Array<{ url: RegExp; status: number; why: string }> = [
  {
    url: /^\/backtesting\/walk-forward\/latest$/,
    status: 404,
    why: 'empty state: no walk-forward run exists yet; the handler 404s with "Run a walk-forward backtest first" and the page shows that guidance',
  },
  {
    url: /^\/superadmin\/step-up\//,
    status: 403,
    why: 'require_superadmin_2fa: the sweep session carries no TOTP step-up proof, and refusing until verified is the entire point of the surface',
  },
  {
    url: /^\/superadmin\/trading\/interventions/,
    status: 403,
    why: 'same step-up gate as /superadmin/step-up/*',
  },
  {
    url: /^\/trading\/ohlcv\//,
    status: 503,
    why: 'sandbox has no market-data feed (yfinance unreachable by design); a structured 503 refusal is the honest answer — the same truth the all-symbols backtest live run records',
  },
  {
    url: /^\/risk\/live-price\//,
    status: 503,
    why: 'same: no market feed in the sandbox',
  },
];

function isHonest(f: { url: string; status: number }): boolean {
  const path = f.url.split('?')[0] ?? f.url;
  return HONEST_FAILURES.some((h) => h.status === f.status && h.url.test(decodeURIComponent(path)));
}

type PageVerdict = {
  route: string;
  component: string;
  verdict: 'OK' | 'CRASH' | 'BLANK' | 'REDIRECT' | 'HTTP_FAIL' | 'PARAM_404';
  paramRoute: boolean;
  chars: number;
  finalPath: string;
  requests: Array<{ method: string; url: string; status: number }>;
  failedRequests: Array<{ method: string; url: string; status: number }>;
  errors: string[];
};

function extractRoutes(): Array<{ path: string; component: string; alias: boolean }> {
  const appSrc = readFileSync(resolve(repoRoot, 'frontend/src/App.tsx'), 'utf8');
  const routes: Array<{ path: string; component: string; alias: boolean }> = [];
  const re = /<Route\s+path="([^"]+)"\s+element=\{(.+?)\}\s*\/>/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(appSrc)) !== null) {
    const path = m[1] ?? '';
    const element = m[2] ?? '';
    if (element.includes('<Navigate')) {
      const to = /to="([^"]+)"/.exec(element)?.[1] ?? '?';
      EXPECTED_REDIRECTS[path] = to;
      routes.push({ path, component: `Navigate→${to}`, alias: true });
    } else {
      // The rendered component is the LAST capitalized JSX tag in the element
      // (wrappers like ErrorBoundary/PageSurface/AuthGuard/gated come first).
      const tags = [...element.matchAll(/<([A-Z][A-Za-z0-9_]*)/g)].map((t) => t[1] ?? '');
      const component = tags.length ? (tags[tags.length - 1] ?? '?') : '?';
      routes.push({ path, component, alias: false });
    }
  }
  return routes;
}

function readBootstrapPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

describe.skipIf(!LIVE)('live page sweep — every routed page against the live backend', () => {
  const verdicts: PageVerdict[] = [];
  let interceptorId: number | null = null;
  let consoleSpy: ReturnType<typeof vi.spyOn> | null = null;
  const capturedErrors: string[] = [];
  const requestLog: Array<{ method: string; url: string; status: number }> = [];

  beforeAll(async () => {
    const { api } = await import('../hooks/useApi');
    const { useStore } = await import('../store');

    api.defaults.baseURL = `${BACKEND}/api`;
    // jsdom's XHR adapter enforces CORS and the backend sends no
    // Access-Control-Allow-Origin for the jsdom origin — every request would
    // die as a network error (status 0). The node http adapter talks to the
    // live backend directly, the way a same-origin browser bundle does.
    api.defaults.adapter = 'http';

    const password = readBootstrapPassword();
    const res = await fetch(`${BACKEND}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'superadmin@hopefx.io', password }),
    });
    if (!res.ok) throw new Error(`login failed: ${res.status} ${await res.text()}`);
    const body = (await res.json()) as { access_token: string; user: Record<string, unknown> };
    useStore.getState().setAuth(body.access_token, body.user as never);

    interceptorId = api.interceptors.response.use(
      (r) => {
        requestLog.push({ method: (r.config.method ?? 'get').toUpperCase(), url: String(r.config.url), status: r.status });
        return r;
      },
      (err) => {
        const cfg = err?.config ?? {};
        requestLog.push({
          method: (cfg.method ?? 'get').toUpperCase(),
          url: String(cfg.url ?? '?'),
          status: err?.response?.status ?? 0,
        });
        return Promise.reject(err);
      },
    );

    consoleSpy = vi.spyOn(console, 'error').mockImplementation((...args: unknown[]) => {
      const text = args.map((a) => (a instanceof Error ? a.message : String(a))).join(' ');
      if (text.includes('[ErrorBoundary]') || text.includes('Uncaught render error')) {
        capturedErrors.push(text.slice(0, 400));
      }
    });
  }, 60_000);

  afterAll(async () => {
    consoleSpy?.mockRestore();
    const { api } = await import('../hooks/useApi');
    if (interceptorId !== null) api.interceptors.response.eject(interceptorId);
    if (verdicts.length) {
      const reportPath = resolve(repoRoot, 'logs/page_sweep_report.json');
      writeFileSync(reportPath, JSON.stringify({ runAt: new Date().toISOString(), backend: BACKEND, verdicts }, null, 2));
      // eslint-disable-next-line no-console
      console.info(`\npage sweep report → ${reportPath}\n`);
      const bad = verdicts.filter((v) => v.verdict !== 'OK');
      for (const v of bad) {
        // eslint-disable-next-line no-console
        console.info(`${v.verdict.padEnd(9)} ${v.route.padEnd(38)} ${v.component.padEnd(26)} chars=${String(v.chars).padStart(6)} failed=${v.failedRequests.length}`);
      }
      // eslint-disable-next-line no-console
      console.info(`\nOK ${verdicts.length - bad.length}/${verdicts.length}`);
    }
  });

  it('renders every routed page without crashing, blanking, or silently failing requests', async () => {
    const App = (await import('../App')).default;
    const allRoutes = extractRoutes();
    const filter = process.env.LIVE_SWEEP_FILTER ?? '';
    const filtered = filter ? allRoutes.filter((r) => r.path.includes(filter)) : allRoutes;
    const routes = LIMIT > 0 ? filtered.slice(0, LIMIT) : filtered;
    if (LIMIT === 0) expect(allRoutes.length).toBeGreaterThan(50); // parser stayed honest

    for (const route of routes) {
      requestLog.length = 0;
      capturedErrors.length = 0;

      // Param routes are probed with a placeholder id: a 404 on the detail
      // fetch is EXPECTED (no such record), anything worse is not. The
      // catch-all `*` is probed with a path that genuinely does not exist.
      const paramRoute = route.path.includes(':');
      const probePath = route.path === '*'
        ? '/sweep-no-such-route'
        : paramRoute ? route.path.replace(/:[^/]+/g, 'sweep-probe') : route.path;
      window.history.pushState({}, '', probePath);
      let chars = 0;
      let renderThrew = '';
      const container = document.createElement('div');
      document.body.appendChild(container);
      try {
        const rendered = render(React.createElement(App), { container });
        // let mount effects, lazy chunks and requests settle
        await new Promise((r) => setTimeout(r, 2600));
        chars = (rendered.container.textContent ?? '').replace(/\s+/g, ' ').trim().length;
      } catch (e) {
        renderThrew = e instanceof Error ? e.message : String(e);
      } finally {
        cleanup();
        container.remove();
      }

      const finalPath = window.location.pathname;
      const requests = [...requestLog];
      // A status-0 entry is a client-side abort (React StrictMode-style
      // duplicate fetch or unmount cancellation). When the SAME url answered
      // 2xx/3xx within the same visit, the page got its data — the 0 is the
      // cancelled twin, not wiring rot. Anything else with status 0 is a
      // genuine network failure and still counts.
      const succeededPaths = new Set(
        requests.filter((r) => r.status >= 200 && r.status < 400).map((r) => r.url.split('?')[0]),
      );
      const failedRequests = requests.filter(
        (r) =>
          (r.status >= 400 || r.status === 0) &&
          !isHonest(r) &&
          !(r.status === 0 && succeededPaths.has(r.url.split('?')[0])),
      );
      const expectedRedirect = route.path in EXPECTED_REDIRECTS;
      const redirected = finalPath !== probePath && !expectedRedirect;

      let verdict: PageVerdict['verdict'] = 'OK';
      if (renderThrew || capturedErrors.length) verdict = 'CRASH';
      else if (redirected) verdict = 'REDIRECT';
      else if (chars < 120) verdict = 'BLANK';
      else if (failedRequests.length) {
        // A param route that rendered fully and only got 404s on its detail
        // fetch is honest ("not found" UI over a real render) — classify it
        // apart so the sweep stays green without hiding genuine wiring rot.
        const only404 = failedRequests.every((r) => r.status === 404);
        verdict = paramRoute && only404 ? 'PARAM_404' : 'HTTP_FAIL';
      }

      verdicts.push({
        route: route.path,
        component: route.component,
        verdict,
        paramRoute,
        chars,
        finalPath,
        requests,
        failedRequests,
        errors: [...capturedErrors, ...(renderThrew ? [renderThrew] : [])],
      });
    }

    const bad = verdicts.filter((v) => v.verdict !== 'OK' && v.verdict !== 'PARAM_404');
    // The sweep is a triage instrument first: it always writes its report, and
    // it fails loudly once any page is classified as broken.
    expect(bad, `\n${bad.map((v) => `${v.verdict} ${v.route} (${v.component}) ${v.errors[0] ?? ''}`).join('\n')}`).toEqual([]);
  }, 30 * 60 * 1000);
});
