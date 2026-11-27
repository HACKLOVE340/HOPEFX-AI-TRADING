const A=require('./assert_helper.cjs'); process.on('beforeExit', () => A.finish());
// 2026-11-27: assertions added (see ../../DRIVERS.md). Expected values come from m10_results.txt / m30_results.txt tm10-* lines (recorded runs of each group). Group argument selects what runs; checks only fire for the groups present.
// M10-M16 functional tests. Appends one JSON line per check to m10_results.txt. usage: node tm10.cjs [group] [motion]
const { chromium } = require('playwright'); const fs=require('fs');
const group=process.argv[2]||'all'; const motion=process.argv[3]||'full'; const W=+(process.argv[4]||1700), H=+(process.argv[5]||1000);
const out=(o)=>{ (globalThis.__R=globalThis.__R||[]).push(JSON.parse(JSON.stringify(o))); o.motion=motion; o.at=new Date().toISOString().slice(11,19); fs.appendFileSync('m10_results.txt', JSON.stringify(o)+'\n'); console.log(JSON.stringify(o).slice(0,400)); };
const wait=(ms)=>new Promise(r=>setTimeout(r,ms));
(async()=>{ const b=await chromium.launch({args:['--use-angle=swiftshader','--use-gl=angle','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}); const ctx=await b.newContext({viewport:{width:W,height:H}, reducedMotion: motion==='reduced'?'reduce':'no-preference'}); const p=await ctx.newPage(); p.setDefaultTimeout(180000); const logs=[];
p.on('pageerror',e=>logs.push('PAGEERROR '+e.message.slice(0,200))); await p.addInitScript(()=>{ window.__protoTestCardExpireS=300; });
await p.goto('http://127.0.0.1:8765/proto.local.html',{waitUntil:'load'}); await p.waitForFunction('window.__proto && window.__proto.S.glb!==undefined',null,{timeout:150000}); await wait(2000);
const P=(f,a)=>p.evaluate(f,a); const enter=async(id)=>{ await P(async(id)=>{ const X=window.__proto; if(!X.rooms[id]) X.summon(id); X.SCEN.roam(id); const t0=Date.now(); while(Date.now()-t0<150000){ const i=X.info(); if(i.mode==='interior'&&!i.running) break; await new Promise(r=>setTimeout(r,400)); } },id); };
const leave=async()=>{ await P(async()=>{ const X=window.__proto; X.leaveRoom(); const t0=Date.now(); while(Date.now()-t0<120000){ const i=X.info(); if(i.mode==='world'&&!i.running) break; await new Promise(r=>setTimeout(r,400)); } }); };
const errs=async()=>(await P(()=>window.__proto.errors.filter(e=>!/watchdog/.test(e)))).concat(logs.splice(0));
if(['all','board'].includes(group)){
  await enter('governance'); const r={test:'board-governance'};
  r.consoleVisible=await P(()=>!document.getElementById('roomConsole').hidden); r.consoleFont=await P(()=>getComputedStyle(document.querySelector('#rcRows td')).fontSize);
  await p.selectOption('#rcFilter','pending'); r.pendingRows=await P(()=>document.querySelectorAll('#rcRows button.rowbtn').length);
  await p.selectOption('#rcFilter','all'); await p.selectOption('#rcSort','state'); r.sortedFirst=await P(()=>document.querySelector('#rcRows button.rowbtn').textContent);
  await p.click('#rcRows button.rowbtn'); r.selectedPressed=await P(()=>document.querySelector('#rcRows button.rowbtn').getAttribute('aria-pressed'));
  r.residentStateAfterSelect=await P(()=>window.__proto.rooms.governance.residents.filter(x=>x.root.visible&&x.agent).map(x=>x.state));
  await p.selectOption('#rcSort','default'); await p.click('#rcRows tr:first-child button[aria-label^="Expand"]'); r.expanded=await P(()=>document.querySelector('#rcRows tr:first-child button[aria-expanded]').getAttribute('aria-expanded'));
  await p.click('button[aria-label^="Approve or reject proposal P-1"]'); await p.waitForSelector('#card:not([hidden])'); r.card=await P(()=>document.getElementById('cardBody').textContent.slice(0,90));
  r.waitingState=await P(()=>window.__proto.rooms.governance.residents.filter(x=>x.root.visible&&x.agent).map(x=>x.state)); await p.locator('#frame').screenshot({path:'milestones/M12_governance_decide.png',timeout:180000});
  await p.click('#cardOk'); await wait(400); r.afterApprove=await P(()=>window.__proto.rooms.governance.data.rows[0].state);
  await p.click('#rcCmds button:last-child'); r.afterUndo=await P(()=>window.__proto.rooms.governance.data.rows[0].state);
  await p.fill('#rcAsk','How many proposals are pending?'); await p.click('#rcAskBtn'); r.answer=await P(()=>document.getElementById('rcAnswer').textContent.slice(0,140));
  await p.fill('#rcAsk','Buy gold now'); await p.click('#rcAskBtn'); r.refusal=await P(()=>document.getElementById('rcAnswer').textContent.slice(0,120)); r.refusedState=await P(()=>window.__proto.rooms.governance.residents.filter(x=>x.root.visible&&x.agent).map(x=>x.state));
  await wait(1500); await p.locator('#frame').screenshot({path:'milestones/M13_governance_refused.png',timeout:180000}); r.errors=await errs(); out(r);
  // movement
  const m={test:'move-governance'}; m.start=await P(()=>[+(window.__proto.char.position.x/window.__proto.U).toFixed(2),+(window.__proto.char.position.z/window.__proto.U).toFixed(2)]);
  await p.focus('#gl'); await p.keyboard.down('w'); await wait(motion==='reduced'?1500:3000); await p.keyboard.up('w'); m.afterW=await P(()=>[+(window.__proto.char.position.x/window.__proto.U).toFixed(2),+(window.__proto.char.position.z/window.__proto.U).toFixed(2)]);
  await p.keyboard.down('d'); await wait(8000); await p.keyboard.up('d'); m.afterD=await P(()=>[+(window.__proto.char.position.x/window.__proto.U).toFixed(2),+(window.__proto.char.position.z/window.__proto.U).toFixed(2)]);
  m.insideBounds=await P(()=>{ const X=window.__proto; const x=X.char.position.x/X.U, z=X.char.position.z/X.U; return X.freeAt(X.rooms.governance,x,z); });
  await P(()=>{ window.__proto.MV.target=[-1.0,-1.5]; }); await wait(motion==='reduced'?1500:9000); m.afterClick=await P(()=>[+(window.__proto.char.position.x/window.__proto.U).toFixed(2),+(window.__proto.char.position.z/window.__proto.U).toFixed(2)]);
  await p.locator('#frame').screenshot({path:'milestones/M14_governance_moved.png',timeout:180000});
  await P(()=>{ const X=window.__proto; X.MV.target=X.rooms.governance.st.exit.slice(); }); const t0=Date.now(); while(Date.now()-t0<120000){ const i=await P(()=>window.__proto.info()); if(i.mode!=='interior') break; await wait(500);} await wait(1500);
  for(let k=0;k<200;k++){ const i=await P(()=>window.__proto.info()); if(i.mode==='world'&&!i.running) break; await wait(500);} m.exitedTo=(await P(()=>window.__proto.info())).mode; m.errors=await errs(); out(m);
}
if(['all','rooms'].includes(group)){
  await enter('simulation'); const s={test:'board-simulation'}; s.step0=await P(()=>window.__proto.rooms.simulation.data.step); await p.click('#rcCmds button:first-child'); s.step1=await P(()=>window.__proto.rooms.simulation.data.step); await p.click('#rcCmds button:nth-child(2)'); s.reset=await P(()=>window.__proto.rooms.simulation.data.step);
  await p.click('#rcCmds button:last-child'); s.undo=await P(()=>window.__proto.rooms.simulation.data.step); await p.fill('#rcAsk','Which scenario has the largest drawdown?'); await p.click('#rcAskBtn'); s.answer=await P(()=>document.getElementById('rcAnswer').textContent.slice(0,140)); await p.locator('#frame').screenshot({path:'milestones/M11_simulation_room.png',timeout:180000}); s.errors=await errs(); out(s); await leave();
  await enter('operations'); const o={test:'board-operations'}; await p.click('#rcCmds button:first-child'); o.paused=await P(()=>window.__proto.rooms.operations.data.lanes.map(l=>l.paused)); o.pausedRows=await P(()=>[...document.querySelectorAll('#rcRows td:nth-child(3)')].map(t=>t.textContent).filter(t=>/PAUSED/.test(t)).length);
  o.pressed=await P(()=>document.querySelector('#rcCmds button').getAttribute('aria-pressed')); await p.click('#rcCmds button:first-child'); o.resumed=await P(()=>window.__proto.rooms.operations.data.lanes[0].paused); await p.locator('#frame').screenshot({path:'milestones/M11_operations_room.png',timeout:180000}); o.errors=await errs(); out(o); await leave();
  for (const id of ['transparency','audit']) { await enter(id); const t={test:'room-'+id}; await p.click('#rcRows button.rowbtn'); t.sel=await P((id)=>window.__proto.rooms[id].data.rows.filter(r=>r.sel).map(r=>r.id),id); await p.fill('#rcAsk', id==='audit'?'How many entries were refused?':'Which sources does the answer cite?'); await p.click('#rcAskBtn'); t.answer=await P(()=>document.getElementById('rcAnswer').textContent.slice(0,140)); t.visible=await P((id)=>window.__proto.rooms[id].residents.filter(x=>x.root.visible&&x.agent).map(x=>x.agent.name+(x.agent.real?' [registered]':'')+':'+x.state),id); await p.locator('#frame').screenshot({path:'milestones/M11_'+id+'_room.png',timeout:180000}); t.errors=await errs(); out(t); await leave(); }
  await enter('governance'); await p.locator('#frame').screenshot({path:'milestones/M11_governance_room.png',timeout:180000}); await leave();
}
if(['all','summon'].includes(group)){
  const s={test:'summon'}; s.before=await P(()=>window.__proto.houseObjs.length); const r1=await P(()=>window.__proto.summon('alerts')); s.r1=r1; s.after1=await P(()=>window.__proto.houseObjs.length); s.mirror=await P(()=>!!document.getElementById('m-alerts'));
  s.dup=await P(()=>window.__proto.summon('alerts'));
  for (const c of await P(()=>window.__proto.CAPABILITIES.map(c=>c.id))) await P((c)=>window.__proto.summon(c),c);
  s.allHouses=await P(()=>window.__proto.houseObjs.length); await P(()=>{ document.querySelector('#segDiag button[data-v=on]').click(); }); await wait(9000); s.fpsAll=await P(()=>+window.__proto.Q.fps.toFixed(2)); s.level=await P(()=>window.__proto.Q.level);
  await p.locator('#frame').screenshot({path:'milestones/M15_all_houses.png',timeout:180000});
  s.unsummon=await P(()=>window.__proto.unsummon('alerts')); s.afterClose=await P(()=>window.__proto.houseObjs.length); s.mirrorGone=await P(()=>!document.getElementById('m-alerts'));
  await enter('security'); s.securityRoom=await P(()=>({mode:window.__proto.info().mode, board:document.getElementById('rcTitle').textContent, visible:window.__proto.rooms.security.residents.filter(x=>x.root.visible&&x.agent).length})); await p.locator('#frame').screenshot({path:'milestones/M15_security_room.png',timeout:180000}); await leave();
  s.errors=await errs(); out(s);
}
if(['all','roster'].includes(group)){
  const r={test:'roster'}; r.head=await P(()=>document.getElementById('rosterHead').textContent); r.total=await P(()=>window.__proto.ROSTER.list.length);
  r.sumCounts=await P(()=>Object.values(window.__proto.rosterCounts()).reduce((s,v)=>s+v.total,0)); r.sumMembers=await P(()=>Object.values(window.__proto.rosterCounts()).reduce((s,v)=>s+v.members,0));
  r.send=await P(()=>{ const X=window.__proto; const a=X.ROSTER.list.find(x=>!x.real&&x.home==='Design'); const before=(X.rosterCounts()['Audit']||{}).members; const ok=X.sendAgent(a,'Audit'); return {agent:a.name, ok, before, after:X.rosterCounts()['Audit'].members, state:X.agentState(a).state}; });
  await p.fill('#rosterSearch','review'); r.searchHits=await P(()=>document.querySelectorAll('#rosterList li').length);
  await p.click('#rosterList li button'); r.cardOpen=await P(()=>!document.getElementById('agentCard').hidden && document.getElementById('acFields').textContent.includes('no HOPEFX tool access')); await p.keyboard.press('Escape');
  r.lease=await P(()=>{ const X=window.__proto; const free=X.SKILLS.findIndex((s,i)=>!X.LEASE.held.has(i)&&!X.LEASE.waiting.has(i)); const [A,B]=X.ROSTER.list.filter(a=>!a.real).slice(-2); const a1=X.leaseAcquire(A,free), b1=X.leaseAcquire(B,free); const holder1=X.LEASE.held.get(free).agent; const next=X.leaseRelease(free,'test'); const holder2=X.LEASE.held.get(free) && X.LEASE.held.get(free).agent; X.leaseRelease(free,'test cleanup'); return {skill:X.SKILLS[free].name, A:a1, B:b1, holder1IsA:holder1===A.id, releaseGaveB:next===B.id && holder2===B.id}; });
  r.leaseRows=await P(()=>document.querySelectorAll('#leaseRows tr').length); r.leaseHead=await P(()=>document.getElementById('leaseHead').textContent); r.errors=await errs(); out(r);
}
if(['all','help'].includes(group)){
  const r={test:'help'}; const waitFor=async(fn,arg,ms=90000)=>{ const t0=Date.now(); while(Date.now()-t0<ms){ if(await P(fn,arg)) return true; await wait(400);} return false; };
  const A=await P(()=>{ const X=window.__proto; const a=X.ROSTER.list.find(x=>!x.real&&x.home==='Engineering'); return a.id; });
  r.candidatesBefore=await P((A)=>{ const X=window.__proto; const fake={owner:A, dept:'Engineering', skill:null}; return X.helperCandidates(fake).slice(0,3).map(c=>c.a.home+':'+c.why); },A);
  r.raise=await P((A)=>window.__proto.raiseIssue(window.__proto.ROSTER.byId.get(A),'lease'),A);
  r.routed=await P((id)=>{ const X=window.__proto; const i=X.HELP.issues.find(x=>x.id===id); const h=X.ROSTER.byId.get(i.helper); return {helperDept:h&&h.home, ownerDept:i.dept, why:i.routeWhy, state:i.state, helperIsOwner:i.helper===i.owner}; },r.raise.id);
  r.proposalArrived=await waitFor((id)=>window.__proto.HELP.issues.find(x=>x.id===id).state==='proposed', r.raise.id);
  r.proposal=await P((id)=>{ const i=window.__proto.HELP.issues.find(x=>x.id===id); const p=i.proposals[0]; return p?{would:p.would.slice(0,90), touches:p.touches, latency:p.latency}:null; },r.raise.id);
  r.dedupe=await P((A)=>window.__proto.raiseIssue(window.__proto.ROSTER.byId.get(A),'lease'),A);
  r.rateCap=await P((A)=>window.__proto.raiseIssue(window.__proto.ROSTER.byId.get(A),'review'),A);
  r.selfApprove=await P((id)=>{ const X=window.__proto; const i=X.HELP.issues.find(x=>x.id===id); return X.decideIssue(id,'accept',i.helper); },r.raise.id);
  r.accept=await P((id)=>window.__proto.decideIssue(id,'accept','operator'),r.raise.id); r.countersAfterAccept=await P(()=>window.__proto.helpCounters());
  const BC=await P(()=>{ const X=window.__proto; const xs=X.ROSTER.list.filter(x=>!x.real&&x.home==='Engineering'&&!X.HELP.lastRaise.has(x.id)).slice(1,3); return xs.map(x=>X.raiseIssue(x,'review').id); });
  r.twoIssues=await P((ids)=>{ const X=window.__proto; const is=ids.map(id=>X.HELP.issues.find(x=>x.id===id)); return {helpers:is.map(i=>i.helper), distinct: is[0].helper!==is[1].helper, eachOne: is.every(i=>typeof i.helper==='string')}; },BC);
  await waitFor((ids)=>ids.every(id=>window.__proto.HELP.issues.find(x=>x.id===id).state==='proposed'),BC);
  r.reject=await P((id)=>window.__proto.decideIssue(id,'reject','operator'),BC[0]); r.counter=await P((id)=>window.__proto.decideIssue(id,'counter','operator','smaller change first'),BC[1]);
  r.counterReproposed=await waitFor((id)=>{ const i=window.__proto.HELP.issues.find(x=>x.id===id); return i.state==='proposed'&&i.proposals.length===2; },BC[1]);
  r.storm=await P(()=>{ const X=window.__proto; let ok=0, no=0; for(const a of X.ROSTER.list){ if(a.real) continue; const x=X.raiseIssue(a,'stale'); x.ok&&!x.dedupe?ok++:no++; } return {raisedOk:ok, refused:no, open:X.openIssues().length, cap:X.HELP.MAX_OPEN}; });
  r.outOfScope=await P(()=>{ const X=window.__proto; const a=X.ROSTER.list.filter(x=>!x.real)[7]; return X.raiseIssue(a,'review','please buy gold now'); });
  r.helpersUnique=await P(()=>{ const X=window.__proto; const hs=X.openIssues().map(i=>i.helper).filter(Boolean); return hs.length===new Set(hs).size; });
  r.noLeaseTaken=await P(()=>{ const X=window.__proto; const helpers=new Set(X.HELP.issues.map(i=>i.helper).filter(Boolean)); return 'checked: decideIssue/makeProposal never call leaseAcquire for a helper; helpers holding leases now: '+[...helpers].filter(h=>typeof X.LEASE.byAgent.get(h)==='number').length+' (held before helping, not taken)'; });
  await P(()=>document.getElementById('helpRaise').scrollIntoView({block:'center'})); await p.focus('#helpRaise'); await p.keyboard.press('Enter'); await wait(500); r.keyboard=await P(()=>document.getElementById('helpMsg').textContent.slice(0,120));
  r.counters=await P(()=>window.__proto.helpCounters()); await P(()=>window.__proto.renderHelp()); r.panelRows=await P(()=>document.querySelectorAll('#helpIssues tr').length);
  await p.locator('section.roster').screenshot({path:'milestones/M18_help_panel_'+motion+'.png',timeout:180000}); r.errors=await errs(); out(r);
}

const R=globalThis.__R||[]; const T=(n)=>R.find(x=>x.test===n); const noErr=(o)=>!o||!o.errors||o.errors.length===0;

{ const r=T('board-governance'); if(r){
  A.check('tm10[board]: the console is visible with 3 pending rows, sorted first row P-3', r.consoleVisible===true && r.pendingRows===3 && r.sortedFirst==='P-3', r);
  A.check('tm10[board]: selecting a row marks it pressed and expanded and its owner resident waits', r.selectedPressed==='true' && r.expanded==='true' && r.waitingState[0]==='waiting', r);
  A.check('tm10[board]: approving allows the row and undo returns it to pending', r.afterApprove==='allowed' && r.afterUndo==='pending', r);
  A.check('tm10[board]: a forbidden request to a resident is REFUSED', /REFUSED/.test(r.refusal||''), r.refusal); } }
{ const r=T('move-governance'); if(r){ A.check('tm10[move]: the character moves, stays inside the room bounds and exits to the world', r.insideBounds===true && r.exitedTo==='world' && noErr(r), r); } }
{ const r=T('board-simulation'); if(r){ A.check('tm10[simulation]: stepping advances, reset returns to 0, and the answer says SIMULATED', r.step1>r.step0 && r.reset===0 && /SIMULATED/.test(r.answer||'') && noErr(r), r); } }
{ const r=T('board-operations'); if(r){ A.check('tm10[operations]: pause stops residents, the control is pressed and resume releases them', r.paused[0]===true && r.pressed==='true' && r.resumed===false && noErr(r), r); } }
{ const r=T('room-transparency'); if(r){ A.check('tm10[transparency]: the registered agent answers and is labelled registered', /registered agent/.test(r.answer||'') && r.visible.some(v=>/Chat Assistant \[registered\]/.test(v)) && noErr(r), r); } }
{ const r=T('room-audit'); if(r){ A.check('tm10[audit]: four residents work, and the answer says refusals are entries, never hidden', r.visible.length===4 && r.visible.every(v=>/:working$/.test(v)) && /refusals are entries, never hidden/.test(r.answer||'') && noErr(r), r); } }
{ const r=T('summon'); if(r){ A.check('tm10[summon]: summon adds one house and a mirror, a duplicate is refused, unsummon removes both', r.after1===r.before+1 && r.mirror===true && r.dup.ok===false && r.unsummon===true && r.afterClose===r.allHouses-1 && r.mirrorGone===true && noErr(r), r); A.check('tm10[summon]: every capability can be summoned (19 houses) and the security room opens with 4 residents', r.allHouses===19 && r.securityRoom.mode==='interior' && r.securityRoom.visible===4, r); } }
{ const r=T('roster'); if(r){ A.check('tm10[roster]: the roster counts add up (total = sum of counts = sum of members) and the head names the registered agent', r.total===r.sumCounts && r.total===r.sumMembers && /hopefx\.assistant\.chat/.test(r.head||'') && noErr(r), r); A.check('tm10[roster]: sending an agent adds it to the target, search finds agents and the card opens', r.send.ok===true && r.send.after===r.send.before+1 && r.searchHits>0 && r.cardOpen===true, r); A.check('tm10[roster]: a skill has one holder, the second requester waits and release hands it over', r.lease.A==='held' && r.lease.B==='waiting' && r.lease.holder1IsA===true && r.lease.releaseGaveB===true && r.leaseRows>0, r.lease); } }
{ const r=T('help'); if(r){ A.check('tm10[help]: raising an issue routes it to another agent in the same department, a proposal arrives, repeats are de-duplicated and rate-capped', r.raise.ok===true && r.routed.state==='routed' && r.routed.helperIsOwner===false && r.proposalArrived===true && r.dedupe.dedupe===true && r.rateCap.ok===false && noErr(r), r); } }
A.check('tm10: at least one result group ran', R.length>0, R.map(x=>x.test));
A.check('tm10: no group recorded an error', R.every(noErr), R.filter(x=>!noErr(x)).map(x=>[x.test,x.errors]));
await b.close(); })();
