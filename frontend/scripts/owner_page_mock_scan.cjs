// Lists the visible DOM text that still says MOCK in one version of the owner page, after boot.
const fs = require('fs'); const crypto = require('crypto'); const { chromium } = require('playwright');
const BASE = 'http://localhost:8000'; const env = Object.fromEntries(fs.readFileSync(require('path').resolve(__dirname, '..', '..', '.env'), 'utf8').split('\n').filter((l) => /^[A-Z0-9_]+=/.exec(l)).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]));
function totp(s) { const a = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; let b = ''; for (const c of s) b += a.indexOf(c).toString(2).padStart(5, '0'); const k = Buffer.from(b.match(/.{8}/g).map((x) => parseInt(x, 2))); const ct = Buffer.alloc(8); ct.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000))); const h = crypto.createHmac('sha1', k).update(ct).digest(); const o = h[h.length - 1] & 15; return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0'); }
const scan = () => { const res = []; const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = tw.nextNode())) { const t = n.textContent; if (!t.includes('MOCK')) continue; const el = n.parentElement; if (!el || el.closest('script')) continue; if (el.offsetParent !== null && getComputedStyle(el).visibility !== 'hidden') res.push(t.trim().slice(0, 110)); } return res; };
(async () => {
  const br = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined, args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--host-resolver-rules=MAP unpkg.com 0.0.0.0'] });
  const out = {};
  for (const v of ['', '2026-12-01-real-data']) {
    const ctx = await br.newContext({ viewport: { width: 1390, height: 2000 } }); const pg = await ctx.newPage();
    await ctx.request.post(BASE + '/api/auth/login', { data: { email: 'superadmin@hopefx.io', password: env.BOOTSTRAP_SUPERADMIN_PASSWORD, totp_code: totp(fs.readFileSync(process.env.TOTP_FILE, 'utf8').trim()) } });
    await pg.goto(BASE + '/api/presence/world/sw.js');
    await pg.evaluate(async () => { const r = await navigator.serviceWorker.register('/api/presence/world/sw.js', { scope: '/api/presence/world/' }); const w = r.installing || r.waiting || r.active; if (w.state !== 'activated') await new Promise((res) => w.addEventListener('statechange', () => w.state === 'activated' && res())); });
    await pg.goto(BASE + '/api/presence/world/page' + (v ? '?v=' + v : ''));
    await pg.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 }); await pg.waitForTimeout(6000);
    out[v || 'original'] = await pg.evaluate(scan);
    await ctx.close();
  }
  await br.close(); fs.writeFileSync(process.env.OUT, JSON.stringify(out, null, 1) + '\n');
  for (const [k, l] of Object.entries(out)) { console.log(k, l.length); for (const x of l.slice(0, 30)) console.log('  -', x); }
})().catch((e) => { console.error(String(e).split('\n')[0]); process.exit(1); });
