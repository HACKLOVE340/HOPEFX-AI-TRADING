const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshot is visual and not asserted.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000}}); const p=await ctx.newPage();
  const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,220)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(6000);
  const info=await p.evaluate(()=>({webgl:window.__proto?.webglOk,frames:window.__proto?.frames,errors:window.__proto?.errors}));
  console.log(JSON.stringify(info)); console.log(logs.slice(0,8).join('\n')||'no console errors');
  await p.locator('#frame').screenshot({path:'shot_world.png'});
  const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

A.check('t1 (smoke): WebGL is available and frames render', info.webgl!==false && info.frames>0, info);
A.check('t1 (smoke): no page errors and no console errors', NW(info.errors).length===0 && !logs.some(l=>/^(PAGEERROR|error:)/.test(l)), [info.errors,logs.slice(0,3)]);
await b.close();
})();
