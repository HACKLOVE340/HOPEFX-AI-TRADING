const { chromium } = require('playwright'); const fs=require('fs'); const path=require('path');
const T=(process.env.THREE_DIR||'frontend/node_modules/three')+'/'; // usage: THREE_DIR=... node render_reference.cjs <page.html> <out.png>
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--enable-webgl'] });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  await p.route('https://unpkg.com/three@0.186.1/**', r => {
    const rel = new URL(r.request().url()).pathname.replace('/three@0.186.1/','');
    const f = T + rel; if (fs.existsSync(f)) r.fulfill({ status:200, contentType:'application/javascript', body: fs.readFileSync(f) }); else r.fulfill({status:404,body:''});
  });
  const errs=[]; p.on('pageerror', e=>errs.push(String(e).slice(0,120))); p.on('console', m=>{ if(m.type()==='error') errs.push(m.text().slice(0,120)); });
  await p.goto('file://'+process.argv[2], { waitUntil:'load', timeout:90000 });
  await p.waitForTimeout(20000);
  await p.screenshot({ path: process.argv[3] });
  console.log('errors:', errs.length, errs.slice(0,3)); await b.close();
})();
