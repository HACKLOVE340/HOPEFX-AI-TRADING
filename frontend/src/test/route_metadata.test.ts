import { describe, expect, it } from 'vitest';
import { CANONICAL_ALIASES, canonicalPathFor } from '../components/RouteMetadata';

describe('route metadata ownership', () => {
  it('maps compatibility aliases to their canonical owners', () => {
    expect(canonicalPathFor('/status')).toBe('/system-status');
    expect(canonicalPathFor('/trading')).toBe('/trading');
    expect(CANONICAL_ALIASES['/system-reliability']).toBe('/reliability');
  });

  it('keeps query-independent deep paths stable', () => {
    expect(canonicalPathFor('/trade')).toBe('/trade');
    expect(canonicalPathFor('/intelligence/ask')).toBe('/intelligence/ask');
    expect(canonicalPathFor('/')).toBe('/');
  });
});
