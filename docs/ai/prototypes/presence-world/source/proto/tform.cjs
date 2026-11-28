const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt [form-woman|man|mannequin|light]: explain true, refuse true, roamIn interior, roamOut true, after world.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: process.argv[2]==='reduced'?'reduce':'no-preference'})).newPage(); const logs=[]; p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
await p.addInitScript(()=>{ window.__protoTestCardExpireS=300; }); /* 2026-11-27: software GL is slow enough for an approval card to expire before the driver clicks it; test mode lengthens the expiry (same hook t2 and tm10 use) */ await p.goto('http://127.0.0.1:8765/proto.local.html#q=auto',{waitUntil:'load'}); await p.waitForFunction('window.__proto && Object.keys(window.__proto.forms).length===3',null,{timeout:150000}); await wait(2500);
const info=()=>p.evaluate(()=>window.__proto.info()); const done=async(max=80000)=>{ const t0=Date.now(); while(Date.now()-t0<max){ const i=await info(); if(!i.running) return true; await wait(300);} return false; };
const tag=process.argv[2]==='reduced'?'r':'f'; const out={};
for(const id of (process.argv[3]||'man,mannequin,light,woman').split(',')){ await p.evaluate((i)=>window.__proto.showForm(i),id); await wait(800); const r={};
  await p.click('#sExplain'); await wait(6500); await p.locator('#frame').screenshot({timeout:180000,path:`rf_${tag}_${id}_explain.png`}); r.explain=await done();
  await p.click('#sRefuse'); await p.waitForSelector('#card:not([hidden])',{timeout:60000}); await p.locator('#frame').screenshot({timeout:180000,path:`rf_${tag}_${id}_refuse.png`}); await p.click('#cardNo'); r.refuse=await done();
  await p.click('#sBuild'); await wait(4500); await p.locator('#frame').screenshot({timeout:180000,path:`rf_${tag}_${id}_walk.png`}); await p.click('#sStop'); await wait(500);
  await p.click('#sRoam'); const t0=Date.now(); while(Date.now()-t0<70000){ const i=await info(); if(i.mode==='interior'&&!i.running) break; await wait(300);} r.roamIn=(await info()).mode; await p.locator('#frame').screenshot({timeout:180000,path:`rf_${tag}_${id}_inside.png`}); await p.keyboard.press('Escape'); r.roamOut=await done(); r.after=(await info()).mode;
  out[id]=r; }
console.log(JSON.stringify(out)); console.log(JSON.stringify(await p.evaluate(()=>window.__proto.errors)), logs.join('|')||'no console errors');
const ERRF=(await p.evaluate(()=>window.__proto.errors)).filter(e=>!/watchdog/.test(e));
for(const id of Object.keys(out)){ const r=out[id]; A.check(`tform[${id}]: explain and refuse finish, the character walks into a room and back, and ends in the world`, r.explain===true && r.refuse===true && r.roamIn==='interior' && r.roamOut===true && r.after==='world', r); }
A.check('tform: at least one form was exercised and no page errors were recorded', Object.keys(out).length>0 && ERRF.length===0 && !logs.some(l=>/PAGEERROR/.test(l)), [Object.keys(out),ERRF,logs.slice(0,3)]);
await b.close(); })();
