'use strict';
// Preloaded by run_drivers.cjs (node -r). Software GL renders about one frame per second, so Playwright's default 30 s action and screenshot
// timeout expires while it waits for the animated canvas to be "stable" (measured 2026-11-27: 22 drivers failed that way under load). This sets a 180 s
// default for every context and page the drivers create. It changes only how long Playwright waits; no assertion is touched.
const pw = require('playwright');
const launch = pw.chromium.launch.bind(pw.chromium);
pw.chromium.launch = async (...a) => {
  const b = await launch(...a);
  const nc = b.newContext.bind(b); b.newContext = async (...x) => { const c = await nc(...x); c.setDefaultTimeout(180000); c.setDefaultNavigationTimeout(180000); return c; };
  const np = b.newPage.bind(b); b.newPage = async (...x) => { const p = await np(...x); p.setDefaultTimeout(180000); p.setDefaultNavigationTimeout(180000); return p; };
  return b;
};
