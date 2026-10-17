/**
 * gen_page_reads.mjs — the endpoints each route reads, taken from the code that reads them.
 *
 * Every page that shows a figure called an endpoint to get it. `useLiveBoard` can draw that
 * exchange, but only if it is told the path — and asking eighty page authors to write their paths
 * a second time is exactly where the last sweep stalled. So the list is derived here instead:
 * `useApi.ts` already maps each `xxxApi.method()` to the path it calls, and each page already says
 * which methods it uses. This reads both and emits one table.
 *
 * Rules that keep the output honest:
 *
 *  · **GET only.** A POST is an action, not a read; its reply can carry a token.
 *  · **No `/auth/`.** A session probe is not a page's subject and its reply names a person.
 *  · **No query strings.** The ledger keys by path, so `?limit=20` would never match.
 *  · **Interpolations become `{param}`.** `/teams/${id}` is a shape, and the board matches it by
 *    prefix at runtime; the record then names the real path that answered.
 *  · **No shell.** A path named by many routes is the header's poll or the sidebar's symbol list,
 *    not the page's subject; those are dropped so six rows of chrome cannot crowd out the feed a
 *    page exists to show.
 *
 * `--check` exits non-zero when the committed table is stale, so CI can prove it was regenerated.
 */
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, '..', 'src');
const outFile = join(src, 'generated', 'pageReads.ts');
const read = (p) => readFileSync(p, 'utf8');

