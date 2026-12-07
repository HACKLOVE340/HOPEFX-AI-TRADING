const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from the recorded run all_full.log and m30_results.txt t2-* lines (every scenario ends idle; act approve shows a receipt; roam enters and leaves an interior), plus directive 15.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const which=process.argv[2]||'all'; const motion=process.argv[3]||'full';
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: motion==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); await p.addInitScript(()=>{ window.__protoTestCardExpireS=300; });
  const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,220)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,300)));
  await p.goto('http://127.0.0.1:8765/proto.local.html#q=auto',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:150000}).catch(()=>{}); await p.waitForTimeout(3500);
  const info=()=>p.evaluate(()=>window.__proto.info());
  const shot=async(n)=>{ await p.locator('#frame').screenshot({timeout:180000,path:`s_${motion}_${n}.png`}); };
  const done=async(max=70000)=>{ const t0=Date.now(); while(Date.now()-t0<max){ const i=await info(); if(!i.running) return i; await wait(300);} return {timeout:true,...(await info())}; };
  const run=async(id,mid)=>{ await p.click('#'+id); if(mid){ await wait(mid[0]); await shot(id+'_mid'); if(mid[1]) { await wait(mid[1]); await shot(id+'_mid2'); } } return done(); };
  const out={};
  if(['all','explain'].includes(which)){ out.explain=await run('sExplain',[4500,5000]); await shot('explain_end'); }
  if(['all','display'].includes(which)){ out.display=await run('sDisplay',[5000,4500]); await shot('display_end'); }
  if(['all','build'].includes(which)){ out.build=await run('sBuild',[2500,3500]); await shot('build_end'); }
  if(['all','act'].includes(which)){
    await p.click('#sAct'); await p.waitForSelector('#card:not([hidden])',{timeout:40000}); out.actCard=await p.evaluate(()=>document.getElementById('cardTitle').textContent+' | '+document.getElementById('cardDiff').textContent); await shot('act_card'); await p.click('#cardOk'); /* test mode lengthens the card expiry (window.__protoTestCardExpireS), so the screenshot and a real click both happen before it expires */ out.actApprove=await done(); await shot('act_applied');
    await p.click('#sAct'); await p.waitForSelector('#card:not([hidden])',{timeout:40000}); await p.click('#cardNo'); out.actReject=await done();
  }
  if(['all','refuse'].includes(which)){ await p.click('#sRefuse'); await p.waitForSelector('#card:not([hidden])',{timeout:40000}); await shot('refuse_card'); await p.click('#cardNo'); out.refuse=await done(); }
  if(['all','roam'].includes(which)){
    await p.click('#sRoam'); await wait(3500); await shot('roam_walk');
    const t0=Date.now(); while(Date.now()-t0<60000){ const i=await info(); if(i.mode==='interior' && !i.running) break; await wait(300);} await shot('roam_inside'); out.roamIn=await info();
    await p.keyboard.press('Escape'); await wait(2500); await shot('roam_out'); out.roamOut=await done(); await shot('roam_home');
  }
  if(['all','stop'].includes(which)){
    await p.click('#sBuild'); await wait(2500); await p.click('#sStop'); await wait(500); out.stopAfterBuild=await info(); await shot('stop_build');
    await p.click('#sRoam'); await wait(2500); await p.keyboard.press('Escape'); await wait(800); out.stopMidWalk=await info(); await shot('stop_walk');
  }
  console.log(JSON.stringify(out,null,1)); console.log('errors',JSON.stringify(await p.evaluate(()=>window.__proto.errors))); console.log(logs.slice(0,8).join('\n')||'no console errors');

const ERR=(await p.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
const has=(i,id)=>i && Array.isArray(i.done) && i.done.includes(id);
const idle=(i)=>i && !i.timeout && !i.running && i.cardHidden===true && i.pending===0;
const all=which==='all';
if(all||which==='explain'){ A.check('t2[explain]: the scenario finishes, in the world, showing the why and sources sheets', idle(out.explain) && has(out.explain,'explain') && out.explain.mode==='world' && out.explain.sheets.includes('why') && out.explain.sheets.includes('sources'), out.explain); }
if(all||which==='display'){ A.check('t2[display]: finishes with the risk, trace and sources sheets (read-only)', idle(out.display) && has(out.display,'display') && ['risk','trace','sources'].every(x=>out.display.sheets.includes(x)), out.display); }
if(all||which==='build'){ A.check('t2[build]: finishes and leaves no sheet open', idle(out.build) && has(out.build,'build') && out.build.sheets.length===0, out.build); }
if(all||which==='act'){
  A.check('t2[act]: an approval card appeared with a title and a diff', typeof out.actCard==='string' && out.actCard.length>3 && out.actCard.includes('|'), out.actCard);
  A.check('t2[act]: directive 15: the card never proposes a risk-limit change', !/risk[ -]limit|per-trade risk|tighter limit|max risk|lower per/i.test(out.actCard||''), out.actCard);
  A.check('t2[act]: approving finishes, closes the card and shows a receipt', idle(out.actApprove) && out.actApprove.sheets.includes('receipt'), out.actApprove);
  A.check('t2[act]: rejecting finishes, closes the card and shows no receipt', idle(out.actReject) && !out.actReject.sheets.includes('receipt'), out.actReject);
}
if(all||which==='refuse'){ A.check('t2[refuse]: the refusal sheet is shown and the card closes', idle(out.refuse) && has(out.refuse,'refuse') && out.refuse.sheets.includes('refusal'), out.refuse); }
if(all||which==='roam'){ A.check('t2[roam]: the character walks into a room (interior, character inside)', out.roamIn.mode==='interior' && !out.roamIn.running && out.roamIn.char.inInterior===true && has(out.roamIn,'roam'), out.roamIn); A.check('t2[roam]: Escape walks back out to the world', idle(out.roamOut) && out.roamOut.mode==='world' && has(out.roamOut,'roam:out') && out.roamOut.char.inInterior===false, out.roamOut); }
if(all||which==='stop'){ A.check('t2[stop]: Stop during a walk and during a build leaves the scenario idle in the world', out.stopAfterBuild.running==null && out.stopAfterBuild.mode==='world' && out.stopMidWalk.running==null && out.stopMidWalk.mode==='world', [out.stopAfterBuild,out.stopMidWalk]); }
A.check('t2: no page error other than the watchdog notice', ERR.length===0, ERR);
await b.close();
})();
