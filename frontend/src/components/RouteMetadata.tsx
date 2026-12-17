import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';

/** Compatibility paths advertise one canonical owner. Must equal the
 *  <CanonicalRedirect> routes in App.tsx (route_metadata.test.tsx checks). */
export const CANONICAL_ALIASES: Record<string, string> = {
  '/home': '/dashboard',
  '/ai': '/ai-core',
  '/analytics': '/performance',
  '/community': '/leaderboard',
  '/account': '/profile',
  '/operations': '/admin',
  '/status': '/system-status',
  '/ai-charts': '/ai-chart',
  '/trading': '/trade',
  '/risk-calc': '/risk-calculator',
  '/feed': '/signals',
  '/social': '/signals',
  '/social-feed': '/signals',
  '/audit-log': '/audit',
  '/superadmin': '/master-control',
  '/system-reliability': '/reliability',
};

const PUBLIC_INDEXABLE = new Set([
  '/', '/landing', '/pricing', '/terms', '/risk-disclosure', '/privacy',
  '/leaderboard', '/marketplace', '/docs', '/system-status',
]);

function ensureMeta(attribute: 'name' | 'property', key: string): HTMLMetaElement {
  const selector = `meta[${attribute}="${key}"]`;
  const current = document.head.querySelector<HTMLMetaElement>(selector);
  if (current) return current;
  const meta = document.createElement('meta');
  meta.setAttribute(attribute, key);
  document.head.appendChild(meta);
  return meta;
}

export function canonicalPathFor(pathname: string): string {
  const canonical = CANONICAL_ALIASES[pathname] ?? pathname;
  return canonical || '/';
}

function titleFor(pathname: string): string {
  if (pathname === '/') return 'HOPEFX — AI-Powered Gold & Forex Trading Platform';
  const parts = pathname.split('/').filter(Boolean);
  const leaf = parts[parts.length - 1] ?? 'platform';
  const label = leaf.replace(/[-_]/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
  return `${label} — HOPEFX`;
}

/** Keeps SPA deep links truthful for search engines, previews, and browser history. */
export default function RouteMetadata(): null {
  const { pathname } = useLocation();

  useEffect(() => {
    const canonicalPath = canonicalPathFor(pathname);
    const origin = window.location.origin || 'https://hopefx.io';
    const canonicalUrl = `${origin}${canonicalPath === '/' ? '/' : canonicalPath}`;
    let link = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
    if (!link) {
      link = document.createElement('link');
      link.rel = 'canonical';
      document.head.appendChild(link);
    }
    link.href = canonicalUrl;

    const ogUrl = ensureMeta('property', 'og:url');
    ogUrl.content = canonicalUrl;
    document.title = titleFor(canonicalPath);

    const robots = ensureMeta('name', 'robots');
    robots.content = PUBLIC_INDEXABLE.has(canonicalPath) ? 'index, follow' : 'noindex, nofollow';
  }, [pathname]);

  return null;
}
