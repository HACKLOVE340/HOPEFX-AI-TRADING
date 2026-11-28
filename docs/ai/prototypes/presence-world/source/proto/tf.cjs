const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: process.argv[3]==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); const logs=[]; p.on('console',m=>{ if(['error'].includes(m.type())) logs.push(m.text().slice(0,260)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:120000}).catch(()=>{}); await wait(3500);
const shot=async(n)=>p.locator('#frame').screenshot({path:'f_'+n+'.png'});
console.log(JSON.stringify(await p.evaluate(()=>({glb:window.__proto.S.glb, form:window.__proto.S.form, forms:Object.keys(window.__proto.forms), errors:window.__proto.errors}))));
const mode=process.argv[2]||'woman';
if(mode==='woman'){ await shot('woman'); await p.evaluate(()=>window.__proto.viewTo('face')); await wait(2500); await shot('woman_face'); }
console.log(logs.join('|')||'no console errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IF=await p.evaluate(()=>({glb:window.__proto.S.glb, forms:Object.keys(window.__proto.forms).length, errors:window.__proto.errors}));
A.check('tf (smoke): the character model loaded, the forms exist and no page error was recorded', IF.glb!==undefined && IF.forms>0 && NW(IF.errors).length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [IF,logs.slice(0,3)]);
await b.close(); })();
