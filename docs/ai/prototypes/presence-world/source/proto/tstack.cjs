const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1280,height:720}})).newPage();
p.on('pageerror',e=>console.log('PAGEERROR', e.stack.slice(0,900))); await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await new Promise(r=>setTimeout(r,25000)); await b.close(); })();
