const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m28_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,800));};
const reduced=process.argv[2]==='reduced'; const R=reduced?'reduced':'full'; const W=reduced?2500:7000;
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,2000));
const slots=await p.evaluate(()=>Object.keys(window.__proto.CARDS.slots));
// swap risk -> news via the select
await p.selectOption('#cardRows li[data-slot="risk"] select','news'); await new Promise(r=>setTimeout(r,800)); const swap=await p.evaluate(()=>{const X=window.__proto; const po=X.panelObjs.find(q=>q.def.id==='risk'); return {type:X.CARDS.slots.risk.type, title:po.def.title, globeVisible:po.globe.group.visible};});
// size via keyboard on market's size group
await p.focus('#cardRows li[data-slot="market"] .sizes button[aria-checked="true"]'); await p.keyboard.press('+'); await p.keyboard.press('+'); const s1=await p.evaluate(()=>window.__proto.CARDS.slots.market.size); await p.keyboard.press('-'); const s2=await p.evaluate(()=>window.__proto.CARDS.slots.market.size);
await p.keyboard.press('+'); await new Promise(r=>setTimeout(r,W)); const scale=await p.evaluate(()=>+window.__proto.panelObjs.find(q=>q.def.id==='market').group.scale.x.toFixed(2));
// focus agents
await p.click('#cardRows li[data-slot="agents"] button[aria-label^="Bring closer"]'); await new Promise(r=>setTimeout(r,W)); const foc=await p.evaluate(()=>{const X=window.__proto; const po=X.panelObjs.find(q=>q.def.id==='agents'); const other=X.panelObjs.find(q=>q.def.id==='route'); return {focus:X.CARDS.focus, f:+X.CARDS.slots.agents.f.toFixed(2), distToCam:+po.group.position.distanceTo(X.camera.position).toFixed(2), otherOpacity:+other.face.material.opacity.toFixed(2)};});
await p.locator('#frame').screenshot({path:`milestones/M28_focus_${R}.png`,timeout:180000});
// explain
await p.click('#cardRows li[data-slot="risk"] button[aria-label^="Explain"]'); const ex=await p.evaluate(()=>({shown:!document.getElementById('cardExplain').hidden, text:document.getElementById('ceBody').textContent.slice(0,200), focus:document.activeElement.id}));
await p.locator('#frame').screenshot({path:`milestones/M28_explain_${R}.png`,timeout:180000});
await p.keyboard.press('Escape'); await new Promise(r=>setTimeout(r,W)); const esc=await p.evaluate(()=>({focus:window.__proto.CARDS.focus, explainHidden:document.getElementById('cardExplain').hidden, f:+window.__proto.CARDS.slots.agents.f.toFixed(2)}));
// swap back
await p.selectOption('#cardRows li[data-slot="risk"] select','risk'); await new Promise(r=>setTimeout(r,1500)); const back=await p.evaluate(()=>{const X=window.__proto; const po=X.panelObjs.find(q=>q.def.id==='risk'); return {title:po.def.title, globeVisible:po.globe.group.visible};});
// every type has source + rule + explain
const cat=await p.evaluate(()=>Object.entries(window.__proto.CARD_TYPES).map(([k,T])=>[k,!!(T.source&&T.rule&&T.explain)]));
out({test:'cards',reduced,slots,swap,size:{afterPlusPlus:s1,afterMinus:s2,scale},focus:foc,explain:ex,escape:esc,swapBack:back,catalogue:cat,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
await b.close(); })();
