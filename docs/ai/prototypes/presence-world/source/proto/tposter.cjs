const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from the poster-first design in PROGRESS.md and the m30 nojs/poster lines; first-paint timing is NOT asserted (software GL).
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms)); const URL='http://127.0.0.1:8765/proto.local.html';
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1500,height:900}}); const p=await ctx.newPage(); const out={};
// hold the engine import for 4 s: any pixels before that are plain HTML/CSS, no module has run
await p.route('**/vendor/three.module.js',async r=>{ await new Promise(x=>setTimeout(x,4000)); r.continue(); });
await p.goto(URL,{waitUntil:'commit'}); await wait(1500);
out.at1500={ moduleRan:await p.evaluate(()=>!!window.__protoBooted), posterDisplay:await p.evaluate(()=>getComputedStyle(document.getElementById('poster')).display), text:await p.evaluate(()=>document.getElementById('plText').textContent), imgLoaded:await p.evaluate(()=>{ const i=document.querySelector('#poster img'); return i.complete&&i.naturalWidth>0; }) };
await p.screenshot({path:'poster_before_js.png'});
await p.waitForFunction('window.__proto && window.__proto.PL.live',null,{timeout:120000}); out.live=await p.evaluate(()=>({live:Math.round(window.__proto.PL.live),fcp:Math.round(window.__proto.PL.fcp)})); await wait(1200); await p.screenshot({path:'poster_after_live.png'});
console.log(JSON.stringify(out));
A.check('tposter: before any script has run the poster is visible with its text and an image', out.at1500.moduleRan===false && out.at1500.posterDisplay!=='none' && (out.at1500.text||'').length>0 && out.at1500.imgLoaded===true, out.at1500);
A.check('tposter: the page goes live after the engine arrives', out.live && out.live.live>0 && out.live.fcp>0, out.live);
await b.close(); })();
