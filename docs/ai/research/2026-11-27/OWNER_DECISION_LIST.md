# Owner decision list (2026-11-27)

**Answered by the owner on 2026-11-27 (the first ten decisions): see [`OWNER_DECISIONS_ANSWERED.md`](OWNER_DECISIONS_ANSWERED.md).**

Status: a dated research record (tier T3, draft). Documentation only: no code was changed, no register was
regenerated, nothing was activated. Live trading stays disabled (DIR 17); this list does not authorise it and
does not ask the owner to weaken any risk gate, kill switch, staleness or drift check.

Built on worktree tip `33e7f81` of `origin/claude/brave-hamilton-f9ih9s` (2026-11-27). Every claim names its
source. Where the evidence is not in the repository the entry says UNVERIFIED. Where two sources disagree the
entry, or the section "Contradictions between sources", says so.

## How to read this list

* Source ids are prefixed because the sources reuse the same letters. `GAP:` is
  `docs/ai/research/2026-11-26/CAPABILITY_GAP_ANALYSIS.md` (GAP:D-01 is the XAUUSD data gap). `PW:` is
  `docs/ai/prototypes/presence-world/REMAINING.md` (PW:D-1 is camera consent). `MO:` is section A of
  `docs/ai/MASTER_OUTSTANDING.md` (MO:A19 is the strategy manager). `REG:` is a finding id in
  `docs/audit/CORRECTION_REGISTER.md`. `DIR n` is a directive in `docs/ai/OWNER_DIRECTIVES.md`. `DEC n` is an item
  in `docs/ai/handover/2026-11/OWNER_DECISIONS_2026-11-12.md`. `ADR nnnn` is `docs/decisions/nnnn-*.md`. `CL` is
  `CLAUDE.md`.
* Decision ids are `T<tier>-<nn>`. Each decision is one question that can be answered with a short choice
  (A, B or C). A decision the sources already partly settled is re-scoped to the open remainder, and says so.
* Legal and regulatory entries state the question a lawyer must confirm. **This is not legal advice** and nothing
  here replaces counsel.
* Sizes and costs are guesses unless a source measured them.

## One-page summary

### The 10 decisions to take first, in order

1. **T0-01** Say what HOPEFX is (software vendor, signal or copy-trading operator, or execution intermediary) and name the first one or two markets. Every legal item waits on this.
2. **T0-03** Commission one scoped counsel review (AML, retention, DPIA and processing record, EU AI Act table, wording) after T0-01; the repo drafts the factual tables first.
3. **T0-02** Set a policy for the 123 anonymous routes that have no recorded decision, by category (not route by route).
4. **T0-07** Make trial expiry and the Stripe webhook replay guard durable (the paid plan itself is already durable per MO:A25 item 1).
5. **T0-06** Approve a camera privacy and retention policy before any camera, vision or incident-view build.
6. **T0-05** Decide whether marketplace and copy-trading performance figures stay visible, and under what counsel-approved wording.
7. **T0-09** Confirm in writing that the first artifact link showing the Mixamo-derived models is private (a one-minute owner action).
8. **T1-02** Name the one owner account (the owner-stated `Hopefx` is UNVERIFIED). Until named, self-approval and kill-switch clearing refuse everyone.
9. **T1-01** Fix the hosted CI billing block, or choose a self-hosted runner. Every "gate passes" today is local evidence.
10. **T1-04** Name the licensed intraday XAUUSD data source and check its redistribution terms.

Right after these: T0-04 waits on counsel (T0-03), T0-08 waits on a read-only host check, and T1-05 (what the ML
layer is for) is the next large unblocker.

### Counts

Decisions per tier (verified by the script recorded in section "How this document was checked"):
**Tier 0 = 9, Tier 1 = 12, Tier 2 = 17, Tier 3 = 20, total 58.**

| Tier | Meaning | Decisions |
|---|---|---:|
| 0 | Blocks a safety or legal exposure now | 9 |
| 1 | Unblocks the most other work | 12 |
| 2 | Product direction | 17 |
| 3 | Later or optional | 20 |

Coverage: all 39 GAP rows flagged "owner decision needed" and all 32 PW rows flagged "owner decision needed" appear
in a decision, in the already-decided list, or in the coverage appendix (checked by script). GAP:B-01 is flagged
"no owner decision" in the gap analysis but was named by the requester, so it is included as T0-07.

### Partly or wholly settled already (do not re-ask)

See section "Already decided, do not re-ask". Notable: RPO 24 hours and RTO 4 hours (MO:A1), `User.plan` is the
plan authority (MO:A25 item 1), the 600-trade evidence bar stays unmet and the 82 trades are accepted
(REG:EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA), the terminal goes on one VPS behind gVisor (ADR 0065), and
self-approval is limited to one named owner account (ADR 0062 item 6; only the identifier is open).

---

## Tier 0: blocks a safety or legal exposure now

Order inside the tier is by how much other work each one blocks.

### T0-01. What HOPEFX is, and where it is offered first

**Question.** Which activity does the platform perform, and in which one or two countries will it be offered first?

**Options.**
* A. Software and analytics vendor: signals and analysis shown to the user, the user's own broker executes, no custody of client money, no operation of a copy-trading service. Main risk: signals can still count as investment advice or a regulated recommendation in some countries, and the fiat wallet, withdrawal and copy-trading code already exist and would have to stay off for A to be true.
* B. Signal and copy-trading operator: strategies are published and others copy them. Main risk: the most regulated retail model, and the platform cannot yet prove any performance (REG:F240 OPEN; GAP:T-02).
* C. Execution intermediary or holder of client funds. Main risk: broker or payment licensing; live execution is disabled by DIR 17 and `LIVE-EXEC-AUTH-GAPS` is OPEN, so C is not buildable safely today.

**Recommendation.** A as the working assumption, with at most two named launch markets, and B and C held off until counsel answers. Reason: it matches the measured state (live disabled, paper only, wallet debit flag off by default per CL and ADR 0021). It is a working assumption for planning, not a legal conclusion.

**Unblocks.** T0-03, T0-04, T0-05, T1-10, T2-10 (tax), T3-07 (localisation), T3-12 (best execution), T3-13 (statements); the Terms and Risk page stops being generic.

**If undecided.** `TermsAndRiskDisclosure.tsx` stays a generic jurisdiction template (GAP:R-01) and every legal workstream has no scope.

**Depends on.** Nothing. Take first.

**Sources.** GAP:R-01, GAP:R-05, GAP:U-04, GAP section d.2; CL (wallet and live-disabled notes); DIR 17.

**Question for a lawyer (not legal advice).** Which regulated activities does each of A, B and C amount to in each target market; whether a licence or authorisation is required to offer or market in that market; and what retail warnings, leverage or marketing limits apply.

### T0-02. Policy for the 123 anonymous routes with no recorded decision

**Question.** Which categories of unauthenticated route stay public, which close, and which require a token?

**Options.** (Counts are from `docs/ROUTE_AUTH_MATRIX.json`: 300 anonymous routes, of which 123 carry the reason "UNDECIDED"; the test ceiling in `tests/unit/test_route_authorization_matrix.py` is also 123.)
* A. Default-deny: all 123 require a token unless the owner names a category public. Main risk: breaks any signed-out page that calls them; which pages do so is UNVERIFIED.
* B. Category policy. Public: the status and `/api/health` summaries (5). The 54 `/api/v1` mirrors follow whatever is decided for their `/api` twin (that every mirror has a twin among the 123 is UNVERIFIED). Closed or network-restricted: `/metrics`, `/openapi.json`, `/redoc`, `/docs`, `/docs/oauth2-redirect`, `/health/detailed`, `/health/invariants`, `/health/ledger`. Token required: market data and analysis (`/api/dom` 7, `/api/timesales` 7, `/api/orderflow` 6, `/api/news` 11, `/api/macro` 3, `/api/dashboard` 3, `/api/sentiment`, `/api/stream` 3, `/ws/live`, `/stream`). Owner names the remaining 13 (`/api/billing` 2, `/api/system` 2, `/godmode`, `/mobile`, `/paper-trading`, and the single routes under `/api/backtesting`, `/api/copy-trading`, `/api/custom-indicators`, `/api/nuclear`, `/api/performance`, `/api/web-vitals`). Main risk: market-data routes may be an intended teaser, and the data licence (T1-04) may forbid anonymous redistribution.
* C. Leave undecided and hold the ceiling at 123. Main risk: the number never falls and each route is an unreviewed public surface.

