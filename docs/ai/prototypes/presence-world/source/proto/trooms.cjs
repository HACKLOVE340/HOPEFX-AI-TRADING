const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt [rooms-board-1280]/[rooms-room-1700]: 19 rooms, no errors. Layout is visual and not asserted.
// shoots every department room (summons the capabilities first). usage: node trooms.cjs [w] [h] [mode room|board] [ids]
const { chromium } = require('playwright'); const fs=require('fs'); const [w,h,mode,ids]=process.argv.slice(2);
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:+(w||1700),height:+(h||1000)}})).newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
const list=await p.evaluate((ids)=>{ const X=window.__proto; X.ROSTER.clockMin=10*60+20; X.ROSTER.paused=true; for (const c of X.CAPABILITIES) X.summon(c.id); return ids? ids.split(','): Object.keys(X.rooms); }, ids||'');
for (const id of list) { await p.evaluate(([id,mode])=>{ const X=window.__proto; X.enterRoomNow(id); X.S.camMode=mode||'room'; }, [id,mode]); await new Promise(r=>setTimeout(r,6000));
  await p.locator('#frame').screenshot({path:`milestones/M21_${id}_${mode||'room'}_${w||1700}.png`,timeout:180000}); await p.evaluate(()=>window.__proto.leaveRoomNow()); }
fs.appendFileSync('m21_results.txt', JSON.stringify({test:'rooms-shot', w, mode, rooms:list.length, errors: (await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e)))).concat(logs)})+'\n'); console.log(list.length, logs.join('|')||'no errors'); const NW=(e)=>(e||[]).filter(x=>!/watchdog/.test(x));

const ERT=NW(await p.evaluate(()=>window.__proto.errors));
A.check('trooms: every requested room was entered and photographed without errors (all 19 when no ids are given)', list.length>0 && (ids?true:list.length===19) && ERT.length===0 && logs.length===0, [list.length,ERT,logs.slice(0,3)]);
await b.close(); })();
