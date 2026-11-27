const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt [transforms-reduced]: 12 pairs, all true. The driver computes the per-pair boolean itself.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: process.argv[2]==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html#q=auto',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}); await wait(2500);
const tag=process.argv[2]==='reduced'?'r':'f'; const shot=(n)=>p.locator('#frame').screenshot({timeout:180000,path:`x_${tag}_${n}.png`});
const ids=['woman','man','mannequin','light']; const res=[];
for(const id of ids){ await p.evaluate((i)=>window.__proto.showForm(i),id); await wait(1500); await shot('form_'+id); }
await p.evaluate(()=>window.__proto.showForm('woman')); await wait(800);
const pairs=[]; for(const a of ids) for(const c of ids) if(a!==c) pairs.push([a,c]);
for(const [a,c] of pairs){ await p.evaluate((i)=>window.__proto.showForm(i),a); await wait(700);
  await p.evaluate((i)=>{ window.__t=window.__proto.performTransform(i); },c); await wait(process.argv[2]==='reduced'?300:620); await shot(`mid_${a}_${c}`);
  await p.evaluate(async()=>{ await window.__t; }); await wait(500);
  const st=await p.evaluate(()=>({cur:window.__proto.curForm, vis:Object.fromEntries(Object.entries(window.__proto.forms).map(([k,v])=>[k,v.root.visible])), proc:window.__proto.J.hips.visible, pts:window.__proto.XFX.pts?window.__proto.XFX.pts.visible:false, cut:[window.__proto.forms.woman.fu.uCutLo.value,window.__proto.forms.woman.fu.uCutHi.value]}));
  res.push([a,c,st.cur===c && st.pts===false && (c==='light'?st.proc && !Object.values(st.vis).some(Boolean):(st.vis[c] && !st.proc && Object.entries(st.vis).filter(([k,v])=>v).length===1))]); if(c===ids[0]&&a===ids[1]) await shot(`after_${a}_${c}`); }
console.log(JSON.stringify(res)); console.log(JSON.stringify(await p.evaluate(()=>window.__proto.errors)), logs.join('|')||'no console errors');
const ERRX=(await p.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
A.check('tx: every one of the 12 form-to-form transformations ends with exactly the target form shown and no leftover effect particles', res.length===12 && res.every(r=>r[2]===true), res.filter(r=>r[2]!==true));
A.check('tx: no page errors', ERRX.length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [ERRX,logs.slice(0,3)]);
await b.close(); })();