**Recommendation.** B. Reason: it decides by category so the owner answers about ten lines instead of 123, and it closes the diagnostic routes that expose internals first. `app.py` disables `/docs` and `/openapi.json` when `APP_ENV=production` (GAP:E-01), yet the matrix lists them as served anonymous; which environment the matrix measured is UNVERIFIED.

**Unblocks.** Lowering the ceiling; GAP:E-01 (public API surface); T2-07; honest data-licence compliance for T1-04.

**If undecided.** 123 routes answer without a token and no one has said that is intended (the repo's own matrix labels them UNDECIDED).

**Depends on.** T0-01 (who the users are). Soft link to T1-04.

**Sources.** `docs/ROUTE_AUTH_MATRIX.json`; `scripts/route_auth_matrix.py` (reason vocabulary); `tests/unit/test_route_authorization_matrix.py` (ceiling 123); GAP section a (300 anonymous routes), GAP:E-01.

### T0-03. Commission one scoped counsel review, and who drafts the facts

**Question.** How is the legal package produced: one scoped engagement, separate engagements, or repo-drafted facts reviewed by counsel?

**Options.**
* A. One scoped engagement after T0-01 covering AML programme (GAP:R-02), retention schedule (GAP:R-03), DPIA and record of processing (GAP:R-04), EU AI Act classification (GAP:A-08), and copy-trading and claims wording (T0-05). Main risk: broad scope costs more up front.
* B. Separate engagements as each item comes due. Main risk: duplicated fact-finding and inconsistent answers.
* C. The repo drafts the factual tables first (data map for the processing record, a feature-by-AI-Act-tier table, the retention matrix, AML screening facts including list-snapshot age), then counsel reviews and judges. Main risk: a wrong draft can anchor counsel; the drafts must be labelled drafts.

**Recommendation.** C feeding A. Reason: counsel's time goes to judgement rather than discovery, and the gap analysis already names the first steps as documentation only (GAP:R-04, GAP:A-08, GAP:R-02). Whether the owner already has counsel is UNVERIFIED.

**Unblocks.** T0-04, T0-05, T1-07 (cross-border and vendor terms), T1-10, T2-09 (AI feedback storage).

**If undecided.** No DPIA, no processing record, no written AI Act classification, and no AML programme evidence exist (GAP:R-02, R-04, A-08).

**Depends on.** T0-01.

**Sources.** GAP:R-02, GAP:R-03, GAP:R-04, GAP:A-08, GAP section d.2 (question list).

**Question for a lawyer (not legal advice).** Whether a DPIA is required and for which features; which AML duties apply to fiat deposits and withdrawals; the AI Act tier of each feature (signals, chat, KYC assist, perception) and the duty to tell users they interact with a machine; cross-border transfer when hosted AI vendors receive user text.

### T0-04. What deleting or exporting an account does, per record class

**Question.** For each record class (ledger, KYC, orders, journal, chat memory, audit), should account erasure keep, anonymise or delete it?

**Options.**
* A. Anonymise personal fields and keep financial, KYC and audit records for the period counsel states. Main risk: needs a per-table list (GAP:U-02 counts 22 user-keyed columns against 9 foreign keys to `users.id`, so 13 columns have no foreign key).
* B. Hard delete everything not legally required. Main risk: destroys records a regulator may expect to be kept.
* C. Soft delete only (disable the account, keep everything). Main risk: does not honour an erasure request.

**Recommendation.** A, with self-service export of the user's own data and the matrix signed off by counsel. Reason: today `DELETE /api/auth/account` runs `session.delete(user)` while its docstring says "all associated data" (`api/settings_extended.py:489-512`), which is wrong in both directions. Which tables are left behind is not listed in the sources.

**Unblocks.** GAP:R-03 (retention), self-service export (GAP:U-02), T0-06 retention numbers, a test that deletion leaves no readable personal data outside required records.

**If undecided.** "Delete account" keeps its misleading docstring and orphaned rows; no user can export their own data without an admin.

**Depends on.** T0-01, T0-03.

**Sources.** GAP:U-02, GAP:R-03, GAP section d.1 item 2.

**Question for a lawyer (not legal advice).** Which GDPR Article 17(3) exceptions, or local equivalents, cover ledger, KYC, audit and AI-decision records, and for how long each must be kept.

### T0-05. Marketplace, leaderboard and copy-trading claims

**Question.** Do performance figures and the copy-trading start flow stay visible to users, and under what wording?

**Options.**
* A. Hide marketplace and leaderboard performance figures and the copy-trading start button until counsel approves wording. Main risk: removes features users may already see.
* B. Keep them, but label every figure backtest, paper or live-verified, and show counsel-approved capital-at-risk text on the copy-trading page. Main risk: the platform has no forward-verified evidence behind any figure (REG:F240 OPEN), so every figure would read "backtest" or "paper".
* C. Keep as is. Main risk: `TermsAndRiskDisclosure.tsx:97` holds only a general warning and the copy-trading page has none (GAP:T-03).

**Recommendation.** B, with A for any figure that cannot be labelled. Reason: the repo already enforces "no performance figure without a label and a source route" on AI pages by test, so the rule exists elsewhere. Whether copy trading is reachable by production users is UNVERIFIED (a plan gate exists).

**Unblocks.** GAP:T-02, GAP:T-03, GAP:R-06; any marketplace launch.

**If undecided.** Performance claims stay unreviewed financial-promotion text.

**Depends on.** T0-01 (wording per market), T0-03.

**Sources.** GAP:T-02, GAP:T-03, GAP:R-06; REG:F240; REG:EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA.

**Question for a lawyer (not legal advice).** Whether showing performance figures or enabling copy trading counts as a financial promotion or a regulated service in the chosen markets, and the required warning text and placement.

### T0-06. Camera data policy (consent, retention, who may view)

**Question.** What may be done with camera input, and for how long is anything kept?

**Options.**
* A. No frames stored or sent off the page; live view only; consent per session with a revoke button; viewable by the owner only; remove the `consented: true` literal; remove the mock camera tiles from the incident view until real feeds are built. Main risk: no incident video evidence.
* B. Short retention of evidence clips (for example 30 days), owner-only, audited, consent until revoked. Main risk: storing faces and room video is biometric-adjacent data and needs the DPIA first (T0-03).
* C. No camera features at all. Main risk: the existing opt-in paths (hand camera, scanner) would be retired.

**Recommendation.** A. Reason: DIR 20 already requires stored consent with a revoke button and a design before any build; A is the smallest design that satisfies it. Also note: the consent store in `ai/privacy/consent.py` defaults to process memory (`_STORE = _MemoryStore()`), so grants and revocations are lost on restart unless a deployment calls `set_store` with a durable store; whether any deployment does is UNVERIFIED.

**Unblocks.** PW:D-4, PW:D-6, DIR 23 (the incident view), GAP:A-09 (vision in production), the P-05 device layer; closes the flagged defect PW:D-2.

**If undecided.** DIR 23 stays "not designed"; the literal `consented: true` stays at `VisualIntelligenceWorkspaces.tsx:161`. That file's own comment (lines 156-160) says the literal is a client triage flag and not a consent grant, so whether it counts as the defect DEC 8 flagged is itself open.

**Depends on.** T0-03 (DPIA) only for option B; option A can be approved without it. T0-04 sets retention numbers for B.

**Sources.** PW:D-1, PW:D-2, PW:D-4, PW:D-7, PW:L-3, PW:A-10, GAP:P-01, GAP:A-09, DIR 20, DIR 23, DEC 8, ADR 0060 item 8, `docs/decisions/outcomes/0060.md`.

**Question for a lawyer (not legal advice).** Whether camera frames or derived expressions are special-category data in the chosen markets, the lawful basis and the retention limit.

### T0-07. Make trial expiry and the Stripe webhook replay guard durable

**Question.** How much subscription state moves from process memory to the database?

**Options.**
* A. Minimal: persist processed Stripe webhook event ids and a trial end date (migration). Main risk: two records of truth (`User.plan` plus the trial end).
* B. A full subscriptions table. Main risk: larger migration for little extra benefit while `User.plan` is the plan authority.
* C. Accept as is while there is one worker. Main risk: after a restart or a second worker, a replayed `checkout.session.completed` could extend `end_date` for free (the code comment says so), and trials do not expire.

**Recommendation.** A. Reason: MO:A25 item 1 already decided `User.plan` is authoritative and `require_plan` reads it (`monetization/subscription.py` `_plan_of_record`), so a paid plan survives a restart; what remains in memory is `_subscriptions`, `_user_subscriptions` and `_processed_webhook_events` (`monetization/subscription.py:300-310`) and "a trial still has no expiry". This narrows GAP:B-01, which says entitlement state is lost on restart. Not executed here: UNVERIFIED by running a restart.

**Unblocks.** GAP:B-01, trial expiry, GAP:B-04 (affiliate persistence is a related separate gap).

**If undecided.** Webhook dedup and trial state vanish on restart; the risk is a replay and non-expiring trials, not loss of a paid plan.

**Depends on.** Nothing. This is an engineering choice with a money consequence, so it is listed for the owner's sign-off; GAP:B-01 itself flags no owner decision.

**Sources.** GAP:B-01, MO:A25 item 1, `monetization/subscription.py`, `tests/unit/test_plan_gate_reads_user_plan.py`.

### T0-08. Terminal runtime: authorise the host check and name the anchor sink

**Question.** May the read-only `/dev/kvm` and gVisor check run on the production VPS, and where do session hash anchors go?

**Options.**
* A. Yes: run the check on the VPS, build nothing yet, and the owner names the off-host sink for session hashes. Main risk: any command on the production host needs care; the check is described as a check, not a build (ADR 0065 outcome item 1).
* B. Keep it design only; run the check on a throwaway VPS first. Main risk: delay and a small cost.
* C. Drop the terminal and keep fixed superadmin jobs (MO:A26). Main risk: reverses DIR 14.

**Recommendation.** A for the check only. Reason: DIR 14 allows the terminal, ADR 0065 chose one VPS with gVisor and left exactly these items open (`/dev/kvm` check outstanding, gVisor never run anywhere, anchor sink "still open", egress allowlist open). Listed in Tier 0 because putting code execution beside the money application is a safety call; nothing is built today, so present exposure is nil.

**This re-scopes the older answer.** DIR 14, DEC 3 and PW:E-1 say "separate VM; provide a host". ADR 0065 superseded that on 2026-11-25 (DIR 14 itself records the update). Only the narrowed items above remain open. The pinned account `Hopefx` is T1-02.

**Unblocks.** PW:E-2, GAP:P-03, the terminal build.

**If undecided.** The terminal stays design only; `SUPERADMIN_TERMINAL_ENABLED` stays unread by any code.

**Depends on.** T1-02 (pinned account) for the build, not for the check.

**Sources.** ADR 0065, `docs/decisions/outcomes/0065.md`, DIR 14, DEC 3, PW:E-1, PW:E-2, PW:E-3, GAP:P-03, MO:A26.

### T0-09. Confirm the Mixamo-derived models are private

**Question.** Is the first published artifact link that shows the Mixamo-derived models (Michelle, Xbot) set to private?

**Options.**
* A. Owner confirms in writing that the link is private. Main risk: nothing in the repository can verify it (PW:F-2 is UNVERIFIED).
* B. Delete the published artifact. Main risk: loses the review copy.
* C. Replace the models with clearly licensed ones now. Main risk: no verified ship-licensed rigged character with facial blendshapes was found (ADR 0061 evaluation); cost and delay.

**Recommendation.** A now, C before anything ships (DIR 19, ADR 0060). Reason: costs one minute and closes the only exposure that exists today. Whether Mixamo's terms allow redistribution is not read in the repository (UNVERIFIED); that is a licence question for the owner or counsel.

**Unblocks.** PW:F-1 planning; T1-08.

**If undecided.** Possible redistribution of third-party assets with unknown terms.

**Depends on.** Nothing.

**Sources.** PW:F-1, PW:F-2, DIR 19, DEC 5, ADR 0060 item 5.

---

## Tier 1: unblocks the most other work

### T1-01. Hosted CI: fix billing, run a self-hosted runner, or keep local evidence only

**Question.** How do the 24 CI jobs get a runner?

**Options.**
* A. Fix the GitHub account billing or raise the spending limit (an owner account action). Main risk: recurring cost.
* B. Self-hosted runner per `docs/runbooks/ci-self-hosted-runner.md` (labels `self-hosted,linux,x64,hopefx`). Main risk: a runner on the production VPS widens the attack surface; a separate host does not exist yet.
* C. Rely on `scripts/local_ci.py` records only. Main risk: nothing is independent or signed, and SLSA-style provenance stays impossible (GAP:S-01).

**Recommendation.** A if the cost is small, otherwise B on a host that is not the app host. Reason: GitHub names the cause itself ("recent account payments have failed or your spending limit needs to be increased", run 44249847174, REG:CI-GATES-NEVER-RAN), so no repository change can fix it.

**Contradiction.** REG:CI-GATES-NEVER-RAN (2026-11-14) says a local CI equivalent was "considered and rejected", while `scripts/local_ci.py`, `docs/LOCAL_CI.md` and a 2026-11-08 section of MO describe one that exists, and CL presents it as the evidence source. Which statement is current is not resolved by the sources.

**Unblocks.** GAP:O-01, GAP:S-01, GAP:O-02, T1-06, REG:F95.

**If undecided.** Every "gate passes" statement stays local evidence only.

**Depends on.** Nothing.

**Sources.** GAP:O-01, REG:CI-GATES-NEVER-RAN, REG:F95, `docs/LOCAL_CI.md`, MO:A3 (nightly runs, decided in ADR 0014).

### T1-02. Name the one owner account

**Question.** Which account identifier is the pinned owner account?

**Options.**
* A. `Hopefx` (the owner-stated identifier in ADR 0065), after confirming it exists as a superadmin with a TOTP step-up enrolled. Main risk: it is UNVERIFIED that the account exists as stated.
* B. A different account the owner names. Main risk: none beyond the same verification.
* C. Leave unnamed. Main risk: self-approval and kill-switch clearing refuse everyone, by design (ADR 0062 item 6).

**Recommendation.** A once verified. Reason: ADR 0062 item 6 already decided that self-approval and the terminal kill-switch clear belong to one named account in protected configuration and left only the identity open; the build "must not default to the first or only superadmin it finds".

**Unblocks.** Owner self-approval (DIR 16), kill-switch clearing, the solo substitute for model promotion (ADR 0062 items 7 and 8), AgentSpec approval routes, the weekly review (PW:L-5), T0-08 build.

**If undecided.** All of the above fail closed.

**Depends on.** Nothing.

**Sources.** ADR 0062 item 6, ADR 0065 item 2, DIR 16, DEC 1, PW:C-5.

### T1-03. A second approver, or leave blocked

**Question.** With the owner as the only human, how do two-person approvals (authorised scans, red-team closure, trading interventions, AI-authored code quorum) get a second approver?

**Options.**
* A. Add a second named identity: a trusted person or an offline break-glass account. Main risk: the break-glass account is itself a target.
* B. Record a per-kind solo-substitute decision. Main risk: weakens a control the owner chose to keep two-person in ADR 0060 answer 2.
* C. Leave blocked until a second person exists. Main risk: those workflows do not run.

**Recommendation.** C for now, A when there is a concrete need. Reason: ADR 0062 item 8 records that blocking is "the safe direction"; ADR 0063 depends on this answer.

**Unblocks.** Authorised scans, red-team closure, ADR 0063 (T2-06), PW:C-4 (approver binding), execution by the governed action runner.

**If undecided.** Those items stay blocked.

**Depends on.** T1-02.

**Sources.** ADR 0062 item 8, ADR 0060 answer 2, ADR 0063 open question 1, ADR 0064 "One human approver", PW:C-4, GAP:A-07.

### T1-04. A named, licensed intraday XAUUSD source

**Question.** Which provider supplies intraday XAUUSD, under terms that allow display to users?

**Options.**
* A. Twelve Data (the live config enables it per MO:A0, commit `237e5c7`), after reading its terms for XAUUSD intraday coverage and redistribution. Main risk: coverage and terms are UNVERIFIED here.
* B. Shortlist another vendor. Main risk: new integration work.
* C. Stay daily-only with the honest 503. Main risk: five of six chart symbols have intraday and the instrument the platform exists for does not (CL).

**Recommendation.** A, checked first. Reason: MO:A0 records the owner's 2026-10-24 answer ("any key ... with proper route and guidance", key held in the host `.env`), and ADR 0062 chose a provider universe scored per symbol and timeframe with OANDA as executor only. Left open is a named provider with licence terms. Do not put a yfinance XAUUSD ticker back (CL).

**Unblocks.** GAP:D-01, GAP:T-05, GAP:D-06, 1h charts, the A0 retrain, T1-05.

**If undecided.** XAUUSD intraday returns 503 and the retrain stays blocked.

**Depends on.** T0-01, soft link to T0-02.

**Sources.** GAP:D-01, MO:A0 (owner answers 2026-10-24), ADR 0062 item 3, CL.

**Question for a lawyer (not legal advice).** Whether the vendor's licence permits showing its data to platform users and to anonymous visitors, and any redistribution limit.

### T1-05. What the ML layer is for

**Question.** Stop building direction models and repurpose the layer, or keep trying?

**Options.**
* A. Repurpose: stop direction models; use a calibrated EWMA volatility forecast in risk sizing and stop distance, judged by a VaR backtest (Kupiec and Christoffersen tests). Main risk: it feeds risk sizing, so it needs its own review and must not weaken any gate.
* B. Keep direction research, register nothing until a model beats the base rate with an AUC lower bound above 0.5 (the gate is unchanged). Main risk: more effort without a measured edge.
* C. A as the product feature and B as a labelled research lane. Main risk: two tracks to maintain.

**Recommendation.** C. Reason: MO:A0 recommends stopping direction models ("Owner decision needed on whether to repurpose the ML layer this way") and CL records the 2026-11-08 retrain: no direction model beat the base rate on clean data.

**Unblocks.** REG:MODEL-166-DAYS-OLD, REG:NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET, GAP:A-05, GAP:A-06, GAP:A-10, T3-09.

**If undecided.** The freshness gate keeps refusing inference (correct) and ML work has no target.

**Depends on.** Soft link to T1-04.

**Sources.** MO:A0, REG:MODEL-166-DAYS-OLD, CL, GAP:A-05.

### T1-06. How this branch reaches main

**Question.** How does the working branch land on `main`?

**Options.**
* A. One merge PR, as PR #315 did (666 commits in one merge per CL), verified by local CI on Python 3.11 and 3.12. Main risk: an unreviewable diff; the only human reviewer is the owner.
* B. Slice into area PRs. Main risk: the branch is 644 commits ahead of `origin/main` (measured today with `git rev-list --count origin/main..HEAD`), so slicing is large work.
* C. Treat the working branch as the trunk and never merge. Main risk: `main` goes stale and deploy scripts that read `main` mislead.

**Recommendation.** A. Reason: it has precedent in this repository and DIR 27 already fixed the consolidation approach onto the working branch.

**Contradiction.** CL names `claude/add-new-skills-lys862` as the follow-up branch; the current working branch is `claude/brave-hamilton-f9ih9s`. DEC lists "PR #414 merge route" as still open.

**Unblocks.** Deploy from `main`, a clean release record.

**If undecided.** `main` keeps drifting.

**Depends on.** T1-01 (soft).

**Sources.** DEC "Still open", DIR 27, `docs/audit/evidence/consolidation_disposition_2026-11-26.md`, CL.

### T1-07. Hosted-model egress policy, and whether hosted output may train a model (O4)

**Question.** Does a superadmin save an egress policy that lets named hosted vendors receive text, and may their output be used for training?

**Options.**
* A. Save a policy naming one vendor, zero retention on, O4 answered "no" for that vendor. Main risk: user text leaves the host (cross-border question, T0-03).
* B. Stay local-only (`llm_local_only` true) indefinitely. Main risk: weaker answers on user-facing tasks.
* C. Save a broad policy. Main risk: vendor terms unread.

**Recommendation.** B until counsel has read the vendor terms (T0-03), then A for one vendor, with O4 "no" by default. Reason: ADR 0064 authorises hosted models but they take effect only when a superadmin saves the policy; O4 is recorded as OPEN and undecided per vendor.

**Unblocks.** The eval call-budget lane, assistant quality, distillation paths that depend on O4.

**If undecided.** Hosted vendors stay blocked (the safe state).

**Depends on.** T0-03.

**Sources.** ADR 0064 (item 1, O4), MO:A22 (decided), PW:L-4, DEC "Still open" (AI_ZERO_RETENTION and egress default).

**Question for a lawyer (not legal advice).** Each vendor's terms on training from outputs, data retention, and cross-border transfer of user text.

### T1-08. ADR 0061: the rigged 3D character

**Question.** Choose option (a), (b) or (c) of ADR 0061 (status: proposed, no outcome file).

**Options.**
* (a) Character replaces the artwork. Main risk: reverses ADR 0045 and needs a licensed asset that does not exist.
* (b) Character beside the artwork behind a flag, artwork as default and fallback. Main risk: two renderings to maintain and a loader to build in React Three Fiber.
* (c) Keep the procedural figure. Main risk: does not meet the owner's wish for a character that changes form.

**Recommendation.** (b), as the recording agent recommended (it is not decided). Reason: keeps ADR 0045, keeps the no-WebGL fallback, satisfies ADR 0049 by tying visible behaviour to measured events.

**Unblocks.** PW:I-1 (port to React), PW:L-1, PW:F-1.

**If undecided.** The 3D world stays a mock prototype.

**Depends on.** T0-09 (assets), T2-02 (flow-prototype approval, DIR 5).

**Sources.** ADR 0061, PW:L-1, PW:I-1, GAP:P-02.

### T1-09. Authorise a timed restore drill

**Question.** Where is a restore timed against the decided 4-hour RTO?

**Options.**
* A. Restore the latest real snapshot into a scratch database on the VPS. Main risk: real user data in a scratch database needs access control (and whether a production database with real users exists is UNVERIFIED).
* B. Restore a synthetic production-sized database with no personal data. Main risk: not representative of real data.
* C. Skip. Main risk: an unmeasured restore on a platform with a money ledger.

**Recommendation.** A if real data exists, otherwise B. Reason: MO:A1 decided RPO 24 hours and RTO 4 hours on 2026-10-24 and says whether a verified restore finishes inside 4 hours "has not been measured on a production-sized database"; no scheduled drill exists (GAP:D-05).

**Unblocks.** GAP:D-05, the point-in-time-recovery decision, GAP:O-08.

**If undecided.** The RTO is a number nobody has measured.

**Depends on.** Nothing.

**Sources.** MO:A1, GAP:D-05, `docs/runbooks/database-restore.md`.

### T1-10. KYC provider and countries

**Question.** Which KYC provider, for which countries, and when does it switch on?

**Options.**
* A. Sumsub. B. Onfido. (Both are wired in `compliance/kyc_provider.py`; the mock is refused in production.) Main risk: no sandbox applicant run is recorded (GAP:U-03).
* C. Defer until fiat withdrawals are in scope (T0-01). Main risk: none today; the debit flag is off and live is disabled.

**Recommendation.** C now, then pick one provider and record one sandbox applicant run when T0-01 puts withdrawals in scope. REG:F198 (the `/kyc` direct-navigation 404) is a defect to fix regardless.

**Unblocks.** GAP:U-03, withdrawals.

**If undecided.** KYC stays wired but unproven.

**Depends on.** T0-01, T0-03.

**Sources.** GAP:U-03, REG:F198.

**Question for a lawyer (not legal advice).** Which identity checks and countries are required before withdrawals.

### T1-11. Dependency advisories with no fix: accept, move, or replace

**Question.** For `ecdsa` (PYSEC-2026-1325, via `hdwallet`, on the deposit-address path), what is the decision?

**Options.**
* A. Accept with written reasons. Main risk: a key-recovery timing attack on a payment path.
* B. Move it off the request path. Main risk: engineering work.
* C. Replace the dependency. Main risk: larger change on the payment path.

**Recommendation.** Re-run `pip-audit` first (that is not an owner decision), then B if deposit addresses are live (UNVERIFIED), and A with reasons for `chromadb` (embedded client only) and `nltk` if not on a request path. Reason: the findings date from 2026-09-09 (PROGRAMME_PLAN) and were not re-measured; `pip-audit` is not installed in the research environment.

**Unblocks.** GAP:S-05.

**If undecided.** Three advisories stay without an owner's decision.

**Depends on.** Nothing.

**Sources.** GAP:S-05, `docs/ai/PROGRAMME_PLAN.md` section 2.

### T1-12. Mean-reversion stop that lands on the wrong side of the entry

**Question.** How should the stop be set when the band-anchored stop would invert?

**Options.**
* A. `min(lower * 0.99, entry * 0.99)`. Main risk: changes the stop distance every downstream risk model sizes from.
* B. Anchor the stop to the fill. Main risk: discards the band as the risk reference.
* C. Refuse the signal when the stop would invert (fail closed). Main risk: trades less.

**Recommendation.** C. Reason: matches the owner's recorded fail-closed choices (MO:A14, MO:A6); MO:A19 measured 990 broken stops against 887 correct over 3,000 ranging windows. Live strategy signals are off (MO:A18, owner 2026-09-24), so the effect today is backtests and paper; whether the current code still has the defect is UNVERIFIED (F286 is not in the correction register).

**Unblocks.** MO:A19 item 1; re-baselining the strategy.

**If undecided.** About half of mean-reversion signals in backtests carry an unusable stop.

**Depends on.** Nothing.

**Sources.** MO:A19 item 1, MO:A18, MO:A14.

---

## Tier 2: product direction

### T2-01. Passkeys (WebAuthn) and the assurance target

**Question.** Add passkeys as an optional second factor, a replacement, or not now?

**Options.** A. Optional add-on beside TOTP. Main risk: two flows to secure. B. Replace TOTP for money routes. Main risk: lockout and recovery design. C. Not now. Main risk: TOTP can be phished on a money-moving platform.

**Recommendation.** A after an ADR choosing the NIST AAL target and a vetted library; nothing in the repo mentions WebAuthn today (GAP:U-01).

**Unblocks.** GAP:U-01. **If undecided.** TOTP only. **Depends on.** Nothing. **Sources.** GAP:U-01.

### T2-02. Where the presence world lives in AI Core, and approve the flow prototype

**Question.** Is the 3D department world a third layout beside Stage and Command center, or a tab, and is the flow prototype approved?

**Options.** A. Third layout in AI Core (the proposal in PRESENCE_SUMMON_DESIGN section 6). Main risk: a third layout to test. B. A tab inside AI Core. Main risk: crowds the existing tabs. C. Do not port. Main risk: the owner's most distinctive screen stays a mock.

**Recommendation.** A, with the prototype approved first as DIR 5 requires. DIR 18 already settled that the world lives inside AI Core.

**Unblocks.** PW:I-1, PW:I-7, GAP:P-02, T1-08. **If undecided.** No production UI. **Depends on.** T1-08. **Sources.** PW:C-3, PW:I-1, PW:I-7, GAP:P-02, DIR 5, DIR 18.

### T2-03. What the presence world may show as residents

**Question.** May third-party plugin agents, simulated activity, skill leases and mock proposals appear in a HOPEFX UI?

**Options.** A. Only registered agents (one today) plus clearly labelled simulation. Main risk: a sparse world. B. Show the 262 external agents as labelled non-HOPEFX. Main risk: licence of their text is unchecked (PW:F-7 UNVERIFIED). C. Drop the roster.

**Recommendation.** A, so the world animates only on measured events (ADR 0061 constraint 2, DIR 15).

**Unblocks.** PW:J-1, PW:J-2, PW:J-4, PW:F-7, PW:P-5. **If undecided.** Mock activity conflicts with "no fake activity". **Depends on.** T2-02. **Sources.** PW:J-1, PW:J-2, PW:J-4, PW:F-7, PW:P-5.

### T2-04. Agent credentials and the presence AgentSpec

**Question.** Provision the agent credential signing key and approve a `hopefx.presence` AgentSpec now, or leave agent credentials and agent-to-agent messaging unused?

**Options.** A. Provision and approve (needs T1-02). Main risk: a new key to manage. B. Leave unused. Main risk: PW:J-3 stays a simulation.

**Recommendation.** B until T1-02 and T1-03 resolve. **Unblocks.** PW:J-3, PW:J-5. **If undecided.** Credentials and A2A keep no production caller. **Depends on.** T1-02, T1-03. **Sources.** PW:J-3, PW:J-5, CL (credentials and A2A rows).

### T2-05. Rebuild or retire the already-published prototype page

**Question.** Rebuild and republish the page from the corrected script, or retire it?

**Options.** A. Rebuild (the build inputs are not all in the repository, PW:I-3). Main risk: cannot be rebuilt from the repo alone. B. Retire the old page. Main risk: loses the review copy.

**Recommendation.** B. Reason: PW:P-4 records the published page was built before the 2026-11-22 correction and may still show a "tighter limit" proposal that DIR 15 puts out of the presence's reach; whether the page still shows it is UNVERIFIED.

**Unblocks.** PW:P-4. **If undecided.** A page that may contradict DIR 15 stays published. **Depends on.** T0-09. **Sources.** PW:P-4, PW:I-3.

### T2-06. ADR 0063: an unrestricted local model as a red-team text generator

**Question.** Accept, amend or refuse ADR 0063 (status: proposed, no outcome file)?

**Options.** A. Refuse. Main risk: coverage stays bounded by a fixed corpus. B. Use a refusal-tuned model for mutation only. Main risk: detection rates look better than they are. C. Option D of the ADR (local model inside the authorised-scan fences) after the benchmark exists. Main risk: a model with no refusal behaviour exists on an owned host.

**Recommendation.** Defer; if forced, B. Reason: the ADR itself says it depends on a measured detection benchmark first, and on the second-approver question (T1-03), and no GPU or VM exists. If the owner reads DIR 17 (offensive tooling stays out) as forbidding this, the rule governs.

**Unblocks.** ADR 0063. **If undecided.** Nothing changes. **Depends on.** T1-03. **Sources.** ADR 0063, DIR 17, ADR 0060.

### T2-07. Public API surface, versioning and paper-only keys

**Question.** Is there a public, versioned API, and do API keys get a paper-only scope?

**Options.** A. Publish a versioned subset and add a paper-only scope. Main risk: support and liability. B. Paper-only scope first, no public docs. Main risk: partners cannot build. C. No public API.

**Recommendation.** B first. Reason: lets developers build with no live path (GAP:E-04), and which scope strings exist is UNVERIFIED.

**Unblocks.** GAP:E-01, GAP:E-04. **If undecided.** `/docs` and `/openapi.json` stay off in production. **Depends on.** T0-01, T0-02. **Sources.** GAP:E-01, GAP:E-04.

### T2-08. Third-party penetration test

**Question.** Does the owner contract an external penetration tester, and when?

**Options.** A. Yes, after T0-02. B. Later. C. Never.

**Recommendation.** A. Reason: the in-repo scanner is self-assessment (GAP:S-02), and offensive tooling stays out of the repo and the terminal image (DIR 17), so the vendor brings the tools. Budget is the owner's.

**Unblocks.** GAP:S-02. **If undecided.** No independent review. **Depends on.** T0-02. **Sources.** GAP:S-02, DIR 17, `docs/SECURITY_SCANS.md`.

### T2-09. May chat feedback and prompts be stored for evaluation?

**Question.** Define and approve the feedback event and its privacy treatment.

**Options.** A. Store a content-free label only (already how rerank features are recorded). B. Store prompt text with retention and consent. Main risk: personal data (DPIA, T0-03). C. Store nothing.

**Recommendation.** A. Reason: the rerank is off in practice because no real feedback exists (CL), and `ai/assistant/rerank.py` already stores no question or answer text.

**Unblocks.** GAP:A-11, GAP:A-03. **If undecided.** Rerank stays dead code. **Depends on.** T0-03. **Sources.** GAP:A-11, CL.

### T2-10. Tax on subscriptions and invoices

**Question.** Where does VAT or sales tax apply to subscriptions, and does Stripe Tax handle it?

**Options.** A. Accountant answers first, then Stripe Tax. B. Another tool. C. Defer.

**Recommendation.** A. Reason: nothing in `monetization`, `payments` or `api` mentions tax (GAP:B-02). This is for an accountant, not legal advice.

**Unblocks.** GAP:B-02. **If undecided.** Cross-border sales have unreviewed tax duties. **Depends on.** T0-01. **Sources.** GAP:B-02.

### T2-11. Usage metering and pricing for AI

**Question.** Are AI costs metered and priced, or kept inside flat plans?

**Options.** A. Report usage per user per month first, no billing. B. Metered billing through Stripe. C. Keep flat plans.

**Recommendation.** A. Reason: budgets are limits, not billing (GAP:B-03); decide pricing from measured usage.

**Unblocks.** GAP:B-03. **If undecided.** Hosted-model cost can exceed flat-plan revenue. **Depends on.** T1-07. **Sources.** GAP:B-03.

### T2-12. Trading-path degradation order

**Question.** When something fails, what degrades first (data, model, execution, display)?

**Options.** A. Fail closed in the order data, model, execution (refuse before degrading). B. Keep the current ad hoc behaviour. C. Owner writes a table.

**Recommendation.** C, using A as the draft. Reason: GAP:O-05 and backlog item 8 mark this as an owner call; no risk gate is weakened by writing it down.

**Unblocks.** GAP:O-05, error-budget policy. **If undecided.** SLOs stay dashboards. **Depends on.** Nothing. **Sources.** GAP:O-05.

### T2-13. `/docs`, `/pricing` and `/status`: which page wins

**Question.** For each of the three pinned collisions, does the server page or the built React page win?

**Options.** A. React page wins for all three. B. Server page wins for `/status` only. C. Rename the server pages.

**Recommendation.** A. Reason: CL records that the Swagger UI shadows `DocsPage` and Jinja templates shadow the built React pages for `/pricing` and `/status`, and that all three "need an owner decision"; `test_a_pinned_collision_is_still_a_collision` fails if one is resolved and left pinned.

**Unblocks.** The pinned-collision test. **If undecided.** Users see server pages instead of the built UI. **Depends on.** Nothing. **Sources.** CL, GAP section d.1 item 11.

### T2-14. Signal features: fail closed or degrade (two behaviours)

**Question.** For `ml/signal_features.py`, raise on out-of-range confidence and require `2 * max(lookback)` bars, or clamp and compute on available bars?

**Options.** A. Fail closed on both. Main risk: a live ensemble that used to return a number starts throwing. B. Degrade on both (clamp; name the feature for the window). Main risk: silent truncation. C. Mixed.

**Recommendation.** A. Reason: matches the owner's recorded fail-closed choices (MO:A14, MO:A6); an unbounded confidence of 4.0 would read four times the stated maximum in anything that sizes from it (MO:A12). `ml/regime.py` imports only `FeatureVector`, so there is no production caller of the feature function today.

**Unblocks.** MO:A12. **If undecided.** The tests record the behaviour without blessing it. **Depends on.** Nothing. **Sources.** MO:A12.

### T2-15. AI-written strategy code: what is the path for?

**Question.** Keep, fix or retire the generate-and-activate path?

**Options.** A. Retire activation until a real process boundary exists. B. Fix the generator prompt to the registry's contract and keep dry run only. C. Widen the registry namespace (the registry's docstring forbids it without a process boundary).

