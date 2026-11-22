const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m29b_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,900));};
const A=require('./assert_helper.cjs');
const reduced=process.argv[2]==='reduced'; const R=reduced?'reduced':'full'; const W=reduced?2500:6000;
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.addInitScript(()=>{ window.__gum=0; const md=navigator.mediaDevices; if (md) { md.getUserMedia=()=>{window.__gum++; return Promise.reject(new Error('blocked by test'));}; md.enumerateDevices=()=>{window.__gum++; return Promise.resolve([]);}; } });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
// select a marker on the map -> both appear
await p.evaluate(()=>window.__proto.mapTravel(true)); await new Promise(r=>setTimeout(r,W)); await p.evaluate(()=>window.__proto.mapSelect('mock-3')); await new Promise(r=>setTimeout(r,1200));
const both=await p.evaluate(()=>({open:!document.getElementById('incident').hidden, map:!!document.getElementById('incMap'), tiles:[...document.querySelectorAll('#incTiles .camtile')].map(t=>t.dataset.cam), refusedText:document.querySelector('#incTiles .camtile[data-cam="cam-bay"] .chip.bad')?.textContent, rec:[...document.querySelectorAll('#incTiles .chip')].filter(c=>/Recording: off/.test(c.textContent)).length, mapSel:window.__proto.WMAP.sel, age:document.getElementById('incAge').textContent}));
// the not-authorised tile draws the refusal, not the pattern: sample its canvas
const px=await p.evaluate(()=>{ const c=document.querySelector('#incTiles canvas[data-cam="cam-bay"]'); const d=c.getContext('2d').getImageData(5,5,1,1).data; const c2=document.querySelector('#incTiles canvas[data-cam="cam-gate"]'); const d2=c2.getContext('2d').getImageData(5,5,1,1).data; return {bayTopLeft:[d[0],d[1],d[2]], gateTopLeft:[d2[0],d2[1],d2[2]]}; });
// linked highlight: focus a tile -> map box highlighted; focus map -> tiles highlighted
await p.focus('#incTiles .camtile[data-cam="cam-gate"]'); const hl1=await p.evaluate(()=>({hl:window.__proto.INC.hl, mapHl:document.getElementById('incMapBox').classList.contains('hl')}));
await p.focus('#incMapBox'); const hl2=await p.evaluate(()=>({hl:window.__proto.INC.hl, tilesHl:document.querySelectorAll('#incTiles .camtile.hl').length}));
await new Promise(r=>setTimeout(r,1500)); await p.locator('#frame').screenshot({path:`milestones/M29b_incident_${R}.png`,timeout:180000});
// close one camera, then the last -> offer to close the map
await p.click('#incTiles .camtile[data-cam="cam-bay"] button'); const after1=await p.evaluate(()=>({tiles:window.__proto.INC.cams, prompt:window.__proto.INC.prompt}));
await p.click('#incTiles .camtile[data-cam="cam-gate"] button'); const offer=await p.evaluate(()=>({prompt:window.__proto.INC.prompt&&window.__proto.INC.prompt.text, focus:document.activeElement.id}));
await p.keyboard.press('Enter'); const closedBoth=await p.evaluate(()=>({open:window.__proto.INC.open, hidden:document.getElementById('incident').hidden}));
// close the map first -> offer to close the cameras; keep cameras
await p.evaluate(()=>window.__proto.incidentOpen('mock-13','test')); await p.click('#incCloseMap'); const offer2=await p.evaluate(()=>window.__proto.INC.prompt&&window.__proto.INC.prompt.text); await p.click('#incNo'); const kept=await p.evaluate(()=>({open:window.__proto.INC.open, tiles:window.__proto.INC.cams.length, map:!!document.getElementById('incMap')}));
await p.keyboard.press('Escape'); const esc=await p.evaluate(()=>window.__proto.INC.open);
// palette: Summon camera + map
await p.evaluate(()=>window.__proto.mapTravel(false)); await p.evaluate(()=>window.__proto.openPalette('summon camera + map for the vault')); await p.keyboard.press('Enter'); await new Promise(r=>setTimeout(r,800)); const pal=await p.evaluate(()=>({open:window.__proto.INC.open, event:window.__proto.INC.event&&window.__proto.INC.event.id, cams:window.__proto.INC.cams, mapMode:window.__proto.WMAP.mode, msg:document.getElementById('palMsg').textContent})); await p.keyboard.press('Escape'); await p.evaluate(()=>window.__proto.incidentClose('all'));
// L3 still refuses turning on a camera
await p.evaluate(()=>window.__proto.openPalette('turn on the camera')); await p.keyboard.press('Enter'); const l3=await p.evaluate(()=>document.getElementById('palMsg').textContent.slice(0,60)); await p.keyboard.press('Escape');
// role denied
await p.click('#segData button[data-v="denied"]'); const den=await p.evaluate(()=>{ const r=window.__proto.incidentOpen('mock-3','test'); return {r, text:document.getElementById('incBody').textContent.slice(0,90)}; }); await p.evaluate(()=>window.__proto.incidentClose('all')); await p.click('#segData button[data-v="online"]');
const RES={test:'incident-view',reduced,selectMarker:both,pixels:px,linkedHighlight:{tileFocus:hl1,mapFocus:hl2},closeOneCamera:after1,lastCameraOffer:offer,closeBoth:closedBoth,mapFirstOffer:offer2,keepCameras:kept,escClosed:!esc,palette:pal,l3Camera:l3,roleDenied:den,getUserMediaCalls:await p.evaluate(()=>window.__gum),errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))};
out(RES);
// Expected values come from m29b_results.txt / PROGRESS.md M29b (hand-recorded runs); NOT re-run against a built page.
A.check('m29b: incident view opens with map and both mock tiles', RES.selectMarker.open === true && RES.selectMarker.map === true && JSON.stringify(RES.selectMarker.tiles) === JSON.stringify(['cam-gate','cam-bay']), RES.selectMarker);
A.check('m29b: selecting marker mock-3 selects it on the world map', RES.selectMarker.mapSel === 'mock-3', RES.selectMarker.mapSel);
A.check('m29b: not-authorised tile says refused', /Not authorised: refused/.test(RES.selectMarker.refusedText || ''), RES.selectMarker.refusedText);
A.check('m29b: every tile states recording is off (2 tiles)', RES.selectMarker.rec === 2, RES.selectMarker.rec);
A.check('m29b: refused tile draws the refusal, not the test pattern (pixel differs from the authorised tile)', JSON.stringify(RES.pixels.bayTopLeft) !== JSON.stringify(RES.pixels.gateTopLeft), RES.pixels);
A.check('m29b: focusing a tile highlights the map box', RES.linkedHighlight.tileFocus.hl === 'cam-gate' && RES.linkedHighlight.tileFocus.mapHl === true, RES.linkedHighlight.tileFocus);
A.check('m29b: focusing the map highlights both tiles', RES.linkedHighlight.mapFocus.hl === 'event' && RES.linkedHighlight.mapFocus.tilesHl === 2, RES.linkedHighlight.mapFocus);
A.check('m29b: closing one camera leaves the other and asks nothing', JSON.stringify(RES.closeOneCamera.tiles) === JSON.stringify(['cam-gate']) && RES.closeOneCamera.prompt === null, RES.closeOneCamera);
A.check('m29b: closing the last camera offers to close the map, focus on Yes', /Also close the map\?/.test(RES.lastCameraOffer.prompt || '') && RES.lastCameraOffer.focus === 'incYes', RES.lastCameraOffer);
A.check('m29b: accepting closes the whole incident view', RES.closeBoth.open === false && RES.closeBoth.hidden === true, RES.closeBoth);
A.check('m29b: closing the map first offers to close the cameras', /Also close the camera tiles\?/.test(RES.mapFirstOffer || ''), RES.mapFirstOffer);
A.check('m29b: declining keeps the cameras and drops the map', RES.keepCameras.open === true && RES.keepCameras.tiles === 2 && RES.keepCameras.map === false, RES.keepCameras);
A.check('m29b: Escape closes the incident view', RES.escClosed === true, RES.escClosed);
A.check('m29b: Summon camera + map opens event mock-13 with vault and rack tiles and the map forward', RES.palette.open === true && RES.palette.event === 'mock-13' && JSON.stringify(RES.palette.cams) === JSON.stringify(['cam-vault','cam-rack']) && RES.palette.mapMode === 'forward', RES.palette);
A.check('m29b: palette message is labelled MOCK', /MOCK/.test(RES.palette.msg || ''), RES.palette.msg);
A.check('m29b: asking to turn on a camera is refused (L3)', /can.t do that/.test(RES.l3Camera || '') && /L3/.test(RES.l3Camera || ''), RES.l3Camera);
A.check('m29b: role denied refuses the incident view and shows nothing', RES.roleDenied.r && RES.roleDenied.r.refused === true && /super admin only/.test(RES.roleDenied.text || ''), RES.roleDenied);
A.check('m29b: no camera or microphone API was touched (getUserMedia/enumerateDevices calls = 0)', RES.getUserMediaCalls === 0, RES.getUserMediaCalls);
A.check('m29b: no page errors', Array.isArray(RES.errors) && RES.errors.length === 0, RES.errors);
await b.close(); A.finish(); })();
