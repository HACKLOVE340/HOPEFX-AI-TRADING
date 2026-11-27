const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const [name,vp,w,h]=process.argv.slice(2);
(async()=>{ const b=await chromium.launch({args});
  const p=await (await b.newContext({viewport:{width:+w,height:+h},reducedMotion:'reduce'})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  if(vp!=='desktop'){ await p.click(`#segVp button[data-v="${vp}"]`,{timeout:10000}); await p.waitForTimeout(1200); }
  await p.click('#sDisplay'); await p.waitForTimeout(9500); await p.locator('#frame').screenshot({path:`q_${name}_display.png`});
  if(vp==='phone'){ await p.click('#sRefuse'); await p.waitForSelector('#card:not([hidden])',{timeout:30000}); await p.locator('#frame').screenshot({path:'q_phone_refuse.png'}); }
  console.log(name,'errors',JSON.stringify(await p.evaluate(()=>window.__proto.errors)),logs.join('|')); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const I13=await p.evaluate(()=>window.__proto.errors);
A.check('t13 (smoke, args: name viewport width height): the display scenario ran at this size without page errors', NW(I13).length===0 && logs.length===0, [I13,logs.slice(0,3)]);
await b.close(); })();
