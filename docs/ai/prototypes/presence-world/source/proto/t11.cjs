const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the layouts are visual and not asserted.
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
  logs.push(name+' errors '+JSON.stringify(await p.evaluate(()=>window.__proto.errors))); await p.close(); /* 2026-11-27: close the first page before the next one loads, software GL cannot animate two copies */
 }
 console.log(logs.join('\n')); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const el=logs.filter(l=>/ errors /.test(l)); const bad=logs.filter(l=>!/ errors /.test(l));
A.check('t11 (smoke): phone and tablet layouts ran the display, build and explain scenarios; both recorded an error list and no page error was thrown', el.length===2 && bad.length===0 && el.every(l=>NW(JSON.parse(l.slice(l.indexOf(' errors ')+8))).length===0), logs);
await b.close(); })();
