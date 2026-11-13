const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1500,height:900}}); const p=await ctx.newPage();
  const logs=[]; p.on('console',m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR: '+e.message.slice(0,250)));
  const cdp=await ctx.newCDPSession(p); await cdp.send('Emulation.setCPUThrottlingRate',{rate:6});
  const t0=Date.now(); await p.goto('http://127.0.0.1:8765/proto.probe.html',{waitUntil:'commit'});
  const samples=[];
  for(const ms of [300,1000,2500,5000,9000,15000,25000]){ await p.waitForTimeout(ms-(Date.now()-t0)>0?ms-(Date.now()-t0):0);
    const s=await p.evaluate(()=>{ const f=document.querySelector('#frame'); const poster=document.querySelector('#poster, #ref, #bootPoster'); const pr=window.__proto; return {t:Math.round(performance.now()), frame:!!f, frames:pr?pr.frames:null, webgl:pr?pr.webglOk:null, bodyText:(document.body.innerText||'').slice(0,60).replace(/\n/g,' '), posterVisible: poster? getComputedStyle(poster).opacity+'/'+getComputedStyle(poster).display:null}; }).catch(e=>({err:String(e).slice(0,80)}));
    samples.push({at:ms,...s}); if(ms===1000) await p.locator('#frame').screenshot({path:'probe_1s.png'}).catch(()=>{}); if(ms===25000) await p.locator('#frame').screenshot({path:'probe_25s.png'}).catch(()=>{}); }
  console.log(JSON.stringify(samples,null,1)); console.log(logs.slice(0,8).join('\n')||'no console errors'); await b.close();
})();
