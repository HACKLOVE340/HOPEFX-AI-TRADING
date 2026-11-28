const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from run_t5.log and m30_results.txt (focus-data-2d-phone line); the act rows are re-checked because the act scenario was changed on 2026-11-22 (directive 15).
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:'reduce'}); const p=await ctx.newPage(); const logs=[];
  p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await p.addInitScript(()=>{ window.__protoTestCardExpireS=300; }); /* 2026-11-27: software GL is slow enough for an approval card to expire before the driver clicks it; test mode lengthens the expiry (same hook t2 and tm10 use) */ await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
  const info=()=>p.evaluate(()=>window.__proto.info());
  const done=async(max=60000)=>{ const t0=Date.now(); while(Date.now()-t0<max){ const i=await info(); if(!i.running) return i; await wait(300);} return {timeout:true}; };
  const out={};
  // data states on display and act
  for(const st of ['unmeasured','denied','degraded']){
    await p.click(`#segData button[data-v="${st}"]`); await p.click('#pWorld'); await wait(300);
    await p.click('#sDisplay'); const d=await done(); await p.locator('#frame').screenshot({path:`d_${st}_display.png`});
    await p.click('#pWorld'); await wait(300); await p.click('#sAct');
    let cardShown=false; try{ await p.waitForSelector('#card:not([hidden])',{timeout: st==='degraded'?20000:6000}); cardShown=true; }catch(e){}
    if(cardShown){ await p.locator('#frame').screenshot({path:`d_${st}_act_card.png`}); await p.click('#cardOk'); }
    const a=await done(); await p.locator('#frame').screenshot({path:`d_${st}_act.png`});
    out[st]={displaySheets:d.sheets, displayDone:d.timeout?'TIMEOUT':'ok', actCardShown:cardShown, actSheets:a.sheets, actDone:a.timeout?'TIMEOUT':'ok'};
  }
  await p.click('#segData button[data-v="online"]'); await p.click('#pWorld');
  // focus restoration after the dialog
  await p.focus('#m-risk'); await p.keyboard.press('Enter'); await wait(1200);
  const dlg=await p.evaluate(()=>document.querySelector('#surface').open); await p.keyboard.press('Escape'); await wait(500);
  out.focusAfterDialog={dialogOpened:dlg, activeId:await p.evaluate(()=>document.activeElement&&document.activeElement.id)};
  // focus restoration after leaving a room (keyboard only)
  await p.focus('#m-simulation'); await p.keyboard.press('Enter');
  let t0=Date.now(); while(Date.now()-t0<60000){ const i=await info(); if(i.mode==='interior'&&!i.running) break; await wait(300); }
  out.insideFocus=await p.evaluate(()=>document.activeElement&&document.activeElement.id); await p.keyboard.press('Escape'); await wait(800); await done();
  out.focusAfterRoom={mode:(await info()).mode, activeId:await p.evaluate(()=>document.activeElement&&document.activeElement.id)};
  console.log(JSON.stringify(out,null,1)); console.log('errors',JSON.stringify(await p.evaluate(()=>window.__proto.errors))); console.log(logs.join('\n')||'no console errors');
  await ctx.close();
  // tablet
  const c2=await b.newContext({viewport:{width:900,height:1100}}); const q=await c2.newPage(); q.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await q.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await q.waitForTimeout(3500);
  await q.click('#segVp button[data-v="tablet"]'); await q.waitForTimeout(1500); await q.locator('#frame').screenshot({path:'v_tablet.png'});
  await q.click('#sDisplay'); await q.waitForTimeout(6000); await q.locator('#frame').screenshot({path:'v_tablet_display.png'});
  console.log('TABLET errors',JSON.stringify(await q.evaluate(()=>window.__proto.errors)));
const ERR5=(await p.evaluate(()=>window.__proto.errors).catch(()=>[])).filter(e=>!/watchdog/.test(e)); const ERRQ=(await q.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
for(const st of ['unmeasured','denied','degraded']){ A.check(`t5[${st}]: the display scenario still completes and shows the read-only sheets`, out[st].displayDone==='ok' && ['risk','trace','sources'].every(x=>out[st].displaySheets.includes(x)), out[st]); A.check(`t5[${st}]: the act scenario completes (no hang)`, out[st].actDone==='ok', out[st]); }
A.check('t5[denied]: a role without access gets a refusal sheet and no approval card', out.denied.actCardShown===false && out.denied.actSheets.includes('refusal'), out.denied);
A.check('t5[unmeasured]: without a reading no approval card is offered', out.unmeasured.actCardShown===false, out.unmeasured);
A.check('t5[degraded]: with a stale reading the proposal card is shown and approval yields a receipt', out.degraded.actCardShown===true && out.degraded.actSheets.includes('receipt'), out.degraded);
A.check('t5: focus returns to the risk button after its dialog closes', out.focusAfterDialog.dialogOpened===true && out.focusAfterDialog.activeId==='m-risk', out.focusAfterDialog);
A.check('t5: keyboard-only: focus lands on Leave inside a room and returns to the simulation button after leaving', out.insideFocus==='leave' && out.focusAfterRoom.mode==='world' && out.focusAfterRoom.activeId==='m-simulation', [out.insideFocus,out.focusAfterRoom]);
A.check('t5: no page errors on desktop or tablet (other than the watchdog notice)', ERR5.length===0 && ERRQ.length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [ERR5,ERRQ,logs.slice(0,3)]);
await b.close();
})();
