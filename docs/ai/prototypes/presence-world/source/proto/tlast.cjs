const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from tlast_real.log / m30_results.txt [focus-data-2d-phone]. The act_unmeasured/act_degraded captions are NOT asserted: they quoted the old risk-limit scenario that directive 15 removed on 2026-11-22.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.addInitScript(()=>{ window.__protoTestCardExpireS=300; }); /* 2026-11-27: software GL is slow enough for an approval card to expire before the driver clicks it; test mode lengthens the expiry (same hook t2 and tm10 use) */ await p.goto('http://127.0.0.1:8765/proto.local.html#q=auto',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}); await wait(2500);
const info=()=>p.evaluate(()=>window.__proto.info()); const done=async(max=80000)=>{ const t0=Date.now(); while(Date.now()-t0<max){ const i=await info(); if(!i.running) return true; await wait(300);} return false; };
const out={};
// focus: panel dialog opened from the text list returns focus to its button
await p.click('#m-risk'); await wait(1200); await p.keyboard.press('Escape'); await wait(800); out.focusPanel=await p.evaluate(()=>document.activeElement&&document.activeElement.id);
// focus: approval card returns focus to the Act button
await p.click('#sAct'); await p.waitForSelector('#card:not([hidden])',{timeout:60000}); await p.click('#cardNo'); await done(); out.focusAfterAct=await p.evaluate(()=>document.activeElement&&document.activeElement.id);
// data states on display and act for the cartoon man
await p.evaluate(()=>window.__proto.showForm('man'));
for(const st of ['unmeasured','denied','degraded']){ await p.click(`#segData button[data-v=${st}]`); await p.click('#sDisplay'); await wait(5200); await p.locator('#frame').screenshot({path:`last_${st}_display.png`}); await p.click('#sStop'); await wait(400); await p.click('#sAct'); await wait(4500); out['act_'+st]=await p.evaluate(()=>({card:!document.querySelector('#card').hidden, caption:document.querySelector('#caption').textContent.slice(0,90)})); await p.click('#sStop'); await wait(400); }
await p.click('#segData button[data-v=online]');
// 2D fallback
await p.click('#segRender button[data-v="2d"]'); await wait(800); await p.locator('#frame').screenshot({path:'last_2d.png',timeout:180000}); out.twoD=await p.evaluate(()=>({fallback:getComputedStyle(document.querySelector('#fallback')).display})); await p.click('#sExplain'); out.twoDsay=await p.evaluate(()=>document.querySelector('#live').textContent); await p.click('#segRender button[data-v="3d"]'); await wait(800);
// phone
await p.setViewportSize({width:430,height:900}); await p.click('#segVp button[data-v=phone]'); await wait(1500); await p.evaluate(()=>window.__proto.showForm('woman')); await wait(1200); await p.locator('#frame').screenshot({path:'last_phone_woman.png',timeout:180000}); await p.click('#sTransform'); await wait(9000); await p.locator('#frame').screenshot({path:'last_phone_transform.png',timeout:180000}); out.phoneOverflowX=await p.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+2);
console.log(JSON.stringify(out)); console.log(JSON.stringify(await p.evaluate(()=>window.__proto.errors)), logs.join('|')||'no console errors');
const ERRL=(await p.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
A.check('tlast: focus returns to the risk button after its dialog and to the Act button after the approval card', out.focusPanel==='m-risk' && out.focusAfterAct==='sAct', [out.focusPanel,out.focusAfterAct]);
A.check('tlast: a role without access gets no approval card in the act scenario', out.act_denied && out.act_denied.card===false, out.act_denied);
A.check('tlast: switching to 2D shows the fallback panel', out.twoD && out.twoD.fallback==='block', out.twoD);
A.check('tlast: the phone layout does not scroll sideways', out.phoneOverflowX===false, out.phoneOverflowX);
A.check('tlast: no page errors', ERRL.length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [ERRL,logs.slice(0,3)]);
await b.close(); })();
