/**
 * Every deep link advertises its own canonical URL, not the landing page's.
 *
 * index.html carries one static <link rel="canonical" href="https://hopefx.io/">
 * and robots "index, follow". In a single-page app nothing replaced them, so
 * every route — /trade, /profile, /admin — told search engines and link
 * previews that it was the landing page, and asked to be indexed.
 * RouteMetadata (ported from the October branch) rewrites the canonical link,
 * og:url, the title and robots on every navigation; an alias advertises its
 * owner. The alias table must be exactly the alias routes App.tsx registers.
 */
import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import RouteMetadata, { CANONICAL_ALIASES, canonicalPathFor } from '../components/RouteMetadata';

const APP = readFileSync(join(__dirname, '..', 'App.tsx'), 'utf8');

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <RouteMetadata />
    </MemoryRouter>,
  );
}

const canonicalHref = () => document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href ?? '';
const robots = () => document.head.querySelector<HTMLMetaElement>('meta[name="robots"]')?.content ?? '';

describe('route metadata ownership', () => {
  it('maps compatibility aliases to their canonical owners', () => {
    expect(canonicalPathFor('/status')).toBe('/system-status');
    expect(canonicalPathFor('/trading')).toBe('/trade');
    expect(CANONICAL_ALIASES['/system-reliability']).toBe('/reliability');
  });

  it('keeps owned paths stable', () => {
    expect(canonicalPathFor('/trade')).toBe('/trade');
    expect(canonicalPathFor('/intelligence/ask')).toBe('/intelligence/ask');
    expect(canonicalPathFor('/')).toBe('/');
  });

  it('has exactly the alias routes App.tsx registers', () => {
    const routed = Object.fromEntries(
      [...APP.matchAll(/<Route path="(\/[^"]*)"\s+element=\{<CanonicalRedirect to="([^"]+)" \/>\} \/>/g)].map((m) => [m[1], m[2]]),
    );
    expect(Object.keys(routed).length).toBeGreaterThan(0);
    expect(CANONICAL_ALIASES).toEqual(routed);
  });

  it('is mounted inside the router', () => {
    expect(APP).toMatch(/<BrowserRouter>\s*<RouteMetadata \/>/);
  });
});

describe('the head follows the route', () => {
  it('an alias advertises its owner, and a private page asks not to be indexed', async () => {
    renderAt('/status?window=24h');
    await waitFor(() => expect(canonicalHref()).toMatch(/\/system-status$/));
    expect(robots()).toBe('index, follow');

    renderAt('/profile');
    await waitFor(() => expect(canonicalHref()).toMatch(/\/profile$/));
    expect(robots()).toBe('noindex, nofollow');
    expect(document.title).toBe('Profile — HOPEFX');
  });
});
