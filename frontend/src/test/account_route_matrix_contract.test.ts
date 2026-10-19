/**
 * Account workspace route matrix.
 *
 * These are source contracts rather than a full App render: they keep the
 * canonical owner and guard visible even when lazy page modules are unavailable
 * to a unit test. CanonicalRedirect's query/hash behavior is covered by its
 * component test; this matrix verifies which routes are allowed to redirect.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const SRC = join(__dirname, '..');
const APP = readFileSync(join(SRC, 'App.tsx'), 'utf8');
const METADATA = readFileSync(join(SRC, 'components/RouteMetadata.tsx'), 'utf8');

function routeBody(path: string): string {
  const start = APP.indexOf(`<Route path="${path}"`);
  if (start < 0) return '';
  const end = APP.indexOf('/>', start);
  return APP.slice(start, end < 0 ? APP.length : end + 2);
}

describe('account route matrix', () => {
  it('/account is a guarded direct URL owned by Hub, not a redirect', () => {
    const route = routeBody('/account');
    expect(route).toContain('<AuthGuard>');
    expect(route).toContain('<Hub />');
    expect(route).not.toContain('CanonicalRedirect');
  });

  it('keeps account/security children directly reachable with their own guard policy', () => {
    for (const path of ['/profile', '/settings', '/2fa-setup', '/notifications', '/mobile']) {
      const route = routeBody(path);
      expect(route, `${path} should be registered`).not.toBe('');
      expect(route, `${path} must fail closed for anonymous direct URLs`).toMatch(/AuthGuard|gated\(/);
      expect(route, `${path} must not replace itself with an alias`).not.toContain('CanonicalRedirect');
    }
  });

  it('maps only documented compatibility URLs to canonical owners', () => {
    const aliases: Array<[string, string]> = [
      ['/home', '/dashboard'],
      ['/status', '/system-status'],
      ['/ai-charts', '/ai-chart'],
      ['/risk-calc', '/risk-calculator'],
      ['/feed', '/signals'],
      ['/social', '/signals'],
      ['/social-feed', '/signals'],
      ['/audit-log', '/audit'],
      ['/system-reliability', '/reliability'],
      ['/mobile-app', '/mobile'],
    ];
    for (const [alias, canonical] of aliases) {
      expect(routeBody(alias), `${alias} should be registered`).toContain(`CanonicalRedirect to="${canonical}"`);
    }
    expect(METADATA).toContain("'/mobile-app': '/mobile'");
  });

  it('does not turn owned operational pages into redirects', () => {
    for (const [path, owner] of [['/trading', '<Trade />'], ['/backtest', '<Backtest />'], ['/account', '<Hub />'] as const]) {
      const route = routeBody(path);
      expect(route, `${path} should remain directly operable`).toContain(owner);
      expect(route, `${path} must not redirect to hide a missing owner`).not.toContain('CanonicalRedirect');
    }
  });
});
