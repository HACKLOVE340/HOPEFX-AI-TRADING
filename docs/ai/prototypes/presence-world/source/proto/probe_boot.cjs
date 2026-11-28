const { chromium } = require('playwright');
const A=require('./assert_helper.cjs');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1500,height:900}}); const p=await ctx.newPage();
  const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,250)));
  const cdp=await ctx.newCDPSession(p); await cdp.send('Emulation.setCPUThrottlingRate',{rate:6});
  const t0=Date.now(); await p.goto(process.env.PROTO_PROBE_URL||'http://127.0.0.1:8765/proto.local.html',{waitUntil:'commit'}); // 2026-11-27: the original proto.probe.html is not in the repository; the built page proto.local.html is probed instead
  const samples=[];
  for(const ms of [300,1000,2500,5000,9000,15000,25000]){ await p.waitForTimeout(ms-(Date.now()-t0)>0?ms-(Date.now()-t0):0);
    const s=await p.evaluate(()=>{ const f=document.querySelector('#frame'); const poster=document.querySelector('#poster, #ref, #bootPoster'); const pr=window.__proto; return {t:Math.round(performance.now()), frame:!!f, frames:pr?pr.frames:null, webgl:pr?pr.webglOk:null, bodyText:(document.body.innerText||'').slice(0,60).replace(/\n/g,' '), posterVisible: poster? getComputedStyle(poster).opacity+'/'+getComputedStyle(poster).display:null}; }).catch(e=>({err:String(e).slice(0,80)}));
    samples.push({at:ms,...s}); if(ms===1000) await p.locator('#frame').screenshot({path:'probe_1s.png'}).catch(()=>{}); if(ms===25000) await p.locator('#frame').screenshot({path:'probe_25s.png'}).catch(()=>{}); }
  console.log(JSON.stringify(samples,null,1)); console.log(logs.slice(0,8).join('\n')||'no console errors'); await b.close();
  // Expectations are structural, from PROGRESS.md (poster-first boot, no console errors). The unthrottled timings recorded
  // there (first paint 376 ms, first frame 1071 ms, live 11.1 s) are NOT asserted: this probe runs at 6x CPU throttle.
  A.check('boot probe: every sample could be read from the page', samples.every(x=>!x.err), samples.filter(x=>x.err));
  A.check('boot probe: seven samples were taken', samples.length === 7, samples.length);
  A.check('boot probe: something is visible by the 2.5 s sample (page text, a poster element or #frame)', samples.slice(0,3).some(x=>(x.bodyText||'').trim().length>0 || x.posterVisible!==null || x.frame===true), samples.slice(0,3));
  A.check('boot probe: the page has a #frame element by 25 s', samples[samples.length-1].frame === true, samples[samples.length-1]);
  // 2026-11-27: the two documented three.js deprecation warnings (THREE.Clock, PCFSoftShadowMap; see built/README.md) are not errors; every other warning or error still fails.
  const realLogs = logs.filter(l => !/^warning: THREE\.(Clock: This module has been deprecated|WebGLShadowMap: PCFSoftShadowMap has been removed)/.test(l));
  A.check('boot probe: no console errors or page errors (the two documented three.js deprecation warnings excepted)', realLogs.length === 0, realLogs.slice(0,8));
  A.finish();
})();
