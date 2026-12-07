/* ---------- skills: separate from agents (never merged); ids and names only are embedded. Exclusive leases, MOCK. ---------- */
let SKILLS = [], SKILL_DEPTS = [];
try { const raw = JSON.parse(document.getElementById('skills-data').textContent); SKILL_DEPTS = raw.depts; for (const [plugin, items] of raw.plugins) for (const [name, di] of items) SKILLS.push({ id: plugin + ':' + name, name, plugin, dept: SKILL_DEPTS[di] }); } catch (e) { errors.push('skills: ' + e.message); }
(function attachOwn() { const own = (() => { try { return JSON.parse(document.getElementById('roster-own').textContent); } catch (e) { return {}; } })(); for (const a of ROSTER.list) a.own = own[a.id] || []; })();
const skillsOf = (a) => { if (a.real) return []; const own = a.own; if (own.length) return own; const d = a.sentTo || a.home; const same = []; for (let i = 0; i < SKILLS.length && same.length < 3; i++) if (SKILLS[i].dept === d) same.push(i); return same; }; // own-plugin skills first, else the department's
const LEASE = { held: new Map(), waiting: new Map(), byAgent: new Map(), log: [] }; // skillIdx -> {agent, since}; skillIdx -> [agentId...]; agentId -> skillIdx | {wait}
function leaseAcquire(a, si) { const h = LEASE.held.get(si); if (!h) { LEASE.held.set(si, { agent: a.id, since: clockText() }); LEASE.byAgent.set(a.id, si); return 'held'; } if (h.agent === a.id) return 'held';
  const q = LEASE.waiting.get(si) || []; if (!q.includes(a.id)) q.push(a.id); LEASE.waiting.set(si, q); LEASE.byAgent.set(a.id, { wait: si }); return 'waiting'; }
function leaseRelease(si, why = 'released') { const h = LEASE.held.get(si); if (!h) return null; LEASE.held.delete(si); LEASE.byAgent.delete(h.agent); LEASE.log.push(clockText() + ' ' + SKILLS[si].name + ' ' + why + ' by ' + h.agent);
  const q = LEASE.waiting.get(si) || []; const next = q.shift(); if (q.length) LEASE.waiting.set(si, q); else LEASE.waiting.delete(si); if (next) { LEASE.held.set(si, { agent: next, since: clockText() }); LEASE.byAgent.set(next, si); } return next || null; }
function leaseReassign(si, agentId) { const h = LEASE.held.get(si); const q = (LEASE.waiting.get(si) || []).filter((x) => x !== agentId); if (h) { LEASE.byAgent.delete(h.agent); } LEASE.held.set(si, { agent: agentId, since: clockText() }); LEASE.byAgent.set(agentId, si); if (q.length) LEASE.waiting.set(si, q); else LEASE.waiting.delete(si); return true; }
function leaseDrop(a) { const v = LEASE.byAgent.get(a.id); if (v == null) return; if (typeof v === 'number') leaseRelease(v, 'released (work ended)'); else { const q = (LEASE.waiting.get(v.wait) || []).filter((x) => x !== a.id); if (q.length) LEASE.waiting.set(v.wait, q); else LEASE.waiting.delete(v.wait); LEASE.byAgent.delete(a.id); } }
function leaseTick() { // deterministic: agents in id-hash order; a working agent takes its first free own skill, else waits for its first one
  const order = ROSTER.list.slice().sort((x, y) => x.h - y.h);
  for (const a of order) { const s = agentState(a); if (s.state !== 'working') { leaseDrop(a); continue; } const cur = LEASE.byAgent.get(a.id); if (typeof cur === 'number') continue;
    const sk = skillsOf(a); if (!sk.length) continue; const free = sk.find((si) => !LEASE.held.has(si)); if (free != null) { if (cur && cur.wait != null) leaseDrop(a); leaseAcquire(a, free); } else if (!cur) leaseAcquire(a, sk[0]); }
}
const agentWait = (a) => { const v = LEASE.byAgent.get(a.id); return v && typeof v === 'object' ? SKILLS[v.wait].name : null; };
const agentSkill = (a) => { const v = LEASE.byAgent.get(a.id); return typeof v === 'number' ? SKILLS[v].name : null; };

