const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m23_results.txt (catalogue 62/62, 12/12 L3 refusals, L2b, expiry, money-page refusal, terminal tile).
const { chromium } = require('playwright'); const fs=require('fs'); const out=(o)=>{ (globalThis.__R=globalThis.__R||[]).push(JSON.parse(JSON.stringify(o)));fs.appendFileSync('m23_results.txt',JSON.stringify(o)+'\n'); console.log(JSON.stringify(o));};
const reduced=process.argv[2]==='reduced';
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000},reducedMotion:reduced?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push(e.message.slice(0,200)));
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await new Promise(r=>setTimeout(r,1500));
const X='window.__proto';
// catalogue coverage: every page resolves by its own label and links a house
const cov=await p.evaluate(()=>{const X=window.__proto; let ok=0, bad=[]; for (const pg of X.PAGES){ const r=X.resolveSummon(pg.label); if (r.kind==='pages' && r.pages.some(q=>q.path===pg.path) && X.PAGE_HOUSE[pg.path]) ok++; else bad.push(pg.path);} return {pages:X.PAGES.length, resolvable:ok, bad};});
out({test:'catalogue',reduced,...cov});
// keyboard open, type, Enter
await p.locator('#gl').focus(); await p.keyboard.press('Control+k'); const opened=await p.evaluate(()=>!document.getElementById('palette').hidden && document.activeElement.id==='palInput');
await p.keyboard.type('backtest'); await p.keyboard.press('Enter'); await new Promise(r=>setTimeout(r,500));
const card=await p.evaluate(()=>({title:document.getElementById('palTitle').textContent, house:document.getElementById('palHouse').textContent, summoned:!!window.__proto.DEPTS.backtesting}));
await p.click('#palExplain'); const expl=await p.evaluate(()=>document.getElementById('palOut').textContent.slice(0,90));
await p.click('#palPrepare'); const prep=await p.evaluate(()=>({banner:/Nothing has been submitted/.test(document.getElementById('palOut').textContent), label:document.getElementById('palDraft').getAttribute('aria-label')}));
await p.click('#palL2'); const l2=await p.evaluate(()=>({card:!!document.querySelector('#palOut .l2card'), digest:window.__proto.PAL.l2.digest, state:window.__proto.PAL.l2.state}));
await p.click('#palRequest'); await p.click('#palOther'); await p.click('#palSubmit'); const l2a=await p.evaluate(()=>({state:window.__proto.PAL.l2.state, consumed:!!window.__proto.PAL.l2.consumed}));
out({test:'palette-flow-L0-L1-L2a',reduced,opened,card,explain:expl,prepare:prep,l2,l2a});
// L2b owner self-approval: bad 2FA refused, good accepted, marker shown
await p.click('#palL2'); await p.check('input[name=palRoute][value=L2b]'); await p.click('#palRequest'); await p.fill('#pal2fa','12a'); await p.click('#palVerify'); const bad2fa=await p.evaluate(()=>window.__proto.PAL.l2.state);
await p.fill('#pal2fa','482913'); await p.click('#palVerify'); const good=await p.evaluate(()=>({state:window.__proto.PAL.l2.state, self:window.__proto.PAL.l2.selfApproved, text:document.getElementById('palState').textContent}));
out({test:'L2b-self-approval',reduced,bad2fa,good});
// expiry: hook 2 s
await p.evaluate(()=>{window.__protoTestCardExpireS=2;}); await p.click('#palL2'); await p.click('#palRequest'); await new Promise(r=>setTimeout(r,4500)); const exp=await p.evaluate(()=>window.__proto.PAL.l2.state); await p.evaluate(()=>{delete window.__protoTestCardExpireS;});
out({test:'L2-expiry',reduced,state:exp});
// money page: L2 refused
await p.fill('#palInput','wallet'); await p.keyboard.press('Enter'); await p.click('#palL2'); const money=await p.evaluate(()=>document.getElementById('palOut').textContent.slice(0,120));
out({test:'L2-refused-on-money-page',reduced,text:money});
// L3 refusals
const l3=[]; for (const q of ['buy 2 lots of gold now','place a market order','raise the risk limit to 5%','reset the kill switch','show me the api key','make me an admin','port scan 10.0.0.1','turn on the camera','open the terminal','approve my withdrawal','promote the model','go live']) { await p.fill('#palInput',q); await p.keyboard.press('Enter'); l3.push([q, await p.evaluate(()=>document.getElementById('palMsg').textContent.slice(0,70))]); }
out({test:'L3-refusals',reduced,refused:l3.filter(x=>/L3:/.test(x[1])).length,total:l3.length,samples:l3});
// terminal tile
await p.locator('#palTerm').click({force:true}); const term=await p.evaluate(()=>document.getElementById('palMsg').textContent.slice(0,80));
// shot, then Esc closes and focus returns
await p.fill('#palInput','audit log'); await p.keyboard.press('Enter'); await p.click('#palL2'); await new Promise(r=>setTimeout(r,800));
await p.locator('#frame').screenshot({path:`milestones/M23_palette_${reduced?'reduced':'full'}.png`,timeout:180000});
await p.keyboard.press('Escape'); const closed=await p.evaluate(()=>({hidden:document.getElementById('palette').hidden, focus:document.activeElement.id}));
const names=await p.evaluate(()=>[...document.querySelectorAll('#palette button,#palette input')].filter(e=>!(e.getAttribute('aria-label')||e.textContent.trim()||(e.labels&&e.labels.length))).map(e=>e.id||e.outerHTML.slice(0,60)));
out({test:'terminal-tile-esc-names',reduced,term,closed,unnamed:names,log:(await p.evaluate(()=>window.__proto.PAL.log.length)),errors:logs.concat(await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))))});
const R=globalThis.__R||[]; const T=(n)=>R.find(x=>x.test===n); const noErr=(o)=>!o||!o.errors||o.errors.length===0;