**Recommendation.** B. Reason: MO:A25 items 2 to 4 record that prompt-conformant code is refused at the dry run, activated strategies are consumed by nothing, and `LLM_CODE_EXECUTION_ENABLED=true` cannot work. These items are not marked decided; whether the code has changed since is UNVERIFIED.

**Unblocks.** MO:A25 items 2, 3 and 4. **If undecided.** A path that looks live but is not. **Depends on.** Nothing. **Sources.** MO:A25, MO:A24 (decided: dry run must pass).

### T2-16. Amber warning versus the daily-loss limit

**Question.** Lower the amber fraction, or accept amber as a multi-day warning?

**Options.** A. Lower the amber fraction so a one-day fall warns before it halts. Main risk: more warnings. B. Accept as a multi-day warning. Main risk: a one-day fall halts before amber warns.

**Recommendation.** A. Reason: with defaults (5% daily, 10% total, amber at 6%) a one-day fall halts first (MO:A25 item 6); a warning earlier does not weaken the halt. Whether this is still true in the code is UNVERIFIED (CL says the amber warning now runs in `update_equity`).

**Unblocks.** MO:A25 item 6. **If undecided.** The warning cannot precede the halt on a bad day. **Depends on.** Nothing. **Sources.** MO:A25 item 6, CL.