/* ---------- roster and skills panel (reviewer area): search, counts per department, cards, send, lease table ---------- */
const RP = { q: '', dept: 'all', state: 'all', shown: 40, lq: '' };
function renderRosterCounts() {
  const tb = $('#rosterCounts'); if (!tb) return; const c = rosterCounts(); tb.replaceChildren();
  const depts = [...new Set(ROSTER.list.map((a) => a.home))].sort();
  for (const k of depts) { const v = c[k] || { working: 0, resting: 0, moving: 0, members: 0 }; const hid = houseOfDept(k); const tr = document.createElement('tr');
    for (const txt of [k, String(v.members), String(v.working), String(v.resting), String(v.moving), hid ? DEPTS[hid].word : 'no house: Summon ' + k]) { const td = document.createElement('td'); td.textContent = txt; tr.appendChild(td); } tb.appendChild(tr); }
  const tot = ROSTER.list.length; $('#rosterHead').textContent = (tot - 1) + ' agents + ' + SKILLS.length.toLocaleString('en-US') + ' skills (separate counts) · plus 1 registered HOPEFX agent (hopefx.assistant.chat) · day clock ' + clockText() + (S.motion === 'reduced' ? ' (paused: reduced motion)' : ROSTER.paused ? ' (paused)' : ' (simulated)');
  const un = SKILLS.filter((s) => s.dept === 'Unassigned').length; $('#skillsNote').textContent = un + ' of ' + SKILLS.length.toLocaleString('en-US') + ' skills have no department (Unassigned): skill department assignment is weak. Only skill ids and names are embedded (descriptions left out to keep the page small).';
}
function renderRosterList() {
  const ul = $('#rosterList'); if (!ul) return; const q = RP.q.toLowerCase(); ul.replaceChildren();
  const all = ROSTER.list.filter((a) => (RP.dept === 'all' || (a.sentTo || a.home) === RP.dept) && (!q || a.name.toLowerCase().includes(q) || a.id.toLowerCase().includes(q)) && (RP.state === 'all' || agentState(a).state === RP.state || (RP.state === 'waiting' && agentWait(a))));
  const homes = [...new Set(ROSTER.list.map((a) => a.home))].sort();
  for (const a of all.slice(0, RP.shown)) { const s = agentState(a); const li = document.createElement('li'); const st = STATE_BADGE[s.state] || STATE_BADGE.idle; const w = agentWait(a), sk = agentSkill(a);
    const sp = document.createElement('span'); sp.textContent = a.name + ' · ' + (a.sentTo || a.home) + ' · ' + st[0] + ' ' + st[1] + (w ? ' (waiting for skill ' + w + ')' : sk ? ' (holds skill ' + sk + ')' : '') + ' · ' + (a.real ? 'registered HOPEFX agent' : 'external plugin agent, MOCK');
    const cb = document.createElement('button'); cb.type = 'button'; cb.className = 'mini'; cb.textContent = 'Card'; cb.setAttribute('aria-label', 'Agent card for ' + a.name); cb.addEventListener('click', () => openAgentCard(a, cb));
    const sel = document.createElement('select'); sel.setAttribute('aria-label', 'Department to send ' + a.name + ' to'); sel.append(...homes.map((h) => { const o = document.createElement('option'); o.value = h; o.textContent = h + (houseOfDept(h) ? '' : ' (no house)'); o.selected = h === (a.sentTo || a.home); return o; }));
    const sb = document.createElement('button'); sb.type = 'button'; sb.className = 'mini'; sb.textContent = 'Send'; sb.setAttribute('aria-label', 'Send ' + a.name + ' to the chosen department (mock move)'); sb.disabled = !!a.real; sb.addEventListener('click', () => { if (!sendAgent(a, sel.value)) say(a.name + ' is already in ' + sel.value + '.'); });
    li.append(sp, cb, sel, sb); ul.appendChild(li); }
  $('#rosterShown').textContent = 'Showing ' + Math.min(RP.shown, all.length) + ' of ' + all.length + ' matching agents.'; $('#rosterMore').hidden = all.length <= RP.shown;
}
function renderLeases() {
  const tb = $('#leaseRows'); if (!tb) return; tb.replaceChildren(); const q = RP.lq.toLowerCase(); let n = 0;
  const ids = [...new Set([...LEASE.held.keys(), ...LEASE.waiting.keys()])].sort((a, b) => (LEASE.waiting.get(b) || []).length - (LEASE.waiting.get(a) || []).length || a - b);
  for (const si of ids) { const h = LEASE.held.get(si), wq = LEASE.waiting.get(si) || []; const sk = SKILLS[si]; if (q && !sk.name.toLowerCase().includes(q) && !(h && h.agent.toLowerCase().includes(q))) continue; if (++n > 25) break;
    const tr = document.createElement('tr'); const nm = (id) => (ROSTER.byId.get(id) || { name: id }).name;
    for (const txt of [sk.name, h ? nm(h.agent) : '(free)', h ? h.since : '', wq.length ? wq.map(nm).join(', ') : '—']) { const td = document.createElement('td'); td.textContent = txt; tr.appendChild(td); }
    const td = document.createElement('td'); const rb = document.createElement('button'); rb.type = 'button'; rb.className = 'mini'; rb.textContent = 'Release'; rb.disabled = !h; rb.setAttribute('aria-label', 'Release skill ' + sk.name + (wq.length ? ' (next waiter takes it)' : ''));
    rb.addEventListener('click', () => { const nx = leaseRelease(si, 'released by the operator'); renderLeases(); renderRosterList(); consoleRefresh(); say('Released ' + sk.name + (nx ? '; ' + nm(nx) + ' now holds it.' : '.') + ' Mock.'); });
    td.appendChild(rb); if (wq.length) { const rs = document.createElement('button'); rs.type = 'button'; rs.className = 'mini'; rs.textContent = 'Give to ' + nm(wq[0]); rs.setAttribute('aria-label', 'Reassign ' + sk.name + ' to ' + nm(wq[0]) + ' (mock)'); rs.addEventListener('click', () => { const prev = h && h.agent; leaseReassign(si, wq[0]); if (prev) { const pa = ROSTER.byId.get(prev); if (pa) leaseAcquire(pa, si); } renderLeases(); renderRosterList(); say('Reassigned ' + sk.name + '. Mock.'); }); td.appendChild(rs); }
    tr.appendChild(td); tb.appendChild(tr); }
  const waiting = [...LEASE.waiting.values()].reduce((s, q) => s + q.length, 0); $('#leaseHead').textContent = LEASE.held.size + ' skills held, ' + waiting + ' agents waiting for a skill (one holder per skill; MOCK).';
}
function consoleRefresh() { if (activeRoom && S.mode === 'interior') { for (const R of rooms[activeRoom].residents) if (R.agent) R.wait = agentWait(R.agent); renderConsoleResidents(); } }
function initRosterPanel() {
  const ds = $('#rosterDept'); ds.append(...['all'].concat([...new Set(ROSTER.list.map((a) => a.home))].sort()).map((d) => { const o = document.createElement('option'); o.value = d; o.textContent = d; return o; }));
  $('#rosterSearch').addEventListener('input', (e) => { RP.q = e.target.value; RP.shown = 40; renderRosterList(); });
  ds.addEventListener('change', (e) => { RP.dept = e.target.value; RP.shown = 40; renderRosterList(); });
  $('#rosterState').addEventListener('change', (e) => { RP.state = e.target.value; RP.shown = 40; renderRosterList(); });
  $('#rosterMore').addEventListener('click', () => { RP.shown += 40; renderRosterList(); });
  $('#leaseSearch').addEventListener('input', (e) => { RP.lq = e.target.value; renderLeases(); });
  $('#rosterPause').addEventListener('click', () => { ROSTER.paused = !ROSTER.paused; $('#rosterPause').setAttribute('aria-pressed', String(ROSTER.paused)); $('#rosterPause').textContent = ROSTER.paused ? 'Resume day clock' : 'Pause day clock'; renderRosterCounts(); });
  leaseTick(); renderRosterCounts(); renderRosterList(); renderLeases();
  setInterval(() => { if (document.hidden) return; const v = ROSTER.ver; if (RP.lastVer !== v) { RP.lastVer = v; leaseTick(); renderRosterCounts(); renderLeases(); if (!document.activeElement || !$('#rosterList').contains(document.activeElement)) renderRosterList(); consoleRefresh(); } }, 1000);
}
/* ---------- the agent card: AgentSpec field names; roster agents are external and MOCK ---------- */
let agentCardOpener = null;
const AC_CORE = ['agent_id', 'tier', 'allowed_tools', 'status'];
function setCardExpanded(on) { const el = $('#agentCard'); el.classList.toggle('collapsed', !on); const b = $('#acMore'); b.setAttribute('aria-expanded', String(on)); b.textContent = on ? 'Fewer fields' : 'All 12 fields'; }
function openAgentCard(x, trigger, focus = true, expanded = !!trigger) {
  const a = x && x.agent ? x.agent : x; if (!a) return; const sp = agentSpecOf(a); const el = $('#agentCard'); $('#acTitle').textContent = a.name + ' · ' + (a.sentTo || a.home);
  const dl = $('#acFields'); dl.replaceChildren();
  for (const k of ['agent_id', 'purpose', 'owner', 'model_route', 'allowed_tools', 'tier', 'max_budget', 'timeout_seconds', 'memory_policy', 'stop_condition', 'version', 'status']) { const dt = document.createElement('dt'); dt.textContent = k; const dd = document.createElement('dd'); dd.textContent = Array.isArray(sp[k]) ? (sp[k].length ? sp[k].join(', ') + ' (all READ_ONLY)' : 'none (no HOPEFX tool access)') : String(sp[k]); if (AC_CORE.includes(k)) { dt.className = 'core'; dd.className = 'core'; } dl.append(dt, dd); }
  const sk = skillsOf(a); const held = agentSkill(a), w = agentWait(a);
  $('#acNote').textContent = (a.real ? 'Registered in HOPEFX (ai/agent/specs/chat.py); the values shown are not live. ' : 'From proto/roster: an external plugin agent, MOCK in this prototype, with no HOPEFX tool access. ') + 'Skills: ' + (sk.length ? sk.length + ' own-plugin skill(s) listed first, any skill may be used' : 'none of its own') + (held ? '; holds ' + held : '') + (w ? '; waiting for ' + w : '') + '. Day state: ' + agentState(a).state + ' (' + agentState(a).why + ').';
  setCardExpanded(expanded); agentCardOpener = trigger || null; el.hidden = false; if (focus) $('#acClose').focus({ preventScroll: true }); say('Agent card: ' + a.name + (a.real ? ', registered agent, read-only.' : ', external plugin agent, mock, no HOPEFX tool access.'));
}
function closeAgentCard() { const el = $('#agentCard'); if (el.hidden) return; el.hidden = true; if (agentCardOpener && agentCardOpener.isConnected) agentCardOpener.focus({ preventScroll: true }); agentCardOpener = null; }
