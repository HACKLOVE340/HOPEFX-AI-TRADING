const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); const logs=[]; p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,300)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}).catch(()=>{}); await wait(3500);
const shot=(n)=>p.locator('#frame').screenshot({path:'r_'+n+'.png'});
console.log(JSON.stringify(await p.evaluate(()=>({look:window.__proto.S.look, forms:Object.keys(window.__proto.forms), errors:window.__proto.errors}))));
await shot('woman_real'); await p.evaluate(()=>window.__proto.viewTo('face')); await wait(2500); await shot('woman_face'); await p.evaluate(()=>window.__proto.viewTo('default')); await wait(1500);
console.log(logs.slice(0,6).join('|')||'no console errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IR=await p.evaluate(()=>({forms:Object.keys(window.__proto.forms).length, errors:window.__proto.errors}));
A.check('tr (smoke): the forms exist and no page error was recorded', IR.forms>0 && NW(IR.errors).length===0 && logs.length===0, [IR,logs.slice(0,3)]);
await b.close(); })();
