const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m24_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,500));};
const A=require('./assert_helper.cjs');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
const rows=[]; let bad=0;
for (const st of ['online','degraded','offline','unmeasured','denied','loading']) { await p.click(`#segData button[data-v="${st}"]`); await new Promise(r=>setTimeout(r,300));
  const r=await p.evaluate(()=>window.__proto.PANELS? null : null) ; const rd=await p.evaluate(()=>['presence','route','agents','risk','market'].map(id=>window.__proto.readingFor(id)));
  for (const x of rd) { if (!x.source) bad++; if (x.value===null && !x.reason) bad++; if (st!=='online' && st!=='degraded' && x.value!==null) bad++; }
  rows.push([st, rd[0].state, rd[0].reason.slice(0,60), rd[4].source]); }
await p.click('#segData button[data-v="denied"]'); await new Promise(r=>setTimeout(r,3000)); await p.locator('#frame').screenshot({path:'milestones/M24_role_denied.png',timeout:180000});
await p.click('#segData button[data-v="online"]'); await new Promise(r=>setTimeout(r,3000)); await p.locator('#frame').screenshot({path:'milestones/M24_sources.png',timeout:180000});
const RES={test:'adapter-readings',states:rows.length,violations:bad,rows, saChip:await p.evaluate(()=>document.getElementById('saChip').textContent), errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))};
out(RES);
// Expected values come from m24_results.txt / PROGRESS.md M24 and WIRING_CONTRACT.md; NOT re-run against a built page.
const WANT={online:'mock',degraded:'stale',offline:'unavailable',unmeasured:'unmeasured',denied:'denied',loading:'loading'};
A.check('m24: six data states were exercised', RES.states === 6, RES.states);
A.check('m24: no reading lacks a source, a null value without a reason, or a value in an unmeasured state (violations = 0)', RES.violations === 0, RES.violations);
for (const r of RES.rows) A.check('m24: data state ' + r[0] + ' reads as ' + WANT[r[0]], r[1] === WANT[r[0]], r);
A.check('m24: offline/unmeasured/denied/loading give a reason', RES.rows.filter(r=>['offline','unmeasured','denied','loading'].includes(r[0])).every(r=>r[2].length > 0), RES.rows.map(r=>[r[0], r[2]]));
A.check('m24: the market panel says it has no presence market feed', RES.rows.every(r=>/no presence market feed/.test(r[3])), RES.rows.map(r=>r[3]));
A.check('m24: the access chip says super admin only', RES.saChip === 'Super admin only', RES.saChip);
A.check('m24: no page errors', Array.isArray(RES.errors) && RES.errors.length === 0, RES.errors);
await b.close(); A.finish(); })();
