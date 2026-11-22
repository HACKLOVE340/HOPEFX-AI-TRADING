const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
const args=['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'];
(async()=>{
  const b=await chromium.launch({args});
  // desktop: pixel comparison against the approved picture
  let ctx=await b.newContext({viewport:{width:1700,height:1000}}); let p=await ctx.newPage(); const logs=[];
  p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); }); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(4500);
  const box=await p.locator('#frame').boundingBox();
  const buf=await p.screenshot({clip:box}); const b64=buf.toString('base64');
  const res=await p.evaluate(async(b64)=>{
    const load=(src)=>new Promise((r)=>{const i=new Image(); i.onload=()=>r(i); i.src=src;});
    const scene=await load('data:image/png;base64,'+b64); const pic=await load(document.querySelector('#ref').src);
    const W=160,H=90; const px=(img)=>{const c=document.createElement('canvas'); c.width=W; c.height=H; const g=c.getContext('2d'); g.drawImage(img,0,0,W,H); return g.getImageData(0,0,W,H).data;};
    const a=px(scene), b=px(pic); let s=0, sa=0, sb=0; const n=W*H; const ya=[],yb=[];
    for(let i=0;i<n;i++){ const ga=0.299*a[i*4]+0.587*a[i*4+1]+0.114*a[i*4+2], gb=0.299*b[i*4]+0.587*b[i*4+1]+0.114*b[i*4+2]; s+=Math.abs(ga-gb); sa+=ga; sb+=gb; ya.push(ga); yb.push(gb); }
    const ma=sa/n, mb=sb/n; let cov=0,va=0,vb=0; for(let i=0;i<n;i++){ cov+=(ya[i]-ma)*(yb[i]-mb); va+=(ya[i]-ma)**2; vb+=(yb[i]-mb)**2; }
    return { meanAbsDiff0to255: +(s/n).toFixed(1), meanLumaScene:+ma.toFixed(1), meanLumaPicture:+mb.toFixed(1), correlation:+(cov/Math.sqrt(va*vb)).toFixed(3) };
  },b64);
  console.log('PIXEL',JSON.stringify(res));
  await p.locator('#cmp').fill('50'); await p.waitForTimeout(300); await p.screenshot({path:'v_compare50.png',clip:box}); await ctx.close();
  // phone viewport
  ctx=await b.newContext({viewport:{width:430,height:900},deviceScaleFactor:1}); p=await ctx.newPage(); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3500);
  await p.click('#segVp button[data-v="phone"]'); await p.waitForTimeout(1500); const fb=await p.locator('#frame').boundingBox(); await p.locator('#frame').screenshot({path:'v_phone.png'});
  await p.click('#sExplain'); await p.waitForTimeout(5000); await p.locator('#frame').screenshot({path:'v_phone_explain.png'});
  console.log('PHONE', JSON.stringify({frame:fb, errors: await p.evaluate(()=>window.__proto.errors)})); await ctx.close();
  // 2D fallback
  ctx=await b.newContext({viewport:{width:1700,height:1000}}); p=await ctx.newPage(); p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200)));
  await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForTimeout(3000);
  await p.click('#segRender button[data-v="2d"]'); await p.waitForTimeout(800); await p.locator('#frame').screenshot({path:'v_2d.png'});
  await p.click('#fallback button >> nth=1'); await p.waitForTimeout(400); const open=await p.evaluate(()=>document.querySelector('#surface').open); await p.keyboard.press('Escape'); await p.waitForTimeout(300);
  await p.click('#sExplain'); await p.waitForTimeout(300); const live=await p.evaluate(()=>document.querySelector('#live').textContent);
  console.log('2D', JSON.stringify({dialogOpened:open, characterButtonMessage:live, errors: await p.evaluate(()=>window.__proto.errors)}));
  console.log(logs.join('\n')||'no console errors'); await b.close();
})();
