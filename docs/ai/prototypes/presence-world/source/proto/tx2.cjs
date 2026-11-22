const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',{timeout:150000}); await wait(2500);
const ids=['woman','man','mannequin','light']; const plan=[['woman','man',0.3],['woman','man',0.55],['woman','man',0.8],['man','mannequin',0.5],['mannequin','light',0.5],['light','woman',0.5],['mannequin','woman',0.5],['light','man',0.5],['man','light',0.5],['woman','mannequin',0.5],['woman','light',0.5],['man','woman',0.5],['mannequin','man',0.5],['light','mannequin',0.5]];
for(const [a,c,k] of plan){ await p.evaluate(async([a,c,k])=>{ const ctx=await window.__proto.xfxPreview(a,c,k); window.__ctx=ctx; },[a,c,k]); await wait(900); await p.locator('#frame').screenshot({path:`xp_${a}_${c}_${Math.round(k*100)}.png`}); await p.evaluate(()=>window.__proto.xfxEnd(window.__ctx)); await wait(200); }
console.log('done', logs.join('|')||'no errors'); await b.close(); })();
