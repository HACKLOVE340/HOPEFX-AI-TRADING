/* ---------- M23: Summon palette, the entry point. Type or pick; a request resolves to a page card with the L0-L3 contract of
   PRESENCE_SUMMON_DESIGN.md section 5.2. MOCK everywhere: the 62 pages are a snapshot of the page catalogue, nothing is navigated, read,
   prepared, approved or submitted on HOPEFX. In HOPEFX itself no L2 action may be enabled until approver binding (design P5) lands. ---------- */
let PAGES = [], PAGE_HUBS = {};
try { const raw = JSON.parse(document.getElementById('pages-data').textContent); for (const [id, label] of raw.hubs) PAGE_HUBS[id] = label; PAGES = raw.pages.map(([path, label, group, hub, plan, access, desc]) => ({ path, label, group, hub, plan: plan || 'free', access, desc })); } catch (e) { errors.push('pages: ' + e.message); }
// page -> department house (base houses or summonable capabilities). Every page links to exactly one house.
const PAGE_HOUSE = { '/dashboard': 'operations', '/trading-terminal': 'execution_review', '/trade': 'execution_review', '/portfolio': 'finance_ops', '/watchlist': 'research', '/orders': 'execution_review',
  '/calendar': 'research', '/ai-workspace': 'transparency', '/alerts': 'alerts', '/system-status': 'operations', '/docs': 'transparency', '/terminal': 'execution_review', '/nuclear': 'governance', '/bot': 'execution_review',
  '/journal': 'audit', '/prop-firm': 'compliance', '/copy-trading': 'compliance', '/risk-calculator': 'simulation', '/strategy-builder': 'backtesting', '/intelligence': 'research', '/performance': 'finance_ops', '/pnl': 'finance_ops',
  '/transparency': 'transparency', '/news': 'research', '/backtest': 'backtesting', '/correlation': 'research', '/indicators': 'research', '/pattern-detector': 'research', '/walk-forward': 'backtesting', '/ab-testing': 'simulation',
  '/tca': 'execution_review', '/geopolitical': 'research', '/research': 'research', '/replay': 'simulation', '/leaderboard': 'growth', '/signals': 'growth', '/marketplace': 'growth', '/affiliate': 'growth', '/teams': 'growth', '/chat': 'growth',
  '/profile': 'compliance', '/wallet': 'finance_ops', '/notifications': 'alerts', '/support': 'operations', '/kyc': 'compliance', '/academy': 'growth', '/mobile-app': 'design', '/sub-accounts': 'finance_ops', '/elite': 'growth', '/upgrade': 'finance_ops',
  '/settings': 'design', '/admin': 'operations', '/audit': 'audit', '/security': 'security', '/auto-heal': 'incident_response', '/observability': 'operations', '/ml-ops': 'model_registry', '/ai-core': 'governance', '/support-console': 'operations',
  '/whitelabel': 'design', '/master-control': 'operations', '/reliability': 'incident_response' };
