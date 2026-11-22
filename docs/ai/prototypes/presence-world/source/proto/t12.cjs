const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args});
 let p=await (await b.newContext({viewport:{width:430,height:900},reducedMotion:'reduce'})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
 await p.click('#segVp button[data-v="phone"]'); await p.waitForTimeout(1200); await p.click('#sRefuse'); await p.waitForTimeout(2500);
 console.log('phone caption', JSON.stringify(await p.evaluate(()=>{ const c=document.querySelector('#caption'); const r=c.getBoundingClientRect(); const f=document.querySelector('#frame').getBoundingClientRect(); return {display:getComputedStyle(c).display, text:c.textContent.slice(0,40), cap:[r.x|0,r.y|0,r.width|0,r.height|0], frame:[f.x|0,f.y|0,f.width|0,f.height|0]}; })));
 await p.locator('#frame').screenshot({path:'p_phone_refuse.png'});
 p=await (await b.newContext({viewport:{width:900,height:1100},reducedMotion:'reduce'})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
 console.log('tablet buttons', await p.evaluate(()=>document.querySelectorAll('#segVp button').length), await p.title());
 await p.click('#segVp button[data-v="tablet"]',{timeout:8000}); await p.waitForTimeout(1500); await p.click('#sDisplay'); await p.waitForTimeout(5000); await p.locator('#frame').screenshot({path:'p_tablet_display.png'});
 console.log('tablet errors', JSON.stringify(await p.evaluate(()=>window.__proto.errors))); await b.close(); })();
