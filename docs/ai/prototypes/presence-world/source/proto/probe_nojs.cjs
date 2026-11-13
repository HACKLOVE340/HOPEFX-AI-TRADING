const { chromium } = require('playwright');
(async()=>{
  const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});
  // 1) JavaScript disabled: what does a viewer see before any script runs?
  const c1=await b.newContext({viewport:{width:1500,height:900},javaScriptEnabled:false}); const p1=await c1.newPage();
  await p1.goto('file:///tmp/claude-0/-home-user/11bd392d-38f3-5ffa-8945-97f509b545e3/scratchpad/proto/artifact.html',{waitUntil:'load'});
  await p1.screenshot({path:'probe_nojs.png'});
  console.log('nojs text:', (await p1.evaluate(()=>document.body.innerText).catch(()=> '')).slice(0,120).replace(/\n/g,' | '));
  // 2) Engine host unreachable: block unpkg, JS on
  const c2=await b.newContext({viewport:{width:1500,height:900}}); const p2=await c2.newPage();
  await p2.route('**/unpkg.com/**', r=>r.abort());
  const logs=[]; p2.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,120)));
  await p2.goto('file:///tmp/claude-0/-home-user/11bd392d-38f3-5ffa-8945-97f509b545e3/scratchpad/proto/artifact.html',{waitUntil:'load'});
  await p2.waitForTimeout(4000); await p2.screenshot({path:'probe_blocked.png'});
  console.log('blocked text:', (await p2.evaluate(()=>document.body.innerText)).replace(/\n/g,' | ').slice(0,300)); console.log(logs.join('\n')||'no page errors');
  await b.close();
})();
