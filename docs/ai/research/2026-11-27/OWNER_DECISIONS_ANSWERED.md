# Owner answers to the decision list (2026-11-27)

Status: a dated record (tier T3). It records the owner's answers to the first ten decisions in
[`OWNER_DECISION_LIST.md`](OWNER_DECISION_LIST.md). The answers were relayed to the platform agent by the owner's
orchestrating session on 2026-11-27; the original messages are not in the repository. Recording an answer builds
nothing and switches nothing on. Live trading stays disabled (DIR 17). Nothing here is legal advice, and where an
answer is a planning assumption it says so.

Each answer is also a numbered directive in [`docs/ai/OWNER_DIRECTIVES.md`](../../OWNER_DIRECTIVES.md)
(directives 28 to 37). Work that follows from the answers is tracked item by item in
[`docs/ai/handover/2026-11/WORK_QUEUE_PLATFORM.md`](../../handover/2026-11/WORK_QUEUE_PLATFORM.md).

## The ten answers

| Decision | Option chosen | Directive | What it unblocks now | What stays open |
|---|---|---|---|---|
| T0-01 What HOPEFX is | **A**, software and analytics vendor. First launch market: owner said "All", recorded as **all, unscoped** | 28 | Planning assumption for T0-03 drafts, T0-05 labels, T1-04 terms reading | A first market for counsel (pushed back, below). Legal confirmation of A in any market |
| T0-03 Counsel review | **C**, the repo drafts the factual tables first; one scoped counsel review judges them afterwards | 29 | Queue item 5: data map, AI Act table, retention matrix, AML facts, counsel questions, all labelled DRAFT | Engaging counsel; whether the owner already has counsel (UNVERIFIED) |
| T0-02 Anonymous routes | **B**, decide by category | 30 | Queue item 3: close or restrict the diagnostic routes; require a token on market-data and analysis routes | The 13 routes the list left to the owner by name (listed in the queue, still UNDECIDED) |
| T0-07 Durable subscription state | **A**, persist the processed Stripe webhook event ids and a trial end date | 31 | Queue item 2: a migration, a DB unique constraint on the event id, trial expiry read on the access path | `User.plan` stays the plan authority (MO:A25 item 1, unchanged). Affiliate persistence (GAP:B-04) is separate |
| T0-06 Camera data | **B**, short evidence retention of camera clips, **7 days** (planning default until counsel and the privacy impact assessment confirm), owner-only, audited, consent until revoked with a revoke button | 32 | Queue item 8: a DESIGN document only | The BUILD is gated on the privacy impact assessment (DPIA) and counsel. The 7-day figure is not final |
| T0-05 Performance claims | **B**, label every figure backtest / paper / live-verified, show counsel-approved capital-at-risk wording on the copy-trading page, hide any figure that cannot be labelled | 33 | Queue item 4: labels from data the API already has; unlabelled figures not rendered; an interim notice | Counsel-approved wording. Until then the copy-trading page shows the existing general risk warning, marked "pending counsel-approved wording" |
| T0-09 Mixamo-derived models | **A**, the owner confirms in writing that the first artifact link with the Mixamo-derived models is private | 34 | Closes the present exposure on the owner's word | The repository cannot verify the link's visibility (UNVERIFIED here). Replacing the models before anything ships stays required (DIR 19) |
| T1-02 Pinned owner account | **A**, the account `Hopefx` | 35 | Queue item 6: the protected configuration key, fail-closed when unset | That `Hopefx` exists as a superadmin with a TOTP step-up enrolled is UNVERIFIED. The value is set in the deployment environment, never in the repository |
| T1-01 Hosted CI | **A**, fix GitHub billing | 36 | Nothing for an agent: it is an owner account action | Hosted CI has never run (REG:CI-GATES-NEVER-RAN). Every "gate passes" stays local evidence until it does |
| T1-04 Intraday XAUUSD data | Owner said "any data provided": **provider-agnostic**, consistent with MO:A0 ("any key with proper route and guidance") | 37 | Queue item 7: read Twelve Data's terms; write the admission rule for any provider | This is **not a licence waiver**: each provider's display and redistribution terms must be read before its data is shown |

## The two answers the agent pushed back on

These are recorded as the owner gave them. The push-back is a question back to the owner, not a change to the
answer.

1. **T0-01 launch market "All".** Recorded as "all, unscoped". The agent did not pick a market. Counsel cannot
   judge licensing, financial-promotion rules or retail warnings without a jurisdiction, so the T0-03 drafts are
   written market-agnostic and the counsel review needs a **first market** named before it starts.
   *Open question for the owner:* which one or two markets should counsel review first?
