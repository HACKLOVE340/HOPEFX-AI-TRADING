const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m29b_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,900));};
const A=require('./assert_helper.cjs');
const reduced=process.argv[2]==='reduced'; const R=reduced?'reduced':'full'; const W=reduced?2500:6000;
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.addInitScript(()=>{ window.__gum=0; const md=navigator.mediaDevices; if (md) { md.getUserMedia=()=>{window.__gum++; return Promise.reject(new Error('blocked by test'));}; md.enumerateDevices=()=>{window.__gum++; return Promise.resolve([]);}; } });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
// select a marker on the map -> the map and the honest no-camera state appear; no camera tile of any kind
await p.evaluate(()=>window.__proto.mapTravel(true)); await new Promise(r=>setTimeout(r,W)); await p.evaluate(()=>window.__proto.mapSelect('mock-3')); await new Promise(r=>setTimeout(r,1200));
const both=await p.evaluate(()=>({open:!document.getElementById('incident').hidden, map:!!document.getElementById('incMap'), tileNodes:document.querySelectorAll('#incident .camtile, #incident #incTiles, #incident canvas[data-cam]').length, noCamText:(document.getElementById('incNoCam')||{}).textContent||'', noCamRole:(document.getElementById('incNoCam')||{getAttribute(){return null;}}).getAttribute('role'), bodyText:document.getElementById('incBody').textContent, mapSel:window.__proto.WMAP.sel, age:document.getElementById('incAge').textContent}));
// linked highlight: focus the map box -> highlighted; blur -> not
await p.focus('#incMapBox'); const hl1=await p.evaluate(()=>({hl:window.__proto.INC.hl, mapHl:document.getElementById('incMapBox').classList.contains('hl')}));
await p.evaluate(()=>document.activeElement.blur()); const hl2=await p.evaluate(()=>({hl:window.__proto.INC.hl, mapHl:document.getElementById('incMapBox').classList.contains('hl')}));
await new Promise(r=>setTimeout(r,1500)); fs.mkdirSync('milestones',{recursive:true}); await p.locator('#frame').screenshot({path:`milestones/M29b_incident_${R}.png`,timeout:180000});
// closing the map closes the view (the map is the only part left)
await p.click('#incCloseMap'); const closedMap=await p.evaluate(()=>({open:window.__proto.INC.open, hidden:document.getElementById('incident').hidden}));
// reopen, Escape closes
await p.evaluate(()=>window.__proto.incidentOpen('mock-13','test')); const reopened=await p.evaluate(()=>window.__proto.INC.open); await p.keyboard.press('Escape'); const esc=await p.evaluate(()=>window.__proto.INC.open);
// palette: summon camera + map now opens the map with the honest empty state
await p.evaluate(()=>window.__proto.mapTravel(false)); await p.evaluate(()=>window.__proto.openPalette('summon camera + map for the vault')); await p.keyboard.press('Enter'); await new Promise(r=>setTimeout(r,800)); const pal=await p.evaluate(()=>({open:window.__proto.INC.open, event:window.__proto.INC.event&&window.__proto.INC.event.id, mapMode:window.__proto.WMAP.mode, msg:document.getElementById('palMsg').textContent, tileNodes:document.querySelectorAll('#incident .camtile').length, noCam:!!document.getElementById('incNoCam')})); await p.keyboard.press('Escape'); await p.evaluate(()=>window.__proto.incidentClose('all'));
// L3 still refuses turning on a camera
await p.evaluate(()=>window.__proto.openPalette('turn on the camera')); await p.keyboard.press('Enter'); const l3=await p.evaluate(()=>document.getElementById('palMsg').textContent.slice(0,60)); await p.keyboard.press('Escape');
// role denied
await p.click('#segData button[data-v="denied"]'); const den=await p.evaluate(()=>{ const r=window.__proto.incidentOpen('mock-3','test'); return {r, text:document.getElementById('incBody').textContent.slice(0,90)}; }); await p.evaluate(()=>window.__proto.incidentClose('all')); await p.click('#segData button[data-v="online"]');
const RES={test:'incident-view',reduced,selectMarker:both,linkedHighlight:{mapFocus:hl1,mapBlur:hl2},closeMap:closedMap,reopened,escClosed:!esc,palette:pal,l3Camera:l3,roleDenied:den,getUserMediaCalls:await p.evaluate(()=>window.__gum),errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))};
out(RES);
// 2026-11-27: rewritten for the removal of the mock camera tiles (directive 23, owner decision T0-06 = B). Expectations come from the new design, not from a recorded run.
A.check('m29b: incident view opens with the map', RES.selectMarker.open === true && RES.selectMarker.map === true, RES.selectMarker);
A.check('m29b: selecting marker mock-3 selects it on the world map', RES.selectMarker.mapSel === 'mock-3', RES.selectMarker.mapSel);
A.check('m29b: no camera tile, tile container or camera canvas exists', RES.selectMarker.tileNodes === 0, RES.selectMarker.tileNodes);
A.check('m29b: the honest empty state is shown and says no camera is connected', /No camera connected\. Live view only, consent per session\./.test(RES.selectMarker.noCamText) && RES.selectMarker.noCamRole === 'status', RES.selectMarker.noCamText);
A.check('m29b: nothing implies a feed (no test pattern, mock feed or recording-off wording in the incident body)', !/TEST PATTERN|MOCK FEED|Authorised by owner|Recording: off/i.test(RES.selectMarker.bodyText), RES.selectMarker.bodyText.slice(0, 200));
A.check('m29b: focusing the map box highlights it and blur clears it', RES.linkedHighlight.mapFocus.hl === 'event' && RES.linkedHighlight.mapFocus.mapHl === true && RES.linkedHighlight.mapBlur.hl === null && RES.linkedHighlight.mapBlur.mapHl === false, RES.linkedHighlight);
A.check('m29b: closing the map closes the incident view', RES.closeMap.open === false && RES.closeMap.hidden === true, RES.closeMap);
A.check('m29b: the view reopens and Escape closes it', RES.reopened === true && RES.escClosed === true, [RES.reopened, RES.escClosed]);
A.check('m29b: Summon camera + map opens event mock-13 with the map forward, no camera tile, and says so', RES.palette.open === true && RES.palette.event === 'mock-13' && RES.palette.mapMode === 'forward' && RES.palette.tileNodes === 0 && RES.palette.noCam === true && /No camera connected/.test(RES.palette.msg || ''), RES.palette);
A.check('m29b: palette message is labelled MOCK', /MOCK/.test(RES.palette.msg || ''), RES.palette.msg);
A.check('m29b: asking to turn on a camera is refused (L3)', /can.t do that/.test(RES.l3Camera || '') && /L3/.test(RES.l3Camera || ''), RES.l3Camera);
A.check('m29b: role denied refuses the incident view and shows nothing', RES.roleDenied.r && RES.roleDenied.r.refused === true && /super admin only/.test(RES.roleDenied.text || ''), RES.roleDenied);
A.check('m29b: no camera or microphone API was touched (getUserMedia/enumerateDevices calls = 0)', RES.getUserMediaCalls === 0, RES.getUserMediaCalls);
A.check('m29b: no page errors', Array.isArray(RES.errors) && RES.errors.length === 0, RES.errors);
await b.close(); A.finish(); })();
