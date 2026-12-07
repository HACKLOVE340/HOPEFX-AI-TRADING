const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{fs.appendFileSync('m28_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,800));};
const A=require('./assert_helper.cjs');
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
const RES={test:'cards',reduced,slots,swap,size:{afterPlusPlus:s1,afterMinus:s2,scale},focus:foc,explain:ex,escape:esc,swapBack:back,catalogue:cat,errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))};
out(RES);
// Expected values come from m28_results.txt / PROGRESS.md M28; NOT re-run against a built page.
A.check('m28: five default card slots', JSON.stringify(RES.slots) === JSON.stringify(['presence','route','agents','risk','market']), RES.slots);
A.check('m28: swapping risk -> news retitles the panel and hides the 3D globe', RES.swap.type === 'news' && RES.swap.title === 'NEWS' && RES.swap.globeVisible === false, RES.swap);
A.check('m28: + + on the size group reaches XL', RES.size.afterPlusPlus === 'XL', RES.size);
A.check('m28: - steps back to L', RES.size.afterMinus === 'L', RES.size);
A.check('m28: XL card is drawn about 1.5x (1.4 to 1.6)', RES.size.scale >= 1.4 && RES.size.scale <= 1.6, RES.size.scale);
A.check('m28: focusing agents pulls the card to the camera (f >= 0.95, about 3.1 to 3.3 m)', RES.focus.focus === 'agents' && RES.focus.f >= 0.95 && RES.focus.distToCam >= 3.0 && RES.focus.distToCam <= 3.4, RES.focus);
A.check('m28: other cards are dimmed to 40% or less while one is focused', RES.focus.otherOpacity <= 0.4, RES.focus.otherOpacity);
A.check('m28: Explain shows SOURCE, rule and a sentence, and moves focus to Close', RES.explain.shown === true && /SOURCE:/.test(RES.explain.text) && /Rule:/.test(RES.explain.text) && RES.explain.focus === 'ceClose', RES.explain);
A.check('m28: Escape unfocuses and hides the explain region', RES.escape.focus === null && RES.escape.explainHidden === true && RES.escape.f <= 0.05, RES.escape);
A.check('m28: swapping back restores RISK and its 3D globe', RES.swapBack.title === 'RISK' && RES.swapBack.globeVisible === true, RES.swapBack);
A.check('m28: catalogue lists nine card types', RES.catalogue.length === 9, RES.catalogue.map(c=>c[0]));
A.check('m28: every card type has a source, a rule and an explanation', RES.catalogue.every(c=>c[1] === true), RES.catalogue.filter(c=>!c[1]).map(c=>c[0]));
A.check('m28: no page errors', Array.isArray(RES.errors) && RES.errors.length === 0, RES.errors);
await b.close(); A.finish(); })();
