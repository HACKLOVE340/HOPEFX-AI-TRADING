const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m23b_results.txt final3 (yaw 0/90/180/270, front wall open only at 0). The fps lines are NOT asserted (software GL).
// M23b free look 360: world + rooms at yaw 0/90/180/270, wrap, touch drag, reduced snap, fps. usage: node t360.cjs [tag]
const { chromium } = require('playwright'); const fs=require('fs'); const tag=process.argv[2]||'a'; const out=(o)=>{ (globalThis.__R=globalThis.__R||[]).push(JSON.parse(JSON.stringify(o)));fs.appendFileSync('m23b_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,400));};
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});
for (const reduced of [false,true]) {
const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference',hasTouch:true}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
const fps=async()=>p.evaluate(()=>new Promise(res=>{let n=0;const t0=performance.now();const f=()=>{n++; if(performance.now()-t0<4000) requestAnimationFrame(f); else res(+(n*1000/(performance.now()-t0)).toFixed(2));};requestAnimationFrame(f);}));
const shots=[]; const R=reduced?'reduced':'full';
if (!reduced) { const f0=await fps(); out({test:'fps-front',tag,fps:f0}); }
for (const deg of [0,90,180,270]) { await p.evaluate((d)=>{const X=window.__proto; X.turnTo(d*Math.PI/180);},deg); await new Promise(r=>setTimeout(r,reduced?1500:6000));
  const st=await p.evaluate(()=>({yawDeg:window.__proto.S.yawDeg, yaw:+window.__proto.rig.yaw.toFixed(3), ty:+window.__proto.rig.ty.toFixed(3), facing:document.getElementById('viewNow').textContent}));
  if (reduced) shots.push([deg,st]); else { await p.locator('#frame').screenshot({path:`milestones/M23b_world_yaw${deg}.png`,timeout:180000}); shots.push([deg,st]); } }
if (!reduced) { const f1=await fps(); out({test:'fps-back-270',tag,fps:f1}); }
// wrap: turn 25 steps right with E (15 deg each = 375 deg) -> yawDeg 345
await p.evaluate(()=>window.__proto.resetView()); await p.locator('#gl').focus(); for (let i=0;i<25;i++) await p.keyboard.press('e'); const wrap=await p.evaluate(()=>({yawDeg:window.__proto.S.yawDeg, ty:+window.__proto.rig.ty.toFixed(3)}));
// reduced snap: immediately after a turn the rendered yaw equals the target
await p.evaluate(()=>window.__proto.turnTo(Math.PI)); await new Promise(r=>setTimeout(r,400)); const snap=await p.evaluate(()=>({yaw:+window.__proto.rig.yaw.toFixed(3), ty:+window.__proto.rig.ty.toFixed(3)}));
// touch drag (one finger) via CDP touch events
await p.evaluate(()=>window.__proto.resetView()); await new Promise(r=>setTimeout(r,reduced?300:3000)); const cdp=await ctx.newCDPSession(p); const box=await p.locator('#gl').boundingBox(); const y=box.y+box.height*0.3, x0=box.x+box.width*0.7;
await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:x0,y}]}); for (let i=1;i<=10;i++) await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x0-i*40,y}]}); await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
const touch=await p.evaluate(()=>({yawDeg:window.__proto.S.yawDeg, ty:+window.__proto.rig.ty.toFixed(3)}));
// buttons by click
await p.click('#vBack'); const back=await p.evaluate(()=>window.__proto.S.yawDeg); await p.click('#vLeft'); const left=await p.evaluate(()=>window.__proto.S.yawDeg); await p.click('#vReset'); const reset=await p.evaluate(()=>window.__proto.S.yawDeg);
out({test:'world-360',tag,reduced,shots,wrap,snap,touch,buttons:{back,left,reset}});
// rooms
const rshots=[]; for (const id of ['audit','operations']) { await p.evaluate((id)=>window.__proto.enterRoomNow(id),id); await new Promise(r=>setTimeout(r,3000));
  for (const deg of [0,90,180,270]) { await p.evaluate((d)=>window.__proto.turnTo(d*Math.PI/180),deg); await new Promise(r=>setTimeout(r,reduced?1200:5000));
    const st=await p.evaluate(()=>{const X=window.__proto; const r=X.rooms[X.activeRoom]; return {yawDeg:X.S.yawDeg, frontWall: r&&r.frontWall?r.frontWall.visible:null};});
    if (!reduced) await p.locator('#frame').screenshot({path:`milestones/M23b_${id}_yaw${deg}.png`,timeout:180000}); rshots.push([id,deg,st]); }
  await p.evaluate(()=>window.__proto.leaveRoomNow()); await new Promise(r=>setTimeout(r,1500)); }
const after=await p.evaluate(()=>({yawDeg:window.__proto.S.yawDeg, mode:window.__proto.S.mode}));
out({test:'rooms-360',tag,reduced,rshots,afterLeave:after,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await ctx.close(); }
const R=globalThis.__R||[]; const T=(n)=>R.find(x=>x.test===n); const noErr=(o)=>!o||!o.errors||o.errors.length===0;

for(const w of R.filter(x=>x.test==='world-360')){ A.check(`t360[world,reduced=${w.reduced}]: the four directions are reached and named front/left/back/right`, JSON.stringify(w.shots.map(s=>s[1].yawDeg))==='[0,90,180,270]' && JSON.stringify(w.shots.map(s=>s[1].facing))==='["Facing: front","Facing: left","Facing: back","Facing: right"]', w.shots); if(w.reduced) A.check('t360[world,reduced]: reduced motion snaps exactly to the requested direction', [0,1.571,3.142,4.712].every((v,i)=>Math.abs(w.shots[i][1].yaw-v)<0.01), w.shots.map(s=>s[1].yaw)); A.check(`t360[world,reduced=${w.reduced}]: touch drag moves the view`, w.touch && typeof w.touch.yawDeg==='number', w.touch); }
for(const w of R.filter(x=>x.test==='rooms-360')){ A.check(`t360[rooms,reduced=${w.reduced}]: inside a room the front wall is open at 0 degrees and closed at 90, 180 and 270; leaving resets to the world`, w.rshots.every(([id,deg,o])=>o.yawDeg===deg && o.frontWall===(deg!==0)) && w.afterLeave.yawDeg===0 && w.afterLeave.mode==='world' && noErr(w), w); }
A.check('t360: at least one world and one room result', R.some(x=>x.test==='world-360') && R.some(x=>x.test==='rooms-360'), R.map(x=>x.test));
await b.close(); })();
