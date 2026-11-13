/* ---------- PEER HELP between agents (MOCK). Any agent can raise an issue or offer help; triage routes each issue to one helper;
   the helper PROPOSES; the owner or the operator decides; every step is logged. Helpers gain no authority: they never take a lease,
   never decide their own proposal, never touch anything outside this mock. Rate caps and dedupe stop a help storm. ---------- */
const HELP = { issues: [], log: [], t: 0, seq: 0, lastRaise: new Map(), helpedAt: new Map(), offers: new Set(), refusedCount: 0, autoAt: 0,
  RATE_MIN: 60, MAX_OPEN: 12, HELPER_MAX_PER_HOUR: 3, AUTO_EVERY: 25 };
const HELP_REASONS = { lease: 'blocked on a skill lease', refused: 'a request was refused', stalled: 'a job looks stalled', stale: 'data looks stale', review: 'asks for a second look (routine)' };
const helpNow = () => HELP.t;
function helpLog(text) { HELP.log.push('[' + clockText() + ' · t' + Math.round(HELP.t) + '] ' + text); if (HELP.log.length > 60) HELP.log.shift(); }
const openIssues = () => HELP.issues.filter((i) => ['open', 'routed', 'proposed', 'countered'].includes(i.state));
function agentHelpState(a) { const own = openIssues().find((i) => i.owner === a.id); if (own) return 'help'; const h = openIssues().find((i) => i.helper === a.id); if (h) return h.state === 'proposed' ? 'waiting' : 'helping'; return null; }
function raiseIssue(a, kind, text = '', by = 'operator') {
  if (!a) return { ok: false, why: 'No agent.' };
  const reason = (HELP_REASONS[kind] || 'custom') + (text ? ': ' + text : '');
  if (OUT_OF_SCOPE.test(text) || OUT_OF_SCOPE.test(kind)) { HELP.refusedCount++; const iss = { id: 'H-' + (++HELP.seq), owner: a.id, kind, reason, state: 'refused', raisedAt: helpNow(), why: 'Out of scope: peer help is limited to explanations and mock proposals; nothing here can trade, move money, change limits or grant access.' }; HELP.issues.push(iss); helpLog(iss.id + ' from ' + a.name + ' REFUSED: ' + iss.why); return { ok: false, why: iss.why, id: iss.id }; }
  const dup = openIssues().find((i) => i.owner === a.id && i.kind === kind); if (dup) return { ok: true, dedupe: true, id: dup.id };
  const last = HELP.lastRaise.get(a.id); if (last != null && helpNow() - last < HELP.RATE_MIN) { HELP.refusedCount++; helpLog(a.name + ' could not raise "' + reason + '": rate cap (one issue per ' + HELP.RATE_MIN + ' simulated minutes per agent).'); return { ok: false, why: 'Rate cap: one issue per ' + HELP.RATE_MIN + ' simulated minutes per agent.' }; }
  if (openIssues().length >= HELP.MAX_OPEN) { HELP.refusedCount++; helpLog(a.name + ' could not raise an issue: the help queue is full (' + HELP.MAX_OPEN + ' open). Storm guard.'); return { ok: false, why: 'Help queue full (' + HELP.MAX_OPEN + ' open issues): storm guard.' }; }
  let skill = null; if (kind === 'lease') { const v = LEASE.byAgent.get(a.id); skill = v && typeof v === 'object' ? v.wait : (skillsOf(a)[0] ?? null); }
  const iss = { id: 'H-' + (++HELP.seq), owner: a.id, dept: a.sentTo || a.home, kind, reason, skill, state: 'open', raisedAt: helpNow(), helper: null, proposals: [], by };
  HELP.issues.push(iss); HELP.lastRaise.set(a.id, helpNow()); helpLog(iss.id + ' raised by ' + a.name + ' (' + iss.dept + '): ' + reason + (by === 'operator' ? ' [raised by the operator]' : ''));
  triage(iss); return { ok: true, id: iss.id };
}
function offerHelp(a, on = true) { if (on) HELP.offers.add(a.id); else HELP.offers.delete(a.id); helpLog(a.name + (on ? ' offers help' : ' withdraws the offer of help') + ' (' + (a.sentTo || a.home) + ').'); }
/* triage: same department first, then owners of a relevant skill; prefer resting, then idle (working with no lease), then working;
   never an agent waiting for approval, never one already helping, never the owner, never over the helper rate cap; one helper per issue */
