const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
// 2x close-ups of the figure alone via the reviewer buttons: node t14.cjs <tag>
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const tag=process.argv[2]||'x';
(async()=>{ const b=await chromium.launch({args}); const p=await (await b.newContext({viewport:{width:1500,height:900},deviceScaleFactor:2})).newPage(); const logs=[];
 p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200))); p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); });
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
 await p.click('#segView button[data-v="face"]'); await p.waitForTimeout(2600); await p.locator('#frame').screenshot({path:`m_${tag}_face.png`});
 await p.click('#segView button[data-v="hands"]'); await p.waitForTimeout(2600); await p.locator('#frame').screenshot({path:`m_${tag}_hands.png`});
 await p.click('#segView button[data-v="default"]'); await p.waitForTimeout(2000);
 await p.evaluate(()=>{ const H=window.__proto.HOME; H.pos.set(0,3.6,4.6); H.look.set(0,3.1,0); }); await p.waitForTimeout(1200); await p.locator('#frame').screenshot({path:`m_${tag}_torso.png`});
 console.log(logs.join('|')||'no console errors'); await b.close(); })();
