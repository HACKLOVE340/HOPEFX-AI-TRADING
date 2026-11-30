#!/usr/bin/env node
// frontend/scripts/presence_world_capture.cjs: evidence capture of the presence world in the BUILT app.
//
// Usage (from frontend/): npm run build && npx vite preview --port 4173 &
//   node scripts/presence_world_capture.cjs <out.png> [width] [height]
//
// What it is and is not: the built frontend at /ai-core as a superadmin, with every /api response route-intercepted,
// because the backend did not run on the host that made the 2026-11-30 evidence (no fastapi). Signals, chat status and
// chat notices are the recorded REAL route output in src/test/fixtures/presence_route_fixtures.json; departments are the
// real directory output in src/test/fixtures/ai_core_departments.json, registered agents the real registry output in
// src/test/fixtures/ai_core_agents.json; /api/ai-core/presence answers 503 (no real capture
// exists); auth is stubbed with an unsigned token that only this browser sees. It proves the page draws, not that a
// server answers. Prints the facts it measured (status line, canvas pixel variety, overflow, page errors) as JSON.
// It needs a Chromium that matches the `playwright` it resolves: `npx playwright install chromium` once, or copy it
// outside frontend/ to use a machine-wide Playwright (how the 2026-11-30 evidence was made); set FIXTURES_DIR then.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const F = JSON.parse(fs.readFileSync(path.join(process.env.FIXTURES_DIR || path.join(__dirname, '../src/test/fixtures'), 'presence_route_fixtures.json'), 'utf8'));
const AGENTS = JSON.parse(fs.readFileSync(path.join(process.env.FIXTURES_DIR || path.join(__dirname, '../src/test/fixtures'), 'ai_core_agents.json'), 'utf8')).ai_core_agents;
const DEP = JSON.parse(fs.readFileSync(path.join(process.env.FIXTURES_DIR || path.join(__dirname, '../src/test/fixtures'), 'ai_core_departments.json'), 'utf8')).ai_core_departments;
const OUT = process.argv[2] || 'presence-world.png';
const W = Number(process.argv[3] || 1440), H = Number(process.argv[4] || 900);
// An unsigned, JWT-shaped token so the client's expiry check passes; it never reaches a server.
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const STUB_TOKEN = `${b64({ alg: 'none', typ: 'JWT' })}.${b64({ sub: 'u-owner', role: 'superadmin', exp: 4102444800 })}.unsigned`;
const user = { id: 'u-owner', email: 'owner@example.test', username: 'owner', role: 'superadmin', plan: 'enterprise' };
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: W, height: H } });
  const p = await ctx.newPage();
  const errors = []; p.on('pageerror', (e) => errors.push(e.message));
  await p.addInitScript((u) => { localStorage.setItem('hopefx-store', JSON.stringify({ state: { user: u, isAuthenticated: true }, version: 0 })); }, user);
  await p.route('**/api/**', (r) => {
    const u = new URL(r.request().url()); const path = u.pathname;
    const json = (status, body) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (path.endsWith('/auth/refresh')) return json(200, { access_token: STUB_TOKEN, token_type: 'bearer' });
    if (path.endsWith('/auth/me')) return json(200, user);
    if (path.endsWith('/ai/presence/signals')) return json(200, F.signals_one_refusal);
    if (path.endsWith('/chat/status')) return json(200, F.chat_status_default_environment);
    if (path.endsWith('/chat/notices')) return json(200, F.chat_notices_one_amber);
    if (path.endsWith('/ai-core/departments')) return json(200, DEP);
    if (path.endsWith('/ai-core/agents')) return json(200, AGENTS);
    if (path.endsWith('/ai-core/presence')) return json(503, { detail: 'not captured for this evidence run' });
    return json(404, { detail: 'not intercepted in this evidence run' });
  });
  await p.goto('http://127.0.0.1:4173/ai-core');
  await p.waitForSelector('[data-testid="presence-world"]', { timeout: 30000 });
  await p.waitForTimeout(6000);
  // Canvas check from pixels actually on screen (a WebGL readPixels after compositing reads zeros).
  const stageShot = await p.locator('[data-testid="presence-world"] canvas').first().screenshot();
  const distinct = await p.evaluate(async (b64) => {
    const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0); const d = g.getImageData(0, 0, c.width, c.height).data;
    const s = new Set(); for (let i = 0; i < d.length; i += 4 * 13) s.add((d[i] >> 3) + ',' + (d[i + 1] >> 3) + ',' + (d[i + 2] >> 3));
    return { width: c.width, height: c.height, distinctQuantisedColours: s.size };
  }, stageShot.toString('base64'));
  const facts = await p.evaluate(() => {
    const world = document.querySelector('[data-testid="presence-world"]');
    return { status: world.querySelector('[role=status]')?.textContent, canvases: world.querySelectorAll('canvas').length, text: world.innerText.slice(0, 2500) };
  });
  facts.sceneCanvasPixels = distinct;
  facts.horizontalOverflowPx = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await p.screenshot({ path: OUT, fullPage: false });
  console.log(JSON.stringify({ facts, errors }, null, 1));
  await b.close();
})();
