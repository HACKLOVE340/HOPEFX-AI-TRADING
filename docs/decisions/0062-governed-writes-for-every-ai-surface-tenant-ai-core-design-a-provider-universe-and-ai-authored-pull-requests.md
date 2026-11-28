# 0062. Governed writes for every AI surface, a tenant AI Core design, a data-provider universe, and AI-authored pull requests

- Status: accepted
- Date: 2026-11-25
- Accepted by: the platform owner (hacklove340), who chose each of the four
  items below in a pop-up on 2026-11-25. Their words are quoted where the
  decision depends on them. Recorded by an agent; the owner made the decision.
- Supersedes in part: ADR 0022 (step 4 of its pipeline and the "NOT implemented
  as auto-branch, auto-commit, auto-PR" sentence only; see item 4 for exactly
  which statements change and which stay). Not a whole-record supersession:
  0022 stays accepted and unedited, because an accepted record is immutable.
- Items 9 to 12 (Batch 3) were added the same day by further owner pop-up answers.
- Amends, by narrowing or overriding: ADR 0060 answer 1 (self-approval is now
  ONE named owner account, not every superadmin; item 6) and answer 7 (only
  that account clears the terminal kill switch, already so in 0060, now with
  a pinned identity); and the owner's 2026-11-12 two-person re-affirmation for
  **site 10 (model promotion) only** (item 8). Items 5 to 8 were added the same
  day by further owner pop-up answers.
- Extends: ADR 0059 guardrail 5 and directive 15, from the presence to the chat
  agent and AI Core (item 1), and ADR 0059 guardrail 4, last sentence only
  (item 4).
- Leaves in force: ADR 0031 (reads run free; every write, send or payment
  asks), ADR 0060 (owner answers, including that scans and red-team closure
  stay two-person), ADR 0013 (data package boundaries), and every risk gate,
  kill switch, staleness and drift check.
- Does not touch: ADR 0061 (still proposed). Nothing here concerns the 3D
  character, the presence artwork or `api/ai_presence_signals.py`.

## Context

Four questions were open after ADR 0059 and 0060, each one a rule the owner
set earlier when the platform had less to protect it with:

1. **Who may write.** Directive 15 / ADR 0059 gave the *presence* governed
   non-financial writes, and left the chat orchestrator (registered read-only
   in `ai/agent/specs/chat.py`) and AI Core as read-only. In practice the
   presence, chat and AI Core are one experience to the owner; a rule that lets
   one of them finish a settings change and not the next one is a rule the owner
   works around.
2. **Who may see AI Core.** AI Core is superadmin-only today (directive 22 for
   the presence; platform telemetry throughout). The platform also has paying
   users whose own account, risk and strategy data would make a useful AI Core
   of their own. There is no tenant-scoped AI Core and no approved design.
3. **Where market data comes from.** `CLAUDE.md` records the facts that
   constrain this. XAUUSD has no intraday source without a live feed: its
   yfinance ticker is deliberately empty (Yahoo delisted it, verified
   2026-07-26) and the bundled CSV is daily/weekly only, so the chart endpoint
   answers 503 and names the timeframes bundled history can serve. Five of the
   six symbols on `/ai-chart-dashboard` have a working yfinance ticker; XAUUSD,
   the instrument this platform trades, does not. Provider choice is today a
   per-feed concern spread over `data_layer/`, `data/` and `market_data/`
   (ADR 0013), not one policy that scores, routes and refuses.
4. **Whether the platform may open its own pull request.** ADR 0022 chose
   draft-only and said any later automatic step "must never become one without
   a new, explicit ADR superseding this one". The owner wants the draft to
   reach review without a human re-typing it, and wants merge to stay human.

Threat-modelled against the **AI control plane** (an agent acting outside its
scope; items 1 and 4) and the **data boundary** (untrusted or fabricated input
reaching the signal path; item 3). Item 2 is a tenant-isolation question and is
design-only here.

Nothing in this record is built. Every item names what must exist before it can
be switched on.

## Options considered

### Item 1 — writes beyond the presence

- **Keep the chat agent and AI Core read-only; only the presence writes.**
  Costs: three surfaces the owner experiences as one behave differently; the
  owner asks chat for a non-financial change and is told to find the presence.
