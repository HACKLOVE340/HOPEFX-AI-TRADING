const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: process.argv[3]==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); const logs=[]; p.on('console',m=>{ if(['error'].includes(m.type())) logs.push(m.text().slice(0,260)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:120000}).catch(()=>{}); await wait(3500);
const shot=async(n)=>p.locator('#frame').screenshot({path:'f_'+n+'.png'});
console.log(JSON.stringify(await p.evaluate(()=>({glb:window.__proto.S.glb, form:window.__proto.S.form, forms:Object.keys(window.__proto.forms), errors:window.__proto.errors}))));
const mode=process.argv[2]||'woman';
if(mode==='woman'){ await shot('woman'); await p.evaluate(()=>window.__proto.viewTo('face')); await wait(2500); await shot('woman_face'); }
console.log(logs.join('|')||'no console errors'); await b.close(); })();
