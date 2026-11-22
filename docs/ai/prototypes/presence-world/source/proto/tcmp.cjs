const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1500,height:600}}); const logs=[]; p.on('pageerror',e=>logs.push(e.message)); await p.goto('http://127.0.0.1:8765/cmp_models.html'); await p.waitForFunction('window.done',{timeout:60000}).catch(()=>{}); await p.waitForTimeout(500); await p.screenshot({path:'cmp_models.png'}); console.log(await p.evaluate('window.names'), logs); await b.close(); })();
