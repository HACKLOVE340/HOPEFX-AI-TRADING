const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args}); const logs=[];
 for (const [name,vp,w,h] of [['phone','phone',430,900],['tablet','tablet',900,1100]]) {
  const p=await (await b.newContext({viewport:{width:w,height:h},reducedMotion:'reduce'})).newPage(); p.on('pageerror',e=>logs.push(name+' '+e.message));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  await p.click(`#segVp button[data-v="${vp}"]`); await p.waitForTimeout(1500);
  await p.click('#sDisplay'); await p.waitForTimeout(4500); await p.locator('#frame').screenshot({path:`p_${name}_display.png`});
  await p.click('#sBuild'); await p.waitForTimeout(6000); await p.locator('#frame').screenshot({path:`p_${name}_build.png`});
  await p.click('#sExplain'); await p.waitForTimeout(8000); await p.locator('#frame').screenshot({path:`p_${name}_explain.png`});
  logs.push(name+' errors '+JSON.stringify(await p.evaluate(()=>window.__proto.errors)));
 }
 console.log(logs.join('\n')); await b.close(); })();
