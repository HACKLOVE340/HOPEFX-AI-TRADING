const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args}); const out={};
 for (const motion of ['reduce','no-preference']) {
  const p=await (await b.newContext({viewport:{width:1500,height:900},reducedMotion:motion})).newPage(); const logs=[]; p.on('pageerror',e=>logs.push(e.message));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  const home=()=>p.evaluate(()=>{ const H=window.__proto.HOME; return [H.pos.x,H.pos.y,H.pos.z].map(v=>+v.toFixed(2)); });
  const pressed=()=>p.evaluate(()=>[...document.querySelectorAll('#segView button')].filter(b=>b.getAttribute('aria-pressed')==='true').map(b=>b.dataset.v));
  const r={default:await home()};
  await p.click('#segView button[data-v="face"]'); await wait(motion==='reduce'?600:1800); r.face=await home(); r.facePressed=await pressed();
  await p.click('#segView button[data-v="hands"]'); await wait(motion==='reduce'?600:1800); r.hands=await home();
  await p.click('#segView button[data-v="face"]'); await wait(motion==='reduce'?600:1800);
  await p.click('#sExplain'); await wait(1500); r.afterScenarioView=await p.evaluate(()=>window.__proto.S.view); await wait(motion==='reduce'?600:1800); r.afterScenarioHome=await home(); r.afterPressed=await pressed();
  await p.click('#sStop'); r.errors=await p.evaluate(()=>window.__proto.errors).then(e=>e.concat(logs));
  out[motion]=r; await p.close();
 }
 console.log('CLOSEUP',JSON.stringify(out)); await b.close(); })();
