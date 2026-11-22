const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1700,height:1000}}); p.on('pageerror',e=>console.log('PAGEERROR',e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:120000}); await wait(3000);
console.log(JSON.stringify(await p.evaluate(()=>{ const {THREE,char,forms}=window.__proto; const out={}; for(const id of Object.keys(forms)){ const F=forms[id]; F.root.visible=true; char.updateMatrixWorld(true); const wp=(o)=>{const v=new THREE.Vector3(); o.getWorldPosition(v); return +v.y.toFixed(2);}; const bx=new THREE.Box3().setFromObject(F.root); out[id]={S0:+F.S0.toFixed(3),rootY:+F.root.position.y.toFixed(2),rootScale:+F.root.scale.x.toFixed(3),headY:wp(F.B.head),handNY:wp(F.B.handN),hipsY:wp(F.B.hips),chestY:wp(F.B.chest),boxMinY:+bx.min.y.toFixed(2),boxMaxY:+bx.max.y.toFixed(2),boxX:[+bx.min.x.toFixed(2),+bx.max.x.toFixed(2)]}; F.root.visible=(id==='woman'); } return out; })));
await b.close(); })();
