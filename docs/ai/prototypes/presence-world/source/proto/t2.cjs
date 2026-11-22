const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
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
  await b.close();
})();
