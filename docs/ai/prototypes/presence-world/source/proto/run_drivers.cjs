'use strict';
// Runs every test driver of the presence world prototype and prints one summary table (added 2026-11-27).
//
// PRIVATE REVIEW ONLY: the built page that these drivers open embeds Mixamo-derived models and the owner's picture.
// The drivers need a BUILT page (`proto.local.html`), which this repository cannot hold (see ../../built/README.md): build it in a
// scratch copy first, then point this runner at that directory.
//
// Usage (headless Chromium with a software renderer; Playwright must be resolvable, e.g. NODE_PATH set):
//   node run_drivers.cjs --build /path/to/scratch/proto            # run all drivers, sequentially
//   node run_drivers.cjs --build DIR --only tm29b,tm28              # a subset (ids; a file name without .cjs matches all its variants)
//   node run_drivers.cjs --build DIR --all-variants                 # also the slower extra variants (reduced motion, other modes)
//   node run_drivers.cjs --build DIR --jobs 2 --timeout 600 --json results.json
//   node run_drivers.cjs --list                                     # the manifest only, runs nothing
//
// Per driver the table shows: kind (assert = it must make checks and they must pass; exploratory = it records observations and
// asserts nothing, see DRIVERS.md), exit code, PASS/FAIL check counts, seconds and a status.
//   PASS        assert driver, exit 0, at least one check, no FAIL
//   FAIL        assert driver exited non-zero, had a FAIL line, or ran zero checks
//   TIMEOUT     killed after --timeout seconds (counts as FAIL for assert drivers)
//   SKIP        a file the driver needs (see manifest `needs`) is not in the build directory
//   RAN         exploratory driver exited 0 (this proves it ran, NOT that anything is correct)
//   CRASHED     exploratory driver exited non-zero or timed out
// The runner exits 1 if any assert driver is not PASS or any exploratory driver CRASHED; SKIP is reported and also exits 1 unless
// --allow-skip is given, because a driver that could not run has proved nothing.

const fs = require('fs');
const path = require('path');
const http = require('http');
const { spawn } = require('child_process');

const SRC = __dirname;
const argv = process.argv.slice(2);
const opt = (name, def) => { const i = argv.indexOf('--' + name); return i >= 0 ? (argv[i + 1] === undefined || argv[i + 1].startsWith('--') ? true : argv[i + 1]) : def; };
const manifest = JSON.parse(fs.readFileSync(path.join(SRC, 'drivers.manifest.json'), 'utf8'));

if (opt('list', false)) {
  for (const d of manifest.drivers) console.log(`${label(d).padEnd(24)} ${d.kind.padEnd(11)} ${d.extra ? 'extra ' : '      '}${d.purpose}`);
  process.exit(0);
}

const BUILD = opt('build', null);
if (!BUILD || BUILD === true) { console.error('usage: node run_drivers.cjs --build <dir containing proto.local.html> [--only a,b] [--jobs N] [--timeout S] [--json FILE] [--allow-skip]'); process.exit(2); }
const BUILD_DIR = path.resolve(BUILD);
if (!fs.existsSync(path.join(BUILD_DIR, 'proto.local.html'))) { console.error('proto.local.html not found in ' + BUILD_DIR + ' (build the page first: see built/README.md)'); process.exit(2); }
const PORT = Number(opt('port', 8765));
const JOBS = Math.max(1, Number(opt('jobs', 1)));
const TIMEOUT_S = Number(opt('timeout', 900));
const only = opt('only', null) && opt('only', null) !== true ? String(opt('only', '')).split(',').map((s) => s.replace(/\.cjs$/, '')) : null;
const allowSkip = !!opt('allow-skip', false);
const allVariants = !!opt('all-variants', false);
const label = (d) => d.id || d.file;

let NODE_PATH = process.env.NODE_PATH || '';
try { const pw = path.dirname(path.dirname(require.resolve('playwright'))); if (!NODE_PATH.split(path.delimiter).includes(pw)) NODE_PATH = pw + (NODE_PATH ? path.delimiter + NODE_PATH : ''); } catch (e) { console.error('playwright is not resolvable from the runner: set NODE_PATH'); process.exit(2); }

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.b64': 'text/plain', '.png': 'image/png', '.webp': 'image/webp', '.glb': 'model/gltf-binary' };
function serve() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const u = decodeURIComponent(req.url.split('?')[0]); const f = path.join(BUILD_DIR, path.normalize(u).replace(/^(\.\.[/\\])+/, ''));
      if (!f.startsWith(BUILD_DIR) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end('not found'); return; }
      res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
    });
    srv.on('error', (e) => { if (e.code === 'EADDRINUSE') { console.error(`port ${PORT} already in use: assuming it already serves ${BUILD_DIR}`); resolve(null); } else { console.error(e); process.exit(2); } });
    srv.listen(PORT, '127.0.0.1', () => resolve(srv));
  });
}