### T2-17. One model-integrity system or two

**Question.** Keep `model_checksums.json` and `registry.json` as two integrity records, or unify, and should the inference-engine loader be gated?

**Options.** A. Unify into one record. Main risk: migration. B. Keep two, document which wins. C. Leave as is under the ratchet.

**Recommendation.** B now, then A. Reason: MO:A7 asks four questions; the two mismatches it described are recorded as resolved in CL (10 entries, 10 files verifying); the remaining ones (one system or two, the exemption, the other twelve loaders) are not marked decided, and the ratchet keeps the debt from growing.

**Unblocks.** MO:A7. **If undecided.** `ml/inference_engine.py` stays an ungated loader named in the debt file. **Depends on.** Nothing. **Sources.** MO:A7, CL.

---

## Tier 3: later or optional

Each entry keeps the same fields in short form.

### T3-01. getLayers.ai: adopt or not
**Question.** Evaluate and possibly adopt getLayers.ai (www.getlayers.ai)? **Options.** A. Evaluate from its own pages first. B. Never. **Recommendation.** A, under DIR 4 and DIR 5; the product is unverified (not fetched, evaluated or licensed). **Unblocks.** PW:K-1. **If undecided.** Nothing depends on it. **Depends on.** Nothing. **Sources.** PW:K-1, DIR 24, DEC 9.

