const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from dept_results.txt (interior mode, residents visible, registry card fields, toggle-off 0, governor level 2 hides residents).
// M6 department test. usage: node tdept.cjs [ids comma] [motion full|reduced]. Appends JSON lines to dept_results.txt as each step finishes.
const { chromium } = require('playwright'); const fs=require('fs');
const wait=(ms)=>new Promise(r=>setTimeout(r,ms)); const ids=(process.argv[2]||'simulation,governance,transparency,operations,audit').split(','); const motion=process.argv[3]||'full';
const out=(o)=>{ (globalThis.__R=globalThis.__R||[]).push(JSON.parse(JSON.stringify(o))); fs.appendFileSync('dept_results.txt', JSON.stringify(o)+'\n'); console.log(JSON.stringify(o)); };
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:1700,height:1000}, reducedMotion: motion==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[]; p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,300))); p.on('console',m=>{ if(m.type()==='error') logs.push(m.text().slice(0,200)); });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await wait(3000);
const info=()=>p.evaluate(()=>window.__proto.info());
for (const id of ids) {
  const r={ test:'dept', motion, id };
  await p.evaluate((id)=>window.__proto.SCEN.roam(id), id);
  let t0=Date.now(); while(Date.now()-t0<120000){ const i=await info(); if(i.mode==='interior' && !i.running) break; await wait(500); }
  const st=await p.evaluate(()=>{ const P=window.__proto; const room=P.rooms[P.activeRoom]; return { mode:P.S.mode, active:P.activeRoom, residents: room.residents.length, visible: room.residents.filter(x=>x.root.visible).length, names: room.residents.map(x=>x.def.name), words: room.residents.map(x=>x.lastWord), pos: room.residents.map(x=>[+x.root.position.x.toFixed(2),+x.root.position.z.toFixed(2)]), cardShown: !document.getElementById('agentCard').hidden, cardTitle: document.getElementById('acTitle').textContent }; });
  Object.assign(r, st); await p.evaluate(()=>{ document.getElementById('poster').style.display='none'; });
  await p.locator('#frame').screenshot({path:`milestones/M06_${id}_inside${motion==='reduced'?'_reduced':''}.png`, timeout:120000});
  await wait(2500); r.pos2 = await p.evaluate(()=>{ const P=window.__proto; return P.rooms[P.activeRoom].residents.map(x=>[+x.root.position.x.toFixed(2),+x.root.position.z.toFixed(2)]); }); r.words2 = await p.evaluate(()=>{ const P=window.__proto; return P.rooms[P.activeRoom].residents.map(x=>x.lastWord); });
  // keyboard path: focus the resident button in the text equivalent and press Enter
  const idx = await p.evaluate(()=>{ const P=window.__proto; return P.residents.indexOf(P.rooms[P.activeRoom].residents[1]); });
  await p.focus('#m-res-'+idx); await p.keyboard.press('Enter'); await wait(400);
  r.kbCard = await p.evaluate(()=>({ shown: !document.getElementById('agentCard').hidden, title: document.getElementById('acTitle').textContent, fields: [...document.querySelectorAll('#acFields dt')].map(x=>x.textContent), focusOnClose: document.activeElement && document.activeElement.id }));
  if (id===ids[0]) await p.locator('#frame').screenshot({path:`milestones/M06_card${motion==='reduced'?'_reduced':''}.png`, timeout:120000});
  await p.keyboard.press('Escape'); await wait(300); r.cardClosedByEsc = await p.evaluate(()=>document.getElementById('agentCard').hidden); r.focusBack = await p.evaluate(()=>document.activeElement && document.activeElement.id);
  await p.keyboard.press('Escape'); t0=Date.now(); while(Date.now()-t0<90000){ const i=await info(); if(i.mode==='world' && !i.running) break; await wait(500); }
  r.after = (await info()).mode; r.errors = await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))); r.logs=logs.splice(0); out(r);
}
// toggle off and governor
await p.click('#segRes button[data-v="off"]'); await p.evaluate(()=>window.__proto.SCEN.roam('audit')); let t0=Date.now(); while(Date.now()-t0<120000){ const i=await info(); if(i.mode==='interior' && !i.running) break; await wait(500); }
out({ test:'toggleOff', motion, visible: await p.evaluate(()=>{ const P=window.__proto; return P.rooms[P.activeRoom].residents.filter(x=>x.root.visible).length; }), sils: await p.evaluate(()=>window.__proto.houseObjs.flatMap(h=>h.windows).filter(w=>w.sil.visible).length) });
await p.click('#segRes button[data-v="on"]'); await p.evaluate(()=>window.__proto.applyQuality(2)); await wait(500);
out({ test:'governor2', motion, visible: await p.evaluate(()=>{ const P=window.__proto; return P.rooms[P.activeRoom].residents.filter(x=>x.root.visible).length; }), level: await p.evaluate(()=>window.__proto.Q.level), errors: await p.evaluate(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e))), logs });
const R=globalThis.__R||[]; const T=(n)=>R.find(x=>x.test===n); const noErr=(o)=>!o||!o.errors||o.errors.length===0;

const D=R.filter(x=>x.test==='dept');
for(const r of D){ A.check(`tdept[${r.id}]: the character enters the room, residents are visible, a card opens by keyboard and shows the registry fields, Escape closes it, and the walk back ends in the world`, r.mode==='interior' && r.active===r.id && r.visible>0 && r.cardShown===true && r.kbCard.shown===true && ['agent_id','purpose','owner','tier','allowed_tools','stop_condition'].every(f=>r.kbCard.fields.includes(f)) && r.cardClosedByEsc===true && r.after==='world' && r.errors.length===0, {id:r.id,mode:r.mode,visible:r.visible,kb:r.kbCard,esc:r.cardClosedByEsc,after:r.after,errors:r.errors}); }
{ const r=T('toggleOff'); if(r) A.check('tdept: switching residents off hides every resident and silhouette', r.visible===0 && r.sils===0, r); }
{ const r=T('governor2'); if(r) A.check('tdept: at performance level 2 residents are hidden without errors', r.visible===0 && r.level===2 && noErr(r), r); }
A.check('tdept: at least one room was exercised', D.length>0, D.length);
await b.close(); })();
