const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
// usage: node troom.cjs <houseId> <out.png> [w] [h] [extra js]
const { chromium } = require('playwright');
const [id,out,w,h,js]=process.argv.slice(2);
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:+(w||1280),height:+(h||720)}})).newPage(); p.setDefaultTimeout(180000); const logs=[];
p.on('pageerror',e=>logs.push('PAGEERROR '+e.stack.slice(0,400))); await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
const r=await p.evaluate(async([id,js])=>{ const P=window.__proto; if(!P.rooms[id]) P.summon(id); P.SCEN.roam(id); const t0=Date.now(); while(Date.now()-t0<150000){ const i=P.info(); if(i.mode==='interior'&&!i.running) break; await new Promise(r=>setTimeout(r,500)); } let x=null; if(js) x=await (eval(js)); return {mode:P.info().mode, x, errs:P.errors.filter(e=>!/watchdog/.test(e))}; },[id,js]);
await new Promise(r=>setTimeout(r,1500)); await p.locator('#frame').screenshot({path:out,timeout:180000}); console.log(JSON.stringify(r), logs.join('|')||'no errors'); await b.close(); })();
