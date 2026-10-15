/**
 * Internal navigation goes through the router, not through a full page load.
 *
 * A raw `<a href="/orders/123">` inside the SPA works — and that is exactly
 * why it survived: it is not a dead click, it is a HARD one. Every click
 * reloads the bundle, re-bootstraps the session, drops the store and flashes
 * the shell, where <Link> moves in one paint. The live operate pass on Orders
 * / Master Control (owner directive 2026-10-15, "clicks not working") found
 * 16 of these across 7 pages; all were converted.
 *
 * This gate pins the literal forms. Exempt — and legitimately so:
 *   - href="/api/..." (real files/endpoints, often target="_blank")
 *   - href="#..." (in-page smooth-scroll anchors)
 *   - mailto:/external URLs (they leave the app anyway)
 *   - dynamic href={variable} (a variable can hold any of the above; the
 *     LandingPage footer maps branch on the value and use Link for routes)
 */
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const SRC = join(__dirname, '..');

function* walk(dir: string): Generator<string> {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry === 'test' || entry === 'node_modules') continue;
      yield* walk(full);
    } else if (entry.endsWith('.tsx')) {
      yield full;
    }
  }
}

describe('internal links navigate client-side', () => {
  it('no raw <a href="/route"> anchors in pages or components', () => {
    const offenders: string[] = [];
    for (const file of walk(SRC)) {
      const rel = file.slice(SRC.length + 1);
      if (!rel.startsWith('pages/') && !rel.startsWith('components/')) continue;
      const src = readFileSync(file, 'utf8');
      // literal hrefs: href="/x" or href={`/x`} — /api/ and # are exempt
      const re = /<a[\s>][\s\S]{0,300}?href=(?:"(\/[^"]*)"|\{`(\/[^`]*)`\})/g;
      let m: RegExpExecArray | null;
      while ((m = re.exec(src)) !== null) {
        const target = m[1] ?? m[2] ?? '';
        if (target.startsWith('/api/')) continue;
        offenders.push(`${rel}: <a href="${target}"> — use <Link to>`);
      }
    }
    expect(offenders, `hard-navigation anchors found:\n${offenders.join('\n')}`).toEqual([]);
  });
});
