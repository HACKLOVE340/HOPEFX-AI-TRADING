const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage({viewport:{width:1700,height:1000}}); p.on('pageerror',e=>console.log('PAGEERROR',e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',{timeout:60000}); await p.waitForTimeout(2500);
console.log(JSON.stringify(await p.evaluate(()=>{ const {THREE,char,J}=window.__proto; const G=window.__glb; char.updateMatrixWorld(true);
 const V=(x,y,z)=>new THREE.Vector3(x,y,z); const hp=V(); G.B.head.getWorldPosition(hp); const tp=V(); G.B.headTop.getWorldPosition(tp);
 const meshes=[]; char.traverse(o=>{ if(o.isSkinnedMesh && o.visible && o.material.isShaderMaterial) meshes.push(o); });
 const ray=new THREE.Raycaster(); const out={headBase:hp.toArray().map(v=>+v.toFixed(2)), headTop:tp.toArray().map(v=>+v.toFixed(2)), front:[], width:[]};
 for(let i=0;i<=10;i++){ const y=hp.y+(tp.y-hp.y)*(i/10)*1.02; ray.set(V(0,y,6),V(0,0,-1)); const h=ray.intersectObjects(meshes,false); out.front.push([+(y-hp.y).toFixed(2), h.length?+h[0].point.z.toFixed(3):null]);
   ray.set(V(5,y,hp.z),V(-1,0,0)); const w=ray.intersectObjects(meshes,false); out.width.push(w.length?+w[0].point.x.toFixed(3):null); }
 const jh=V(); J.head.getWorldPosition(jh); out.jhead=jh.toArray().map(v=>+v.toFixed(2)); const sc=V(); J.head.getWorldScale(sc); out.jscale=+sc.x.toFixed(3);
 out.irisW=J.head.userData.irises.map(m=>{ const v=V(); m.getWorldPosition(v); return v.toArray().map(x=>+x.toFixed(2)); });
 return out; })));
await b.close(); })();
