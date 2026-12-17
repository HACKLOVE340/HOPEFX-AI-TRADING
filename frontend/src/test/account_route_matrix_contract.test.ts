/**
 * Account workspace route matrix (ported from the October branch, rewritten
 * for main's route table).
 *
 * Source contracts rather than a full App render: they keep the canonical
 * owner and guard visible even when lazy page modules are unavailable to a
 * unit test. CanonicalRedirect's query/hash behaviour is covered by
 * canonical_redirect.test.tsx; this matrix pins which routes may redirect,
 * that every redirect keeps the query and hash, and that the alias table
 * RouteMetadata advertises is the one App.tsx routes.
 *
 * Differences from the October file, each a later decision on main:
 *   - /account redirects to /profile (grouped navigation replaced the
 *     account hub, directive 9); October rendered a Hub there.
 *   - /trading redirects to /trade; October rendered <Trade /> at both.
 *   - the mobile page lives at /mobile-app; there is no /mobile route.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { CANONICAL_ALIASES } from '../components/RouteMetadata';

const SRC = join(__dirname, '..');
const APP = readFileSync(join(SRC, 'App.tsx'), 'utf8');

function routeBody(path: string): string {
  const start = APP.indexOf(`<Route path="${path}"`);
  if (start < 0) return '';
  const end = APP.indexOf('/>', APP.indexOf('element=', start));
  return APP.slice(start, end < 0 ? APP.length : end + 2);
}

describe('account route matrix', () => {
  it('/account is a compatibility URL for the profile page', () => {
    expect(routeBody('/account')).toContain('<CanonicalRedirect to="/profile"');
  });

  it('keeps account/security pages directly reachable with their own guard policy', () => {
    for (const path of ['/profile', '/settings', '/2fa-setup', '/notifications', '/mobile-app']) {
      const route = routeBody(path);
      expect(route, `${path} should be registered`).not.toBe('');
      expect(route, `${path} must fail closed for anonymous direct URLs`).toMatch(/AuthGuard|gated\(/);
      expect(route, `${path} must not replace itself with an alias`).not.toMatch(/CanonicalRedirect|<Navigate/);
    }
  });

  it('every compatibility URL keeps its query and hash on the way to its owner', () => {
    const aliases: Array<[string, string]> = [
      ['/home', '/dashboard'],
      ['/account', '/profile'],
      ['/status', '/system-status'],
      ['/ai-charts', '/ai-chart'],
      ['/trading', '/trade'],
      ['/risk-calc', '/risk-calculator'],
      ['/feed', '/signals'],
      ['/social', '/signals'],
      ['/social-feed', '/signals'],
      ['/audit-log', '/audit'],
      ['/system-reliability', '/reliability'],
    ];
    for (const [alias, canonical] of aliases) {
      expect(routeBody(alias), `${alias} should redirect through CanonicalRedirect`).toContain(`CanonicalRedirect to="${canonical}"`);
      expect(CANONICAL_ALIASES[alias], `${alias} canonical owner`).toBe(canonical);
    }
    // No static alias route may use a bare <Navigate>, which drops ?query and #hash.
    expect(APP).not.toMatch(/<Route path="[^"]+"\s+element=\{<Navigate /);
  });

  it('does not turn owned operational pages into redirects', () => {
    for (const [path, owner] of [['/trade', '<Trade />'], ['/backtest', '<Backtest />'], ['/profile', '<Profile />']] as const) {
      const route = routeBody(path);
      expect(route, `${path} should remain directly operable`).toContain(owner);
      expect(route, `${path} must not redirect to hide a missing owner`).not.toContain('CanonicalRedirect');
    }
  });
});
