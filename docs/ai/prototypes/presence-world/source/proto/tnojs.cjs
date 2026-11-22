const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright'); const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1500,height:900},javaScriptEnabled:false}); const p=await ctx.newPage();
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await wait(1500);
const o=await p.evaluate?null:null; const info={ posterDisplay:await p.$eval('#poster',e=>getComputedStyle(e).display), text:await p.$eval('#plText',e=>e.textContent), imgOk:await p.$eval('#poster img',e=>e.complete&&e.naturalWidth>0) };
await p.screenshot({path:'poster_nojs.png'}); console.log(JSON.stringify(info)); await b.close(); })();
