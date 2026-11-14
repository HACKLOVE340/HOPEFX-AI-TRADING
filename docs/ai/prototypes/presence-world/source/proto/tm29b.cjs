const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m29b_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,900));};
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
out({test:'incident-view',reduced,selectMarker:both,pixels:px,linkedHighlight:{tileFocus:hl1,mapFocus:hl2},closeOneCamera:after1,lastCameraOffer:offer,closeBoth:closedBoth,mapFirstOffer:offer2,keepCameras:kept,escClosed:!esc,palette:pal,l3Camera:l3,roleDenied:den,getUserMediaCalls:await p.evaluate(()=>window.__gum),errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await b.close(); })();