2. **T1-04 "any data provided".** Recorded as provider-agnostic. It does not waive any provider's terms: a provider
   whose display or redistribution terms forbid showing its data to users (or to anonymous visitors, see T0-02) is
   not admitted for display, whatever its coverage. The admission rule is queue item 7.

## Tensions the answers create (open, not resolved here)

* **T0-01 A against T0-05 B.** The decision list says that for A to be true the copy-trading code "would have to
  stay off" (T0-01 option A). T0-05 B keeps copy-trading figures and the copy-trading page visible with labels and a
  notice. Both answers are recorded as given. *Open question for the owner:* is copy trading in scope for a
  software-vendor launch, or only visible as a labelled, paper-only feature?
* **T0-06 B against the list's recommendation A.** The list recommended A (no frames stored). B stores clips, which
  is biometric-adjacent data, so the DPIA comes first (T0-03) and no storage is built until it is done. The 7-day
  retention is a planning default; the list said T0-04 (account erasure per record class, unanswered) sets retention
  numbers for B.
* **T0-02 B and T1-04.** Market-data routes move behind a token in queue item 3; that also fits a data licence that
  forbids anonymous redistribution, which is still unread (queue item 7).

## Dependencies

* Queue item 5 (legal fact drafts) feeds the counsel review, which feeds T0-04, the final wording for T0-05, the
  retention figure for T0-06 and the DPIA that gates any camera storage build.
* Queue item 6 (pinned owner account) is needed before owner self-approval, kill-switch clearing and the terminal
  build (T0-08) can work at all.
* Queue item 3 lowers the anonymous-route ceiling only by real closures and recorded decisions, never by relabelling.

## Facts checked while recording (not owner answers)

* The correction register on this tip prints `200 findings · OPEN 16 · PARTIAL 2 · OWNER 3 · UNVERIFIED 2 ·
  FIXED 177` (`python scripts/correction_register.py`, run with `PATH=/tmp/ci-venv/bin:$PATH`; under a different
  interpreter the pytest-backed probes print UNVERIFIED instead). The gap analysis and the decision list stated
  198 / OPEN 15; both were corrected in the same commit as this file.
* `RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE` is FIXED (the 2FA route landed 2026-11-26 in
  `api/superadmin/fill_reconciliation.py`); `UNRECONCILED-FILL-BLOCK-BYPASSABLE` and `UNKNOWN-FILL-OPERATOR-UI` are
  OPEN beside it.
* `F198` and `F199` are not in the register's OPEN list on this tip; the gap analysis still names F198 as OPEN. That
  line was left as it is, because this record changes only the facts it was asked to change.

## Later owner answers (2026-11-27, second batch)

Relayed to the platform agent by the owner's orchestrating session on 2026-11-27, after the first ten; the original
messages are not in the repository. Each is also a numbered directive (38 to 52) in `docs/ai/OWNER_DIRECTIVES.md`.
Recording an answer builds nothing and switches nothing on. Not legal advice.

