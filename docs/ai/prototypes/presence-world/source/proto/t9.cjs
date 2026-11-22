const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{ const b=await chromium.launch({args}); const p=await (await b.newContext({viewport:{width:1500,height:900},deviceScaleFactor:1})).newPage();
 await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
 await p.evaluate(()=>{ const H=window.__proto.HOME; H.pos.set(0,4.0,3.4); H.look.set(0,3.5,0); }); await p.waitForTimeout(1200);
 const info=await p.evaluate(()=>{ const P=window.__proto; const out=[]; P.scene.traverse(o=>{ if(o.isPoints||o.isSprite) out.push({type:o.type, n:o.geometry&&o.geometry.attributes.position?o.geometry.attributes.position.count:1, hasMap:!!(o.material&&o.material.map), size:o.material&&o.material.size}); }); return out.slice(0,20); });
 console.log(JSON.stringify(info));
 await p.evaluate(()=>{ const P=window.__proto; P.scene.traverse(o=>{ if(o.isPoints) o.visible=false; }); }); await p.waitForTimeout(600); await p.locator('#frame').screenshot({path:'k_nopoints.png'});
 await p.evaluate(()=>{ const P=window.__proto; P.scene.traverse(o=>{ if(o.isSprite) o.visible=false; }); }); await p.waitForTimeout(600); await p.locator('#frame').screenshot({path:'k_nosprites.png'});
 await b.close(); })();
