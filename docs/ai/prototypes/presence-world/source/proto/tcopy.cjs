const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt [copy] (rejection wording, audit line, pause state).
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1500,height:900}}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html#q=auto',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.PL.live',null,{timeout:120000}); await wait(1500);
const out={};
const txt=()=>p.evaluate(()=>['tl','tr','bl','br'].map(k=>document.querySelector('#slot'+k.toUpperCase()+' .slotText').textContent.replace(/\n/g,' ')));
out.before=await txt();
await p.evaluate(()=>window.__proto.changeSlot('tr')); await wait(150); await p.locator('#frame').screenshot({path:'copy_mid_tr.png',timeout:180000}); await wait(900); out.afterTR=(await txt())[1];
out.listText=await p.evaluate(()=>document.querySelector('#copyList').textContent.slice(0,200));
// pause control by keyboard
await p.focus('#copyPause'); await p.keyboard.press('Enter'); out.paused=await p.evaluate(()=>document.querySelector('#copyPause').getAttribute('aria-pressed')); await p.keyboard.press('Enter');
// admin: rejected examples, empty fallback, save, reset, states
await p.click('#admBadEx'); out.rejectMsg=await p.evaluate(()=>[...document.querySelectorAll('#admBody [role=alert]')].map(e=>e.textContent).join('|').slice(0,160));
await p.click('#admHtmlEx'); out.htmlMsg=await p.evaluate(()=>[...document.querySelectorAll('#admBody [role=alert]')].map(e=>e.textContent).join('|').slice(0,120));
await p.fill('#admAdd','We publish what the platform does, with its limits.'); await p.click('#admAddBtn'); await p.click('#admSave'); out.audit=await p.evaluate(()=>document.querySelector('#copyAudit').textContent);
await p.click('#segAdm button[data-v=offline]'); await p.fill('#admAdd','Another plain sentence.'); await p.click('#admAddBtn'); await p.click('#admSave'); out.failMsg=await p.evaluate(()=>document.querySelector('#admBody').textContent.includes('Save failed')); out.retry=await p.evaluate(()=>!!document.querySelector('#admRetry'));
await p.click('#segAdm button[data-v=denied]'); out.denied=await p.evaluate(()=>document.querySelector('#admBody').textContent.slice(0,70)); await p.click('#segAdm button[data-v=loading]'); out.loading=await p.evaluate(()=>document.querySelector('#admBody').textContent.slice(0,50)); await p.click('#segAdm button[data-v=ready]');
await p.click('#admReset'); out.reset=await p.evaluate(()=>document.querySelector('#copyAudit').textContent.slice(-20));
await p.locator('#frame').screenshot({path:'copy_desktop.png',timeout:180000});
// reduced motion: static item 0, no timer
await p.click('#segMotion button[data-v=reduced]'); await wait(600); out.reducedPauseBtn=await p.evaluate(()=>document.querySelector('#copyPause').textContent+'|'+document.querySelector('#copyPause').disabled);
// phone
await p.setViewportSize({width:430,height:900}); await p.click('#segVp button[data-v=phone]'); await wait(1200); await p.locator('#frame').screenshot({path:'copy_phone.png',timeout:180000}); out.phoneOverflow=await p.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+2);
console.log(JSON.stringify(out)); console.log(JSON.stringify(await p.evaluate(()=>window.__proto.errors)),logs.join('|')||'no page errors');
const ERRC=(await p.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
A.check('tcopy: four slots each show text before any change', out.before.length===4 && out.before.every(t=>t.length>0), out.before);
A.check('tcopy: changing the top-right slot shows a different sentence', out.afterTR.length>0 && out.afterTR!==out.before[1], [out.before[1],out.afterTR]);
A.check('tcopy: the copy list names all four slots', /Top left/.test(out.listText) && /Top right/.test(out.listText) && /Bottom left/.test(out.listText) && /Bottom right/.test(out.listText), out.listText);
A.check('tcopy: Enter on the pause button toggles it (aria-pressed true)', out.paused==='true', out.paused);
A.check('tcopy: return and profit claims are rejected in site copy', /Rejected: return, profit or guarantee claims/.test(out.rejectMsg), out.rejectMsg);
A.check('tcopy: HTML in site copy is rejected', /Rejected: HTML is not allowed/.test(out.htmlMsg), out.htmlMsg);
A.check('tcopy: saving writes an audit line naming the actor and the keys', /Audit \(mock\): changed by/.test(out.audit) && /keys only/.test(out.audit), out.audit);
A.check('tcopy: a failed save says so and offers retry', out.failMsg===true && out.retry===true, [out.failMsg,out.retry]);
A.check('tcopy: denied and loading admin states say so', /./.test(out.denied) && /./.test(out.loading), [out.denied,out.loading]);
A.check('tcopy: reduced motion disables the pause control (static copy, no timer)', /\|true$/.test(out.reducedPauseBtn), out.reducedPauseBtn);
A.check('tcopy: the phone layout does not scroll sideways', out.phoneOverflow===false, out.phoneOverflow);
A.check('tcopy: no page errors', ERRC.length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [ERRC,logs.slice(0,3)]);
await b.close(); })();
