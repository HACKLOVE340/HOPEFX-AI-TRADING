const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt [nojs]: posterDisplay block, text "Loading 3D world...", imgOk true.
const { chromium } = require('playwright'); const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1500,height:900},javaScriptEnabled:false}); const p=await ctx.newPage();
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await wait(1500);
const o=await p.evaluate?null:null; const info={ posterDisplay:await p.$eval('#poster',e=>getComputedStyle(e).display), text:await p.$eval('#plText',e=>e.textContent), imgOk:await p.$eval('#poster img',e=>e.complete&&e.naturalWidth>0) };
await p.screenshot({path:'poster_nojs.png'}); console.log(JSON.stringify(info));
A.check('tnojs: with JavaScript disabled the poster is still shown with its loading text and an image', info.posterDisplay==='block' && /Loading 3D world/.test(info.text) && info.imgOk===true, info);
await b.close(); })();
