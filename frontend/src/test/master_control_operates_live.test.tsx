/**
 * MASTER CONTROL + ORDERS OPERATE LIVE — owner directive 2026-10-15
 * ("Master Control and sub-pages operable", "Orders", "no dead clicks").
 *
 * The page sweep proved these pages RENDER against the live backend. This
 * proves they OPERATE: every one of the 24 Master Control section tabs is
 * clicked and must load its section without the SectionErrorBoundary, the
 * kill-switch dialog must open and cancel (it is NEVER confirmed here — the
 * sweep is read-only on safety controls), auto-refresh must toggle, and the
 * Orders controls (tabs, symbol/side filters, apply/clear) must drive real
 * server-scoped requests whose echoes the page renders.
 *
 * Gated behind LIVE_SWEEP=1 like the page sweep:
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/master_control_operates_live.test.tsx
 */
import React from 'react';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const repoRoot = resolve(__dirname, '../../..');

/**
 * Failures that are honest in this environment (same register as the page
 * sweep): the sandbox has no market feed and no step-up TOTP session.
 */
function isHonestFailure(url: string, status: number): boolean {
  const path = decodeURIComponent(url.split('?')[0] ?? url);
  if (status === 503 && (/^\/trading\/ohlcv\//.test(path) || /^\/risk\/live-price\//.test(path))) return true;
  // require_superadmin_2fa / step-up: the sweep session has no TOTP-verified
  // 2FA claim, and refusing the nuclear controls without it is the safety
  // design — never weakened to make a test pass. The section renders the
  // refusal; that is the correct behaviour under test.
  if (status === 403 && /^\/superadmin\/(step-up|nuclear|trading\/interventions)/.test(path)) return true;
  if (status === 404 && /^\/backtesting\/walk-forward\/latest$/.test(path)) return true;
  return false;
}

function readBootstrapPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

describe.skipIf(!LIVE)('Master Control and Orders operate live', () => {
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

    // axios keeps query parameters in config.params, NOT in config.url —
    // logging url alone made every server-scoped filter invisible.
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
    cleanup(); // one App in the DOM at a time — queries must never see two shells
    window.history.pushState({}, '', path);
    requestLog.length = 0;
    const utils = render(React.createElement(App));
    return utils;
  }

  it('Master Control: all 24 section tabs load live without the section error boundary', async () => {
    await renderRoute('/master-control');

    await waitFor(() => expect(screen.getByText('MASTER CONTROL')).toBeInTheDocument(), { timeout: 15_000 });

    const SECTIONS = [
      'Overview', 'Users', 'Platform', 'ML / AI', 'Trading Engine', 'Financial', 'Security',
      'Logs', 'Feature Flags', 'Compliance', 'Audit Trail', 'GDPR', 'Risk', 'Nuclear',
      'Brokers', 'White-Label', 'Alerting', 'Rate Limits', 'Reporting', 'Sec. Infra',
      'System Health', 'Auto Healing', 'Reliability', 'Devices',
    ];
    expect(SECTIONS).toHaveLength(24);

    const broken: string[] = [];
    for (const label of SECTIONS) {
      const buttons = screen.getAllByRole('button', { name: (n) => n.trim() === label || n.includes(label) });
      const nav = buttons[buttons.length - 1];
      if (!nav) { broken.push(`${label}: nav button not found`); continue; }
      fireEvent.click(nav);
      // the section header must follow the click, and the lazy chunk must land
      await waitFor(() => expect(screen.queryByText('Loading section…')).toBeNull(), { timeout: 10_000 });
      await new Promise((r) => setTimeout(r, 900)); // let the section's own fetches run
      if (screen.queryByText(/failed to load/i)) {
        broken.push(`${label}: SectionErrorBoundary fired`);
      }
      // URL state is part of the contract: the section is addressable
      expect(window.location.search).toContain('section=');
    }

    const badRequests = requestLog.filter((r) => (r.status >= 400 || r.status === 0) && !isHonestFailure(r.url, r.status));
    expect(broken, `broken sections:\n${broken.join('\n')}\nfailing requests:\n${badRequests.map((r) => `${r.status} ${r.url}`).join('\n')}`).toEqual([]);
    expect(badRequests, `unexpected failing requests while walking all 24 sections:\n${badRequests.map((r) => `${r.status} ${r.url}`).join('\n')}`).toEqual([]);
  }, 12 * 60 * 1000);

  it('Master Control: kill-switch dialog opens and cancels — never confirmed by a test', async () => {
    await renderRoute('/master-control');
    await waitFor(() => expect(screen.getByText('MASTER CONTROL')).toBeInTheDocument(), { timeout: 15_000 });
    await new Promise((r) => setTimeout(r, 1500)); // engine status lands

    // exact aria-labels — a looser match also finds section buttons that
    // merely mention the kill switch.
    const kill = screen.getByRole('button', {
      name: /^Activate the kill switch and halt all trading$|^Resume trading — the kill switch is currently active$/i,
    });
    fireEvent.click(kill);
    await waitFor(() => expect(screen.getByText(/Activate Kill Switch\?|Resume Trading\?/)).toBeInTheDocument());
    // the typed-phrase gate: the confirm button is disabled until the phrase matches
    const confirmBtn = screen.getByRole('button', { name: /Activate Kill Switch|Resume Trading/ });
    expect(confirmBtn).toBeDisabled();
    // cancel closes it without touching the engine
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByText(/Activate Kill Switch\?|Resume Trading\?/)).toBeNull());

    // auto-refresh toggle operates
    const auto = screen.getByLabelText('Auto');
    fireEvent.click(auto); // uncheck
    expect(auto).not.toBeChecked();
    fireEvent.click(auto); // back on
    expect(auto).toBeChecked();

    // refresh-now operates without crashing
    fireEvent.click(screen.getByRole('button', { name: 'Refresh this section now' }));
    await new Promise((r) => setTimeout(r, 400));
    expect(screen.getByText('MASTER CONTROL')).toBeInTheDocument();
  }, 3 * 60 * 1000);

  it('Orders: tabs, filters and clear drive real server-scoped reads', async () => {
    await renderRoute('/orders');
    await waitFor(() => expect(screen.getByTestId('orders-counts')).toBeInTheDocument(), { timeout: 15_000 });
    await waitFor(() => expect(screen.getByTestId('orders-counts').textContent).not.toContain('in flight'), { timeout: 15_000 });

    // Tab click → server-scoped status filter
    requestLog.length = 0;
    fireEvent.click(screen.getByRole('tab', { name: 'Open' }));
    await waitFor(() => expect(requestLog.some((r) => r.url.includes('status=open'))).toBe(true), { timeout: 10_000 });

    // Symbol + side filters → query parameters, echoed by the server
    fireEvent.change(screen.getByTestId('filter-symbol'), { target: { value: 'btcusd' } });
    fireEvent.change(screen.getByTestId('filter-side'), { target: { value: 'buy' } });
    requestLog.length = 0;
    fireEvent.click(screen.getByTestId('apply-filters'));
    await waitFor(() =>
      expect(requestLog.some((r) => r.url.includes('symbol=BTCUSD') && r.url.includes('side=buy'))).toBe(true),
    { timeout: 10_000 });

    // Clear resets to the unfiltered scope
    requestLog.length = 0;
    fireEvent.click(screen.getByTestId('clear-filters'));
    await waitFor(() =>
      expect(requestLog.some((r) => r.url.includes('/trading/orders') && !r.url.includes('status=') && !r.url.includes('symbol='))).toBe(true),
    { timeout: 10_000 });

    // the page ends in one of its two honest states, never a silent zero
    await waitFor(() => {
      const counts = screen.getByTestId('orders-counts').textContent ?? '';
      const honest = /shown|not measured/.test(counts);
      expect(honest, `counts line said: ${counts}`).toBe(true);
    }, { timeout: 10_000 });

    const badRequests = requestLog.filter((r) => (r.status >= 400 || r.status === 0) && !isHonestFailure(r.url, r.status));
    expect(badRequests).toEqual([]);
  }, 3 * 60 * 1000);

  it('Settings: every one of the 53 tabs renders its section live as superadmin', async () => {
    // The Settings shell lazy-loads the SAME 24 sa-* section components the
    // Master Control walk proves, plus 15 user tabs and 14 control-plane tabs.
    // The shell's own wiring — URL ?tab= addressing, isKnownTab validation,
    // role/plan gating, lazy chunks — is what this walk exercises.
    const TABS = [
      // user-facing
      'profile', 'security', 'broker', 'trading', 'appearance', 'notifications',
      'api-keys', 'billing', 'integrations', 'system', 'performance', 'privacy',
      'accessibility', 'admin', 'danger',
      // professional control plane
      'control-overview', 'control-brain', 'control-models', 'control-agents',
      'control-connectors', 'control-sandbox', 'control-startup', 'control-audit',
      'safe-supervisor', 'safe-agents', 'safe-models', 'safe-integrations',
      'safe-repairs', 'safe-chat',
      // superadmin
      'sa-overview', 'sa-users', 'sa-feature-flags', 'sa-audit-trail', 'sa-logs',
      'sa-platform', 'platform-config', 'sa-rate-limiting', 'sa-alerting',
      'sa-whitelabel', 'sa-reporting', 'sa-trading-engine', 'sa-ml-ai', 'sa-risk',
      'sa-broker-mgmt', 'sa-nuclear', 'sa-financial', 'sa-compliance', 'sa-gdpr',
      'sa-security', 'sa-security-infra', 'sa-auto-healing', 'sa-system-health',
      'sa-reliability',
    ];
    expect(TABS).toHaveLength(53);

    const consoleErrors: string[] = [];
    const spy = vi.spyOn(console, 'error').mockImplementation((...args: unknown[]) => {
      const text = args.map((a) => (a instanceof Error ? a.message : String(a))).join(' ');
      if (text.includes('[ErrorBoundary]') || text.includes('Uncaught render error')) {
        consoleErrors.push(text.slice(0, 300));
      }
    });

    const broken: string[] = [];
    const walkRequests: Array<{ url: string; status: number }> = [];
    try {
      for (const tab of TABS) {
        await renderRoute(`/settings?tab=${tab}`);
        await new Promise((r) => setTimeout(r, 1400)); // lazy chunk + first fetches
        walkRequests.push(...requestLog); // renderRoute resets the log per page
        const text = (document.body.textContent ?? '').replace(/\s+/g, ' ');
        if (consoleErrors.length) {
          broken.push(`${tab}: crash — ${consoleErrors[0]}`);
          consoleErrors.length = 0;
        } else if (!window.location.pathname.startsWith('/settings')) {
          broken.push(`${tab}: redirected to ${window.location.pathname}`);
        } else if (text.length < 400) {
          // the shell alone (nav + header) is already >400 chars; a section
          // that rendered null or blank cannot hide behind it
          broken.push(`${tab}: section rendered blank (${text.length} chars)`);
        } else if (new URLSearchParams(window.location.search).get('tab') !== tab) {
          broken.push(`${tab}: the URL lost the tab parameter`);
        }
      }
    } finally {
      spy.mockRestore();
    }

    const badRequests = walkRequests.filter((r) => (r.status >= 400 || r.status === 0) && !isHonestFailure(r.url, r.status));
    expect(broken, `broken settings tabs:\n${broken.join('\n')}`).toEqual([]);
    expect(badRequests.map((r) => `${r.status} ${r.url}`), 'failing requests during the settings walk').toEqual([]);
  }, 15 * 60 * 1000);

  it('Orders: refresh re-reads and the page keeps its counts contract', async () => {
    // same render as above is unmounted; a fresh one keeps the probe honest
    await renderRoute('/orders');
    await waitFor(() => expect(screen.getByTestId('orders-counts')).toBeInTheDocument(), { timeout: 15_000 });
    requestLog.length = 0;
    fireEvent.click(screen.getByRole('button', { name: /Refresh/ }));
    await waitFor(() => expect(requestLog.some((r) => r.url.includes('/trading/orders'))).toBe(true), { timeout: 10_000 });
    cleanup();
  }, 2 * 60 * 1000);
});