function helperCandidates(iss) {
  const owner = ROSTER.byId.get(iss.owner); const relevant = iss.skill != null ? [iss.skill] : skillsOf(owner);
  const busy = new Set(openIssues().filter((i) => i.helper).map((i) => i.helper)); const ownersOpen = new Set(openIssues().map((i) => i.owner));
  const out = [];
  for (const a of ROSTER.list) {
    if (a.real || a.id === iss.owner || busy.has(a.id) || ownersOpen.has(a.id)) continue;
    const st = agentState(a); if (st.state === 'moving') continue; const hs = agentHelpState(a); if (hs === 'waiting' || residents.some((R) => R.agent === a && R.state === 'waiting')) continue;
    const recent = (HELP.helpedAt.get(a.id) || []).filter((t) => helpNow() - t < 60); if (recent.length >= HELP.HELPER_MAX_PER_HOUR) continue;
    const same = (a.sentTo || a.home) === iss.dept; const owns = relevant.some((si) => a.own.includes(si));
    if (!same && !owns) continue;
    const idle = st.state === 'working' && typeof LEASE.byAgent.get(a.id) !== 'number';
    const avail = st.state === 'resting' ? 0 : idle ? 1 : 2; const offered = HELP.offers.has(a.id) ? -0.5 : 0;
    out.push({ a, tier: same ? 0 : 1, avail: avail + offered, why: (same ? 'same department' : 'owns a relevant skill') + ', ' + (st.state === 'resting' ? 'resting' : idle ? 'idle' : 'working') + (offered ? ', offered help' : '') });
  }
  out.sort((x, y) => x.tier - y.tier || x.avail - y.avail || x.a.h - y.a.h); return out;
}
function triage(iss) {
  if (iss.helper) return; const c = helperCandidates(iss)[0];
  if (!c) { iss.state = 'open'; iss.note = 'No eligible helper is available now (all busy, moving, waiting for approval or over their cap). It stays open.'; helpLog(iss.id + ': no eligible helper yet; stays open.'); return; }
  iss.helper = c.a.id; iss.state = 'routed'; iss.routedAt = helpNow(); iss.routeWhy = c.why; iss.dueAt = helpNow() + 1 + (c.a.h % 2); // a proposal arrives 1-2 simulated minutes later
  HELP.helpedAt.set(c.a.id, (HELP.helpedAt.get(c.a.id) || []).concat(helpNow())); helpLog(iss.id + ' routed to ' + c.a.name + ' (' + c.why + ').');
}
function makeProposal(iss, counter = '') {
  const owner = ROSTER.byId.get(iss.owner), helper = ROSTER.byId.get(iss.helper); const sk = iss.skill != null ? SKILLS[iss.skill].name : null;
  const alt = (owner.own || []).find((si) => si !== iss.skill && !LEASE.held.has(si));
  const P = { lease: { would: alt != null ? 'switch ' + owner.name + ' to its own free skill ' + SKILLS[alt].name + ' and keep waiting for ' + sk + ' only if needed' : 'keep ' + owner.name + ' queued for ' + sk + '; the holder releases it when its work ends', why: owner.name + ' has been waiting for ' + (sk || 'a skill') + '.', touches: 'the mock lease table for ' + owner.name + ' only; no lease is taken from anyone', alt },
    refused: { would: 'explain why the request was refused and suggest a read-only alternative', why: 'refusals are correct but should be understood', touches: 'nothing; explanation only' },
    stalled: { would: 'check the lane and propose resuming it after a look at the held job', why: 'a held or paused lane can look stalled', touches: 'the mock job lane on this page, only if the operator approves' },
    stale: { would: 'mark the source as stale on the board and ask its feed owner for a refresh', why: 'stale data should be visible, not hidden', touches: 'a note on the mock board' },
    review: { would: 'review the last change on the board and note one finding', why: 'a routine second look', touches: 'nothing; a note in the help log' } }[iss.kind] || { would: 'look at it and write a note', why: iss.reason, touches: 'nothing' };
  const prop = { n: iss.proposals.length + 1, by: helper.id, would: P.would + (counter ? ' (revised after the counter-proposal: ' + counter + ')' : ''), why: P.why, touches: P.touches, alt: P.alt, at: helpNow(), latency: helpNow() - (counter ? iss.counterAt : iss.routedAt) };
  iss.proposals.push(prop); iss.state = 'proposed'; helpLog(iss.id + ' proposal ' + prop.n + ' by ' + helper.name + ': I would ' + prop.would + '. Touches: ' + prop.touches + '.');
}
function decideIssue(issId, decision, decider = 'operator', counter = '') {
  const iss = HELP.issues.find((i) => i.id === issId); if (!iss) return { ok: false, why: 'No such issue.' };
  if (iss.state !== 'proposed') return { ok: false, why: 'There is no proposal to decide (state ' + iss.state + ').' };
  if (decider === iss.helper) { helpLog(iss.id + ': ' + (ROSTER.byId.get(decider) || {}).name + ' tried to decide its own proposal: REFUSED (a helper never approves its own proposal).'); return { ok: false, why: 'A helper cannot decide its own proposal.' }; }
  if (decider !== 'operator' && decider !== iss.owner) return { ok: false, why: 'Only the issue owner or the operator decides.' };
  const who = decider === 'operator' ? 'the operator' : (ROSTER.byId.get(decider) || {}).name; const prop = iss.proposals[iss.proposals.length - 1];
  if (decision === 'counter') { iss.state = 'countered'; iss.counter = counter || 'narrower scope, please'; iss.counterAt = helpNow(); iss.dueAt = helpNow() + 1; helpLog(iss.id + ': ' + who + ' counter-proposed: ' + iss.counter); return { ok: true }; }
  iss.state = decision === 'accept' ? 'accepted' : 'rejected'; iss.decidedBy = who; iss.closedAt = helpNow();
  if (decision === 'accept' && iss.kind === 'lease' && prop.alt != null) { const owner = ROSTER.byId.get(iss.owner); leaseDrop(owner); leaseAcquire(owner, prop.alt); } // the owner's own choice; nothing is taken from another agent
  helpLog(iss.id + ' ' + iss.state.toUpperCase() + ' by ' + who + '. Outcome logged; MOCK, nothing outside this page changed.'); return { ok: true };
}
function helpCounters() { const props = HELP.issues.flatMap((i) => i.proposals || []); const lat = props.map((p) => p.latency); return { open: openIssues().length, proposals: props.length, accepted: HELP.issues.filter((i) => i.state === 'accepted').length, rejected: HELP.issues.filter((i) => i.state === 'rejected').length, refused: HELP.refusedCount, meanToProposal: lat.length ? +(lat.reduce((s, x) => s + x, 0) / lat.length).toFixed(2) : null }; }
function helpTick(dtReal) {
  const clockRunning = !ROSTER.paused && S.motion !== 'reduced' && !document.hidden; const before = HELP.lastClock ?? ROSTER.clockMin; HELP.lastClock = ROSTER.clockMin;
  HELP.t += clockRunning ? ((ROSTER.clockMin - before + 1440) % 1440) : dtReal; // the help clock follows the day clock, or real seconds as minutes when the day is paused
  for (const iss of HELP.issues) { if (iss.state === 'open') triage(iss); if ((iss.state === 'routed' || iss.state === 'countered') && helpNow() >= iss.dueAt) makeProposal(iss, iss.state === 'countered' ? iss.counter : '');
    if (iss.state === 'proposed' && iss.by === 'auto' && helpNow() - iss.proposals[iss.proposals.length - 1].at > 30) { const prop = iss.proposals[iss.proposals.length - 1]; if (/^nothing/.test(prop.touches)) decideIssue(iss.id, 'accept', iss.owner); } }
  // routine raises: at most one every AUTO_EVERY simulated minutes, from agents waiting for a skill (or a routine review)
  if (clockRunning && HELP.t - HELP.autoAt > HELP.AUTO_EVERY) { HELP.autoAt = HELP.t; const waiter = ROSTER.list.find((a) => agentWait(a) && !openIssues().some((i) => i.owner === a.id) && ((HELP.lastRaise.get(a.id) ?? -1e9) < HELP.t - HELP.RATE_MIN));
    if (waiter) raiseIssue(waiter, 'lease', '', 'auto'); }
}
function renderHelp() {
  const c = helpCounters(); const h = $('#helpCounters'); if (!h) return;
  h.textContent = 'Open issues ' + c.open + ' · proposals ' + c.proposals + ' · accepted ' + c.accepted + ' · rejected ' + c.rejected + ' · refused ' + c.refused + ' · mean time to proposal ' + (c.meanToProposal == null ? 'n/a' : c.meanToProposal + ' simulated min') + ' · MOCK';
  const av = $('#helpAvail'); av.replaceChildren(); const by = {};
  for (const a of ROSTER.list) { const d = a.sentTo || a.home; by[d] = by[d] || { resting: 0, idle: 0, working: 0, waiting: 0, help: 0 }; const s = agentState(a), hs = agentHelpState(a); if (hs === 'waiting') by[d].waiting++; else if (hs === 'help') by[d].help++; else if (s.state === 'resting') by[d].resting++; else if (s.state === 'working') { if (typeof LEASE.byAgent.get(a.id) === 'number') by[d].working++; else by[d].idle++; } }
  for (const [d, v] of Object.entries(by).sort()) { const tr = document.createElement('tr'); for (const x of [d, v.resting, v.idle, v.working, v.waiting, v.help]) { const td = document.createElement('td'); td.textContent = String(x); tr.appendChild(td); } av.appendChild(tr); }
  const tb = $('#helpIssues'); tb.replaceChildren(); const nm = (id) => (ROSTER.byId.get(id) || { name: id || '—' }).name;
  for (const iss of HELP.issues.slice(-12).reverse()) { const tr = document.createElement('tr'); const prop = iss.proposals && iss.proposals[iss.proposals.length - 1];
    const cells = [iss.id, nm(iss.owner), iss.reason, ({ open: '○ OPEN', routed: '→ ROUTED', proposed: '□ PROPOSED', countered: '⇄ COUNTERED', accepted: '✓ ACCEPTED', rejected: '✕ REJECTED', refused: '■ REFUSED' })[iss.state] + (iss.why ? ': ' + iss.why : iss.note ? ': ' + iss.note : ''), iss.helper ? nm(iss.helper) + ' (' + iss.routeWhy + ')' : '—', prop ? 'I would ' + prop.would + '. Why: ' + prop.why + ' Touches: ' + prop.touches + '.' : '—'];
    for (const x of cells) { const td = document.createElement('td'); td.textContent = x; tr.appendChild(td); }
    const td = document.createElement('td'); if (iss.state === 'proposed') { for (const [lbl, dcs] of [['Accept', 'accept'], ['Reject', 'reject'], ['Counter', 'counter']]) { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini'; b.textContent = lbl; b.setAttribute('aria-label', lbl + ' proposal for ' + iss.id + ' (mock)'); b.addEventListener('click', () => { const r = decideIssue(iss.id, dcs, 'operator', dcs === 'counter' ? ($('#helpCounter').value || '') : ''); say(r.ok ? iss.id + ' ' + dcs + 'ed (mock).' : r.why); renderHelp(); renderRosterList(); }); td.appendChild(b); } } tr.appendChild(td); tb.appendChild(tr); }
  $('#helpLog').textContent = HELP.log.slice(-14).join('\n');
}
function initHelp() {
  const sel = $('#helpAgent'); const opts = ROSTER.list.filter((a) => !a.real).slice().sort((x, y) => x.name.localeCompare(y.name)); sel.replaceChildren(...opts.map((a) => { const o = document.createElement('option'); o.value = a.id; o.textContent = a.name + ' (' + a.home + ')'; return o; }));
  $('#helpRaise').addEventListener('click', () => { const a = ROSTER.byId.get(sel.value); const r = raiseIssue(a, $('#helpKind').value, $('#helpText').value.trim()); $('#helpMsg').textContent = r.ok ? (r.dedupe ? 'Already open as ' + r.id + ' (deduplicated).' : 'Raised ' + r.id + '.') : 'Not raised: ' + r.why; renderHelp(); renderRosterList(); });
  $('#helpOffer').addEventListener('click', () => { const a = ROSTER.byId.get(sel.value); const on = !HELP.offers.has(a.id); offerHelp(a, on); $('#helpMsg').textContent = a.name + (on ? ' now offers help.' : ' no longer offers help.'); renderHelp(); });
  let last = performance.now(); setInterval(() => { const now = performance.now(); helpTick((now - last) / 1000); last = now; if (!$('#helpIssues').contains(document.activeElement)) renderHelp(); }, 1000);
  renderHelp();
}
