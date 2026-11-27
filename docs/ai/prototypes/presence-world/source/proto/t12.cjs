const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the phone caption geometry and screenshots are visual and not asserted.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args});
 let p=await (await b.newContext({viewport:{width:430,height:900},reducedMotion:'reduce'})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
 await p.click('#segVp button[data-v="phone"]'); await p.waitForTimeout(1200); await p.click('#sRefuse'); await p.waitForTimeout(2500);
 console.log('phone caption', JSON.stringify(await p.evaluate(()=>{ const c=document.querySelector('#caption'); const r=c.getBoundingClientRect(); const f=document.querySelector('#frame').getBoundingClientRect(); return {display:getComputedStyle(c).display, text:c.textContent.slice(0,40), cap:[r.x|0,r.y|0,r.width|0,r.height|0], frame:[f.x|0,f.y|0,f.width|0,f.height|0]}; })));
 await p.locator('#frame').screenshot({path:'p_phone_refuse.png'});
 await p.close(); /* 2026-11-27: see t11 */ p=await (await b.newContext({viewport:{width:900,height:1100},reducedMotion:'reduce'})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
 console.log('tablet buttons', await p.evaluate(()=>document.querySelectorAll('#segVp button').length), await p.title());
 await p.click('#segVp button[data-v="tablet"]',{timeout:8000}); await p.waitForTimeout(1500); await p.click('#sDisplay'); await p.waitForTimeout(5000); await p.locator('#frame').screenshot({path:'p_tablet_display.png'});
 console.log('tablet errors', JSON.stringify(await p.evaluate(()=>window.__proto.errors))); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IT=await p.evaluate(()=>({btn:document.querySelectorAll('#segVp button').length, errors:window.__proto.errors}));
A.check('t12 (smoke): the tablet layout has its viewport buttons and no page error was recorded', IT.btn>=3 && NW(IT.errors).length===0, IT);
await b.close(); })();