### T3-02. Geo-enrichment of attack events and the geospatial provider
**Question.** Keyless offline geo-IP, a provider, or none? **Options.** A. Offline geo-IP, no keys. B. A provider through superadmin settings, never keys in code. C. None; show "count unavailable". **Recommendation.** C until needed. **Unblocks.** PW:A-6, PW:A-8, PW:K-2, GAP:P-06. **If undecided.** Attack maps show nothing real. **Depends on.** Nothing. **Sources.** PW:A-6, PW:A-8, PW:K-2, GAP:P-06, DEC "Still open".

### T3-03. Should the presence ever get a market feed
**Question.** Add a market block to the presence signals? **Options.** A. No. B. Yes, from the existing quote route. **Recommendation.** A for now; keep "Unmeasured: No quote has arrived". **Unblocks.** PW:A-4. **If undecided.** The panel stays unavailable. **Depends on.** T2-02. **Sources.** PW:A-4.

### T3-04. Presence staleness thresholds
**Question.** Accept the adapter's default thresholds? **Options.** A. Accept a default the adapter documents. B. Owner sets them. **Recommendation.** A; the route supplies no time-to-live (PW:B-1 and the wiring contract G8). **Unblocks.** PW:B-1. **If undecided.** The adapter has no threshold. **Depends on.** T2-02. **Sources.** PW:B-1.

