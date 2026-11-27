const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}}); const p=await ctx.newPage(); const logs=[]; p.on('console',m=>{ if(['error'].includes(m.type())) logs.push(m.text().slice(0,260)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:60000}); await wait(3000);
const shot=async(n)=>p.locator('#frame').screenshot({path:'g5_'+n+'.png'});
await shot('full'); await p.evaluate(()=>window.__proto.viewTo('hands')); await wait(2500); await shot('hands'); await p.evaluate(()=>window.__proto.viewTo('default')); await wait(2000);
await p.click('#sBuild'); await wait(1500); await shot('walk1'); await wait(2500); await shot('build'); await p.click('#sStop'); await wait(500);
await p.click('#sExplain'); await wait(7000); await shot('explain'); await p.click('#sStop'); await wait(500);
await p.click('#sRefuse'); await wait(6000); await shot('refuse'); await p.click('#sStop');
console.log(JSON.stringify(await p.evaluate(()=>({errors:window.__proto.errors,info:window.__proto.info()}))), logs.join('|')||'no console errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IG2=await p.evaluate(()=>({errors:window.__proto.errors,info:window.__proto.info()}));
A.check('tg2 (smoke): the build, explain and refuse scenarios were stopped cleanly (idle, in the world) and no page error was recorded', IG2.info.running==null && IG2.info.mode==='world' && NW(IG2.errors).length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [IG2,logs.slice(0,3)]);
await b.close(); })();
