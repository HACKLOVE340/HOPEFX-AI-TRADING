const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). The disabled-state expectation is the driver's own last observation (toggles disabled on another form); the screenshots in between are visual and not asserted.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',{timeout:150000}); await wait(2500);
const shot=(n)=>p.locator('#frame').screenshot({path:'t_'+n+'.png'});
await shot('both_shown');
await p.click('#segAcc button[data-v=hide]'); await wait(1200); await shot('acc_hidden');
await p.click('#segCloth button[data-v=hide]'); await wait(1200); await shot('acc_cloth_hidden');
await p.click('#segAcc button[data-v=show]'); await wait(1200); await shot('cloth_hidden_only');
// disabled state on other forms
await p.evaluate(()=>window.__proto.showForm('man')); await wait(500);
console.log(JSON.stringify(await p.evaluate(()=>({disabled:[...document.querySelectorAll('#segAcc button, #segCloth button')].map(b=>b.disabled), note:document.querySelector('#formNote').textContent}))), logs.join('|')||'no errors');
const dis=await p.evaluate(()=>({disabled:[...document.querySelectorAll('#segAcc button, #segCloth button')].map(b=>b.disabled), note:document.querySelector('#formNote').textContent}));
A.check('tt: on a form without accessories or clothing the toggles are disabled and a note says why', dis.disabled.length>0 && dis.disabled.every(Boolean) && dis.note.length>0, dis);
A.check('tt: no page errors', !logs.some(l=>/PAGEERROR/.test(l)), logs.slice(0,3));
await b.close(); })();
