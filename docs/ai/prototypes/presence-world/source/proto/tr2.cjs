const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). SMOKE only: the screenshots are visual and not asserted.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}})).newPage(); const logs=[]; p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,300)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,300)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}); await wait(2500);
const shot=(n)=>p.locator('#frame').screenshot({path:'r_'+n+'.png'});
for(const id of ['man','mannequin']){ await p.evaluate((i)=>window.__proto.showForm(i),id); await wait(1500); await shot(id+'_real'); await p.evaluate(()=>window.__proto.viewTo('face')); await wait(2300); await shot(id+'_face'); await p.evaluate(()=>window.__proto.viewTo('default')); await wait(1500); }
// man looking sideways (head-turn artefact): explain makes the figure look at the panels
await p.evaluate(()=>window.__proto.showForm('man')); await p.click('#sExplain'); await wait(6000); await shot('man_turn'); await p.click('#sStop'); await wait(500);
// hologram look
await p.click('#segLook button[data-v=hologram]'); await wait(1200); await p.evaluate(()=>window.__proto.showForm('woman')); await wait(1500); await shot('woman_holo'); await p.evaluate(()=>window.__proto.showForm('man')); await wait(1200); await p.click('#sExplain'); await wait(6000); await shot('man_turn_holo'); await p.click('#sStop'); await wait(500);
await p.click('#segLook button[data-v=real]'); await wait(800);
// real-look mid transform woman->man and man->light
await p.evaluate(async()=>{ const c=await window.__proto.xfxPreview('woman','man',0.5); window.__c=c; }); await wait(1000); await shot('xfx_woman_man'); await p.evaluate(()=>window.__proto.xfxEnd(window.__c)); await wait(300);
await p.evaluate(async()=>{ const c=await window.__proto.xfxPreview('man','woman',0.7); window.__c=c; }); await wait(1000); await shot('xfx_man_woman'); await p.evaluate(()=>window.__proto.xfxEnd(window.__c));
console.log(JSON.stringify(await p.evaluate(()=>window.__proto.errors)), logs.slice(0,6).join('|')||'no console errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const IR2=await p.evaluate(()=>window.__proto.errors);
A.check('tr2 (smoke): form changes, hologram look and transformation previews ran without page errors', NW(IR2).length===0 && logs.length===0, [IR2,logs.slice(0,3)]);
await b.close(); })();
