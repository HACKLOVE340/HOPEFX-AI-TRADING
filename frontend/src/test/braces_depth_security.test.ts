/** GHSA-vfj7-8cjw-p6xm: structural depth is bounded before recursive walkers run. */
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { realpathSync, readFileSync } from 'node:fs';
import { dirname, join, sep } from 'node:path';
import { createHash } from 'node:crypto';
import { describe, expect, it } from 'vitest';

const require = createRequire(import.meta.url);
const modulePath = () => require.resolve('braces');

function hostile(method: string, inputKind = 'braces', options = '{}') {
  const child = spawnSync(process.execPath, ['-e', `
    const braces = require(process.argv[1]);
    const method = process.argv[2], kind = process.argv[3];
    let input;
    if (kind === 'ast' || kind === 'cycle') {
      input = { type: 'root', nodes: [] };
      let node = input;
      for (let i = 0; i < 7000; i++) { const next = { type: 'root', nodes: [] }; node.nodes.push(next); node = next; }
      node.nodes.push(kind === 'cycle' ? input : { type: 'text', value: 'x' });
    } else if (kind === 'parens') input = '('.repeat(4800) + 'x' + ')'.repeat(4800);
    else input = '{'.repeat(4800) + 'a,b' + '}'.repeat(4800);
    try {
      (method === 'main' ? braces : braces[method])(input, ${options});
      process.stdout.write(JSON.stringify({ code: null, input_length: typeof input === 'string' ? input.length : null }));
    } catch (error) {
      process.stdout.write(JSON.stringify({ code: error.code ?? null, name: error.name, message: error.message, input_length: typeof input === 'string' ? input.length : null }));
    }
  `, modulePath(), method, inputKind], { encoding: 'utf8', timeout: 4000, maxBuffer: 1024 * 1024 });
  expect(child.error, String(child.error)).toBeUndefined();
  expect(child.status, child.stderr).toBe(0);
  const result = JSON.parse(child.stdout);
  if (inputKind === 'braces' || inputKind === 'parens') expect(result.input_length).toBeLessThan(10000);
  return result as { code: string | null; name?: string; message?: string };
}

describe('the private braces depth patch', () => {
  it.each(['main', 'parse', 'compile', 'expand', 'stringify'])('%s refuses deep structural brace input, not by exhausting the JS stack', (method) => {
    const error = hostile(method);
    expect(error.code).toBe('ERR_BRACES_DEPTH');
    expect(error.name).toBe('SyntaxError');
    expect(error.message).toMatch(/depth/i);
  });

  it('also bounds parentheses, which use the same parser stack', () => {
    expect(hostile('parse', 'parens').code).toBe('ERR_BRACES_DEPTH');
  });

  it.each(['compile', 'expand', 'stringify'])('%s validates caller-supplied ASTs too', (method) => {
    expect(hostile(method, 'ast').code).toBe('ERR_BRACES_DEPTH');
  });

  it('does not loop forever on a cyclic caller-supplied AST', () => {
    expect(hostile('stringify', 'cycle').code).toBe('ERR_BRACES_DEPTH');
  });

  it('cannot be disabled by caller options', () => {
    expect(hostile('compile', 'braces', '{ maxDepth: Infinity, maxNestingDepth: Infinity }').code).toBe('ERR_BRACES_DEPTH');
  });

  it('preserves normal ranges, padding and source-file glob expansion', () => {
    const braces = require('braces');
    expect(braces.expand('src/**/*.{ts,tsx}')).toEqual(['src/**/*.ts', 'src/**/*.tsx']);
    expect(braces.expand('file-{001..003}.{ts,tsx}')).toEqual([
      'file-001.ts', 'file-001.tsx', 'file-002.ts', 'file-002.tsx', 'file-003.ts', 'file-003.tsx',
    ]);
  });

  it('does not count quoted or escaped braces as structural nesting', () => {
    const braces = require('braces');
    const literal = '{'.repeat(4000);
    expect(braces.compile(`'${literal}'`)).toBe(literal);
    expect(braces.compile(String.raw`\{`.repeat(4000))).toBe(literal);
  });

  it('accepts the documented boundary and refuses the next structural level', () => {
    const braces = require('braces');
    expect(() => braces.compile('{'.repeat(63) + 'a,b' + '}'.repeat(63))).not.toThrow();
    expect(() => braces.compile('{'.repeat(64) + 'a,b' + '}'.repeat(64))).toThrow(/depth/);
  });

  it('attests the exact private patch and leaves unrelated upstream runtime files unchanged', () => {
    const root = dirname(modulePath());
    const provenance: { original_sha256: Record<string, string>; patched_sha256: Record<string, string> } =
      JSON.parse(readFileSync(join(root, 'UPSTREAM.json'), 'utf8'));
    expect(require('braces/package.json').version).toBe('3.0.3-hopefx.1');
    for (const [file, hash] of Object.entries(provenance.original_sha256)) {
      if (file in provenance.patched_sha256) continue;
      expect(createHash('sha256').update(readFileSync(join(root, file))).digest('hex'), file).toBe(hash);
    }
    for (const [file, hash] of Object.entries(provenance.patched_sha256)) {
      expect(createHash('sha256').update(readFileSync(join(root, file))).digest('hex'), file).toBe(hash);
    }
  });

  it('uses the same patched source through each actual toolchain consumer', () => {
    const patched = realpathSync(modulePath());
    expect(patched).toContain(`${sep}vendor${sep}braces${sep}`);
    for (const parent of ['micromatch', 'chokidar', 'fast-glob']) {
      const caller = createRequire(require.resolve(parent));
      expect(realpathSync(caller.resolve('braces')), `${parent} resolved another copy`).toBe(patched);
    }
  });
});
