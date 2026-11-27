const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m30_results.txt first block (throttle, delay, zero, lost, noengine, raf modes) and the poster-first design in PROGRESS.md.
const { chromium } = require('playwright');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms)); const mode=process.argv[2]||'base';
const URL='http://127.0.0.1:8765/proto.local.html';
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1500,height:900}}); const p=await ctx.newPage(); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200))); p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,160)); });
const out={mode};
const luma=async(file)=>{ await p.locator('#frame').screenshot({path:file,timeout:180000}); };
if(mode==='base'||mode==='throttle'||mode==='delay'){
  const client=await ctx.newCDPSession(p); if(mode==='throttle') await client.send('Emulation.setCPUThrottlingRate',{rate:6}); if(mode==='delay') await p.addInitScript(()=>{ window.__DELAY_GLB=6000; });
  const t0=Date.now(); await p.goto(URL,{waitUntil:'commit'}); await p.waitForSelector('#poster',{state:'attached'}); await wait(50);
  out.posterAtCommit=await p.evaluate(()=>({present:!!document.getElementById('poster'), text:document.getElementById('plText')?.textContent})); await p.waitForLoadState('domcontentloaded'); out.msToDomReady=Date.now()-t0; await p.screenshot({path:`bug_${mode}_poster.png`,timeout:180000});
  out.posterVisibleEarly=await p.evaluate(()=>{ const po=document.getElementById('poster'); return getComputedStyle(po).display!=='none' && getComputedStyle(po).opacity!=='0'; });
  await p.waitForFunction('window.__proto && window.__proto.PL && window.__proto.PL.live',null,{timeout:120000}).catch(()=>{}); out.live=await p.evaluate(()=>({fcp:Math.round(window.__proto.PL.fcp),firstFrame:Math.round(window.__proto.PL.frame),live:Math.round(window.__proto.PL.live),loop:window.__proto.Q.loop,errors:window.__proto.errors})); await wait(1500); await luma(`bug_${mode}_live.png`);
  out.noInput=true;
}
if(mode==='zero'){ // the page inside an iframe that starts at 0x0 and is resized later
  await p.setContent(`<body style="margin:0;background:#111"><iframe id="f" src="${URL}" style="width:0;height:0;border:0"></iframe></body>`); await wait(2500);
  const fr=p.frames().find(f=>f.url().includes('proto.local')); out.beforeResize=await fr.evaluate(()=>({poster:getComputedStyle(document.getElementById('poster')).display, frames:window.__proto?window.__proto.frames:null, live:window.__proto?window.__proto.PL.live:null}));
  await p.evaluate(()=>{ const f=document.getElementById('f'); f.style.width='1400px'; f.style.height='1700px'; }); await p.waitForFunction(()=>true); await wait(5000);
  out.afterResize=await fr.evaluate(()=>({frames:window.__proto.frames, live:Math.round(window.__proto.PL.live), canvasW:document.getElementById('gl').width, canvasH:document.getElementById('gl').height, posterGone:getComputedStyle(document.getElementById('poster')).display==='none'}));
  await p.screenshot({path:'bug_zero_after.png',timeout:180000});
}
if(mode==='lost'){
  await p.goto(URL,{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.PL.live',null,{timeout:120000}); await wait(1000);
  await p.evaluate(()=>{ const gl=document.getElementById('gl').getContext('webgl2')||document.getElementById('gl').getContext('webgl'); gl.getExtension('WEBGL_lose_context').loseContext(); }); await wait(1500);
  out.afterLoss=await p.evaluate(()=>({ctxLost:window.__proto.Q.ctxLost, posterDisplay:getComputedStyle(document.getElementById('poster')).display, text:document.getElementById('plText').textContent, reloadShown:!document.getElementById('plReload').hidden})); await luma('bug_lost.png');
}
if(mode==='noengine'){ await p.route('**/vendor/three.module.js',r=>r.abort()); await p.route('**/vendor/three.core.js',r=>r.abort()); await p.goto(URL,{waitUntil:'load'}); await wait(2500);
  out.engine=await p.evaluate(()=>({text:document.getElementById('plText').textContent, reload:!document.getElementById('plReload').hidden, display:getComputedStyle(document.getElementById('poster')).display})); await luma('bug_noengine.png'); }
if(mode==='raf'){ // requestAnimationFrame never fires until input
  await p.addInitScript(()=>{ const real=window.requestAnimationFrame.bind(window); let on=false; window.__rafOn=()=>{on=true;}; window.requestAnimationFrame=(cb)=>{ if(on) return real(cb); return 0; }; });
  await p.goto(URL,{waitUntil:'load'}); await wait(7000);
  out.rafBlocked=await p.evaluate(()=>({frames:window.__proto.frames, loop:window.__proto.Q.loop, live:Math.round(window.__proto.PL.live||0), errors:window.__proto.errors})); await luma('bug_raf.png'); }
out.logs=logs.slice(0,4); console.log(JSON.stringify(out));
const ERR=(await p.evaluate(()=>window.__proto?window.__proto.errors:[]).catch(()=>[])).filter(e=>!/watchdog/.test(e)); const M=out.mode; const noPageErr=!logs.some(l=>/^PAGEERROR/.test(l));
A.check(`tbug[${M}]: no uncaught page errors`, noPageErr, logs.slice(0,4));
if(['base','throttle','delay'].includes(M)){
  A.check(`tbug[${M}]: the poster is in the DOM at first commit with a status text`, out.posterAtCommit.present===true && (out.posterAtCommit.text||'').length>0, out.posterAtCommit);
  A.check(`tbug[${M}]: the page goes live with a first paint, a first frame and a live time`, !!out.live && out.live.fcp>0 && out.live.firstFrame>0 && out.live.live>0, out.live);
  A.check(`tbug[${M}]: the render loop is requestAnimationFrame or the documented timer fallback`, !!out.live && ['raf','timer'].includes(out.live.loop), out.live&&out.live.loop);
  A.check(`tbug[${M}]: the only page-recorded error is the documented watchdog notice`, !!out.live && out.live.errors.every(e=>/^watchdog/.test(e)), out.live&&out.live.errors);
}
if(M==='zero'){ A.check('tbug[zero]: after the iframe is resized the canvas has a size, frames render and the poster is gone', out.afterResize.frames>0 && out.afterResize.canvasW>0 && out.afterResize.canvasH>0 && out.afterResize.posterGone===true, out.afterResize); }
if(M==='lost'){ A.check('tbug[lost]: a lost graphics context shows the poster, says so and offers reload', out.afterLoss.ctxLost>=1 && out.afterLoss.posterDisplay==='block' && /graphics context lost/.test(out.afterLoss.text) && out.afterLoss.reloadShown===true, out.afterLoss); }
if(M==='noengine'){ A.check('tbug[noengine]: a blocked 3D engine shows the poster with a reload button and an honest message', out.engine.display==='block' && out.engine.reload===true && /Could not load the 3D engine/.test(out.engine.text), out.engine); }
if(M==='raf'){ A.check('tbug[raf]: with requestAnimationFrame blocked the watchdog falls back to the timer loop and frames still render', out.rafBlocked.loop==='timer' && out.rafBlocked.frames>0 && out.rafBlocked.errors.every(e=>/^watchdog/.test(e)), out.rafBlocked); }
if(M!=='noengine' && M!=='lost') A.check(`tbug[${M}]: the page recorded no error other than the watchdog notice`, ERR.length===0, ERR);
await b.close(); })();
