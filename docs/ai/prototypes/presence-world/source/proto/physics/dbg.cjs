const A=require('../assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// TODO: no assertions yet. The logged observations below must become A.check(...) calls with expected values taken from
// PROGRESS.md / the matching m*_results.txt. Until then this driver exits 1 ("zero checks ran") when it ends, on purpose,
// so it cannot be read as a pass. Added 2026-11-22; no expectation was invented.
const { chromium } = require('playwright');
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const p=await b.newPage();
p.on('pageerror',e=>console.log('PAGEERROR',e.message));
await p.goto('http://127.0.0.1:8765/physics/test.html'); await p.waitForFunction('window.T&&window.T.ready',null,{timeout:120000});
console.log(JSON.stringify(await p.evaluate(()=>{ const T=window.T; const ch=T.sm.chains[0]; const r=(v)=>v.toArray().map(x=>+x.toFixed(3)); const out=[]; T.state.walk=1; T.sm.reset();
  for(let i=0;i<60;i++){ T.group.position.x+=0.025; T.advance(1/60); if(i%10===0||i===59) out.push({i,gx:+T.group.position.x.toFixed(3),root:r(ch.nodes[0].pose),n1pose:r(ch.nodes[1].pose),n1pos:r(ch.nodes[1].pos),n3pose:r(ch.nodes[3].pose),n3pos:r(ch.nodes[3].pos),rest:ch.nodes.map(n=>+n.restLen.toFixed(3)),ready:ch.ready}); }
  return out; })));
await b.close(); })();
