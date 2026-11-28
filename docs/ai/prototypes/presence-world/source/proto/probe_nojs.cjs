const { chromium } = require('playwright');
const A=require('./assert_helper.cjs');
// Built page to probe. The original run used a scratch path that no longer exists; pass PROTO_ARTIFACT_URL (file:// or http://).
const ART = process.env.PROTO_ARTIFACT_URL || 'file:///tmp/proto-work/artifact.html';
(async()=>{
  const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});
  // 1) JavaScript disabled: what does a viewer see before any script runs?
  const c1=await b.newContext({viewport:{width:1500,height:900},javaScriptEnabled:false}); const p1=await c1.newPage();
  await p1.goto(ART,{waitUntil:'load'});
  await p1.screenshot({path:'probe_nojs.png'});
  console.log('nojs text:', (await p1.evaluate(()=>document.body.innerText).catch(()=> '')).slice(0,120).replace(/\n/g,' | '));
  const nojsHtml = await p1.content();
  // PROGRESS.md: "JavaScript disabled PASS (poster)": with scripts off the viewer still gets a poster, not a blank page.
  A.check('nojs probe: the page loaded with JavaScript disabled and has body content', nojsHtml.length > 200, nojsHtml.length);
  A.check('nojs probe: a poster (image or poster element) is in the markup', /<img|poster/i.test(nojsHtml), nojsHtml.slice(0,200));
  // 2) Engine host unreachable: block unpkg, JS on
  const c2=await b.newContext({viewport:{width:1500,height:900}}); const p2=await c2.newPage();
  await p2.route('**/unpkg.com/**', r=>r.abort());
  const logs=[]; p2.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,120)));
  await p2.goto(ART,{waitUntil:'load'});
  await p2.waitForTimeout(17000); /* 2026-11-27: the page's own engine watchdog fires at 15 s */ await p2.screenshot({path:'probe_blocked.png'});
  console.log('blocked text:', (await p2.evaluate(()=>document.body.innerText)).replace(/\n/g,' | ').slice(0,300)); console.log(logs.join('\n')||'no page errors');
  const blockedText = (await p2.innerText('body')).replace(/\n/g,' | '); // 2026-11-27: not truncated; the 300-character cut hid the message behind the reviewer panel text
  await b.close();
  // PROGRESS.md: "engine blocked PASS (message + Reload)".
  A.check('blocked-engine probe: the page shows a message with a Reload control', /reload/i.test(blockedText), blockedText.slice(-300));
  A.check('blocked-engine probe: no uncaught page errors', logs.length === 0, logs);
  A.finish();
})();
