const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m27_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,700));};
const reduced=process.argv[2]==='reduced'; const R=reduced?'reduced':'full'; const W=reduced?2000:7000;
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
await p.click('#mapTravel'); await new Promise(r=>setTimeout(r,W)); const view=await p.evaluate(()=>({view:window.__proto.WMAP.view, camZ:+window.__proto.camera.position.z.toFixed(2), btn:document.getElementById('mapTravel').textContent}));
// keyboard: canvas arrows step through events
await p.locator('#gl').focus(); await p.keyboard.press('ArrowRight'); await p.keyboard.press('ArrowRight'); const kbSel=await p.evaluate(()=>({sel:window.__proto.WMAP.sel, text:document.getElementById('mapSel').textContent.slice(0,90)}));
// click a marker: project the selected event's map position to the screen and click it
const pt=await p.evaluate(()=>{ const X=window.__proto, T=X.THREE; const e=X.GEO.events.find(x=>x.id!==X.WMAP.sel && X.geoVisible().includes(x)); const m=X.WMAP.mesh; m.updateMatrixWorld(true); const u=(e.lon+180)/360, v=(e.lat+90)/180; const lp=new T.Vector3((u-0.5)*X.WMAP.W,(v-0.5)*X.WMAP.H,0); const wp=lp.applyMatrix4(m.matrixWorld).project(X.camera); const r=document.getElementById('gl').getBoundingClientRect(); return {id:e.id, x:r.left+(wp.x+1)/2*r.width, y:r.top+(1-wp.y)/2*r.height}; });
await p.mouse.click(pt.x, pt.y); await new Promise(r=>setTimeout(r,800)); const clickSel=await p.evaluate(()=>window.__proto.WMAP.sel);
await p.locator('#frame').screenshot({path:`milestones/M27_map_view_${R}.png`,timeout:180000});
await p.keyboard.press('Escape'); await new Promise(r=>setTimeout(r,1500)); const esc=await p.evaluate(()=>window.__proto.WMAP.view);
// summon forward / send back
await p.click('#mapFwd'); await new Promise(r=>setTimeout(r,W)); const fwd=await p.evaluate(()=>({mode:window.__proto.WMAP.mode, k:+window.__proto.WMAP.k.toFixed(2), z:+window.__proto.WMAP.mesh.position.z.toFixed(2)}));
await p.locator('#frame').screenshot({path:`milestones/M27_map_forward_${R}.png`,timeout:180000});
await p.click('#mapFwd'); await new Promise(r=>setTimeout(r,W)); const back=await p.evaluate(()=>({mode:window.__proto.WMAP.mode, k:+window.__proto.WMAP.k.toFixed(2), z:+window.__proto.WMAP.mesh.position.z.toFixed(2)}));
// palette: 'world map'
await p.evaluate(()=>window.__proto.openPalette('show me the world map')); await p.keyboard.press('Enter'); await new Promise(r=>setTimeout(r,500)); const pal=await p.evaluate(()=>({mode:window.__proto.WMAP.mode, msg:document.getElementById('palMsg').textContent.slice(0,60)})); await p.keyboard.press('Escape'); await p.evaluate(()=>window.__proto.mapSetMode('back'));
// list row Show button
await p.click('#geoRows tr:nth-child(2) button'); await new Promise(r=>setTimeout(r,800)); const show=await p.evaluate(()=>({view:window.__proto.WMAP.view, sel:window.__proto.WMAP.sel, rowSel:!!document.querySelector('#geoRows tr.sel')})); await p.evaluate(()=>window.__proto.mapTravel(false));
// unavailable on the map
await p.click('#segData button[data-v="unmeasured"]'); await new Promise(r=>setTimeout(r,1500)); await p.evaluate(()=>window.__proto.mapTravel(true)); await new Promise(r=>setTimeout(r,W)); await p.locator('#frame').screenshot({path:`milestones/M27_map_unavailable_${R}.png`,timeout:180000}); await p.evaluate(()=>window.__proto.mapTravel(false)); await p.click('#segData button[data-v="online"]');
out({test:'world-map',reduced,view,kbSel,clickTarget:pt.id,clickSel,escReturned:!esc,fwd,back,palette:pal,listShow:show,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await b.close(); })();
