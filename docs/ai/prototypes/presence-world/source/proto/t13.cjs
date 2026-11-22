const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const [name,vp,w,h]=process.argv.slice(2);
(async()=>{ const b=await chromium.launch({args});
  const p=await (await b.newContext({viewport:{width:+w,height:+h},reducedMotion:'reduce'})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  if(vp!=='desktop'){ await p.click(`#segVp button[data-v="${vp}"]`,{timeout:10000}); await p.waitForTimeout(1200); }
  await p.click('#sDisplay'); await p.waitForTimeout(9500); await p.locator('#frame').screenshot({path:`q_${name}_display.png`});
  if(vp==='phone'){ await p.click('#sRefuse'); await p.waitForSelector('#card:not([hidden])',{timeout:30000}); await p.locator('#frame').screenshot({path:'q_phone_refuse.png'}); }
  console.log(name,'errors',JSON.stringify(await p.evaluate(()=>window.__proto.errors)),logs.join('|')); await b.close(); })();