### T3-05. Three leftover questions from the 2026-11-12 list
**Question.** Answer or drop: the real-time planet name, what "LLC" meant, and the canonical live-mode check? **Options.** A. Owner answers each in one line. B. Drop them. **Recommendation.** B unless they still matter; the sources do not restate the questions (UNVERIFIED what each meant). **Unblocks.** PW:L-4. **If undecided.** They stay in "Still open". **Depends on.** Nothing. **Sources.** DEC "Still open", PW:L-4.

### T3-06. Accept the owner-picture match
**Question.** Accept the prototype's partial match to the owner's picture (correlation 0.336 against a 0.40 target)? **Options.** A. Accept. B. Ask for more. **Recommendation.** A for a mock; revisit at the React port. **Unblocks.** PW:P-7. **If undecided.** The visual target stays unmet. **Depends on.** T1-08. **Sources.** PW:P-7.

### T3-07. Localisation
**Question.** Which languages, if any? **Options.** A. English only. B. Add languages for the T0-01 markets. **Recommendation.** A until T0-01. **Unblocks.** GAP:U-04. **If undecided.** English only. **Depends on.** T0-01. **Sources.** GAP:U-04.

### T3-08. Education content as an owned product
**Question.** Is there an owner and a review rule for education content? **Options.** A. Yes. B. No, keep it unadvertised (REG:F201 is fixed). **Recommendation.** B until an owner exists. **Unblocks.** GAP:T-07. **If undecided.** Risk of advertised-but-empty pages returns. **Depends on.** T0-01. **Sources.** GAP:T-07.