function runOne(d) {
  return new Promise((resolve) => {
    const missing = (d.needs || []).filter((n) => !fs.existsSync(path.join(BUILD_DIR, n)));
    if (missing.length) { resolve({ file: label(d), kind: d.kind, status: 'SKIP', exit: null, pass: 0, fail: 0, seconds: 0, note: 'missing in build dir: ' + missing.join(', ') }); return; }
    const t0 = Date.now(); let out = ''; let timedOut = false;
    const child = spawn(process.execPath, ['-r', path.join(SRC, 'pw_defaults.cjs'), path.join(SRC, d.file), ...(d.args || [])], { cwd: BUILD_DIR, env: { ...process.env, NODE_PATH, ...Object.fromEntries(Object.entries(d.env || {}).map(([k, v]) => [k, String(v).replace('{BUILD}', BUILD_DIR)])) }, stdio: ['ignore', 'pipe', 'pipe'] });
    child.stdout.on('data', (b) => { out += b; }); child.stderr.on('data', (b) => { out += b; });
    const timer = setTimeout(() => { timedOut = true; child.kill('SIGKILL'); }, TIMEOUT_S * 1000);
    child.on('close', (code) => {
      clearTimeout(timer);
      const pass = (out.match(/^PASS /gm) || []).length; const fail = (out.match(/^FAIL /gm) || []).length; const zero = /zero checks ran/.test(out);
      let status;
      if (d.kind === 'assert') status = timedOut ? 'TIMEOUT' : (code === 0 && pass > 0 && fail === 0 && !zero ? 'PASS' : 'FAIL');
      else status = (!timedOut && code === 0) ? 'RAN' : 'CRASHED';
      const tail = out.trim().split('\n').slice(-3).join(' | ').slice(0, 240);
      resolve({ file: label(d), kind: d.kind, status, exit: timedOut ? 'timeout' : code, pass, fail, seconds: Math.round((Date.now() - t0) / 1000), note: status === 'PASS' || status === 'RAN' ? '' : tail });
    });
  });
}

(async () => {
  fs.mkdirSync(path.join(BUILD_DIR, 'milestones'), { recursive: true });
  const srv = await serve();
  const list = manifest.drivers.filter((d) => (only ? (only.includes(label(d)) || only.includes(d.file.replace(/\.cjs$/, ''))) : (allVariants || !d.extra)));
  const results = new Array(list.length); let next = 0;
  async function worker() { while (next < list.length) { const i = next++; process.stderr.write(`running ${label(list[i])} ...\n`); results[i] = await runOne(list[i]); process.stderr.write(`  ${results[i].status} (${results[i].seconds}s)\n`); } }
  await Promise.all(Array.from({ length: JOBS }, worker));
  if (srv) srv.close();
  const pad = (s, n) => String(s).padEnd(n);
  console.log(pad('driver', 24) + pad('kind', 12) + pad('status', 9) + pad('exit', 9) + pad('pass', 6) + pad('fail', 6) + pad('sec', 6) + 'note');
  for (const r of results) console.log(pad(r.file, 24) + pad(r.kind, 12) + pad(r.status, 9) + pad(r.exit, 9) + pad(r.pass, 6) + pad(r.fail, 6) + pad(r.seconds, 6) + r.note);
  const by = (s) => results.filter((r) => r.status === s).length;
  const assertN = results.filter((r) => r.kind === 'assert').length;
  console.log(`\nassert drivers: ${assertN}  PASS ${by('PASS')}  FAIL ${by('FAIL')}  TIMEOUT ${by('TIMEOUT')}  | exploratory: ${results.length - assertN}  RAN ${by('RAN')}  CRASHED ${by('CRASHED')}  | SKIP ${by('SKIP')}`);
  console.log('checks passed: ' + results.reduce((a, r) => a + r.pass, 0) + ', failed: ' + results.reduce((a, r) => a + r.fail, 0) + '. RAN means "completed", not "correct".');
  const j = opt('json', null); if (j && j !== true) fs.writeFileSync(j, JSON.stringify({ at: new Date().toISOString(), build: BUILD_DIR, results }, null, 2));
  const bad = results.some((r) => ['FAIL', 'TIMEOUT', 'CRASHED'].includes(r.status) || (r.status === 'SKIP' && !allowSkip));
  process.exit(bad ? 1 : 0);
})();
