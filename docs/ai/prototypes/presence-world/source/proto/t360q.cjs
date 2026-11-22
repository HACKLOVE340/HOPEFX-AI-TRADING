const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000},reducedMotion:'reduce'})).newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
for (const deg of (process.argv[2]||'0,90,180,270').split(',').map(Number)) { await p.evaluate((d)=>window.__proto.turnTo(d*Math.PI/180),deg); await new Promise(r=>setTimeout(r,2500)); await p.locator('#frame').screenshot({path:`milestones/M23b_world_yaw${deg}.png`,timeout:180000}); }
console.log('errors',JSON.stringify(logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e)))))); await b.close(); })();
