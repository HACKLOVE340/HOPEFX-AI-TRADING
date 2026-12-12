import { test, expect, type Page, type Route } from '@playwright/test';
import { resolve } from 'node:path';

type MockUser = {
  id: string; email: string; username: string;
  role: 'trader' | 'admin' | 'superadmin'; plan: string; is_active: boolean;
};

const MOCK_USER: MockUser = {
  id: 'mock-trader-1', email: 'mock-trader@example.invalid', username: 'mock_trader',
  role: 'trader', plan: 'professional', is_active: true,
};

function mockUserForRole(role: MockUser['role']): MockUser {
  return {
    ...MOCK_USER,
    id: `mock-${role}-1`,
    username: `mock_${role}`,
    role,
    plan: role === 'superadmin' ? 'enterprise' : 'professional',
  };
}
// Decodes to an intentionally non-signable, future-expiry JWT-shaped fixture;
// API calls are intercepted, so it is never accepted by any service.
const ACCESS_TOKEN = 'eyJhbGciOiJub25lIn0.eyJleHAiOjQ3MDAwMDAwMDB9.';
const REFRESH_TOKEN = 'mock-refresh-token-not-a-credential';

/**
 * Deterministic, offline UI contract fixture. Every /api request is intercepted
 * so these tests can never hit a real backend, broker, market-data vendor, or
 * account. The orders fixture contains no financial records.
 */
async function installOfflineApi(
  page: Page,
  ordersStatus: number,
  orderRows: Array<Record<string, unknown>> = [],
  role: MockUser['role'] = 'trader',
): Promise<string[]> {
  const observed: string[] = [];
  const user = mockUserForRole(role);
  await page.route('https://fonts.googleapis.com/**', (route) => route.abort());
  await page.route('https://fonts.gstatic.com/**', (route) => route.abort());
  await page.route('**/api/**', async (route: Route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    observed.push(`${request.method()} ${path}${new URL(request.url()).search}`);

    if (path === '/api/auth/login' && request.method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        headers: { 'set-cookie': 'hopefx_refresh_token=offline-e2e; Path=/; HttpOnly; SameSite=Lax' },
        body: JSON.stringify({
          access_token: ACCESS_TOKEN, refresh_token: REFRESH_TOKEN,
          token_type: 'bearer', expires_in: 3600, user,
        }),
      });
    }
    if (path === '/api/auth/refresh' && request.method() === 'POST') {
      return route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ access_token: ACCESS_TOKEN, refresh_token: REFRESH_TOKEN }),
      });
    }
    if (path === '/api/auth/me') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) });
    }
    if (path === '/api/auth/csrf-token') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ csrf_token: 'offline-e2e-csrf' }) });
    }
    if (path === '/api/billing/subscription') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ plan: user.plan, status: 'active' }) });
    }
    if (path === '/api/trading/orders') {
      return route.fulfill({
        status: ordersStatus,
        contentType: 'application/json',
        body: ordersStatus === 200
          ? JSON.stringify({ orders: orderRows, count: orderRows.length, total: orderRows.length, offset: 0, limit: 50 })
          : JSON.stringify({ detail: 'Orders service unavailable in this test fixture' }),
      });
    }
    if (path.startsWith('/api/trading/orders/')) {
      const id = decodeURIComponent(path.slice('/api/trading/orders/'.length));
      const record = orderRows.find((row) => String(row.order_id ?? row.id) === id);
      return route.fulfill({
        status: record ? 200 : 404,
        contentType: 'application/json',
        body: JSON.stringify(record ?? { detail: 'Not found in offline test fixture' }),
      });
    }
    if (path === '/api/web-vitals/report') return route.fulfill({ status: 204, body: '' });

    // Unrelated shell bootstrap calls receive an explicit empty test response;
    // no market prices or account figures are supplied by this fixture.
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });
  await page.routeWebSocket('**/ws/**', (socket) => socket.close());
  return observed;
}

async function signInWithFixture(page: Page, user: MockUser = MOCK_USER): Promise<void> {
  await page.goto('/login');
  await page.locator('#identifier').fill(user.email);
  await page.locator('input[type="password"]').fill('offline-only-not-a-real-password');
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText(user.username, { exact: false }).first()).toBeVisible({ timeout: 15_000 });
}

test.use({ video: 'off' });