| Decision | Owner's choice | Directive | What it means now | What stays open or blocked |
|---|---|---|---|---|
| T0-04 account erasure | **A**: anonymise personal fields; keep financial, KYC and audit records for the period counsel states; add self-service export of the user's own data; per-table matrix signed off by counsel | 38 | Implementation can be designed (per-table matrix, export route) | Retention periods from counsel; counsel sign-off of the matrix |
| T0-08 terminal host | **A**: the read-only `/dev/kvm` and gVisor check MAY run on the production VPS (check only, build nothing) | 39 | The check may be run by someone with host access | The off-host session-hash anchor sink: the owner names it later. No terminal is built |
| T1-03 second approver | **C**: two-person workflows stay blocked until a second person exists | 40 | Nothing to build | Authorised scans, red-team closure and governed-runner execution stay blocked |
| T1-05 ML layer | **C**: a calibrated EWMA volatility forecast in risk sizing, judged by a VaR backtest (its own review; must not weaken any gate), plus a labelled direction-research lane; register nothing until a direction model beats the base rate with an AUC lower bound above 0.5 | 41 | Volatility work and a research lane may start | The volatility forecast needs its own review before it touches sizing; no gate is weakened |
| T1-06 branch to main | **A**: one merge PR, verified by local CI on Python 3.11 and 3.12 | 42 | The route to `main` is decided | Opening and merging the PR is the owner's action |
| T1-07 hosted AI egress | **B**: local-only until counsel has read the vendor terms; then one vendor with zero retention and "no training use" by default | 43 | Hosted vendors stay blocked (the safe state) | Counsel's reading of vendor terms |
| T1-08 / ADR 0061 rigged 3D character | Owner's words: "the 3D should replace the head and the fallback should be the 3D, nothing changes". Clarified as **option A**: the rigged 3D character REPLACES the approved artwork as the presence's face; if its asset fails to load, the fallback is the existing built-in 3D figure; on a device with no WebGL at all there is only a text status | 44 | Supersedes ADR 0045 and the rule in `frontend/src/hub/AGENTS.md` ("owner-approved head artwork must not be replaced by a procedural head") | **BLOCKED on a licensed asset**: no ship-licensed rigged character with facial blendshapes exists (the Mixamo-derived models are private review only, DIR 19). ADR 0061 is still `proposed`; an outcome file is owed once it is accepted through the repo's ADR procedure (`scripts/adr.py` refuses an outcome for a proposed record) |
| T1-09 restore drill | **A**: restore the latest real snapshot into an access-controlled scratch database; if no real data exists, a synthetic production-sized database | 45 | The drill is authorised | Needs host access: an owner/host step |
| T1-10 KYC | **C**: defer until fiat withdrawals are in scope; fix the `/kyc` direct-navigation 404 (REG:F198) regardless | 46 | F198 reads FIXED in the register on this tip (`python scripts/correction_register.py --id F198`), so it needs re-verification only | Provider choice when withdrawals come into scope |
| T1-11 ecdsa advisory | Re-run `pip-audit` first; then move `ecdsa` off the request path if deposit addresses are live; accept `chromadb` (embedded client only) and `nltk` with written reasons if not on a request path | 47 | A re-measure job can run | Whether deposit addresses are live is UNVERIFIED |
| T1-12 mean-reversion stop | **C**: refuse the signal when the stop would invert (fail closed); measure first whether the current code still has the defect | 48 | Measure, then fix test-first | Whether the defect is still present is UNVERIFIED |
| T2-02 presence home | Owner: "it is the AI presence page inside AI Core, so replace it, and I approve it": the 3D world REPLACES the existing AI presence page inside AI Core (superadmin only), and the FLOW PROTOTYPE IS APPROVED | 49 | The React port may start, test-first, inside the frontend gates (colour, size, emoji ratchets; PageShell; density tokens; accessible names) | The character part waits on a licensed asset (T1-08); the world can start with the built-in 3D figure |
| T2-03 residents | Owner: "allow all and they shouldn't be mocked, they should be working in real time". Rule: EVERYTHING shown must be real and measured | 50 | Mock residents, simulated activity, skill leases and mock proposals are not shown | **Open problem reported back to the owner:** the 262 third-party plugin agents, the skill leases and the proposals have NO HOPEFX runtime today (`ai/agent/registry.py` is empty by default; one chat agent is registered at startup), so they cannot be real residents until a real registry and real execution exist; until then they stay hidden, not mocked |
| T2-05 old published page | Retire the old link (the owner does this himself); the corrected page stays in the repo | 51 | Nothing for an agent | The owner retires the link |
| Queue | Do not drop platform queue items 5, 7 or 8 | 52 | All three were done and pushed (see the queue) | none |

## Owner authority and the 3D override (2026-11-27, third batch)

* **Directive 53.** The owner states he owns the platform, wrote every rule, and may override, replace or retire any
  of them. Applied to the rules blocking the 3D character replacing the presence head: ADR 0045 (and its overlay
  geometry as the face rule), the head rule in `frontend/src/hub/AGENTS.md`, and any directive or test pinned to the
  artwork as the face. Recorded in ADR 0066 (accepted; supersedes 0045; closes 0061, both now `superseded by 0066`,
  outcome files `outcomes/0061.md` and `outcomes/0066.md` pending). **Scope limit:** the override covers the
  3D-replacement rules only; the live-trading gate, kill switch, risk gates, staleness and drift checks, auth controls
  and offensive-security rules stay in force until the owner names a specific rule and change. The replacement stays
  blocked on a licensed asset (directive 19).
* **Directive 54.** The agent registry must not stay empty; agents are built later from a recorded plan (NEXT_DISPATCH
  job 11); nothing is registered without a real runtime.
* **Plugin agents question.** Answered with measured facts in `docs/ai/handover/2026-11/INDEX.md`, section "Owner
  question: the plugin agents".

## The 3D character asset route (2026-11-27)

* **Directive 55.** The owner chose **"CC0 VRM first, custom later"**: a CC0 VRM avatar with facial blendshapes
  first, a custom VRoid-made or commissioned character later. Licence read at the original source and recorded (URL,
  date, licence-text hash) before use; never an aggregator's claim. Assets over 500 KB go in split gzip parts or a
  documented external location; the 500 KB hook limit is not raised. NEXT_DISPATCH job 13.