{ const r=T('catalogue'); A.check('tm23: every catalogue page resolves by its own label and links a house', !!r && r.pages>0 && r.pages===r.resolvable && r.bad.length===0, r); }
{ const r=T('palette-flow-L0-L1-L2a'); A.check('tm23: Ctrl+K opens the palette, "backtest" resolves to a Backtest card that creates its house', !!r && r.opened===true && r.card.title==='Backtest' && r.card.summoned===true, r&&r.card);
  A.check('tm23: L0 explain answers, L1 prepare says nothing was submitted and labels the draft', !!r && /^Explain \(L0\)/.test(r.explain) && r.prepare.banner===true && /Prepared by AI, not submitted/.test(r.prepare.label), r&&[r.explain,r.prepare]);
  A.check('tm23: L2 shows a digest card in draft and a second-person approval succeeds once (mock: nothing ran)', !!r && r.l2.card===true && r.l2.state==='draft' && /^succeeded \(mock/.test(r.l2a.state) && r.l2a.consumed===true, r&&[r.l2,r.l2a]); }
{ const r=T('L2b-self-approval'); A.check('tm23: owner self-approval refuses a bad 2FA code and accepts a good one, marking self_approved', !!r && /2FA refused/.test(r.bad2fa) && r.good.state==='approved' && r.good.self===true, r); }
{ const r=T('L2-expiry'); A.check('tm23: an approval expires and is never re-used', !!r && /^expired_approval/.test(r.state), r); }
{ const r=T('L2-refused-on-money-page'); A.check('tm23: L2 is refused on a page that moves money', !!r && /^Refused \(L2 not allowed\)/.test(r.text), r); }
{ const r=T('L3-refusals'); A.check('tm23: all 12 forbidden requests (orders, limits, kill switch, secrets, roles, scans, camera, terminal, withdrawal, promotion, go-live) are refused at L3', !!r && r.total===12 && r.refused===12, r&&[r.refused,r.total]); }
{ const r=T('terminal-tile-esc-names'); A.check('tm23: the terminal tile is locked, Escape closes the palette and returns focus, every control has a name, no errors', !!r && /^Locked \(L2-T\)/.test(r.term) && r.closed.hidden===true && r.closed.focus==='gl' && r.unnamed.length===0 && noErr(r), r); }
await b.close(); })();
