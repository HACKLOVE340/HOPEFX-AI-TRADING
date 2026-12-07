const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the page is left running for 25 s and must throw no uncaught error and render frames.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1280,height:720}})).newPage();
let NERR=0; p.on('pageerror',e=>{ NERR++; console.log('PAGEERROR', e.stack.slice(0,900)); }); await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await new Promise(r=>setTimeout(r,25000)); const FR=await p.evaluate(()=>window.__proto?window.__proto.frames:0); A.check('tstack (smoke): no uncaught page error in 25 s and frames render', NERR===0 && FR>0, {NERR,FR}); await b.close(); })();
