'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const { mkdtemp, mkdir, writeFile, rm } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const path = require('node:path');
const workbox = require('workbox-build');
const workboxRequire = createRequire(require.resolve('workbox-build'));

test('Workbox discovers matching assets through the overridden glob', async () => {
  assert.equal(workboxRequire('glob/package.json').version, '14.0.6');
  const root = await mkdtemp(path.join(tmpdir(), 'hopefx-workbox-'));
  try {
    await mkdir(path.join(root, 'nested'));
    await writeFile(path.join(root, 'index.html'), 'home');
    await writeFile(path.join(root, 'nested', 'app.js'), 'app');
    await writeFile(path.join(root, 'nested', 'ignored.js'), 'ignore');
    await writeFile(path.join(root, 'notes.txt'), 'notes');
    const result = await workbox.getManifest({
      globDirectory: root,
      globPatterns: ['**/*.{html,js}'],
      globIgnores: ['**/ignored.js'],
    });
    assert.deepEqual(result.manifestEntries.map(entry => entry.url).sort(), ['index.html', 'nested/app.js']);
    assert.deepEqual(result.warnings, []);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
