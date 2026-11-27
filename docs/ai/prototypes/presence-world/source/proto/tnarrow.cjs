const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m10_results.txt narrow-* and overflow-390-recheck lines (a real 456 px overflow at 390 px was fixed: no sideways page scroll now).
const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});
for (const [w,h,vp] of [[390,844,'phone390']]) { const p=await (await b.newContext({viewport:{width:w,height:h}})).newPage(); p.setDefaultTimeout(180000);
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
 if (vp.startsWith('phone')) await p.click('#segVp button[data-v=phone]');
 await p.evaluate(async()=>{ const X=window.__proto; X.SCEN.roam('audit'); const t0=Date.now(); while(Date.now()-t0<150000){ const i=X.info(); if(i.mode==='interior'&&!i.running) break; await new Promise(r=>setTimeout(r,400)); } });
 const r=await p.evaluate(()=>{ const el=document.getElementById('roomConsole'); const td=document.querySelector('#rcRows td'); const btn=document.querySelector('#rcRows button.rowbtn'); return { placedBelow: el.classList.contains('below'), frameW: document.getElementById('frame').clientWidth, cellFont: getComputedStyle(td).fontSize, btnFont: getComputedStyle(btn).fontSize, consoleW: el.clientWidth, overflowX: document.documentElement.scrollWidth>document.documentElement.clientWidth, rows: document.querySelectorAll('#rcRows button.rowbtn').length }; });
 A.check('tnarrow['+vp+']: the room console is placed below the frame, with 12px type, and the page does not scroll sideways at '+w+'px', r.placedBelow===true && r.cellFont==='12px' && r.btnFont==='12px' && r.overflowX===false && r.rows>0, r);
 await p.locator('#roomConsole').screenshot({path:`milestones/M12_console_${vp}_1280.png`,timeout:180000}); await p.locator('#frame').screenshot({path:`milestones/M12_frame_${vp}_1280.png`,timeout:180000});
 const o=JSON.stringify(Object.assign({test:'narrow-'+vp,viewport:w+'x'+h},r)); fs.appendFileSync('m10_results.txt',o+'\n'); console.log(o); await p.close(); }
await b.close(); })();
