const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
// usage: node t7.cjs <tag> [walk]
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
const tag=process.argv[2]||'x'; const mode=process.argv[3]||'';
(async()=>{
  const b=await chromium.launch({args}); const ctx=await b.newContext({viewport:{width:1700,height:1000}}); const p=await ctx.newPage(); const logs=[];
  p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(4500);
  const box=await p.locator('#frame').boundingBox();
  if(mode==='walk'){ await p.evaluate(()=>{ const P=window.__proto; P.C.mover={x:0,z:3.6,speed:2.0,res(){},rej(){}}; }); await p.waitForTimeout(1300); }
  const buf=await p.screenshot({clip:box}); require('fs').writeFileSync(`f_${tag}_full.png`,buf);
  await p.screenshot({path:`f_${tag}_torso.png`,clip:{x:box.x+box.width*0.36,y:box.y+box.height*0.02,width:box.width*0.28,height:box.height*0.5}});
  await p.screenshot({path:`f_${tag}_figure.png`,clip:{x:box.x+box.width*0.3,y:box.y,width:box.width*0.4,height:box.height*0.85}});
  const res=await p.evaluate(async(b64)=>{
    const load=(src)=>new Promise((r)=>{const i=new Image(); i.onload=()=>r(i); i.src=src;});
    const scene=await load('data:image/png;base64,'+b64); const pic=await load(document.querySelector('#ref').src);
    const W=160,H=90; const px=(img)=>{const c=document.createElement('canvas'); c.width=W; c.height=H; const g=c.getContext('2d'); g.drawImage(img,0,0,W,H); return g.getImageData(0,0,W,H).data;};
    const a=px(scene), b=px(pic); let s=0,sa=0,sb=0; const n=W*H; const ya=[],yb=[]; let mxa=0;
    for(let i=0;i<n;i++){ const ga=0.299*a[i*4]+0.587*a[i*4+1]+0.114*a[i*4+2], gb=0.299*b[i*4]+0.587*b[i*4+1]+0.114*b[i*4+2]; s+=Math.abs(ga-gb); sa+=ga; sb+=gb; ya.push(ga); yb.push(gb); }
    const ma=sa/n, mb=sb/n; let cov=0,va=0,vb=0; for(let i=0;i<n;i++){ cov+=(ya[i]-ma)*(yb[i]-mb); va+=(ya[i]-ma)**2; vb+=(yb[i]-mb)**2; }
    return { MAD:+(s/n).toFixed(1), lumaScene:+ma.toFixed(1), lumaPicture:+mb.toFixed(1), corr:+(cov/Math.sqrt(va*vb)).toFixed(3) };
  },buf.toString('base64'));
  console.log(tag,JSON.stringify(res), logs.join('|')||'no console errors'); await b.close();
})();
