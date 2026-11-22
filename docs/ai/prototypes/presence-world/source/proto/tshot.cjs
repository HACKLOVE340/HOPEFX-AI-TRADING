const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
// usage: node tshot.cjs <outfile.png> "<js evaluated in page after load>" [waitMs] [viewportW] [viewportH]
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms)); const [out,js,wms,vw,vh]=process.argv.slice(2);
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:+(vw||1700),height:+(vh||1000)}})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,300))); p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}).catch(()=>{}); await wait(2500);
let r=null; if(js) { r=await p.evaluate(js).catch(e=>'EVALERR '+e.message); } await wait(+(wms||3000));
await p.locator('#frame').screenshot({path:out,timeout:120000}); console.log(JSON.stringify(r), logs.join('|')||'no errors', JSON.stringify(await p.evaluate(()=>window.__proto.errors))); await b.close(); })();
