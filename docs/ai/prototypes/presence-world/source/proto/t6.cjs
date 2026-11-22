const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args}); const p=await (await b.newContext({viewport:{width:1700,height:1000},reducedMotion:'reduce'})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
 // 2D fallback: character button message
 await p.click('#segRender button[data-v="2d"]'); await p.waitForTimeout(500); await p.click('#sExplain'); await p.waitForTimeout(400);
 const msg=await p.evaluate(()=>document.querySelector('#live').textContent); const running=await p.evaluate(()=>window.__proto.S.running);
 // focus after approval card (keyboard): back to 3D, Enter on Act, Tab/Enter approve
 await p.click('#segRender button[data-v="3d"]'); await p.waitForTimeout(500);
 await p.focus('#sAct'); await p.keyboard.press('Enter'); await p.waitForSelector('#card:not([hidden])',{timeout:30000});
 const onCard=await p.evaluate(()=>document.activeElement.id); await p.keyboard.press('Enter');
 const t0=Date.now(); while(Date.now()-t0<40000){ if(!(await p.evaluate(()=>window.__proto.S.running))) break; await p.waitForTimeout(300); }
 const after=await p.evaluate(()=>document.activeElement.id);
 // Stop with Esc then focus
 await p.focus('#sBuild'); await p.keyboard.press('Enter'); await p.waitForTimeout(800); await p.keyboard.press('Escape'); await p.waitForTimeout(500);
 const run2=await p.evaluate(()=>window.__proto.S.running);
 console.log(JSON.stringify({twoD_msg:msg,twoD_running:running,focusOnCardOpen:onCard,focusAfterApprove:after,runningAfterEsc:run2,errors:await p.evaluate(()=>window.__proto.errors)})); await b.close(); })();