### T3-09. Training hardware and spend
**Question.** GPU or hosted training, and what budget? **Options.** A. None (CPU only). B. A GPU host. C. Hosted training. **Recommendation.** A until T1-05 picks a use. **Unblocks.** GAP:A-10, ADR 0063 hardware. **If undecided.** Training contracts keep refusing (`TrainerUnavailable`). **Depends on.** T1-05. **Sources.** GAP:A-10.

### T3-10. Adopt a model-risk framework
**Question.** Adopt SR 11-7-style inventory and validation, or not? **Options.** A. A one-table model inventory. B. Full framework. C. No. **Recommendation.** A; applicability to a non-bank is UNVERIFIED. **Unblocks.** GAP:A-05. **If undecided.** No materiality tiers. **Depends on.** T1-05. **Sources.** GAP:A-05.

### T3-11. Affiliate payouts
**Question.** Persist affiliate payouts and meet payee obligations? **Options.** A. Verify what `init_affiliate_ledger` persists first. B. Build durable payouts. C. Keep payouts off. **Recommendation.** C until A is read. **Unblocks.** GAP:B-04. **If undecided.** Payouts stay in-process. **Depends on.** T0-01, T0-07. **Sources.** GAP:B-04. Tax and payee identity are an accountant and counsel question, not advice here.

### T3-12. Best-execution evidence pack
**Question.** Produce one only if a regulated activity is chosen? **Options.** A. Only after T0-01 says so. B. Now. **Recommendation.** A; live execution is off. **Unblocks.** GAP:R-05. **If undecided.** Nothing. **Depends on.** T0-01. **Sources.** GAP:R-05.

### T3-13. User tax and P&L statements
**Question.** Export-only CSV of closed trades, or formatted forms? **Options.** A. Export-only, no tax formulas. B. Forms. **Recommendation.** A. Reason: the platform must not give tax advice (GAP section d.2 item 9). **Unblocks.** GAP:T-01. **If undecided.** Users cannot get a trade record. **Depends on.** T0-01. **Sources.** GAP:T-01.

### T3-14. Third-party webhooks and plugins
**Question.** Ever allow user-controlled outbound HTTP or third-party code? **Options.** A. No (current egress deny-by-default). B. Webhooks only, after an egress change. **Recommendation.** A. **Unblocks.** GAP:E-02, GAP:E-03. **If undecided.** Stays refused. **Depends on.** T2-08. **Sources.** GAP:E-02, GAP:E-03, GAP section d.2 item 3.

### T3-15. Strategy promotion record
**Question.** Add a recorded backtest, walk-forward, forward-paper, human-approval path for strategy code (live stays off)? **Options.** A. Design note only, reusing the `ml/loop` pattern. B. Build. **Recommendation.** A. **Unblocks.** GAP:T-04. **If undecided.** A strategy can reach users on one backtest. **Depends on.** T0-05. **Sources.** GAP:T-04, REG:F240.

### T3-16. Multi-region and failover
**Question.** Is multi-region wanted? **Options.** A. No; single host. B. Later after T1-09. **Recommendation.** A. **Unblocks.** GAP:O-08. **If undecided.** Single host. **Depends on.** T1-09. **Sources.** GAP:O-08.

### T3-17. Spatial planned capabilities and the device layer
**Question.** Park the six planned spatial capabilities and the device layer? **Options.** A. Park. B. Pick one. **Recommendation.** A; none is on the critical path. **Unblocks.** GAP:P-04, GAP:P-05. **If undecided.** Stay planned. **Depends on.** T0-06. **Sources.** GAP:P-04, GAP:P-05.

### T3-18. Replay engine and the non-causal groups
**Question.** Withdraw or keep the replay engine's causal claim for backtests? **Options.** A. Drop the non-causal groups from replay. B. Keep and document. **Recommendation.** A, matching the training-path decision (MO:A13, decided 2026-10-24). **Unblocks.** MO:A13. **If undecided.** Backtests inject constant groups. **Depends on.** Nothing. **Sources.** MO:A13.

### T3-19. Does Group 2 own deterministic auto-remediation
**Question.** Where is the line for a borderline auto-remediation? **Options.** A. Thresholds are Group 2; anomaly scores are Group 1. **Recommendation.** Keep the recorded line; decide the first borderline case when it appears. **Unblocks.** MO:A4. **If undecided.** Nothing. **Depends on.** Nothing. **Sources.** MO:A4.

### T3-20. Strategy manager naming and drawdown conventions
**Question.** Which strategy-name spelling wins (CamelCase or snake_case), and does `max_drawdown` use currency, starting capital or P&L-relative? **Options.** A. Follow the MO:A9 pattern: one vocabulary enforced at the boundary; drawdown takes a starting capital. B. Document the P&L-relative form. **Recommendation.** A. **Unblocks.** MO:A19 items 2 and 3 (F283, F284). **If undecided.** The brain returns a hardcoded candidate and drawdown can read 200%. **Depends on.** Nothing. **Sources.** MO:A19, MO:A9 (decided).

---

## Already decided, do not re-ask

| Settled | By | Note |
|---|---|---|
| Live trading stays disabled until gates pass and the owner separately activates it | DIR 17 | |
| AI Core is the one AI hub; AI Hub retired | DIR 1 | |
| Sandboxed superadmin terminal is allowed in principle; sessions recorded; recordings kept 1 year; any superadmin may trip the kill switch, only the owner account clears it | DIR 14, ADR 0060 | Placement superseded: one VPS with gVisor (ADR 0065) |
| Presence and chat agent may submit non-financial actions through ToolBus with approval and audit | DIR 15, ADR 0062 | Financial actions excluded |
| Owner may approve own proposals with a fresh 2FA; restricted to one named account | DIR 16, ADR 0060, ADR 0062 item 6 | Only the identifier is open (T1-02) |
| Authorised scans and red-team closure stay two-person | ADR 0060 answer 2 | See T1-03 for the one-human problem |
| 3D department world lives inside AI Core | DIR 18, ADR 0060 | |
| Mixamo-derived models are private review only | DIR 19, ADR 0060 | |
| Camera consent stored with a revoke button; design before build | DIR 20, ADR 0060 item 8 | Policy details are T0-06 |
| The presence is for the superadmin only | DIR 22 | `PRESENCE_ROLE`; PW:C-2 is settled by this |
| Hosted models authorised, effective only when a superadmin saves the egress policy; CPU torch accepted; no-network code sandbox; eval lane budget | ADR 0064, MO:A22 | O4 open (T1-07) |
| Provider universe for market data; OANDA is executor only; no fabricated data | ADR 0062 | Named provider open (T1-04) |
| The platform may open a branch and PR from an AI draft; merge stays human | ADR 0062 item 4 | Supersedes ADR 0022 step 4 only |
| RPO 24 hours, RTO 4 hours; no point-in-time recovery | MO:A1, 2026-10-24 | Measurement open (T1-09) |
| `User.plan` is the plan authority | MO:A25 item 1, 2026-10-24 | |
| Wallet: one reconciled opening entry per account, then switch the displayed balance | MO:A20, 2026-10-24 | Operator steps pending; BALANCE-SOURCE-SPLIT PARTIAL |
| Paper engine fallback deleted, fail loudly | MO:A6, 2026-10-24 | |
| Lockdown router owner; Breakout strategy off until backtested | MO:A16, MO:A17, 2026-10-24 | |
| `data/` and `data_layer/` boundary | MO:A2, ADR 0013 | |
| Nightly slow and e2e runs | MO:A3, ADR 0014 | |
| Seven dead deployment artifacts: make them work, not remove | MO:A21, 2026-10-22 | |
| Egress policy seeded for local development only | MO:A22, 2026-10-02 | |
| AI Strategy open to the plan; dry run must pass | MO:A23, MO:A24, 2026-10-02 | |
| Heavy work as fixed superadmin jobs, no free-form terminal | MO:A26 | Reversed in part by DIR 14 |
| Accept the 82 paper trades as evidence; the 600-trade bar stays unmet; threshold not lowered | REG:EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA, 2026-11-14 | |
| Live strategy signals off until a current model is registered | MO:A18, 2026-09-24 | |
| Drop non-causal groups from training, then retrain | MO:A13, 2026-10-24 | Replay engine is T3-18 |
| Widen the training universe to 14 symbols; keep trading unchanged; key in host `.env` | MO:A0, 2026-10-24 | |
| One vocabulary for order side; fail closed on pre-trade gates; wire the attack feed | MO:A9, MO:A14, MO:A15 | |
| Consolidation: land only needed fixes, merge `-s ours`, push once to that branch | DIR 27 | |
| getLayers.ai recorded, not adopted | DIR 24 | T3-01 |
| `CachedSeries.describe()` must disclose the repair | DIR 26 | Tracked OPEN as a register finding |

