const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright'); const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage();
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); const t0=Date.now();
for(let i=0;i<14;i++){ await wait(3000); const s=await p.evaluate(()=>({forms:Object.keys(window.__proto.forms).length, frames:window.__proto.frames, loop:window.__proto.Q.loop, lv:window.__proto.Q.level, live:!!window.__proto.PL.live, fps:Math.round(window.__proto.Q.fps||0)})); console.log(Math.round((Date.now()-t0)/1000)+'s',JSON.stringify(s)); }
const t1=Date.now(); try{ await p.locator('#frame').screenshot({path:'dbg2.png',timeout:60000}); console.log('shot ok ms',Date.now()-t1);}catch(e){ console.log('shot fail', e.message.slice(0,80)); }
await b.close(); })();