- **Any registered tool, approval optional.** Costs: an injected instruction in
  anything the agent reads becomes an action; one model output from a financial
  tool. Rejected, as in ADR 0059.
- **Governed non-financial, reversible writes for every AI surface** (chosen):
  an approved `AgentSpec`, `ToolBus` only, a shown "what I am about to do"
  card, a plan-digest-bound approval, an outcome-carrying audit record. Costs:
  the write tier, the card and the audit record must be built (ADR 0059 phases
  S1 to S3, below), and each surface's spec must be reviewed separately.

### Item 2 — tenant AI Core

- **Build the tenant AI Core now.** Costs: it is a new user-facing surface on a
  money-moving platform, with a tenant-isolation boundary nobody has drawn;
  directive 5 requires a flow prototype before production UI.
- **Never give paying users an AI Core.** Costs: the capability the owner wants
  to sell is not offered.
- **Design only, behind a `flow-prototype` approval; no production UI until the
  owner approves the prototype** (chosen). Costs: nothing ships for paying users
  until the prototype is approved, and the design may be rejected.

### Item 3 — market data

- **One provider, chosen once.** Costs: a single provider's weak symbol or
  timeframe becomes the platform's gap, which is exactly the XAUUSD intraday
  situation today.
- **Fill gaps with a synthetic or interpolated series.** Costs: fabricated bars
  reach the signal path. Rejected outright; it contradicts the standing rule
  that the platform refuses to fabricate data.
- **A provider universe, scored per symbol and timeframe, routed with
  failover, refusing when none is good enough** (chosen). Costs: a scoring
  model, a registry of provider capabilities, a router, and the discipline to
  show "unavailable" more often than today instead of a plausible number.
- **Treat OANDA as a data provider.** Rejected by the owner: "OANDA is for
  execution, not streaming data". It is treated as an executor only.

### Item 4 — AI-authored pull requests

- **Keep ADR 0022 draft-only.** Costs: every improvement needs a human to
  re-enter the draft by hand; the pipeline is no faster than its typist.
- **Auto-branch, auto-PR, auto-merge after CI.** Costs: merge after "CI" is a
  gate that has not always run (GitHub Actions is billing-blocked; local CI is
  the evidence), and merge by the platform is a write path to its own source
  driven by untrusted text. Rejected: **merge stays human.**
- **Auto-apply and run in the API process.** Rejected outright, as in 0022:
  it executes model output beside broker keys and the database.
- **Open a branch and a pull request from an AI draft; a human reviews and
  merges; protected paths are refused** (chosen). Costs: the platform gains a
  write credential to a repository and a push path to build and defend; PR
  spam and prompt-steered patches become possible and are bounded below.

### Items 5 to 8 — approvals with one human

- **Leave model promotion two-person.** Costs: with the owner the only human,
  no model can ever be promoted, so the gate is unreachable rather than strict
  (though no model passes the statistical gate today anyway).
- **Let any superadmin, or the owner with a session flag alone, approve their
  own promotion.** Costs: no delay, no independent measurement, no review.
  Rejected.
- **Solo substitute: fresh TOTP, 24-hour time-lock, automated independent
  holdout re-run, weekly-review entry** (chosen, for model promotion only).
  Costs: weaker than two people; the same person controls every part.
- **Self-approval for every superadmin** (ADR 0060). Costs: any compromised
  superadmin account self-approves. Replaced by one pinned account.
- **One named owner account in protected config** (chosen). Costs: the account
  is not yet named, so until it is, self-approval fails closed.

## Decision

The owner chose each item on 2026-11-25. Where their words matter they are
quoted.

### 1. Governed non-financial writes for the chat agent and AI Core, as well as the presence

Non-financial, **reversible** writes may run under an approved `AgentSpec`,
through `ToolBus` only, with a shown "what I am about to do" card and an
approval bound to the plan digest, for **the chat agent and AI Core as well as
the presence**. The write tier, the card and the approval/audit record are the
ones already designed for ADR 0059; this extends who may hold them, not what
they are.

**Build scope: ADR 0059 steps S1 to S3** (the phases in
docs/security/OWNER_SELF_APPROVAL.md section 9):

- **S1** — the superadmin plus fresh-2FA check, its predicate, and the honour-list
  constant.
