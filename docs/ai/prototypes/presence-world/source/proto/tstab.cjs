const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,300)));
if(process.argv[2]==='novig') await p.addInitScript(()=>{document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');s.textContent='#vig{display:none!important}';document.head.append(s);});}); await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}).catch(e=>logs.push('nowait'));
for (let i=0;i<5;i++){ const r=await p.evaluate(()=>{const f=document.getElementById('frame').getBoundingClientRect(); return [f.x,f.y,f.width,f.height, document.scrollingElement.scrollTop, (window.__proto&&window.__proto.errors||[]).slice(-3)]}); console.log(JSON.stringify(r)); await new Promise(r=>setTimeout(r,1500)); }
console.log(logs.join('\n')); await b.close(); })();
