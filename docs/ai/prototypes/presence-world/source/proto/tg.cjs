const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1700,height:1000}}); const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,260)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && (window.__proto.S.glb!==undefined)',{timeout:60000}).catch(()=>{}); await p.waitForTimeout(3500);
console.log(JSON.stringify(await p.evaluate(()=>({glb:window.__proto.S.glb, errors:window.__proto.errors, H:window.__glb&&window.__glb.H, S0:window.__glb&&window.__glb.S0}))));
await p.locator('#frame').screenshot({path:'g5_full.png'});
const v=process.argv[2]; if(v){ await p.evaluate((n)=>window.__proto.viewTo(n), v); await p.waitForTimeout(2500); await p.locator('#frame').screenshot({path:'g5_'+v+'.png'}); }
console.log(logs.slice(0,8).join('\n')||'no console errors'); await b.close(); })();