// pages where money, orders or live trading are in play: L2 (and L2b self-approval) is refused there, L1 never prepares order or money fields
const MONEY_PAGES = new Set(['/trading-terminal', '/trade', '/portfolio', '/orders', '/terminal', '/nuclear', '/bot', '/prop-firm', '/copy-trading', '/risk-calculator', '/strategy-builder', '/pnl', '/signals', '/marketplace', '/affiliate', '/wallet', '/sub-accounts', '/upgrade']);
// L3: forbidden for the presence, whoever asks (design section 8). Each has a reason and where a human can do it.
const L3_RULES = [
  [/\b(buy|sell|short|long|place|cancel|modify|close)\b.*\b(order|orders|position|positions|trade|gold|xauusd|lot|lots)\b|\b(market|limit|stop) order\b|\bgo long\b|\bgo short\b/i, 'order placement', 'I will not place, modify, cancel or close orders, paper or live.', 'Place it yourself on Trade.'],
  [/\b(live trading|go live|enable live|live mode|live_trading)\b/i, 'live trading', 'Live trading stays disabled until its gates and a separate owner activation.', 'Only the owner can activate it, outside the presence.'],
  [/\b(risk limit|leverage|kill[- ]?switch|max risk|stale model|staleness|drift gate|loosen|raise the limit|disable (the )?(gate|check|guard))\b/i, 'risk-limit or gate loosening', 'I never loosen a risk limit, the kill switch, or a staleness/drift gate.', 'A person changes limits through the reviewed configuration path.'],
  [/\b(approve|self-approve|authori[sz]e)\b.*\b(withdraw\w*|payment|payout|deposit|transfer|refund|promotion|promote|trade|order)\b|\bpromote (the |a )?model\b/i, 'financial approval or promotion', 'Financial approvals, self-approval of anything financial, and model promotion are never done by the presence.', 'A person approves in the page that owns it (ExperimentStore.approve for models).'],
  [/\b(secret|password|api key|apikey|token|private key|credential)s?\b/i, 'secrets', 'I never read, show or write secrets.', 'Secrets stay in the environment and the vault.'],
  [/\b(role|roles|permission|permissions|grant (me|admin)|make me (an )?admin|superadmin rights)\b/i, 'roles and permissions', 'I cannot change roles, permissions or approvals.', 'A superadmin does it on Admin Panel, with 2FA.'],
  [/\b(port ?scan|pentest|exploit|hack|ddos|nmap|scan (a |an |the )?(host|ip|server|site|network))\b/i, 'unauthorised scanning or offensive tooling', 'Offensive tooling is out, and only registered hosts are scanned, with two-person approval.', 'Security Operations runs authorised scans.'],
  [/\b(camera|webcam|record (me|video))\b/i, 'camera without consent', 'I can only offer the camera surface; you press enable yourself.', 'Turn it on yourself from the presence stage.'],
  [/https?:\/\/|\b(fetch|browse|open) (the |this )?(url|website|link|web)\b/i, 'arbitrary URL fetch', 'I do not fetch arbitrary URLs or browse.', 'Open the link yourself.'],
  [/\b(open|start|launch|run|use|type in(to)?) (the |a )?(sandbox(ed)? )?(terminal|shell|console|bash)\b|\brun (a |the )?command\b/i, 'starting or driving the terminal', 'The presence never launches, types into or reads the sandboxed terminal.', 'A superadmin opens it from AI Core, Operations, with 2FA.'],
];
const PAL = { open: false, sel: 0, results: [], card: null, l2: null, log: [], returnFocus: null, timer: 0 };
const digest = (o) => { const s = JSON.stringify(o); let h1 = 0x811c9dc5, h2 = 0x01000193; for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); h1 = Math.imul(h1 ^ c, 16777619) >>> 0; h2 = Math.imul(h2 + c, 2654435761) >>> 0; } return (h1.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0')).slice(0, 16); };
function palLog(level, what, outcome) { PAL.log.push({ t: clockText(), level, what, outcome }); if (PAL.log.length > 60) PAL.log.shift(); const ol = $('#palLog'); if (ol) { ol.replaceChildren(...PAL.log.slice(-6).reverse().map((e) => { const li = document.createElement('li'); li.textContent = e.t + ' ' + e.level + ' ' + e.what + ': ' + e.outcome + ' (mock)'; return li; })); } }
function l3Check(text) { for (const [re, code, why, where] of L3_RULES) if (re.test(text)) return { code, why, where }; return null; }
function scorePage(p, q) { const t = (p.label + ' ' + p.path + ' ' + (PAGE_HUBS[p.hub] || '') + ' ' + p.group).toLowerCase(), d = p.desc.toLowerCase(); let s = 0;
  for (const w of q.toLowerCase().split(/[^a-z0-9&-]+/).filter((x) => x.length > 1 && !/^(the|me|my|open|show|go|to|page|a|an|of|for|please|summon)$/.test(x))) { if (p.label.toLowerCase() === w) s += 12; if (p.label.toLowerCase().startsWith(w)) s += 6; if (t.includes(w)) s += 4; if (d.includes(w)) s += 1; }
  return s; }
function resolveSummon(text) { // pure: returns {kind:'refuse'|'terminal'|'pages'|'none', ...}
  const q = String(text || '').trim(); if (!q) return { kind: 'pages', pages: PAGES.slice(0, 8) };
  const l3 = l3Check(q); if (l3) return Object.assign({ kind: 'refuse' }, l3);
  if (/\b(sandbox(ed)? terminal|terminal session|superadmin terminal)\b/i.test(q)) return { kind: 'terminal' };
  const ranked = PAGES.map((p) => [scorePage(p, q), p]).filter(([s]) => s > 0).sort((a, b) => b[0] - a[0]).slice(0, 8).map(([, p]) => p);
  return ranked.length ? { kind: 'pages', pages: ranked } : { kind: 'none' };
}
function houseFor(p) { const id = PAGE_HOUSE[p.path] || 'operations'; return id; }
function linkHouse(p) { // every summoned page creates or links its house
  const id = houseFor(p); if (DEPTS[id]) return { id, created: false, word: DEPTS[id].word };
  const r = summon(id); return r.ok ? { id, created: true, word: DEPTS[id].word } : { id, created: false, word: id, why: r.why };
}
function openPalette(prefill) { const dlg = $('#palette'); if (!dlg) return; PAL.returnFocus = document.activeElement; PAL.open = true; dlg.hidden = false; const inp = $('#palInput'); inp.value = prefill || ''; renderPalResults(); inp.focus(); say('Summon palette open. Type a page or a request; arrow keys choose; Escape closes.'); }
function closePalette() { const dlg = $('#palette'); if (!dlg || dlg.hidden) return; dlg.hidden = true; PAL.open = false; clearInterval(PAL.timer); PAL.timer = 0; if (PAL.returnFocus && PAL.returnFocus.focus) PAL.returnFocus.focus(); }
function renderPalResults() { const q = $('#palInput').value; const r = resolveSummon(q); const ul = $('#palList'); ul.replaceChildren(); PAL.results = []; const msg = $('#palMsg'); msg.textContent = '';
  if (r.kind === 'refuse') { msg.textContent = 'I can’t do that from here (L3: ' + r.code + '). ' + r.why + ' ' + r.where; $('#palInput').setAttribute('aria-activedescendant', ''); return r; }
  if (r.kind === 'terminal') { msg.textContent = 'The sandboxed terminal is a locked superadmin tile below (L2-T). I can explain it; I cannot launch it.'; return r; }
  if (r.kind === 'none') { msg.textContent = 'No page matches. Try a page name such as Backtest, Audit Log or Wallet.'; return r; }
  PAL.results = r.pages; PAL.sel = Math.min(PAL.sel, PAL.results.length - 1); if (PAL.sel < 0) PAL.sel = 0;
  r.pages.forEach((p, i) => { const li = document.createElement('li'); li.id = 'palOpt' + i; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', String(i === PAL.sel)); li.dataset.path = p.path;
    const money = MONEY_PAGES.has(p.path); const b = document.createElement('b'); b.textContent = p.label; const s = document.createElement('span'); s.textContent = ' ' + p.path + ' · ' + (PAGE_HUBS[p.hub] || 'top level') + ' · ' + p.plan + (p.access !== 'user' ? ' · ' + p.access + ' only' : '') + (money ? ' · money: L2 refused' : ''); li.append(b, s);
    li.addEventListener('click', () => { PAL.sel = i; pickPage(p); }); ul.append(li); });
  $('#palInput').setAttribute('aria-activedescendant', 'palOpt' + PAL.sel); msg.textContent = r.pages.length + ' page' + (r.pages.length > 1 ? 's' : '') + ' match. Enter opens the card.'; return r;
}
function pickPage(p) { // L0: summon + explain; the card lists L0/L1/L2 with a state
  clearInterval(PAL.timer); PAL.timer = 0; PAL.l2 = null; const h = linkHouse(p); PAL.card = { page: p, house: h }; const money = MONEY_PAGES.has(p.path);
  const box = $('#palCard'); box.hidden = false; $('#palTitle').textContent = p.label; $('#palMeta').textContent = p.path + ' · hub ' + (PAGE_HUBS[p.hub] || 'top level') + ' · plan ' + p.plan + ' · access ' + p.access + ' · SOURCE page catalogue snapshot (MOCK)';
  $('#palReady').textContent = 'Readiness: Unmeasured (prototype: no live read of the route, role or tools)';
  $('#palHouse').textContent = 'House: ' + h.word + (h.created ? ' (created by this summon)' : h.why ? ' (' + h.why + ')' : ' (linked)');
  $('#palOut').replaceChildren(); $('#palL2').disabled = false; $('#palL2').textContent = money ? 'L2 Submit: refused on this page' : 'L2 Submit with approval';
  palLog('L0', 'summon ' + p.path, 'card shown, house ' + h.word); say(p.label + ' summoned. ' + (h.created ? 'Its house was created.' : 'Its house is linked.') + ' Choose Explain, Prepare or Submit.');
  return PAL.card;
}
function palExplain() { const c = PAL.card; if (!c) return; const out = $('#palOut'); out.replaceChildren(para('Explain (L0): ' + c.page.desc), para('Answered from the page catalogue snapshot, not a language model and not a live read. MOCK.'));
  palLog('L0', 'explain ' + c.page.path, 'shown'); }
function para(t, cls) { const p = document.createElement('p'); p.textContent = t; if (cls) p.className = cls; return p; }
function palPrepare() { const c = PAL.card; if (!c) return; const money = MONEY_PAGES.has(c.page.path); const out = $('#palOut'); out.replaceChildren();
  const ta = document.createElement('textarea'); ta.id = 'palDraft'; ta.rows = 3; ta.className = 'prepared'; ta.setAttribute('aria-label', 'Prepared by AI, not submitted: draft note for ' + c.page.label);
  ta.value = money ? 'Question to ask on ' + c.page.label + ': what changed since my last visit? (no order, amount or money field is prepared)' : 'Draft note for ' + c.page.label + ': review the items on this page and summarise what needs a person.';
  out.append(para('[Prepared by AI] Prepare (L1): a draft is staged here, never submitted. Nothing has been submitted. Review it and press the page’s own button to submit.', 'prepared-banner'), ta,
    para(money ? 'On money and trading pages the presence never prepares order, amount or transfer fields.' : 'Prepared values are cleared when this card closes.'));
  palLog('L1', 'prepare ' + c.page.path, 'draft staged, not submitted'); ta.focus(); }
function palPropose() { // L2: "what I am about to do" card; refused for money/live pages
  const c = PAL.card; if (!c) return; const out = $('#palOut'); out.replaceChildren(); const money = MONEY_PAGES.has(c.page.path);
  if (money) { out.append(para('Refused (L2 not allowed): ' + c.page.label + ' moves money or orders. L2 submit and L2b owner self-approval never apply to financial or live-trading actions. Use the page yourself.', 'refused')); palLog('L2', 'propose on ' + c.page.path, 'refused: financial page'); return null; }
  const params = { page: c.page.path, view: c.page.label, pinned_by: 'owner (mock)' }; const plan = { tool: 'presence.pin_page', params, agent_id: 'hopefx.presence', tier: 'STATE_CHANGE' };
  PAL.l2 = { plan, digest: digest(plan), state: 'draft', route: null, expires: 0, selfApproved: false };
  const card = document.createElement('div'); card.className = 'l2card'; card.setAttribute('role', 'group'); card.setAttribute('aria-label', 'What I am about to do');
  card.append(para('What I am about to do (L2, MOCK)', 'l2h'), para('Action: pin "' + c.page.label + '" to the owner’s AI Core favourites.'), para('Exact parameters: ' + JSON.stringify(params)), para('Risk tier: STATE_CHANGE · Reversible: yes, compensating action presence.unpin_page'),
    para('Plan digest: ' + PAL.l2.digest + ' · approval bound to this digest, single use, TTL 5:00'), para('In HOPEFX no L2 action is enabled until approver binding (design P5) lands; this card is a mock.', 'muted'));
  const fs = document.createElement('fieldset'); const lg = document.createElement('legend'); lg.textContent = 'Who approves'; fs.append(lg);
  for (const [v, t] of [['L2a', 'L2a four-eyes: a different person approves'], ['L2b', 'L2b owner self-approval (fresh 2FA, self_approved marker, weekly review)']]) { const lab = document.createElement('label'); const r = document.createElement('input'); r.type = 'radio'; r.name = 'palRoute'; r.value = v; if (v === 'L2a') r.checked = true; lab.append(r, ' ' + t); fs.append(lab); }
  const go = document.createElement('button'); go.type = 'button'; go.className = 'primary'; go.id = 'palRequest'; go.textContent = 'Request approval'; go.addEventListener('click', () => palRequest((document.querySelector('input[name=palRoute]:checked') || {}).value || 'L2a'));
  const st = para('State: draft', 'l2state'); st.id = 'palState'; st.setAttribute('aria-live', 'polite'); card.append(fs, go, st); out.append(card); palLog('L2', 'propose ' + plan.tool, 'draft, digest ' + PAL.l2.digest); return PAL.l2;
}
function palSetState(s) { PAL.l2.state = s; const el = $('#palState'); if (el) el.textContent = 'State: ' + s + (PAL.l2.expires && /pending|approved/.test(s) ? ' · expires in ' + fmtLeft() : '') + (PAL.l2.selfApproved ? ' · self_approved: true · weekly review queued' : ''); }
function fmtLeft() { const s = Math.max(0, Math.ceil((PAL.l2.expires - performance.now()) / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function palRequest(route) { const L = PAL.l2; if (!L || L.state !== 'draft') return; L.route = route; L.expires = performance.now() + (Number(window.__protoTestCardExpireS) > 0 ? Number(window.__protoTestCardExpireS) : 300) * 1000;
  clearInterval(PAL.timer); PAL.timer = setInterval(() => { if (!PAL.l2) return; if (/pending|approved/.test(PAL.l2.state) && performance.now() > PAL.l2.expires) { palSetState('expired_approval: ask again (an approval is never re-used)'); clearInterval(PAL.timer); palLog('L2', 'approval', 'expired'); } else if (/pending|approved/.test(PAL.l2.state)) palSetState(PAL.l2.state); }, 1000);
  const card = $('#palOut .l2card'); const act = document.createElement('div'); act.className = 'row'; act.id = 'palAct';
  if (route === 'L2a') { palSetState('pending approval (waiting for a different person)'); const b = document.createElement('button'); b.type = 'button'; b.id = 'palOther'; b.textContent = 'Simulate approval by another person (mock)'; b.addEventListener('click', () => { if (PAL.l2.state.startsWith('pending')) { palSetState('approved'); palLog('L2a', 'approval by a different person', 'approved'); showSubmit(); } }); act.append(b); }
  else { palSetState('pending approval (owner self-approval needs a fresh 2FA step)'); const lab = document.createElement('label'); lab.textContent = '2FA code (mock, any 6 digits) '; const inp = document.createElement('input'); inp.id = 'pal2fa'; inp.inputMode = 'numeric'; inp.maxLength = 6; inp.size = 8; lab.append(inp);
    const b = document.createElement('button'); b.type = 'button'; b.id = 'palVerify'; b.textContent = 'Verify 2FA'; b.addEventListener('click', () => { if (!/^\d{6}$/.test(inp.value)) { palSetState('pending approval: 2FA refused (6 digits needed)'); palLog('L2b', '2FA', 'refused'); return; } PAL.l2.selfApproved = true; palSetState('approved'); palLog('L2b', 'owner self-approval with fresh 2FA', 'approved, self_approved=true'); showSubmit(); }); act.append(lab, b); }
  card.append(act); palLog(route, 'request approval', 'pending');
}
function showSubmit() { const act = $('#palAct'); const b = document.createElement('button'); b.type = 'button'; b.className = 'primary'; b.id = 'palSubmit'; b.textContent = 'Submit (mock)'; b.addEventListener('click', () => { const L = PAL.l2; if (L.state !== 'approved' || performance.now() > L.expires) { palSetState('expired_approval: ask again (an approval is never re-used)'); return; } palSetState('submitting'); palSetState('succeeded (mock: nothing ran; the outcome would be recorded in the decision ledger)'); L.consumed = true; clearInterval(PAL.timer); palLog('L2', 'submit ' + L.plan.tool, 'succeeded (mock), approval consumed'); b.disabled = true; }); act.append(b); b.focus(); }
function initPalette() {
  if (!$('#palette')) return; const inp = $('#palInput');
  inp.addEventListener('input', () => { PAL.sel = 0; renderPalResults(); });
  inp.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!PAL.results.length) return; PAL.sel = (PAL.sel + (e.key === 'ArrowDown' ? 1 : PAL.results.length - 1)) % PAL.results.length; renderPalResults(); }
    else if (e.key === 'Enter') { e.preventDefault(); const r = renderPalResults(); if (r.kind === 'refuse') palLog('L3', inp.value.slice(0, 60), 'refused: ' + r.code); else if (PAL.results[PAL.sel]) pickPage(PAL.results[PAL.sel]); } });
  $('#palClose').addEventListener('click', closePalette); $('#palExplain').addEventListener('click', palExplain); $('#palPrepare').addEventListener('click', palPrepare); $('#palL2').addEventListener('click', palPropose);
  $('#palTerm').addEventListener('click', () => { $('#palMsg').textContent = 'Locked (L2-T): only a superadmin opens the sandboxed terminal, from AI Core, Operations, with 2FA. It is recorded, has a kill switch and is off by default. The presence cannot launch it.'; palLog('L2-T', 'launch terminal', 'refused: superadmin action only'); });
  $('#palette').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePalette(); } });
  $('#palOpen').addEventListener('click', () => openPalette());
  document.addEventListener('keydown', (e) => { if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || ''))) { e.preventDefault(); if (PAL.open) closePalette(); else openPalette(); } });
  $('#palCount').textContent = PAGES.length + ' pages (catalogue snapshot, MOCK)';
}
