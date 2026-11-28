const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the crops are visual and not asserted.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const tag=process.argv[2]||'a';
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000},deviceScaleFactor:1}); const p=await ctx.newPage();
  const logs=[]; p.on('console',m=>{ if(['error'].includes(m.type())) logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(4500);
  const box=await p.locator('#frame').boundingBox();
  await p.screenshot({path:`c_${tag}_full.png`,clip:box});
  await p.screenshot({path:`c_${tag}_crop.png`,clip:{x:box.x+box.width*0.3,y:box.y,width:box.width*0.4,height:box.height*0.8}});
  console.log(JSON.stringify(await p.evaluate(()=>({errors:window.__proto.errors,frames:window.__proto.frames})))); console.log(logs.join('\n')||'no console errors');
  const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const I3=await p.evaluate(()=>({errors:window.__proto.errors,frames:window.__proto.frames}));
A.check('t3 (smoke): frames render and no page error was recorded', I3.frames>0 && NW(I3.errors).length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [I3,logs.slice(0,3)]);
await b.close();
})();
