/* ---------- the agent roster: real names from proto/roster, a simulated daily cycle, aggregate counts ---------- */
const ROSTER_DEPT_HOUSE = { Simulation: 'simulation', 'Model Governance': 'governance', Transparency: 'transparency', Operations: 'operations', Audit: 'audit' };
for (const c of CAPABILITIES) for (const r of c.roster) ROSTER_DEPT_HOUSE[r] = c.id;
let ROSTER_RAW = []; try { ROSTER_RAW = JSON.parse(document.getElementById('roster-data').textContent); } catch (e) { errors.push('roster: ' + e.message); }
const hashStr = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
const AG = ROSTER_RAW.map((a) => ({ id: a.id, name: a.name, dept: a.dept, desc: a.desc || '', plugin: String(a.id).split(':')[0], real: false, h: hashStr(a.id), home: a.dept, sentTo: null, sentAt: 0, note: '' }));
AG.unshift(Object.assign({ plugin: 'hopefx', h: 1, home: 'Transparency', sentTo: null, sentAt: 0, note: '' }, CHAT_AGENT));
const ROSTER = { list: AG, byId: new Map(AG.map((a) => [a.id, a])), clockMin: 9 * 60 + 20, paused: false, lastTick: 0, ver: 0 };
const deptOfHouse = (hid) => Object.keys(ROSTER_DEPT_HOUSE).filter((k) => ROSTER_DEPT_HOUSE[k] === hid);
const houseOfDept = (dept) => { const hid = ROSTER_DEPT_HOUSE[dept]; return hid && DEPTS[hid] ? hid : null; };
/* deterministic day: shift start/end, lunch, and for one agent in five a collaboration visit to another housed department */
function agentState(a, m = ROSTER.clockMin) {
  const home = a.sentTo || a.home; const start = 8 * 60 + (a.h % 120), end = 17 * 60 + ((a.h >>> 7) % 150), lunch = 12 * 60 + ((a.h >>> 3) % 60);
  if (a.sentTo && m - a.sentAt < 20 && m >= a.sentAt) return { state: 'moving', where: a.sentTo, why: 'sent by the operator (mock move)' };
  if (m < start || m >= end) return { state: 'resting', where: home, why: 'off shift' };
  if (m >= lunch && m < lunch + 45) return { state: 'resting', where: home, why: 'break in the lounge' };
  if (!a.real && !a.sentTo && a.h % 5 === 0) {
    const housed = Object.keys(DEPTS); const other = housed[(a.h >>> 5) % housed.length]; const od = deptOfHouse(other)[0] || DEPTS[other].word;
    const c0 = 14 * 60 + ((a.h >>> 9) % 90);
    if (od !== home && houseOfDept(home)) { if (m >= c0 && m < c0 + 20) return { state: 'moving', where: od, why: 'going to collaborate with ' + DEPTS[other].word };
      if (m >= c0 + 20 && m < c0 + 80) return { state: 'working', where: od, why: 'visiting ' + DEPTS[other].word + ' to collaborate', visiting: true };
      if (m >= c0 + 80 && m < c0 + 100) return { state: 'moving', where: home, why: 'returning home' }; }
  }
  return { state: 'working', where: home, why: 'at a station' };
}
function rosterCounts() {
  const out = {}; for (const a of ROSTER.list) { const s = agentState(a); const k = s.where; out[k] = out[k] || { working: 0, resting: 0, moving: 0, total: 0, members: 0 }; out[k][s.state]++; out[k].total++; const hm = a.sentTo || a.home; out[hm] = out[hm] || { working: 0, resting: 0, moving: 0, total: 0, members: 0 }; out[hm].members++; }
  return out;
}
const clockText = () => { const m = Math.floor(ROSTER.clockMin) % 1440; return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0'); };
function tickRoster(now) { // one simulated hour every 15 s; paused under reduced motion (states then stay as they are)
  if (!ROSTER.lastTick) ROSTER.lastTick = now; const dtS = (now - ROSTER.lastTick) / 1000; ROSTER.lastTick = now;
  if (ROSTER.paused || S.motion === 'reduced' || document.hidden) return;
  const before = Math.floor(ROSTER.clockMin / 10); ROSTER.clockMin = (ROSTER.clockMin + dtS * 4) % 1440;
  if (Math.floor(ROSTER.clockMin / 10) !== before) { ROSTER.ver++; if (activeRoom) assignBodies(activeRoom); renderRosterCounts(); }
}
function sendAgent(a, dept) { // MOCK move: the agent's department changes for this page only; counts and the visible room follow
  if (!dept || dept === (a.sentTo || a.home)) return false; const prev = a.sentTo || a.home;
  a.sentTo = dept === a.home ? null : dept; a.sentAt = ROSTER.clockMin; ROSTER.ver++;
  ROSTER.log = (ROSTER.log || []).concat({ id: a.id, from: prev, to: dept, at: clockText() }).slice(-20);
  if (activeRoom) assignBodies(activeRoom); renderRosterCounts(); renderRosterList();
  note('Roster', 'Send ' + a.name + ' to ' + dept, 'Counts updated', 'In place', 'Mock move only: it changes this page and nothing else. Undo by sending the agent back.');
  say(a.name + ' sent to ' + dept + '. Mock move.'); return true;
}
function agentSpecOf(a) { // AgentSpec field names; roster agents are external plugin agents with no HOPEFX tool access
  if (a.real) return { agent_id: a.id, purpose: a.desc, owner: 'platform:assistant', model_route: 'gateway:reasoning', allowed_tools: ['assistant.market_chart', 'assistant.risk_status', 'assistant.account_balance', 'assistant.platform_status', 'assistant.recent_incidents'], tier: 'READ_ONLY', max_budget: 3, timeout_seconds: 600, memory_policy: 'session', stop_condition: 'final answer, or the tool-call budget is spent', version: '1', status: 'approved (registered in HOPEFX; values shown here are not live)' };
  return { agent_id: a.id, purpose: a.desc || '(no description in the plugin)', owner: 'external plugin ' + a.plugin, model_route: 'none in HOPEFX', allowed_tools: [], tier: 'none: not registered in HOPEFX', max_budget: 0, timeout_seconds: 'n/a', memory_policy: 'none', stop_condition: 'n/a', version: 'n/a', status: 'external plugin agent, MOCK in the prototype, no HOPEFX tool access' };
}
