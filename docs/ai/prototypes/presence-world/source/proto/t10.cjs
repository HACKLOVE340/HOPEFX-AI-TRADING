// EXPLORATORY driver (2026-11-27): it records observations and screenshots and asserts NOTHING. Screenshots of the light rays and a forced walk for visual review. Listed in ../../DRIVERS.md; run_drivers.cjs reports it as RAN, never as PASS.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args}); const p=await (await b.newContext({viewport:{width:1500,height:900},deviceScaleFactor:1})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message));
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
 await p.locator('#frame').screenshot({path:'g_rays.png'});
 await p.evaluate(()=>{ const P=window.__proto; P.HOME.pos.set(0,4.6,7.2); P.HOME.look.set(0,1.8,0); P.C.mover={x:3.4,z:0,speed:1.6,res(){},rej(){}}; });
 await p.waitForTimeout(1500); await p.locator('#frame').screenshot({path:'g_walk.png'});
 console.log(logs.join('|')||'no errors'); await b.close(); })();
