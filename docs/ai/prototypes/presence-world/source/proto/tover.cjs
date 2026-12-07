const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected value comes from m10_results.txt "overflow-390-recheck": scrollWidth 390 = clientWidth 390, no page scroll (a real overflow of 456 px was found and fixed).
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:390,height:844}})).newPage();
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000});
console.log(JSON.stringify(await p.evaluate(()=>{ const W=document.documentElement.clientWidth; const out=[]; for (const el of document.querySelectorAll('body *')) { const r=el.getBoundingClientRect(); if (r.right>W+1 && r.width>0) out.push((el.id||el.tagName)+':'+Math.round(r.right)); } return {W, sw:document.documentElement.scrollWidth, out:out.slice(0,15)}; })));
const ov=await p.evaluate(()=>{ const W=document.documentElement.clientWidth; const out=[]; for (const el of document.querySelectorAll('body *')) { const r=el.getBoundingClientRect(); if (r.right>W+1 && r.width>0) out.push((el.id||el.tagName)+':'+Math.round(r.right)); } return {W, sw:document.documentElement.scrollWidth, out:out.slice(0,15)}; });
A.check('tover: at 390 px the page does not scroll sideways (scrollWidth equals clientWidth)', ov.sw<=ov.W, ov);
await b.close(); })();
