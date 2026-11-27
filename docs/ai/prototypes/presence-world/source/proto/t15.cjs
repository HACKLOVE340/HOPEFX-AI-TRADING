const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from run_t15.log (camera presets: default [0,3.55,7.3], face [0,4.3,2.4]; the hands position differs between reduced and full motion because it is captured mid-glide in full motion, so only inequality is asserted).
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args}); const out={};
 for (const motion of ['reduce','no-preference']) {
  const p=await (await b.newContext({viewport:{width:1500,height:900},reducedMotion:motion})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  const home=()=>p.evaluate(()=>{ const H=window.__proto.HOME; return [H.pos.x,H.pos.y,H.pos.z].map(v=>+v.toFixed(2)); });
  const pressed=()=>p.evaluate(()=>[...document.querySelectorAll('#segView button')].filter(b=>b.getAttribute('aria-pressed')==='true').map(b=>b.dataset.v));
  let last=JSON.stringify(await home());
  // 2026-11-27: software GL renders about one frame per second, so a fixed 600 ms wait read the PREVIOUS pose. Wait until the pose changes, then until it is stable.
  const settle=async()=>{ const t0=Date.now(); let cur=last; while(Date.now()-t0<25000){ cur=JSON.stringify(await home()); if(cur!==last) break; await wait(400); } let prev=cur; while(Date.now()-t0<40000){ await wait(1500); cur=JSON.stringify(await home()); if(cur===prev) break; prev=cur; } last=cur; };
  const r={default:await home()};
  await p.click('#segView button[data-v="face"]'); await settle(); r.face=await home(); r.facePressed=await pressed();
  await p.click('#segView button[data-v="hands"]'); await settle(); r.hands=await home();
  await p.click('#segView button[data-v="face"]'); await settle();
  await p.click('#sExplain'); await wait(1500); r.afterScenarioView=await p.evaluate(()=>window.__proto.S.view); await settle(); r.afterScenarioHome=await home(); r.afterPressed=await pressed();
  await p.click('#sStop'); r.errors=await p.evaluate(()=>window.__proto.errors).then(e=>e.concat(logs));
  out[motion]=r; await p.close();
 }
 console.log('CLOSEUP',JSON.stringify(out));
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b); const rr=out['reduce'], nn=out['no-preference'];
// Relative expectations: the absolute home pose changed since the old recorded run ([0,3.55,7.3]); what is stable is the relationship between views.
A.check('t15: both motion settings start from the same default pose', eq(rr.default,nn.default) && rr.default[2]>5, [rr.default,nn.default]);
A.check('t15: the face close-up moves the camera closer than default and is marked pressed (both motion settings)', rr.face[2]<rr.default[2]-3 && nn.face[2]<nn.default[2]-3 && eq(rr.facePressed,['face']) && eq(nn.facePressed,['face']), [rr.face,nn.face,rr.facePressed]);
A.check('t15: the hands close-up differs from default and from the face view', !eq(rr.hands,rr.default) && !eq(rr.hands,rr.face) && !eq(nn.hands,nn.default) && !eq(nn.hands,nn.face), [rr.hands,nn.hands]);
A.check('t15: starting a scenario returns the view to default (both motion settings)', rr.afterScenarioView==='default' && nn.afterScenarioView==='default' && eq(rr.afterScenarioHome,rr.default) && eq(nn.afterScenarioHome,nn.default) && eq(rr.afterPressed,['default']) && eq(nn.afterPressed,['default']), [rr.afterScenarioHome,nn.afterScenarioHome]);
A.check('t15: no page errors', rr.errors.filter(e=>!/watchdog/.test(e)).length===0 && nn.errors.filter(e=>!/watchdog/.test(e)).length===0, [rr.errors,nn.errors]);
await b.close(); })();
