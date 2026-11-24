/**
 * Page audit 2026-11-24: /dashboard/reliability loaded nothing and its Run
 * probe / Self-test buttons posted to the wrong place, because it called the
 * shared axios client (whose baseURL is already /api) with paths that started
 * with /api again: GET /api/api/superadmin/reliability/status -> 404.
 *
 * The class, not the instance: no call on the shared client may start its
 * path with /api/.
 */
import { describe, it, expect } from 'vitest';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === 'test' || name === 'node_modules' ? [] : sources(p);
    return /\.(ts|tsx)$/.test(name) ? [p] : [];
  });
}

const DOUBLED = /\bapi\.(get|post|put|patch|delete)\(\s*['`]\/api\//;

describe('the shared API client is never given a second /api prefix', () => {
  it('no source file calls api.<verb>("/api/...")', () => {
    const offenders = sources(SRC)
      .filter((f) => DOUBLED.test(readFileSync(f, 'utf8')))
      .map((f) => relative(SRC, f));
    expect(offenders).toEqual([]);
  });
});