- **S2** — the TOTP step-up endpoint, `ApprovalRef` approver fields (ToolBus
  approvals record a requester but no approver today), and honouring sites 1 to 6.
- **S3** — the weekly self-approval list and notice. Any UI behind an approved
  flow prototype (directive 5).

Each registered write-capable spec is separately approved by someone other than
its owner (`ai/agent/registry.py`), starts with the smallest tool list, and
the existing chat spec `hopefx.assistant.chat` is **not widened by this
record**; widening it is a later, reviewed change to its spec.

**Excluded, and not reopened by this item:** anything at `paper_trading`,
`live_trading` or `irreversible` risk; any order, position, balance, payment,
withdrawal, risk-limit, kill-switch or model-promotion change; live trading;
and the protected-path floor (`ai/vault/protected.py`). These stay refused by
ToolBus as out-of-spec tools, not merely hidden from the card. "Reversible"
means the change can be undone through the platform without a financial or
trust consequence; a tool that cannot say so is not eligible.

### 2. A tenant-scoped AI Core for paying users: design only

A tenant-scoped AI Core for paying users is **designed, not built**, and the
design goes through a `flow-prototype` approval. **Platform telemetry stays
superadmin-only**: the ledger, presence signals, learning-loop state, model
health, incidents and anything about other tenants. A tenant sees their own
data only, by construction at the API (the caller's `sub`, as the chat tools
already do), not by hiding fields in the UI. **No production UI ships until the
owner approves the prototype.** The prototype must show what a tenant AI Core
can never show, not only what it can.

### 3. A market-data provider universe; OANDA is an executor only

The owner wants a **universe** of providers, not one: any provider can serve
the part where it is strong, and a provider that is weak or absent for a
symbol or timeframe is replaced by another that is stronger. "OANDA is for
execution, not streaming data": OANDA is registered as an executor only and
is not a candidate for market-data routing.

The design the build must satisfy (it is a design contract, not code):

1. **Score per (provider, symbol, timeframe)**, not per provider: coverage,
   freshness, gap rate, agreement with peers, latency, and licence/limit
   status, each measured and each carried with its `source` and `at`. An
   unmeasured score is `unmeasured`, never a default number, and never counts
   as good.
2. **Route** each request to the best-scoring eligible provider for that exact
   symbol and timeframe, and **fail over** to the next-best when the first
   times out, errs or falls below the quality floor.
3. **Refuse when none is good enough.** The existing rule is unchanged and is
   the point: the platform **refuses to fabricate data**. XAUUSD intraday has
   no source today, and until a provider scores above the floor for it the
   endpoint continues to answer 503 naming what can be served (the bundled
   daily/weekly history). A provider universe makes that refusal rarer only
   when a real source exists; it never replaces a refusal with a synthetic
   series, a stale bar, a resampled coarser series presented as finer, or a
   different instrument.
4. **Do not put a yfinance ticker back for XAUUSD.** The "delisted `GC=F`
   futures served as spot" defect is the cautionary case; a provider's claim
   to cover a symbol is verified against peers before it is scored above the
   floor.
5. **The staleness and drift gates are unchanged** and read the routed series
   like any other; a failover that lands on a staler provider is still refused
   by them.
6. **Package boundaries stand (ADR 0013):** the registry and router belong with
   market-data *access* in `data_layer/`; streaming and serving stay in
   `data/`; broker-side feeds stay in `market_data/`. This record does not move
   code across the line.
7. **Mixed sources are labelled.** A series assembled from more than one
   provider carries which bars came from which (`data_layer/mixed_source.py`
   is the existing place), so a backtest cannot silently train on a seam.

### 4. AI-authored pull requests: a branch and a PR from an AI draft; merge stays human

The platform may **open a branch and a pull request from an AI draft**. Merge
stays human. **Protected paths are refused.** This supersedes ADR 0022 step 4
only; it does not retire the rest of that record.

**What changes**