## Contradictions between sources

1. **Terminal host.** DIR 14, DEC 3 and PW:E-1 say a separate VM and "provide a host". ADR 0065 (2026-11-25) superseded that with one VPS behind gVisor, and DIR 14 records the update. PW:E-1 and GAP:P-03 are stale on this point. Used in T0-08.
2. **Subscription state.** GAP:B-01 says entitlement and subscription state live in process memory and may be lost on restart. MO:A25 item 1 decided on 2026-10-24 that `User.plan` is authoritative and `require_plan` reads it. The code still holds `SubscriptionManager` state in memory (`monetization/subscription.py:300-310`). Both are partly true: the plan survives, trial and webhook state do not. UNVERIFIED by running a restart. Used in T0-07.
3. **Local CI.** REG:CI-GATES-NEVER-RAN (2026-11-14) says a local CI equivalent was considered and rejected; MO (2026-11-08), `scripts/local_ci.py`, `docs/LOCAL_CI.md` and CL describe one that exists. Also GAP counts 23 workflow files, REG counts 24 jobs in the run and a run page names 25. Used in T1-01.
4. **Camera consent literal.** DEC 8 and DIR 20 say a hard-coded `consented: true` in a `pages/` file at line 156; PW:D-2 and the tip put it in `components/intelligence/VisualIntelligenceWorkspaces.tsx` at line 161 with a comment calling it a client triage flag; GAP:P-01 agrees with 161. The default consent store is process memory. Used in T0-06.
5. **Self-approval identity.** DEC 1 and PW:C-5 say every superadmin can self-approve and one named account is only recommended; ADR 0062 item 6 decided one named account and left the identity open; ADR 0065 records the owner-stated identifier as UNVERIFIED. DIR 16 carries all three updates. Used in T1-02.
6. **Branch names.** CL names `claude/add-new-skills-lys862` as the follow-up branch; the working branch is `claude/brave-hamilton-f9ih9s`. Used in T1-06.
7. **Struck-through decisions.** GAP section a lists seven struck-through section A items (A2, A3, A16, A17, A22, A23, A24); the file also strikes A6 in its heading (decided 2026-10-24).
8. **ML repurpose.** MO:A0 says "owner decision needed" on repurposing the ML layer; no later source records an answer (searched MO, DIR, ADRs and the register for "repurpose"). Used in T1-05.
9. **Format baseline.** The task and GAP section e give 245 files unformatted; `ruff format --check .` at tip `33e7f81` prints 246. Not changed by this document.
10. **Anonymous routes.** The matrix has 300 anonymous routes, of which 123 are UNDECIDED (matches the test ceiling); a naive text filter on one reason string finds 117, because reasons vary in wording. 123 is the verified figure.

## Not asked, because no owner decision is needed

Engineering items already tracked in the correction register and not repeated here: `LIVE-EXEC-AUTH-GAPS`, `EXEC-ACCOUNTING-NOT-ONE-TRANSACTION`, `ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE`, `UNRECONCILED-FILL-BLOCK-BYPASSABLE`, `UNKNOWN-FILL-OPERATOR-UI` (`RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE` is FIXED since 2026-11-26), `FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK`, `TRAINING-JOB-ORPHANS-NEVER-RECONCILED`, `F198`, `F199`, `F246`, `F240`, `LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE`. ADRs 0061 and 0063 are the two still `proposed` with no outcome file (T1-08 and T2-06); outcomes 0059, 0060, 0062, 0064 and 0065 are pending with reviews due 2027-02-12 and 2027-02-25. Not asked: A-01 runtime evidence, A-02 chat guardrails, A-04 AI incident runbook, A-03 prompt versioning, S-04 threat model (engineering, no owner choice needed).

## Coverage appendix

GAP rows flagged "owner decision needed" (39) and where each is handled:

| GAP id | Decision | GAP id | Decision | GAP id | Decision |
|---|---|---|---|---|---|
| GAP:U-01 | T2-01 | GAP:R-01 | T0-01 | GAP:O-01 | T1-01 |
| GAP:U-02 | T0-04 | GAP:R-02 | T0-03 | GAP:O-05 | T2-12 |
| GAP:U-03 | T1-10 | GAP:R-03 | T0-03, T0-04 | GAP:O-08 | T3-16 |
| GAP:U-04 | T3-07 | GAP:R-04 | T0-03 | GAP:S-02 | T2-08 |
| GAP:T-01 | T3-13 | GAP:R-05 | T3-12 | GAP:S-05 | T1-11 |
| GAP:T-02 | T0-05 | GAP:R-06 | T0-05 | GAP:E-01 | T2-07 |
| GAP:T-03 | T0-05 | GAP:B-02 | T2-10 | GAP:E-02 | T3-14 |
| GAP:T-04 | T3-15 | GAP:B-03 | T2-11 | GAP:E-03 | T3-14 |
| GAP:T-07 | T3-08 | GAP:B-04 | T3-11 | GAP:P-01 | T0-06 |
| GAP:A-05 | T3-10 | GAP:D-01 | T1-04 | GAP:P-02 | T2-02 |
| GAP:A-07 | T1-03 | GAP:A-08 | T0-03 | GAP:P-03 | T0-08 |
| GAP:A-09 | T0-06 | GAP:A-10 | T3-09 | GAP:P-04 | T3-17 |
| GAP:A-11 | T2-09 | GAP:P-05 | T3-17 | GAP:P-06 | T3-02 |

PW rows flagged "owner decision needed" (32) and where each is handled:

| PW id | Decision | PW id | Decision | PW id | Decision |
|---|---|---|---|---|---|
| PW:A-4 | T3-03 | PW:D-2 | T0-06 | PW:J-2 | T2-03 |
| PW:A-6 | T3-02 | PW:D-4 | T0-06 | PW:J-3 | T2-04 |
| PW:A-8 | T3-02 | PW:D-7 | T0-06 | PW:J-4 | T2-03 |
| PW:A-10 | T0-06 | PW:E-1 | T0-08 | PW:J-5 | T2-04 |
| PW:B-1 | T3-04 | PW:E-2 | T0-08 | PW:K-1 | T3-01 |
| PW:C-2 | already decided (DIR 22) | PW:F-1 | T0-09, T1-08 | PW:K-2 | T3-02 |
| PW:C-3 | T2-02 | PW:F-2 | T0-09 | PW:L-1 | T1-08 |
| PW:C-4 | T1-03 | PW:F-7 | T2-03 | PW:L-3 | T0-06 |
| PW:C-5 | T1-02 | PW:I-1 | T2-02, T1-08 | PW:L-4 | T1-07, T3-02, T3-05 |
| PW:D-1 | T0-06 | PW:J-1 | T2-03 | PW:P-4 | T2-05 |
| PW:P-5 | T2-03 | PW:P-7 | T3-06 | | |

## How this document was checked

* Tier counts, field completeness, top-10 ids, and coverage of the 39 GAP and 32 PW owner ids were checked by a
  script (`python` reading this file, run before commit). The script is not committed; its checks are: each `###`
  heading `T<tier>-<nn>` is counted per tier and compared with the summary line; each decision carries the labels
  Question, Options, Recommendation, Unblocks, If undecided, Depends on and Sources; each of the ten summary ids
  exists as a heading; each owner id appears in the body; the file is pure ASCII and under 100 KB.
* The 39 and 32 owner-flag counts were reproduced by splitting the source tables on unescaped pipes.
* Route figures: `docs/ROUTE_AUTH_MATRIX.json` (300 anonymous, 123 with the reason "UNDECIDED") and the ceiling in
  `tests/unit/test_route_authorization_matrix.py`.
* Branch distance: `git rev-list --count origin/main..HEAD` gave 644 at tip `33e7f81`.
* Register counts: `python scripts/correction_register.py` (re-run 2026-11-27 with `PATH=/tmp/ci-venv/bin:$PATH`: 200 findings: OPEN 16, PARTIAL 2, OWNER 3, UNVERIFIED 2, FIXED 177; it read 198 / OPEN 15 when this list was written).
* Not executed: any restart test, any browser run, any `pip-audit`, any vendor terms reading. Entries that depend on
  them say UNVERIFIED.