// ── 1. Every api group and the path each method calls ────────────────────────
const apiFile = read(join(src, 'hooks', 'useApi.ts'));
/** group → method → { verb, path } */
const groups = new Map();
for (const block of apiFile.matchAll(/export const (\w+)Api = \{([\s\S]*?)\n\};/g)) {
  const [, name, body] = block;
  const methods = new Map();
  for (const m of body.matchAll(/(\w+)\s*:\s*(?:async\s*)?\([^)]*\)\s*=>\s*api\.(get|post|put|patch|delete)(?:<[^()]{0,240}>)?\(\s*[`'"]([^`'"]+)/g)) {
    methods.set(m[1], { verb: m[2], path: m[3] });
  }
  // A method with a body (`trades: (params) => { … return api.get(…) }`) still names one path; the
  // first `api.get` inside it is the read. Without this, `/portfolio` and `/trade` looked like
  // pages that read nothing, because their only read is written that way.
  for (const m of body.matchAll(/(\w+)\s*:\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*\{[\s\S]{0,400}?api\.(get)(?:<[^()]{0,240}>)?\(\s*[`'"]([^`'"]+)/g)) {
    if (!methods.has(m[1])) methods.set(m[1], { verb: m[2], path: m[3] });
  }
  for (const m of body.matchAll(/async\s+(\w+)\s*\([^)]*\)\s*\{[\s\S]{0,400}?api\.(get)(?:<[^()]{0,240}>)?\(\s*[`'"]([^`'"]+)/g)) {
    if (!methods.has(m[1])) methods.set(m[1], { verb: m[2], path: m[3] });
  }
  groups.set(name, methods);
}

// ── 2. Every route and the module that renders it ────────────────────────────
const app = read(join(src, 'App.tsx'));
const lazy = new Map();
for (const m of app.matchAll(/const\s+(\w+)\s*=\s*React\.lazy\(\(\)\s*=>\s*import\('([^']+)'\)\)/g)) lazy.set(m[1], m[2]);

const routes = [];
for (const m of app.matchAll(/<Route\s+path="([^"]+)"\s+element=\{([\s\S]*?)\}\s*\/>/g)) {
  const [, path, element] = m;
  const comps = [...element.matchAll(/<(\w+)/g)].map((c) => c[1]).filter((c) => lazy.has(c));
  const comp = comps.at(-1);
  if (comp) routes.push({ path, module: lazy.get(comp) });
}

/**
 * The page module itself, plus its siblings *inside the same page folder*.
 *
 * A route that renders a barrel (`pages/intelligence/workspaceRoutes.tsx`) keeps its readers one
 * level down; a page that imports the header or the ticker does not, because those live outside
 * `pages/` and their reads are the shell's.
 */
function moduleFiles(spec) {
  const base = join(src, spec);
  const entry = [`${base}.tsx`, `${base}.ts`, join(base, 'index.tsx'), join(base, 'index.ts')]
    .find((p) => existsSync(p)) ?? (existsSync(base) ? base : null);
  if (!entry) return [];
  const files = [entry];
  const folder = dirname(relative(src, entry));           // e.g. `pages` or `pages/intelligence`
  for (const m of read(entry).matchAll(/from\s+'(\.\.?\/[^']+)'/g)) {
    const dep = join(dirname(entry), m[1]);
    const depFile = [`${dep}.tsx`, `${dep}.ts`, join(dep, 'index.tsx'), join(dep, 'index.ts')].find((p) => existsSync(p));
    if (!depFile || files.includes(depFile)) continue;
    const rel = relative(src, depFile);
    if (rel.startsWith('pages/') && dirname(rel).startsWith(folder)) files.push(depFile);
  }
  return files;
}

// ── 3. The GET paths each page names ─────────────────────────────────────────
const clean = (raw) => {
  const path = raw.split('?')[0].replace(/\$\{[^}]*\}/g, '{param}').replace(/\/+$/, '');
  if (!path || path.includes('${')) return null;
  return path.startsWith('/') ? path : `/${path}`;
};

const perRoute = new Map();
for (const route of routes) {
  const found = [];
  for (const file of moduleFiles(route.module)) {
    const text = read(file);
    for (const m of text.matchAll(/\b(\w+)Api\.(\w+)\s*\(/g)) {
      const method = groups.get(m[1])?.get(m[2]);
      if (method?.verb === 'get') found.push(method.path);
    }
    for (const m of text.matchAll(/\bapi\.get(?:<[^()]{0,240}>)?\(\s*[`'"]([^`'"]+)/g)) found.push(m[1]);
  }
  const paths = [];
  for (const raw of found) {
    const path = clean(raw);
    if (!path || /\/auth(\/|$)/.test(path)) continue;
    const withApi = path.startsWith('/api/') ? path : `/api${path}`;
    if (!paths.includes(withApi)) paths.push(withApi);
  }
  perRoute.set(route.path, paths);
}

/** A path named by more than this share of routes is the shell, wherever it sits in the module. */
const frequency = new Map();
for (const paths of perRoute.values()) for (const p of paths) frequency.set(p, (frequency.get(p) ?? 0) + 1);
const SHELL_SHARE = 0.4;
const shell = new Set(
  [...frequency].filter(([, n]) => n / Math.max(routes.length, 1) > SHELL_SHARE).map(([p]) => p),
);

const table = {};
for (const [route, paths] of perRoute) {
  const ranked = paths
    .filter((p) => !shell.has(p))
    .sort((a, b) => (frequency.get(a) ?? 0) - (frequency.get(b) ?? 0));
  if (ranked.length) table[route] = ranked.slice(0, 6);
}

const sorted = Object.fromEntries(Object.keys(table).sort().map((k) => [k, table[k]]));
const banner = `/**
 * pageReads.ts — GENERATED by scripts/gen_page_reads.mjs. Do not edit.
 *
 * Route → the GET paths that route's own module calls, resolved through useApi.ts. \`PageReads\`
 * turns each path into a board source, so the exchange behind a figure is openable on pages that
 * never declared one. Regenerate with \`npm run gen:reads\`; \`--check\` proves the file is current.
 */
`;
const body = `export const PAGE_READS: Readonly<Record<string, readonly string[]>> = ${JSON.stringify(sorted, null, 2)} as const;\n`;

if (process.argv.includes('--check')) {
  const current = existsSync(outFile) ? read(outFile) : '';
  if (current !== banner + body) {
    console.error('pageReads.ts is stale — run `npm run gen:reads`');
    process.exit(1);
  }
  console.log(`pageReads.ts is current — ${Object.keys(sorted).length} routes`);
  process.exit(0);
}

mkdirSync(dirname(outFile), { recursive: true });
writeFileSync(outFile, banner + body);
const empty = routes.filter((r) => !sorted[r.path]).length;
console.log(`wrote ${relative(process.cwd(), outFile)} — ${Object.keys(sorted).length} routes with reads, ${empty} without`);
