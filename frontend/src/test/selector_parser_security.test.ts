/** F-144 / GHSA-rj75-hqrm-r3gf: keep the patched parser and its real CSS API. */
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { describe, expect, it } from 'vitest';

const require = createRequire(import.meta.url);

describe('the build selector parser', () => {
  it('installs the patched release rather than the vulnerable 6.x transitive dependency', () => {
    expect(require('postcss-selector-parser/package.json').version).toBe('7.1.6');
  });

  it('round-trips the selectors used by our legacy utility compiler', () => {
    const parser = require('postcss-selector-parser');
    for (const selector of [
      String.raw`.sm\:grid-cols-2:hover > .group\/row[data-state="open"]`,
      String.raw`.bg-\[var\(--raised\)\]\/40, :is(.dark .text-slate-300)`,
      String.raw`[data-theme="light"] :not(.a, .b)::before`,
    ]) {
      expect(parser().processSync(selector, { lossless: true })).toBe(selector);
    }
  });

  it('parses an adversarial flat selector without quadratic exhaustion', () => {
    // Isolate the advisory's actual shape in a killable child. Nesting limits do
    // not help a depth-zero selector. This is a liveness regression, not a
    // production latency SLA; the old parser times out rather than hanging Vitest.
    const child = spawnSync(process.execPath, ['-e', `
      const parser = require(process.argv[1]);
      const count = 100000;
      const ast = parser().astSync('.a'.repeat(count));
      let actual = 0;
      ast.walkClasses(() => actual++);
      process.stdout.write(JSON.stringify({ actual }));
    `, require.resolve('postcss-selector-parser')], {
      encoding: 'utf8', timeout: 8000, maxBuffer: 1024 * 1024,
    });
    expect(child.error, `parser child failed or exceeded its budget: ${String(child.error)}`).toBeUndefined();
    expect(child.status, child.stderr).toBe(0);
    expect(JSON.parse(child.stdout)).toEqual({ actual: 100000 });
  }, 12000);
});