* **Measured facts recorded with it.**
  * No 3D asset files exist on any remote branch: `git for-each-ref refs/remotes/origin` (34 refs on 2026-11-27,
    including every `claude/*`, `arena/*`, codex, copilot, integration and `main`), each scanned with
    `git ls-tree -r --name-only <ref> | grep -iE "\.(glb|gltf|vrm|fbx)$"`: no match.
  * The 2026-11-13 evaluation (`docs/ai/research/2026-11-13/AVATAR_ASSET_AND_TOOLING_EVALUATION.md`) found that AI
    mesh generators (TRELLIS and similar) produce static meshes without a rig or blendshapes and do not state output
    ownership, and that `@pixiv/three-vrm` is MIT.
  * The US Copyright Office's Copyright and Artificial Intelligence Part 2 report (2025-01-29) says purely
    AI-generated output is not copyrightable and that prompts alone are insufficient (as relayed by the owner's
    session; the report was not re-read in this repository: UNVERIFIED here). Not legal advice.
  * Candidate CC0 sources were seen only as search excerpts on 2026-11-27 (Polygonal Mind "100 Avatars" CC0 series
    via vtubeme.com; catalogue listings on shapeweld.com and opensourceavatars.com; Microsoft Rocketbox listed on
    shapeweld.com): all UNVERIFIED until read at the original source.

## Latest answers (2026-11-27 and 2026-11-28, fourth batch)

Relayed by the owner's orchestrating session; the original messages are not in the repository. Directives 56 to 59 in
`docs/ai/OWNER_DIRECTIVES.md`. Recording an answer builds nothing and switches nothing on. Not legal advice.

| Decision | Owner's choice | Directive | What it means now | What stays open or blocked |
|---|---|---|---|---|
| T0-01 counsel's first market | "Pick one or two first", but the markets were NOT named | 56 | Legal fact drafts stay market-agnostic | **OPEN: ask the owner again** for the one or two markets |
| Six routes with a real unauthenticated caller (`/metrics`, `/health/invariants`, four API-docs routes) | They must REQUIRE A SERVICE TOKEN | 57 | New NEXT_DISPATCH job 14 | Caller reconfiguration (Prometheus scrape config, `scripts/invariant_soak.py`); API-docs routes first confirmed disabled in production by `APP_ENV` |
| Agent-spec approval with no second person | The owner approves: self-approval through the fail-closed owner-account pin (superadmin plus fresh 2FA), marked `self_approved`, reviewed weekly; EXCLUDES anything financial or live-trading | 58 | Job 11 may register agents that are not financial or live-trading and have them approved this way | Nothing calls `security/owner_account.py` yet (grep, 2026-11-27); job 11 wires it first. The pin value is not yet on the host |
| Dispatch | "I pick everything you listed": jobs run ONE AT A TIME in the order 6, 14, 11, 13, 1 | 59 | Order and status column in NEXT_DISPATCH | Each job's own owner step |
\n
| Market data network (7-phase plan) | INTERNAL DATA PLANT FIRST (stages 0-3); no external data business now | 60 | NEXT_DISPATCH job 15, last in the execution order | Licensing (the biggest blocker, not engineering): sources and budget, counsel, a CME licence only if COMEX data is wanted. Stages 4 and 5 are later |

## Latest answers (2026-11-28, fifth batch)

Relayed by the owner's orchestrating session; the original messages are not in the repository. Directives 61 and 62 in
`docs/ai/OWNER_DIRECTIVES.md`. Recording an answer builds nothing and switches nothing on. Live trading stays disabled
(DIR 17).

| Decision | Owner's choice | Directive | What it means now | What stays open |
|---|---|---|---|---|
| Unreconciled-fill block: store or database unreadable | **STOP ALL NEW ENTRIES on the shared broker (fail closed).** Closes and stop-loss/take-profit exits stay allowed | 61 | Answers the one question in `UNRECONCILED_FILL_BLOCK_OPTIONS.md` section 7 | The cost is accepted: a database outage stops new entries on every path |
| Which option to build | **Option C** (durable per-symbol flag plus the same helper on every non-gate path), AFTER the five queued jobs | 62 | NEXT_DISPATCH job 16, ORDER row 7 (TODO, after row 6) | Paths not yet examined (OMS, legacy, mobile reach) stay UNVERIFIED until read |

**Correction to the previous batch.** Directive 60's job (NEXT_DISPATCH job 15) quoted file counts (`data/` 210,
`data_layer/` 59, `market_data/` 7, `brokers/` 38, `backtesting/` 28, TimescaleDB in 15 files, FIX 46, Twelve Data 45,
API-key code 402) as "the owner's figures". They were not: they came from the assistant's own grep of file mentions on
2026-11-27, counts of files that mention a term and not proof that anything works. They remain UNVERIFIED as measures of
working code.
