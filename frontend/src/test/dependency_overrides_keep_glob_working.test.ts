/** Security overrides must preserve both minimatch APIs and PWA file discovery. */
import { createRequire } from 'node:module';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const require = createRequire(import.meta.url);

describe('frontend dependency compatibility', () => {
  it('discovers source files through modern glob and brace expansion', () => {
    const workboxRequire = createRequire(require.resolve('workbox-build'));
    const { globSync } = workboxRequire('glob');
    const files = globSync('src/components/ai/*.{ts,tsx}');
    expect(files).toContain('src/components/ai/GenerationWorkbench.tsx');
    expect(files).toContain('src/components/ai/AIChat.tsx');
  });

  it('uses the patched PWA glob chain and respects absolute ignores in brace paths', () => {
    const workboxRequire = createRequire(require.resolve('workbox-build'));
    expect(workboxRequire('glob/package.json').version).toBe('14.0.6');
    expect(workboxRequire('minimatch/package.json').version).toBe('11.0.18');
    const { globSync } = workboxRequire('glob');
    const root = mkdtempSync(join(tmpdir(), 'hopefx-{glob}-'));
    try {
      writeFileSync(join(root, 'keep.js'), 'keep');
      writeFileSync(join(root, 'private.js'), 'private');
      expect(globSync('**/*.js', { cwd: root, ignore: [join(root, 'private.js')] })).toEqual(['keep.js']);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it('keeps the older minimatch callable used by accessibility lint', () => {
    const lintRequire = createRequire(require.resolve('eslint-plugin-jsx-a11y'));
    const minimatch = lintRequire('minimatch');
    expect(minimatch('answer.tsx', '*.{ts,tsx}')).toBe(true);
  });

  it('installs matching patched Vitest packages', () => {
    const versions = ['vitest', '@vitest/coverage-v8', '@vitest/ui', '@vitest/mocker']
      .map(name => require(`${name}/package.json`).version as string);
    expect(new Set(versions).size).toBe(1);
    const [major, minor, patch] = versions[0]!.split('.').map(Number);
    expect(major).toBe(4);
    expect(minor! > 1 || (minor === 1 && patch! >= 11)).toBe(true);
  });
});