- ADR 0022, Decision, **step 4** ("A human applies it, locally or by handing it
  to a real coding session"): a human may now alternatively authorise the
  platform to publish the draft as a branch and pull request. The local/coding
  session route remains available.
- ADR 0022's bold sentence "This is NOT implemented as auto-merge, auto-commit,
  auto-branch, auto-PR or auto-run": **auto-branch, auto-PR and the commit
  that populates that branch are now permitted**, under the conditions below.
  **auto-merge and auto-run remain forbidden.**
- ADR 0059 guardrail 4, last sentence ("ADR 0022 stands: no AI output is
  applied, run or committed by the platform"): the words **"or committed"** no
  longer hold for a commit on an AI-authored branch. "Applied" and "run" still
  hold, and so does the first part of the guardrail: the presence, the chat
  orchestrator and every AgentSpec remain refused at the terminal routes.

**What does not change (explicit)**

- 0022 steps 1 to 3 and 5 to 6: a 2FA superadmin starts the draft; the model
  sees file **paths** only, no contents, environment or secrets; the draft is
  written verbatim under a `NOT APPLIED` header and audited; **normal tests,
  pre-commit, CI and code review** apply; **a human merges.**
- `drafts/` stays gitignored; the draft is untrusted model output until a
  human has authorised publishing it.
- 0022's rejection of in-process apply/run, and of merge after CI.
- Nothing runs the draft's content: the platform writes text to a branch, it
  does not execute it, in the API process or anywhere else.
- Conflicts with `draft_improvement`'s test
  (`tests/unit/test_admin_draft_improvement.py` fails if a process, VCS or
  apply path is added to that job): **the draft job itself stays draft-only.**
  Publishing is a separate, separately authorised action with its own
  credential and tests; when built, that test is updated deliberately in the
  same change, with the reason stated.

**Conditions that are part of this decision, not follow-ups**

1. **Protected paths are refused.** Every path in the diff is checked against
   `ai/vault/protected.py` (the floor; config can add paths, never remove one)
   before anything is pushed; a single protected path refuses the whole
   proposal, with a recorded reason, and no push occurs.
2. **Human authorisation to publish:** 2FA superadmin with a fresh TOTP, an
   approval bound to the digest of the exact diff, shown to the approver as
   the "what I am about to do" card. Self-approval follows ADR 0060 and the
   honour-list (item 1): it is permitted here only where the honour-list says
   so, and never at the financial, model-promotion, live-trading, HRI or
   AI-code-quorum sites the list excludes.
3. **Narrow credential.** The push credential can create branches and pull
   requests in this one repository and cannot merge, force-push, delete
   branches other than its own, change branch protection, touch workflows or
   read secrets. It is held outside the API process's reach as far as the
   deployment allows and is revocable by a persisted switch like the terminal
   kill switch.
4. **Bounded.** A cap on open AI-authored PRs and on proposals per day; the PR
   is labelled as AI-authored and carries the draft's `run_id`, the approval's
   digest and "NOT REVIEWED" until a human reviews it; the branch name is
   fixed-prefix.
5. **No workflow or hook edits.** Changes under `.github/`, hooks, settings and
   permission files are refused whatever the floor lists today.
6. **Audit.** Request, approval, refusal (with reason), push and PR creation
   are written to the superadmin audit chain with outcome (success, refused,
   outcome unknown). An unknown outcome is not retried blindly.

### 5. The owner is the only human; there is no second approver

The owner stated, 2026-11-25, that they are the **only human** operating this
platform. Every "second person" in an existing rule is therefore either the
owner again (where a record allows self-approval) or **nobody** (where it does
not). Items 6 to 8 follow from that fact; this item is the premise, and it is
not a control.

### 6. One named owner account for self-approval and for clearing the terminal kill switch (tightens ADR 0060)

ADR 0060 answer 1 let **every superadmin** self-approve (with a fresh 2FA), and
recorded the one-named-account restriction as a recommendation, not decided
(OWNER_SELF_APPROVAL.md D1). The owner has now decided it: **self-approval, and
clearing the terminal kill switch, are restricted to ONE named owner account,
pinned in protected configuration** (not in a request field, a database row an
admin can edit, or an environment variable a deployment default can unset;
placement follows the `ai/vault/protected.py` floor's rule of being
non-overridable by config). Any superadmin may still *trip* the kill switch
(ADR 0060 answer 7). A fresh TOTP at the moment of approval is still required.
This **narrows** 0060 answer 1 and removes its recorded caveat; it does not
widen anything.

**OPEN, not invented:** *which account.* The identity is **TBD**. Until the
owner names it, no account is the owner account, so self-approval and
kill-switch clearing fail closed (refused), not "any superadmin". The build
must not default to the first or only superadmin it finds.

### 7. Superadmin+2FA HTTP routes to register and approve AgentSpecs and model promotions; the approver comes from the token

Build superadmin+2FA HTTP routes to **register and approve `AgentSpec`s** and to
**approve model promotions**. **The approver is taken from the authenticated
token, never from a request field**: a body, query or header value naming the
approver (or the proposer) is ignored and a test must prove it (the same
reason `ChatRequest` carries no user field). Each route sits behind
`require_superadmin_2fa`, writes the audit record with outcome, and applies the
rules of items 1, 6 and 8; none of them weakens `ai/agent/registry.py::resolve_for_execution`,
which still refuses anything not approved.

### 8. Model promotion with no second human: the SOLO SUBSTITUTE (overrides the 2026-11-12 two-person re-affirmation for site 10 ONLY)

Site 10 of OWNER_SELF_APPROVAL.md (`ml/experiment_tracker.py::approver_problem`,
used by `ml/loop/promotion.py`) was listed "must not" and re-affirmed
two-person by the owner on 2026-11-12. With the owner as the only human that is
a promotion nobody can ever approve. The owner has decided, 2026-11-25, that
**for model promotion only**, in place of a second person, the approval is the
**solo substitute**, all four parts required together:

1. a **fresh TOTP** from the pinned owner account (item 6);
2. a **24-hour time-lock** between request and effect, during which the
   request can be cancelled;
3. an **automated, independent holdout re-run** of the candidate, by a path
   that is not the one that trained or selected it, whose result the approval
   is bound to; and
4. an entry in the **weekly review list**, marked `self_approved`, that the
   owner must acknowledge (an unacknowledged week shows a warning, ADR 0060).

**Stated plainly: this is weaker than two people.** It replaces an
independent human judgement with a delay, a repeat measurement and an
after-the-fact review, all under the control of the same person. It detects
and slows; it does not prevent a determined or compromised owner account.

**What stays exactly as it is:** the **statistical promotion gate is
unchanged** (`ml.oos_skill.skill_over_base_rate_check`, the holdout-only
challenger evaluation and the AUC-lower-bound margin in `ml/loop/promotion.py`,
and `promotion_eligible`); the solo substitute replaces only the *approver
differs from author* check, never the gate. **No model passes that gate today**
(measured 2026-11-08, WP-1; see CLAUDE.md), so this decision promotes nothing
and the gate keeps refusing. The staleness and drift checks and the
checksum-verified model loading are untouched.

**Where the solo substitute does NOT apply** (these stay as decided, and with
one human the two-person ones are effectively blocked):

- anything financial, live trading, and trading interventions (site 11);
- HRI confirmations (site 9);
- authorized scans (site 7) and red-team closure (site 8), which ADR 0060 kept
  two-person;
- AI-authored code quorum (site 12) and the `ai/vault/protected.py` floor.

**OPEN question for the owner, not decided here:** with a single human,
authorized scans, red-team closure, trading interventions and the code quorum
can only be approved by a **second account or a new decision**. Until one of
those exists they are blocked, which is the safe direction; the owner should
decide whether to add a second approver identity (a trusted person or a
separate break-glass account held offline) or to record a decision for each.

### 9. An optional `-ml` image variant on a separate worker

Add an **optional `-ml` image variant** carrying torch, transformers, peft and
the framework extras (`requirements-frameworks.txt`), **pinned and hashed**
like the main lock, running on a **separate worker**, not in the API image or
process. The default image and `requirements.txt` do not gain these packages.
This is what lets `ml/finetune/` and `ml/governed_training/` stop refusing with
`TrainerUnavailable`; it does not by itself train anything, register or activate
a model, or touch the promotion gate (item 8). Model artifacts it produces
remain subject to `ai/supply_chain` manifests and the checksum-verified loader.
Not built.

### 10. Terminal VM: later; build the VM-independent parts

The terminal VM comes **later**. The VM-independent parts (policy engine,
session recorder with the lock the scan audit store lacks, gateway contract,
tests that read the runner's compose file) may be built now. **The terminal
stays design-only and off until the owner provides a VM** (ADR 0060 answer 3);
nothing here starts a runner or opens a terminal route in a live state.

### 11. Admin-job egress: credential-free HTTPS_PROXY and a read-only DB URL

The scrubbed admin-job environment (`api/admin_jobs.py`, MASTER_OUTSTANDING
§A26) may now forward **`HTTPS_PROXY` only when its value carries no
credentials** (no userinfo; refused and not forwarded otherwise) and, for
reconciliation jobs only, a **read-only database URL** (a distinct setting, not
`DATABASE_URL`). **Excluded, unchanged:** credentialed proxies, and any
write-capable database access; `DATABASE_URL` itself stays withheld. The job
list stays fixed argv with enumerated options.

### 12. One governed browser-automation handler for read-only research sites

Register **ONE** browser-automation handler under `ai/automation/`'s
`GovernedActionRunner` for **read-only research sites**: https-only domain
allowlist (empty means none), dry-run by default, execution only after approval
by a **non-proposer** bound to the plan digest, every step through
`ToolBus.invoke`. No form submission, login, payment, trading or money words
(plan validation already refuses them). **Dependency, stated plainly:** the
non-proposer requirement is not relaxed here (site 1 is honourable only by the
item 6 owner account per item 1), but with the owner the only human this
depends on the **open second-approver question** of item 8; until it is
resolved by the owner's own self-approval under items 1 and 6, or a second
account, execution stays blocked and only dry runs happen.

## Consequences

Easy: the owner's non-financial intent can be completed from chat or AI Core
without hunting for the presence; an improvement can reach review as a real PR
with CI and a human reviewer; a data provider that is weak for one symbol no
longer caps the platform, and a missing source is named instead of papered
over; the tenant AI Core gets a real design before anyone builds it.

Hard, deliberately: the write path (item 1) and the PR path (item 4) widen the
set of things injection can aim at; they are contained by spec tool lists, the
digest-bound approval, the floor and a credential that cannot merge, and each
containment must be tested as a control, not asserted. Self-approval removes a
second pair of eyes at the honouring sites; the weekly list detects after the
fact rather than preventing. Item 3 will make the platform say "unavailable"
for symbols and timeframes it serves with a worse source today; that is the
refusal rule working. A provider score is only as honest as the peer data it is
checked against, so a symbol with one source cannot be cross-checked and must
say so.

Debt this creates or leaves visible: (a) ToolBus approvals have no approver
field (S2 adds it); (b) there is no platform "owner" role and ADR 0060 settled
the identity as superadmin plus fresh 2FA, so "the owner" at any new site means
that; (c) a repository write credential does not exist and its custody is an
owner and deployment decision; (d) the provider universe needs a measured peer
baseline that does not exist yet, and no provider has been scored; (e)
`docs/ai/OWNER_DIRECTIVES.md` directive 15 and
`docs/ai/MASTER_OUTSTANDING.md` §A26/`draft_improvement` text said "presence
only" and "no PR"; they now carry dated pointers here, and the ADR 0022 and 0059
records stay unedited.

**Nothing is built or switched on by this record.** Live trading stays
disabled until the production release gates pass and the owner separately and
explicitly activates it. No risk gate, kill switch, staleness check, drift
check, approval token, idempotency rule or authorization dependency is weakened
or changed. Offensive tooling stays out. The scan and red-team two-person rules
(ADR 0060) stand.

## Evidence

Owner decisions given in the pop-up of 2026-11-25; quoted where it matters.
Facts relied on, read from this branch on 2026-11-25: ADR 0022 (steps 1 to 6 and
its "must never become one without a new, explicit ADR" clause), ADR 0059
(guardrails 4 and 5, phase S1 to S3 in
docs/security/OWNER_SELF_APPROVAL.md section 9), ADR 0060 (identity and
two-person exceptions), `ai/vault/protected.py` (the floor, and that it reads no
environment), and `CLAUDE.md` (XAUUSD intraday has no source, yfinance ticker
deliberately empty, the 503 naming bundled timeframes, ADR 0013).

No runtime code ships with this record, so there is no behavioural evidence
yet, and none is claimed. The outcome file (outcomes/0062.md) records the
checkable expectations and stays pending until something is built.
`python scripts/adr.py --check` validates this record's form only.
