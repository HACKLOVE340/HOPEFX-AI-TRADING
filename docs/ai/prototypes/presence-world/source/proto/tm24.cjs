const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m24_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,500));};
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
const rows=[]; let bad=0;
for (const st of ['online','degraded','offline','unmeasured','denied','loading']) { await p.click(`#segData button[data-v="${st}"]`); await new Promise(r=>setTimeout(r,300));
  const r=await p.evaluate(()=>window.__proto.PANELS? null : null) ; const rd=await p.evaluate(()=>['presence','route','agents','risk','market'].map(id=>window.__proto.readingFor(id)));
  for (const x of rd) { if (!x.source) bad++; if (x.value===null && !x.reason) bad++; if (st!=='online' && st!=='degraded' && x.value!==null) bad++; }
  rows.push([st, rd[0].state, rd[0].reason.slice(0,60), rd[4].source]); }
await p.click('#segData button[data-v="denied"]'); await new Promise(r=>setTimeout(r,3000)); await p.locator('#frame').screenshot({path:'milestones/M24_role_denied.png',timeout:180000});
await p.click('#segData button[data-v="online"]'); await new Promise(r=>setTimeout(r,3000)); await p.locator('#frame').screenshot({path:'milestones/M24_sources.png',timeout:180000});
out({test:'adapter-readings',states:rows.length,violations:bad,rows, saChip:await p.evaluate(()=>document.getElementById('saChip').textContent), errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await b.close(); })();
