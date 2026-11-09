const { chromium } = require('/home/claude/wt-presence/frontend/node_modules/playwright');
const fs = require('fs');
const FX = '/tmp/claude-0/probe/';
const BASE = process.env.BASE || 'http://127.0.0.1:4173';
const fixture = (p) => { const f = FX + 'fx_' + p.replace(/^\//,'').replace(/\//g,'_') + '.json'; return fs.existsSync(f) ? JSON.parse(fs.readFileSync(f)) : null; };
const user = { id: 1, sub: 'owner', username: 'owner', email: 'o@x', role: 'superadmin', plan: 'professional', subscription_tier: 'professional', is_superadmin: true };
const b64=(o)=>Buffer.from(JSON.stringify(o)).toString('base64url');
const JWT=b64({alg:'HS256',typ:'JWT'})+'.'+b64({sub:'owner',role:'superadmin',exp:Math.floor(Date.now()/1000)+86400})+'.sig';
(async () => {
  const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell' });
  const report = { unstubbed: {}, console: [], pageErrors: [], pages: {} };
  for (const [name, path] of (process.env.CLICK ? [['ai-core','/ai-core']] : [['ai-core', '/ai-core'], ['dashboard', '/dashboard'], ['ai-core-demo', '/ai-core?presenceDemo=1']])) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await ctx.addInitScript((u)=>{try{localStorage.setItem('hopefx-store',JSON.stringify({state:{user:u},version:0}))}catch(e){}}, user);
    const page = await ctx.newPage();
    page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') report.console.push(`[${name}] ${m.type()}: ${m.text().slice(0, 200)}`); });
    page.on('pageerror', (e) => report.pageErrors.push(`[${name}] ${e.message.slice(0, 300)}`));
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url()); const p = url.pathname;
      if (p === '/api/auth/csrf-token') return route.fulfill({ status: 200, contentType: 'application/json', body: '{"csrf_token":"x"}' });
      if (p === '/api/health' || p === '/api/health/live') return route.fulfill({ status: 200, contentType: 'application/json', body: '{"status":"ok"}' });
      if (p === '/api/auth/me') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) });
      if (p === '/api/auth/refresh') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ access_token: JWT, refresh_token: 'r', user }) });
      const fx = fixture(p);
      if (fx) return route.fulfill({ status: fx.status, contentType: 'application/json', body: fx.body });
      report.unstubbed[p] = (report.unstubbed[p] || 0) + 1;
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not stubbed"}' });
    });
    await page.goto(BASE + path, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(6000);
    await page.screenshot({ path: `/tmp/claude-0/pw/shots/${name}.png` });
    const info = await page.evaluate(() => ({
      url: location.pathname,
      dialog: !!document.querySelector('[aria-label="AI presence"]'),
      picture: !!document.querySelector('img[src*="ai-core-presence"]'),
      buttons: [...document.querySelectorAll('[aria-label="HOPEFX AI Core reference scene"] button')].map((b) => b.getAttribute('aria-label') || b.textContent.trim()).slice(0, 30),
      demoChip: document.querySelector('.ppic-demo-chip')?.textContent || null,
      overlay: !!document.querySelector('[data-presence-anywhere]'),
      statusText: (document.querySelector('[role="status"]')?.textContent || '').slice(0, 200),
    }));
    report.pages[name] = info;
    if (process.env.CLICK) {
      report.clicks = [];
      for (const label of info.buttons.filter((b)=>!b.startsWith('Mobile'))) {
        await page.goto(BASE + path, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(3500);
        const before = await page.evaluate(()=>document.body.innerText.length);
        await page.getByRole('button', { name: label, exact: true }).first().click({ timeout: 4000 }).catch((e)=>report.clicks.push({label, error: e.message.slice(0,900)}));
        await page.waitForTimeout(1500);
        const after = await page.evaluate(()=>({url: location.pathname, len: document.body.innerText.length, dialogs: [...document.querySelectorAll('[role=dialog]')].map(d=>d.getAttribute('aria-label'))}));
        report.clicks.push({label, before, ...after});
        await page.screenshot({ path: `/tmp/claude-0/pw/shots/click-${label.split(':')[0].replace(/\W+/g,'_')}.png` });
      }
    }
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(report, null, 1));
})();
