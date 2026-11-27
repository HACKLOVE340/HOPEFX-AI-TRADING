const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1700,height:1000}}); const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,260)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && (window.__proto.S.glb!==undefined)',{timeout:60000}).catch(()=>{}); await p.waitForTimeout(3500);
console.log(JSON.stringify(await p.evaluate(()=>({glb:window.__proto.S.glb, errors:window.__proto.errors, H:window.__glb&&window.__glb.H, S0:window.__glb&&window.__glb.S0}))));
await p.locator('#frame').screenshot({path:'g5_full.png'});
const v=process.argv[2]; if(v){ await p.evaluate((n)=>window.__proto.viewTo(n), v); await p.waitForTimeout(2500); await p.locator('#frame').screenshot({path:'g5_'+v+'.png'}); }
console.log(logs.slice(0,8).join('\n')||'no console errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IG=await p.evaluate(()=>({glb:window.__proto.S.glb, errors:window.__proto.errors}));
A.check('tg (smoke): the character model state is defined and no page error was recorded', IG.glb!==undefined && NW(IG.errors).length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [IG,logs.slice(0,3)]);
await b.close(); })();
