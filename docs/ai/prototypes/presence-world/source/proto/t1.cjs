const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000}}); const p=await ctx.newPage();
  const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,220)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(6000);
  const info=await p.evaluate(()=>({webgl:window.__proto?.webglOk,frames:window.__proto?.frames,errors:window.__proto?.errors}));
  console.log(JSON.stringify(info)); console.log(logs.slice(0,8).join('\n')||'no console errors');
  await p.locator('#frame').screenshot({path:'shot_world.png'});
  await b.close();
})();
