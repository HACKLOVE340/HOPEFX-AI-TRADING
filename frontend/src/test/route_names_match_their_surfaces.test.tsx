/**
 * A URL's name must match the surface it serves — on both sides of the wire.
 *
 * F-39 recorded two routes whose names promised work they did not do:
 *
 *     /backtest → /ai-strategy    a backtesting request answered with strategy generation
 *     /trading  → /ai-chart       a trading request answered with a chart page
 *
 * Both are fixed in `App.tsx` (`/backtest` renders the Backtest page, `/trading` renders the
 * paper-trading terminal in place — same element as `/trade`, no redirect). The second half of the fix is the one that is easy to lose again:
 * the page's subscription gate and the API's own plan requirement have to name the same tier.
 * `frontend/src/lib/subscription.ts` is a UI convenience — anyone can set the store's plan in
 * devtools — so the gate that counts is the one on the server. A page gated at one tier while
 * the API serves it at another is the defect `tests/unit/test_plan_gates_match_the_ui.py`
 * documents for seven routers, and the shape that would silently return here.
 *
 * This reads both sources and holds them against each other. It cannot run the browser, so it
 * asserts the wiring, not the rendering; the rendering is measured by
 * `audit-2026-10/browser/links.mjs` and `contrast-rendered.mjs`.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8');

const APP = read('../App.tsx');
const NAV = read('../components/sidebar/navConfig.ts');
const SUBSCRIPTION = read('../lib/subscription.ts');
const BACKTEST_API = read('../../../api/backtesting.py');

const routeLine = (path: string) => {
  const line = new RegExp(`<Route path="${path}"[^>]*?/>`, 's').exec(APP);
  expect(line, `no <Route path="${path}"> in App.tsx`).not.toBeNull();
  return line![0];
};

describe('route names and the surfaces behind them', () => {
  it('serves /backtest with the backtest page instead of the strategy generator', () => {
    const line = routeLine('/backtest');
    expect(line).toContain('<Backtest />');
    expect(line).not.toContain('Navigate');
    expect(line).not.toContain('ai-strategy');
  });

  it('serves /trading with the trading surface in place, and leaves the charting alias as one', () => {
    // Replacement decision (2026-10-17): the URL renders the terminal rather than redirecting to
    // it. F-39's requirement was that /trading must not be answered with a chart page; rendering
    // the same Trade element satisfies that without changing the URL a reader arrived at.
    const line = routeLine('/trading');
    expect(line).toContain('<Trade />');
    expect(line).not.toContain('Navigate');
    expect(line).not.toContain('ai-chart');
    expect(routeLine('/ai-charts')).toContain('to="/ai-chart"');
  });

  it('serves /superadmin with the master-control dashboard in place, not a redirect', () => {
    // F-249: /superadmin was a literal <Navigate to="/master-control" replace />. It is the URL
    // Login, NotFound and four in-app links send a superadmin to, so the address they arrived at
    // was rewritten before the first paint and the census could not measure the page at all.
    // Rendering the same element keeps one implementation and leaves the URL alone.
    const line = routeLine('/superadmin');
    expect(line).toContain('<SuperAdminDashboard />');
    expect(line).not.toContain('Navigate');
    expect(line).toContain('superAdminOnly');
  });

  it('advertises the backtest page in the sidebar under its own feature key', () => {
    const entry = /path: '\/backtest'[^}]*}/.exec(NAV);
    expect(entry, 'no /backtest entry in navConfig.ts').not.toBeNull();
    expect(entry![0]).toContain("featureKey: 'backtest'");
    expect(entry![0]).toContain("hub: 'analytics'");
  });

  it('gates the page at the same tier the API enforces', () => {
    // The page's key resolves through PLAN_FEATURES; the API names its tier in require_plan().
    const declared = /'backtest':\s*'(\w+)'/.exec(SUBSCRIPTION);
    expect(declared, "no 'backtest' key in PLAN_FEATURES").not.toBeNull();
    const apiTier = /@router\.post\("\/run"[\s\S]{0,400}?require_plan\("(\w+)"\)/.exec(BACKTEST_API);
    expect(apiTier, 'POST /api/backtesting/run declares no require_plan(...)').not.toBeNull();
    expect(declared![1]).toBe(apiTier![1]);
  });

  it('keeps the backtest page free of a hard-coded strategy list', () => {
    // The list must come from GET /api/backtesting/strategies — the endpoint that builds each
    // name through the registry. A page that carries its own copy re-introduces the advertised
    // names nothing can construct.
    const page = read('../pages/Backtest.tsx');
    expect(page).toMatch(/backtestApi\s*\.\s*strategies\(\)/);
    expect(page).not.toMatch(/'bollinger',\s*'rsi'/);
  });
});
