const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1700,height:1000}}); p.on('pageerror',e=>console.log('PAGEERROR',e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:60000}); await p.waitForTimeout(2500);
console.log(JSON.stringify(await p.evaluate(()=>{ const {THREE,char,J}=window.__proto; const G=window.__glb; char.updateMatrixWorld(true); const V=(x,y,z)=>new THREE.Vector3(x,y,z);
 const out={irisW:J.head.userData.irises.map(m=>{ const v=V(); m.getWorldPosition(v); return v.toArray().map(x=>+x.toFixed(3)); }), kids:J.head.children.length, skinN:J.head.userData.skinN, vess:[J.head.userData.vess0,J.head.userData.vess1], hidden:J.head.children.map((c,i)=>c.visible?'':i).filter(x=>x!=='').length };
 const meshes=[]; char.traverse(o=>{ if(o.isSkinnedMesh && o.visible && o.material.isShaderMaterial) meshes.push(o); }); out.nmesh=meshes.length;
 const ray=new THREE.Raycaster(); const o=J.head.localToWorld(V(0,0.365,3)); const e=J.head.localToWorld(V(0,0.365,0)); ray.set(o,e.sub(o).normalize()); const h=ray.intersectObjects(meshes,false); out.hit=h.length?J.head.worldToLocal(h[0].point.clone()).toArray().map(x=>+x.toFixed(3)):null;
 out.irisLocalZ=J.head.userData.irises.map(m=>+m.position.z.toFixed(3)); return out; })));
await b.close(); })();
