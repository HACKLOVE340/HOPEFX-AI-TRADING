const A=require('../assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright'); const fs = require('fs');
const dir = __dirname + '/'; const R = dir + 'results.json'; const res = fs.existsSync(R) ? JSON.parse(fs.readFileSync(R)) : {};
const save = () => fs.writeFileSync(R, JSON.stringify(res, null, 1));
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--use-gl=angle', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await (await b.newContext({ viewport: { width: 700, height: 700 } })).newPage(); const logs = [];
  p.on('pageerror', e => logs.push('PAGEERROR ' + e.message.slice(0, 300))); p.on('console', m => { if (m.type() === 'error') logs.push(m.text().slice(0, 200)); });
  await p.goto('http://127.0.0.1:8765/physics/test.html', { waitUntil: 'load' });
  await p.waitForFunction('window.T && window.T.ready', null, { timeout: 120000 });
  res.setup = await p.evaluate(() => ({ chains: window.T.sm.stats().chainNames, colliders: window.T.sm.colliders.map(c => c.name) })); save();
  for (const name of ['walk', 'turn', 'point', 'teleport']) { res['lag_' + name] = await p.evaluate((n) => window.T.lagTrace(n), name); res['stats_after_' + name] = await p.evaluate(() => window.T.sm.stats()); save(); }
  res.perf = await p.evaluate(() => window.T.perf(600)); save();
  const plans = { walk: ['back', [0.05, 0.4, 0.8, 1.2, 1.35, 1.5, 1.8, 2.4]], turn: ['head', [0.05, 0.2, 0.3, 0.4, 0.55, 0.8, 1.2, 1.9]], point: ['head', [0.05, 0.15, 0.25, 0.4, 0.55, 0.8, 1.2, 1.9]], teleport: ['back', [0.2, 0.32, 0.34, 0.4, 0.5, 0.9]] };
  for (const [name, [kind, times]] of Object.entries(plans)) { const frames = await p.evaluate(([n, k, t]) => window.T.frames(n, k, t), [name, kind, times]);
    frames.forEach((f, i) => fs.writeFileSync(dir + `frame_${name}_${String(i).padStart(2, '0')}_t${f.t}.png`, Buffer.from(f.url.split(',')[1], 'base64'))); res['frames_' + name] = frames.map(f => f.t); save(); }
  // physics off (reduced motion) comparison: the same walk with the module disabled, lag must be zero
  res.lag_reduced = await p.evaluate(() => window.T.lagTrace('reduced')); res.reduced_maxLag = Math.max(...res.lag_reduced.map(r => r[1])); save();
  res.final = await p.evaluate(() => window.T.sm.stats()); res.logs = logs; save(); console.log(JSON.stringify({ setup: res.setup, perf: res.perf, reduced_maxLag: res.reduced_maxLag, logs })); await b.close();
})();
