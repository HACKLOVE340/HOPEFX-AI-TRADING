const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m26_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,600));};
const reduced=process.argv[2]==='reduced';
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[], ext=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200))); p.on('request',r=>{ const u=r.url(); if(!/^(http:\/\/127\.0\.0\.1|data:|blob:)/.test(u)) ext.push(u.slice(0,80)); });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2500));
const info=await p.evaluate(()=>{const X=window.__proto; const geoP=X.planets.filter(P=>P.geo); return {landRings:X.LAND_RINGS.length, geoGlobes:geoP.length, markers:geoP.map(P=>P.geo.mk.count), state:X.geoState().state, rows:document.querySelectorAll('#geoRows tr').length, age:document.getElementById('geoAge').textContent};});
// filters: uncheck attack, check marker count drops
const before=await p.evaluate(()=>window.__proto.geoVisible().length); await p.uncheck('#geoCats input[value=attack]'); const afterCat=await p.evaluate(()=>({vis:window.__proto.geoVisible().length, mk:window.__proto.planets.find(P=>P.geo).geo.mk.count})); await p.check('#geoCats input[value=attack]');
await p.selectOption('#geoWin','15'); const win=await p.evaluate(()=>window.__proto.geoVisible().length); await p.selectOption('#geoWin','0');
// poll diff
const poll=await p.evaluate(()=>{const X=window.__proto; const a=X.GEO.events.map(e=>e.id); X.geoPoll(); const b=X.GEO.events.map(e=>e.id); return {before:a.length, after:b.length, added:[...X.GEO.newIds].length, polls:X.GEO.polls};});
// states
const states={}; for (const st of ['offline','unmeasured','denied','loading','online']) { await p.click(`#segData button[data-v="${st}"]`); await new Promise(r=>setTimeout(r,1500)); states[st]=await p.evaluate(()=>({geo:window.__proto.geoState().state, label:document.getElementById('geoState').textContent.slice(0,90), markers:window.__proto.planets.find(P=>P.geo).geo.mk.count, rows:document.querySelectorAll('#geoRows tr').length})); }
// keyboard: filter checkbox toggles with Space
await p.focus('#geoCats input[value=rate]'); await p.keyboard.press('Space'); const kb=await p.evaluate(()=>window.__proto.GEO.filter.has('rate')); await p.keyboard.press('Space');
await new Promise(r=>setTimeout(r,2500)); await p.locator('#frame').screenshot({path:`milestones/M26_globes_${reduced?'reduced':'full'}.png`,timeout:180000});
await p.locator('#geoPanel').screenshot({path:`milestones/M26_event_list_${reduced?'reduced':'full'}.png`,timeout:60000});
out({test:'geo-globes',reduced,info,filter:{before,afterCat,window15:win},poll,states,keyboardToggleOff:!kb,externalRequests:ext,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await b.close(); })();