test.describe('isolated critical-route runtime contracts (mock API only)', () => {
  test('cold direct link renders the truthful empty state from an empty account response', async ({ page }) => {
    const observed = await installOfflineApi(page, 200);
    await signInWithFixture(page);
    await page.goto('/orders');

    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('No orders here yet')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Source: Account-scoped trading orders endpoint/)).toBeVisible();
    expect(observed.some((entry) => entry.startsWith('GET /api/trading/orders'))).toBe(true);
    expect(observed.some((entry) => /^(POST|PATCH|DELETE) \/api\/trading\/(orders|positions)(\/|$)/.test(entry))).toBe(false);
  });

  test('critical trader pages open directly and reach their page-level headings', async ({ page }) => {
    await installOfflineApi(page, 200);
    await signInWithFixture(page);

    const pages = [
      { path: '/dashboard', heading: 'Dashboard' },
      { path: '/trade', heading: 'Trade' },
      { path: '/terminal', text: 'Order Entry' }, // approved terminal exception: own frame, not PageShell
      { path: '/trading-terminal', heading: 'Trading terminal' },
      { path: '/positioning', heading: 'Positions' },
      { path: '/risk-calculator', heading: 'Risk / Reward Calculator' },
      { path: '/assistant', heading: 'AI Assistant' },
    ];
    for (const route of pages) {
      await page.goto(route.path);
      if (route.heading) {
        await expect(page.getByRole('heading', { name: route.heading, exact: true }).first(), `${route.path} should render its own page heading`).toBeVisible({ timeout: 15_000 });
      } else if (route.text) {
        await expect(page.locator('body'), `${route.path} should render its approved terminal frame`).toContainText(route.text, { timeout: 15_000 });
        await expect(page.getByText(/No OHLCV data for this symbol\/timeframe|Awaiting price/).first()).toBeVisible();
      }
    }
  });

  test('superadmin lands on the separate Admin Assistant page', async ({ page }) => {
    const superadmin = mockUserForRole('superadmin');
    await installOfflineApi(page, 200, [], 'superadmin');
    await signInWithFixture(page, superadmin);
    await page.goto('/admin/assistant');
    await expect(page.getByRole('heading', { name: 'Admin Assistant', exact: true })).toBeVisible({ timeout: 15_000 });
  });

  test('a blotter record drills into its detail and returns to the originating list', async ({ page }) => {
    const order = {
      order_id: 'e2e-order-1', symbol: 'EURUSD', side: 'buy', type: 'limit',
      quantity: 1, filled_quantity: 0, price: 1.08, status: 'open',
      created_at: '2026-01-05T14:30:00Z',
    };
    const observed = await installOfflineApi(page, 200, [order]);
    await signInWithFixture(page);
    await page.goto('/orders');

    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('EURUSD', { exact: true })).toBeVisible();
    await page.getByRole('link', { name: 'Inspect order e2e-order-1' }).click();
    await expect(page).toHaveURL(/\/orders\/e2e-order-1$/);
    await expect(page.getByRole('heading', { name: /EURUSD OPEN/i })).toBeVisible();
    await expect(page.getByText('Fully filled')).toHaveCount(0);
    await page.getByRole('link', { name: 'All orders' }).click();
    await expect(page).toHaveURL(/\/orders$/);
    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible();
    expect(observed).toContain('GET /api/trading/orders/e2e-order-1');
  });

  test('orders provides sortable rows, server-backed filters, and current-page CSV export', async ({ page }) => {
    const orders = [
      { order_id: 'sort-2', symbol: 'ZAR_USD', side: 'sell', type: 'limit', quantity: 2, filled_quantity: 0, price: 1.2, status: 'open' },
      { order_id: 'sort-1', symbol: 'EUR_USD', side: 'buy', type: 'market', quantity: 1, filled_quantity: 1, price: null, status: 'filled' },
    ];
    const observed = await installOfflineApi(page, 200, orders);
    await signInWithFixture(page);
    await page.goto('/orders');
    await expect(page.getByText('ZAR_USD', { exact: true })).toBeVisible({ timeout: 15_000 });

    const sortedRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === '/api/trading/orders' && url.searchParams.get('sort') === 'symbol';
    });
    await page.getByRole('button', { name: /symbol/i }).click();
    await sortedRequest;
    const visibleSymbols = await page.locator('tbody tr td:nth-child(2)').allTextContents();
    expect(visibleSymbols).toEqual(['EUR_USD', 'ZAR_USD']);

    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: /export page csv/i }).click();
    const csvDownload = await download;
    expect(csvDownload.suggestedFilename()).toMatch(/orders-page-1\.csv/);

    const filteredRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === '/api/trading/orders' && url.searchParams.get('side') === 'buy';
    });
    await page.getByLabel('Filter orders by side').selectOption('buy');
    await expect(page).toHaveURL(/side=buy/);
    await filteredRequest;
    expect(observed.some((entry) => entry.startsWith('GET /api/trading/orders?') && entry.includes('side=buy'))).toBe(true);

    const rangeRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === '/api/trading/orders' && url.searchParams.get('quantityMin') === '1';
    });
    await page.getByLabel('Minimum order quantity').fill('1');
    await rangeRequest;
    expect(page.url()).toContain('quantityMin=1');

    const dateRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === '/api/trading/orders' && url.searchParams.get('createdFrom') === '2026-10-01';
    });
    await page.getByLabel('Orders created on or after').fill('2026-10-01');
    await dateRequest;
    expect(page.url()).toContain('createdFrom=2026-10-01');
  });

  test('per-account columns and order detail drawer are keyboard operable', async ({ page }) => {
    const order = {
      order_id: 'drawer-order-1', symbol: 'EUR_USD', side: 'buy', type: 'limit',
      quantity: 2, filled_quantity: 1, price: 1.2, status: 'open',
      created_at: '2026-11-01T12:00:00Z',
    };
    await installOfflineApi(page, 200, [order]);
    await signInWithFixture(page);
    await page.goto('/orders');
    await expect(page.getByText('EUR_USD', { exact: true })).toBeVisible({ timeout: 15_000 });

    await page.getByRole('button', { name: 'Columns' }).click();
    const typeColumn = page.getByRole('checkbox', { name: 'Show Type column' });
    await typeColumn.uncheck();
    await expect(page.getByRole('columnheader', { name: /type/i })).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole('columnheader', { name: /type/i })).toHaveCount(0);

    const details = page.getByRole('button', { name: 'Quick view order drawer-order-1' });
    await details.focus();
    await details.click();
    await expect(page.getByRole('complementary', { name: 'Order details' })).toContainText('EUR_USD');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('complementary', { name: 'Order details' })).toHaveCount(0);
    await expect(details).toBeFocused();
  });

  test('Orders empty state has no automated WCAG 2.1 AA violations', async ({ page }) => {
    await installOfflineApi(page, 200);
    await signInWithFixture(page);
    await page.goto('/orders');
    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('No orders here yet')).toBeVisible({ timeout: 15_000 });

    await page.addScriptTag({ path: resolve('node_modules/axe-core/axe.min.js') });
    const audit = await page.evaluate(async () => {
      // axe is loaded by the test fixture, not by the production application.
      // @ts-expect-error axe is injected into the browser context for this audit.
      return window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] } });
    });
    expect(audit.violations.map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      description: violation.description,
      nodes: violation.nodes.map((node) => ({ target: node.target, summary: node.failureSummary })),
    }))).toEqual([]);
  });

  test('Orders populated table and detail drawer have no automated WCAG 2.1 AA violations', async ({ page }) => {
    const order = {
      order_id: 'axe-order-1', symbol: 'EUR_USD', side: 'buy', order_type: 'limit',
      quantity: 1000, price: 1.08, filled_quantity: null, status: 'open', created_at: '2026-12-11T12:00:00Z',
    };
    await installOfflineApi(page, 200, [order]);
    await signInWithFixture(page);
    await page.goto('/orders');
    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('EUR_USD', { exact: true })).toBeVisible({ timeout: 15_000 });
    await page.getByRole('button', { name: 'Quick view order axe-order-1' }).click();
    await expect(page.getByRole('complementary', { name: 'Order details' })).toBeVisible();
    await page.addScriptTag({ path: resolve('node_modules/axe-core/axe.min.js') });
    const audit = await page.evaluate(async () => {
      // @ts-expect-error axe is injected into the browser context for this audit.
      return window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] } });
    });
    expect(audit.violations.map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      description: violation.description,
      nodes: violation.nodes.map((node) => ({ target: node.target, summary: node.failureSummary })),
    }))).toEqual([]);
  });

  test('service failure is distinct from an empty account and exposes a retry', async ({ page }) => {
    await installOfflineApi(page, 503);
    await signInWithFixture(page);
    await page.goto('/orders');

    await expect(page.getByRole('heading', { name: 'Orders' })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('alert')).toContainText('Orders service unavailable');
    await expect(page.getByRole('button', { name: /try again/i })).toBeVisible();
    await expect(page.getByText('No orders here yet')).toHaveCount(0);
  });
});
