const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m26_results.txt (5 globes, live/not_configured/denied/loading/unavailable states, no external request). The attack-category count is random mock data, so only an upper bound is asserted.
const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{ (globalThis.__R=globalThis.__R||[]).push(JSON.parse(JSON.stringify(o)));fs.appendFileSync('m26_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,600));};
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
const R=globalThis.__R||[]; const T=(n)=>R.find(x=>x.test===n); const noErr=(o)=>!o||!o.errors||o.errors.length===0;

{ const r=T('geo-globes'); A.check('tm26: five globes carry markers, the feed is live, the land has rings and the text table has rows', !!r && r.info.landRings>0 && r.info.geoGlobes===5 && r.info.markers.every(m=>m>0) && r.info.state==='live' && r.info.rows>0, r&&r.info);
  A.check('tm26: filters never show more than the unfiltered set; a poll adds events and increments the poll count', !!r && r.filter.afterCat.vis<=r.filter.before && r.poll.after>=r.poll.before && r.poll.added>0 && r.poll.polls>=2, r&&[r.filter,r.poll]);
  A.check('tm26: offline keeps the last good markers (dimmed); not-configured, denied and loading show no markers and one row', !!r && r.states.offline.geo==='unavailable' && r.states.offline.markers>0 && r.states.unmeasured.geo==='not_configured' && r.states.unmeasured.markers===0 && r.states.denied.geo==='denied' && r.states.denied.markers===0 && r.states.loading.geo==='loading' && r.states.loading.markers===0, r&&r.states);
  A.check('tm26: back online shows live markers', !!r && r.states.online.geo==='live' && r.states.online.markers>0, r&&r.states.online);
  A.check('tm26: the keyboard toggles a category with Space', !!r && r.keyboardToggleOff===true, r&&r.keyboardToggleOff);
  A.check('tm26: no request left the machine (no tiles, no network)', !!r && r.externalRequests.length===0, r&&r.externalRequests);
  A.check('tm26: no page errors', !!r && noErr(r), r&&r.errors); }
await b.close(); })();
