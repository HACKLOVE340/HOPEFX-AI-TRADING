// @vitest-environment node
/** Run the unmodified upstream corpus against the actually installed private patch. */
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { runInThisContext } from 'node:vm';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { describe, expect, it } from 'vitest';

const require = createRequire(import.meta.url);
const installed = require.resolve('braces');
const root = dirname(installed);
const provenance: { test_sha256: Record<string, string> } = JSON.parse(readFileSync(join(root, 'UPSTREAM.json'), 'utf8'));

// The reviewed upstream files import Mocha only for its global test functions.
// Supply Vitest's equivalents, rather than adding an obsolete Mocha dependency.
// These fixed fixtures execute Bash echo comparisons; no arbitrary import, test
// source, shell entry point or lifecycle script is admitted by this adapter.
const imports = (name: string): unknown => {
  if (name === 'mocha') return {};
  if (name === 'assert') return require('node:assert');
  if (name === 'bash-path') return () => 'bash';
  if (name === 'child_process') return { spawnSync };
  if (name === '..') return require(installed);
  if (['../lib/compile', '../lib/expand', '../lib/parse'].includes(name)) return require(join(root, name.slice(3)));
  throw new Error(`unreviewed upstream fixture import: ${name}`);
};

describe('braces 3.0.3 upstream compatibility', () => {
  it('has Bash available for the native expansion comparisons', () => {
    expect(spawnSync('bash', ['--version'], { encoding: 'utf8', timeout: 5000 }).status).toBe(0);
  });
  for (const [name, hash] of Object.entries(provenance.test_sha256)) {
    describe(name, () => {
      const source = readFileSync(join(root, 'upstream-test', name), 'utf8');
      if (createHash('sha256').update(source).digest('hex') !== hash) throw new Error(`upstream fixture changed: ${name}`);
      const run = runInThisContext(`(function(require, describe, it) {\n${source}\n})`, { filename: `upstream-braces/${name}` }) as
        (load: typeof imports, suite: typeof describe, test: typeof it) => void;
      run(imports, describe, it);
    });
  }
});
