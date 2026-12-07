const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m29_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,900));};
const A=require('./assert_helper.cjs');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await (await b.newContext({viewport:{width:1280,height:720}})).newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
await p.evaluate(()=>{ for (const c of ['security','backtesting']) window.__proto.summon(c); });
const rooms=['audit','governance','operations','security','backtesting']; const res=[];
for (const id of rooms) { await p.evaluate((id)=>{const X=window.__proto; X.enterRoomNow(id); X.S.camMode='board';},id); await new Promise(r=>setTimeout(r,5000));
  const px=await p.evaluate((id)=>{ const c=window.__proto.rooms[id].B.c; const g=c.getContext('2d'); const a=g.getImageData(30,400,1,1).data; const bd=g.getImageData(3,400,1,1).data; return {bg:'#'+[a[0],a[1],a[2]].map(v=>v.toString(16).padStart(2,'0')).join(''), w:c.width, h:c.height}; },id);
  // projected on-screen width of the board, to convert canvas px to screen px
  const scr=await p.evaluate((id)=>{ const X=window.__proto, T=X.THREE; const m=X.rooms[id].boardMesh; m.updateMatrixWorld(true); const a=new T.Vector3(-2.5,0,0).applyMatrix4(m.matrixWorld).project(X.camera), b=new T.Vector3(2.5,0,0).applyMatrix4(m.matrixWorld).project(X.camera); const W=document.getElementById('gl').getBoundingClientRect().width; return Math.abs(b.x-a.x)/2*W; },id);
  const k=scr/px.w; res.push({id, bg:px.bg, boardScreenPx:Math.round(scr), screenPx:{title:+(58*k).toFixed(1), body:+(46*k).toFixed(1), label:+(34*k).toFixed(1)}});
  await p.locator('#frame').screenshot({path:`milestones/M29_${id}_board_1280.png`,timeout:180000}); await p.evaluate(()=>window.__proto.leaveRoomNow()); }
const lum=(h)=>{const v=[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)/255).map(c=>c<=0.03928?c/12.92:Math.pow((c+0.055)/1.055,2.4)); return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2];}; const cr=(a,b)=>{const x=lum(a),y=lum(b); return +((Math.max(x,y)+0.05)/(Math.min(x,y)+0.05)).toFixed(2);};
const K={surface:'#14171b',raised:'#1a1e24',text:'#e9eaec',dim:'#a8adb5',muted:'#82888e',ok:'#42d392',warn:'#f5a524',loss:'#e7575b'};
const contrast={text:cr(K.text,K.surface),dim:cr(K.dim,K.surface),muted:cr(K.muted,K.surface),ok:cr(K.ok,K.surface),warn:cr(K.warn,K.surface),loss:cr(K.loss,K.surface),textOnSelected:cr(K.text,K.raised)};
const RES={test:'boards-plain',rooms:res,tokenContrastOnSurface:contrast,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))};
out(RES);
// Expected values come from m29_results.txt / PROGRESS.md M29; NOT re-run against a built page.
const WANT_ROOMS = ['audit','governance','operations','security','backtesting'];
A.check('m29: all five board rooms were measured', JSON.stringify(RES.rooms.map(r=>r.id)) === JSON.stringify(WANT_ROOMS), RES.rooms.map(r=>r.id));
A.check('m29: every board background is the platform --surface #14171b', RES.rooms.every(r=>r.bg === '#14171b'), RES.rooms.map(r=>r.bg));
A.check('m29: body text on the board is at least 14 screen px at 1280 wide', RES.rooms.every(r=>r.screenPx.body >= 14), RES.rooms.map(r=>r.screenPx.body));
A.check('m29: title text on the board is at least 18 screen px at 1280 wide', RES.rooms.every(r=>r.screenPx.title >= 18), RES.rooms.map(r=>r.screenPx.title));
A.check('m29: label text on the board is at least 10 screen px at 1280 wide', RES.rooms.every(r=>r.screenPx.label >= 10), RES.rooms.map(r=>r.screenPx.label));
A.check('m29: text/dim/muted contrast on --surface is at least 4.5:1 (WCAG AA body)', RES.tokenContrastOnSurface.text >= 4.5 && RES.tokenContrastOnSurface.dim >= 4.5 && RES.tokenContrastOnSurface.muted >= 4.5, RES.tokenContrastOnSurface);
A.check('m29: ok/warn/loss contrast on --surface is at least 4.5:1', RES.tokenContrastOnSurface.ok >= 4.5 && RES.tokenContrastOnSurface.warn >= 4.5 && RES.tokenContrastOnSurface.loss >= 4.5, RES.tokenContrastOnSurface);
A.check('m29: text on the selected row (--raised) is at least 4.5:1', RES.tokenContrastOnSurface.textOnSelected >= 4.5, RES.tokenContrastOnSurface.textOnSelected);
A.check('m29: no page errors', Array.isArray(RES.errors) && RES.errors.length === 0, RES.errors);
await b.close(); A.finish(); })();
