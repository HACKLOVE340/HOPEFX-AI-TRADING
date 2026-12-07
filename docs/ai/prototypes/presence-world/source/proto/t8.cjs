// EXPLORATORY driver (2026-11-27): it records observations and screenshots and asserts NOTHING. Close-up screenshots of head, torso and hands for visual review. Listed in ../../DRIVERS.md; run_drivers.cjs reports it as RAN, never as PASS.
// close-up of the figure alone: node t8.cjs <tag>
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const tag=process.argv[2]||'x';
(async()=>{ const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1500,height:900},deviceScaleFactor:2}); const p=await ctx.newPage(); const logs=[];
 p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200))); p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); });
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
 const shot=async(name,pos,look)=>{ await p.evaluate(([a,b])=>{ const H=window.__proto.HOME; H.pos.set(...a); H.look.set(...b); },[pos,look]); await p.waitForTimeout(1500); await p.locator('#frame').screenshot({path:`k_${tag}_${name}.png`}); };
 await shot('head_torso',[0,4.0,3.4],[0,3.5,0]);
 await shot('hands',[-1.2,2.7,3.0],[-1.0,2.6,0]);
 console.log(logs.join('|')||'no console errors'); await b.close(); })();
