// EXPLORATORY driver (2026-11-27): it records observations and screenshots and asserts NOTHING. Prints form/frame/fps samples every 3 s for debugging load time; no expected values exist. Listed in ../../DRIVERS.md; run_drivers.cjs reports it as RAN, never as PASS.
const { chromium } = require('playwright'); const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage();
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); const t0=Date.now();
for(let i=0;i<14;i++){ await wait(3000); const s=await p.evaluate(()=>({forms:Object.keys(window.__proto.forms).length, frames:window.__proto.frames, loop:window.__proto.Q.loop, lv:window.__proto.Q.level, live:!!window.__proto.PL.live, fps:Math.round(window.__proto.Q.fps||0)})); console.log(Math.round((Date.now()-t0)/1000)+'s',JSON.stringify(s)); }
const t1=Date.now(); try{ await p.locator('#frame').screenshot({path:'dbg2.png',timeout:60000}); console.log('shot ok ms',Date.now()-t1);}catch(e){ console.log('shot fail', e.message.slice(0,80)); }
await b.close(); })();
