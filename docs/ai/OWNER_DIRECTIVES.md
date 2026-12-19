# Owner directives: standing instructions for AI and design work

These are the owner's standing instructions. They apply to every session and
every agent working in this repository. They were given in conversation on
2026-10-23 and are recorded here so they do not depend on any one session.
Change an entry only when the owner revises it in writing.

## Architecture

1. **AI Core is the main hub.** It is the only surface that talks to every
   other page and department. Everything AI goes into AI Core. The separate
   AI Hub (`/ai`, the spatial scene) is retired. Do not add features to it.
2. **Read-only and no external execution.** Keep the boundary. Writes are
   governed: operator-scoped and approval-gated. Do not remove a refusal
   without written sign-off from the owner.
   *Amended 2026-11-12 by directives 14 to 16:* the boundary still holds by
   default, with three owner-authorised exceptions — a sandboxed superadmin
   terminal (14), governed non-financial presence actions (15) and owner
   self-approval (16). Everything else in this directive stands.
3. **Do not restore removed features as such.** AI Core should have what the
   presence layer needs, not the old features as they were.

## Design

4. **Use the references and skills the owner provides.** Read them before
   designing. They are `.claude/skills/frontend-design`, `flow-prototype`,
   `flow-by-flow`, the pinned references in
   `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md`, and the design
   direction in `docs/ai/research/DESIGN_REFERENCES_2026-10-23.md`. Do not
   substitute your own visual defaults for them.
5. **Production UI needs a flow prototype and owner approval first**
   (`flow-prototype`). Prototype, get approval, then build, then remove the
   prototype.
6. **Colour comes from tokens, never literals.** Blue-indigo for presence,
   gold for trading pages.
7. **Colour must not be the only signal.** Every status, direction and alert
   also carries a shape, icon, label or pattern. Colour-vision deficiency
   (protan, deutan, tritan) must be supported. Check it, do not assume it.
8. **Each page is finished, not partly done.** Finishing a page means: its
   colours pass the colour-vision and contrast checks, its navigation works,
   and it sits in its place in the sidebar.

## Navigation and layout

9. **The sidebar and page arrangement are part of the deliverable.** Pages
   are grouped, ordered and reachable from one sidebar. Duplicate or
   superseded pages are removed or redirected, not left beside their
   replacements.
10. **Layout is React layout and React cards.** Use the approved layout
    library (`react-grid-layout`, approved 2026-10-23) and card components.

## How to work

11. **Keep working.** If a decision is needed, recommend an option and take the
    default until the owner picks. Use a question only when it blocks.
12. **Report what is not finished, explicitly.** Do not describe partial work
    as complete. Name the open items.
13. **Leave the local checkout `/home/user/HOPEFX-AI-TRADING` as it is.** Do
    not reset it.


## Owner rule changes (2026-11-12)

Given by the owner in conversation on 2026-11-12 and recorded in
[ADR 0059](../decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md).
They are decisions, not built features: nothing is implemented or switched on
by recording them. Designs: [TERMINAL_DESIGN.md](../security/TERMINAL_DESIGN.md)
and [OWNER_SELF_APPROVAL.md](../security/OWNER_SELF_APPROVAL.md).

14. **A sandboxed superadmin terminal is allowed** (reverses "no terminal",
    MASTER_OUTSTANDING §A26). A real terminal, in an isolated container that
    is not the app host, for superadmins with 2FA only. Every session is fully
    recorded, keystrokes in and output out, hash-chained like the scan audit
    log. It has a session time limit, an idle timeout and a persisted kill
    switch. No production secrets and no production database credentials are
    inside it. Egress is deny-by-default with an allow-list. CPU, memory, pids
    and disk are limited; the root filesystem is read-only with a scratch
    volume; there is no docker socket and no host mount. It is **off by
    default** until the owner switches it on, enabled per deployment by an
    explicit flag, and shows an owner-visible banner while on. The terminal is
    for a human: the presence and AI agents may not drive it.
    *Answered 2026-11-12 (ADR 0060):* the runner goes on a **separate VM**; none
    exists in the build environment, so the terminal is **design only until the
    owner provides a host**. Recordings are kept **1 year**. Any superadmin may
    trip the kill switch; **only the owner account, with a fresh 2FA, may clear
    it**.
    *Updated 2026-11-25 (ADR 0065):* the separate-VM answer is superseded: the
    terminal runs on the one VPS behind gVisor, flag off and runner unit
    masked; still design only, nothing built. The pinned owner account the
    owner stated, `Hopefx`, is unverified and unusable until confirmed.
    *Extended 2026-11-30 (ADR 0067, directive 64):* layered containment and an automatic escape
    response on top of ADR 0065; still design only.
15. **The presence may submit non-financial actions.** It may operate pages
    and submit non-financial mutating actions, but only through ToolBus, as an
    approved AgentSpec, with an approval bound to the plan digest, an audit
    record that carries the outcome (success, refused, outcome unknown), and a
    clearly shown "what I am about to do" card. **Read-only remains the
    default level.** Orders, positions, balances, payments, withdrawals, risk
    limits, the kill switch and model promotion are financial and stay out of
    the presence's reach.
16. **The owner may approve their own proposals.** The "approver must differ
    from the proposer" rule is relaxed for the owner role only: the owner may
    approve what the owner, or the presence acting for the owner, proposed.
    A self-approval requires the owner's 2FA, is recorded with an explicit
    `self_approved` marker, and appears in the audit log and in a weekly
    review list. It does **not** apply to anyone other than the owner role,
    and it does not apply to financial or live-trading approvals.
    *Answered 2026-11-12 (ADR 0060):* the owner role is the `superadmin` role
    plus a **fresh 2FA at the moment of approval** (not the stored flag). This
    means every superadmin can self-approve; the recommendation to restrict it
    to one named account in config is **not yet confirmed**. Authorized-scan
    approvals and red-team closure **stay two-person**. The weekly review is an
    in-app list plus a weekly digest; the owner acknowledges each week, and an
    unacknowledged week shows a visible warning.
    *Narrowed 2026-11-25 ([ADR 0062](../decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md) items 5 to 8):*
    the owner is the only human; self-approval and clearing the terminal kill
    switch are restricted to **one named owner account** in protected config
    (**which account: open**; fails closed until named), no longer every
    superadmin. Model promotion (site 10) uses a **solo substitute** (fresh
    TOTP, 24h time-lock, automated independent holdout re-run, weekly-review
    entry), weaker than two people, with the statistical gate unchanged; scans,
    red-team closure, interventions, HRI and the code quorum stay as decided.
    *Narrowed 2026-12-13 ([ADR 0079](../decisions/0079-solo-owner-approves-own-live-orders-inside-standing-limits.md), accepted in [ADR 0080](../decisions/0080-owner-accepts-0079-solo-owner-approvals.md)):*
    the owner, as the only owner and admin, may approve their own live order and their own standing limits for
    the engine, with a fresh TOTP, one exact order at a time, single-use, expiring, marked `self_approved`, and only
    inside the standing limits. It applies only to the one named owner account and only when
    `HOPEFX_SOLO_OWNER_APPROVALS=on` (off by default). Every other approval keeps the rule as written.
17. **Unchanged by these decisions.** Live trading stays disabled until the
    production release gates pass and the owner separately and explicitly
    activates it. The isolated-security-tools rule is unchanged: offensive
    tooling stays out, including out of the terminal image. Risk gates, the
    kill switch and the staleness and drift checks are not changed.
18. **The 3D department world lives inside AI Core** (with directive 1), not
    as a separate page. *2026-11-12, [ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md).*
19. **Licensing: Mixamo-derived models (Michelle, Xbot) are for private review
    only.** The owner sets the first artifact link that shows them to private.
    Replace them with clearly licensed models before anything ships.
    *2026-11-12, [ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md).*
20. **Camera consent is stored, with a revoke button.** A privacy and retention
    design comes **before** the build. The hard-coded `{ consented: true }` in
    `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx`
    (line 156) is a flagged defect and is **not yet changed**.
    *2026-11-12, [ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md).*
21. **The owner's answers to ADR 0059's open questions** are recorded in
    [ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md); directives 14 and 16 carry them inline.
22. **The AI presence is for the superadmin only** (2026-11-13). Not for
    ordinary users and not for admins below superadmin: the artwork, any 3D
    character, `PresenceAnywhere` and the presence signals. The server-side
    switch is `PRESENCE_ROLE = "superadmin"` in `api/ai_presence_signals.py`,
    the one constant to change. Recorded as a constraint in every option of
    [ADR 0061](../decisions/0061-a-rigged-3d-character-for-the-presence-beside-the-artwork.md).
    *Amended 2026-11-25 by [ADR 0062](../decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md):*
    directive 15 now covers the **chat agent and AI Core as well as the
    presence** (same conditions; non-financial and reversible only; ADR 0059
    phases S1 to S3 are the build scope). Directive 15's exclusions, the
    protected-path floor and live trading are unchanged. Not built.
    Also from ADR 0062, not renumbered into the list above: a **tenant-scoped
    AI Core for paying users is design only** behind a `flow-prototype` approval
    (platform telemetry stays superadmin-only; no production UI until the owner
    approves the prototype); market data is a **provider universe** scored per
    symbol and timeframe with failover, **OANDA is an executor only**, and the
    platform still refuses to fabricate data; and the platform **may open a
    branch and PR from an AI draft** (merge stays human, protected paths
    refused), superseding ADR 0022 step 4 only.
    Added 2026-11-25 by [ADR 0064](../decisions/0064-hosted-model-egress-an-assistant-code-sandbox-cpu-torch-in-the-default-image-and-an-eval-call-budget-lane.md),
    also not renumbered: hosted models are **authorized** but take effect only
    when a superadmin saves the egress policy (training on their output, O4, is
    still open); the assistant may get a **no-network code sandbox** through
    ToolBus that is **not** the terminal (directive 14 unchanged); CPU torch is
    accepted in the default image and the GPU stack stays in the `-ml` image
    (supersedes ADR 0015 constraint 2 only); the eval runner gets its **own
    call-budget lane** while the 120 calls/hour operator cap for real users is
    unchanged. Not built.
23. **OPEN — one incident view binding the map and the camera views**
    (owner wish, 2026-11-13). Superadmin only, like the presence. Not designed
    or built. Real camera feeds still need the privacy, consent and retention
    design first (directive 20); until then the view may show only map data
    and non-camera evidence.

## Owner decisions recorded while landing the consolidation (2026-11-26)

Relayed to the landing session by the owner's orchestrating session on 2026-11-26; the original
messages are not in the repository. Recorded so they do not depend on one session. Nothing below is
built or switched on by recording it.

24. **getLayers.ai (www.getlayers.ai) is a front-end layers/design option.** Recorded in the owner's
    terms as relayed: a front-end layers/design option. The product has **not been verified** — not
    fetched, evaluated or licensed — and nothing depends on it. It goes through directives 4 and 5
    (references first, flow prototype and approval before production UI) like any other.
25. **OD-07's three model-integrity test rewrites are confirmed.** `advanced_oos.pkl` is retired; the
    tests reason about the artifact OD-07 kept. On the tip that work is `c75427fee`; the
    consolidation's `29b6c273c` is superseded by it.
26. **`CachedSeries.describe()` must disclose the repair** of the default XAUUSD series (441
    reconstructed bars). Confirmed 2026-11-20; tracked OPEN as `CACHED-SERIES-DESCRIBE-HIDES-REPAIR`.
27. **Consolidation approach.** Land only the still-needed fixes onto the current tip of
    `claude/brave-hamilton-f9ih9s`, preserve the rest of the consolidation's history with a
    `git merge -s ours` that changes no file, and push once to that branch only — never forced, no
    hook skipped. The owner confirmed every push to that branch is his own sessions and authorised
    committing everything. Disposition per commit:
    `docs/audit/evidence/consolidation_disposition_2026-11-26.md`.

## Owner answers to the decision list (2026-11-27)

Relayed to the platform agent by the owner's orchestrating session on 2026-11-27; the original messages
are not in the repository. The full record, with the options chosen, the two answers the agent pushed back
on and what each unblocks, is
[`research/2026-11-27/OWNER_DECISIONS_ANSWERED.md`](research/2026-11-27/OWNER_DECISIONS_ANSWERED.md).
Nothing below is built or switched on by recording it, and nothing here is legal advice.

28. **T0-01: HOPEFX is a software and analytics vendor** (option A) as a planning assumption, not a legal
    conclusion. First launch market: the owner said "All", recorded as **all, unscoped**; no agent picks a
    market. Counsel needs a first market named before its review starts (open question to the owner).
29. **T0-03: the repo drafts the factual tables first**, labelled DRAFT and not legal advice; one scoped
    counsel review judges them afterwards (option C).
30. **T0-02: anonymous routes are decided by category** (option B). Diagnostic routes close or are
    network-restricted, market-data and analysis routes require a token, `/api/v1` mirrors follow their twin,
    and the public health and status summaries stay public. A route a real caller needs unauthenticated stays
    as it is until the owner decides. The 13 routes the list named for the owner stay UNDECIDED.
31. **T0-07: persist processed Stripe webhook event ids and a trial end date** (option A, a migration).
    `User.plan` stays the plan authority (MO:A25 item 1).
32. **T0-06: camera evidence clips may be kept for 7 days** (option B): a planning default until counsel and
    the privacy impact assessment confirm it; owner-only, audited, consent until revoked with a revoke
    button. Only the design is written now; **no storage is built before the privacy impact assessment and
    counsel**. Directive 20 stands.
33. **T0-05: every marketplace, leaderboard and copy-trading performance figure carries a label** (backtest,
    paper or live-verified) from data the platform already has; a figure that cannot be labelled is not
    shown. The copy-trading page shows counsel-approved capital-at-risk wording; until counsel approves it,
    the existing general risk warning is shown, marked as pending counsel-approved wording (option B).
34. **T0-09: the owner confirms in writing that the first artifact link with the Mixamo-derived models is
    private** (option A). The repository cannot verify this. Directive 19 stands.
35. **T1-02: the pinned owner account is `Hopefx`** (option A). It is set in the deployment environment, never
    in the repository. That the account exists as a superadmin with a TOTP step-up enrolled is UNVERIFIED.
36. **T1-01: the owner fixes GitHub billing** (option A). An owner account action; nothing for an agent to do.
    Until hosted CI runs, every "gate passes" is local evidence.
37. **T1-04: market data is provider-agnostic** ("any data provided", consistent with MO:A0). This is not a
    licence waiver: each provider's display and redistribution terms are read and recorded before its data is
    shown.

## Later owner answers (2026-11-27, second batch)

Relayed by the owner's orchestrating session on 2026-11-27; the original messages are not in the repository. Full
record: [`research/2026-11-27/OWNER_DECISIONS_ANSWERED.md`](research/2026-11-27/OWNER_DECISIONS_ANSWERED.md),
section "Later owner answers". Nothing below is built or switched on by recording it, and nothing is legal advice.

38. **T0-04: account erasure anonymises personal fields and keeps financial, KYC and audit records** for the period
    counsel states; users get self-service export of their own data; the per-table matrix is signed off by counsel.
39. **T0-08: the read-only `/dev/kvm` and gVisor check may run on the production VPS.** Check only, build nothing.
    The owner names the off-host session-hash anchor sink later.
40. **T1-03: two-person workflows stay blocked until a second person exists.**
41. **T1-05: the ML layer's product use is a calibrated EWMA volatility forecast in risk sizing**, judged by a VaR
    backtest, with its own review and no gate weakened, plus a labelled direction-research lane. Nothing is
    registered until a direction model beats the base rate with an AUC lower bound above 0.5.
42. **T1-06: the branch reaches `main` by one merge PR**, verified by local CI on Python 3.11 and 3.12.
43. **T1-07: hosted AI stays local-only until counsel has read the vendor terms**; then one vendor with zero
    retention and no training use by default.
44. **T1-08 / ADR 0061: the rigged 3D character replaces the approved artwork as the presence's face** (option A).
    If its asset fails to load the fallback is the existing built-in 3D figure; with no WebGL at all, a text status
    only. This supersedes ADR 0045 and the head-artwork rule in `frontend/src/hub/AGENTS.md`. ADR 0061 must be
    accepted through the ADR procedure and its outcome file written. The replacement is **blocked on a licensed
    asset**: no ship-licensed rigged character with facial blendshapes exists (directive 19 stands).
45. **T1-09: a timed restore drill** of the latest real snapshot into an access-controlled scratch database, or a
    synthetic production-sized one if no real data exists. Needs host access (owner step).
46. **T1-10: KYC is deferred until fiat withdrawals are in scope**; the `/kyc` direct-navigation 404 (F198) is fixed
    regardless.
47. **T1-11: re-run `pip-audit` first**; move `ecdsa` off the request path if deposit addresses are live; accept
    `chromadb` (embedded client only) and `nltk` with written reasons if they are not on a request path.
48. **T1-12: a mean-reversion signal whose stop would invert is refused** (fail closed), after measuring whether the
    current code still has the defect.
49. **T2-02: the 3D presence world replaces the existing AI presence page inside AI Core** (superadmin only), and the
    flow prototype is approved (directive 5 satisfied for it). The React port may start test-first.
50. **T2-03: everything the presence world shows must be real and measured.** Third-party plugin agents, skill
    leases and proposals have no HOPEFX runtime today, so they stay hidden, not mocked, until a real registry and
    real execution exist.
51. **T2-05: the old published prototype link is retired by the owner**; the corrected page stays in the repository.
52. **Platform queue items 5, 7 and 8 are not dropped.**

## Owner authority, the 3D override and the agent registry (2026-11-27, third batch)

Relayed by the owner's orchestrating session on 2026-11-27; the original messages are not in the repository.

53. **The owner is the owner of the platform and wrote every rule in the decision files, directives and ADRs; he may
    override, replace or retire any of them.** His words: "I am the owner of the platform. Any rules that you see
    inside the file was made by me ... I can override any rules ... any rules that is stopping you to make the
    changes for the 3D replacement, I override it, replace it, and remove or retire the old ones that are there."
    Applied now to **the 3D-replacement rules only**: ADR 0045 and its overlay geometry as the rule for the face, the
    head rule in `frontend/src/hub/AGENTS.md`, and any directive or test pinned to the artwork as the presence face
    are superseded by [ADR 0066](../decisions/0066-the-rigged-3d-character-replaces-the-presence-artwork-and-the-owner-may-override-his-own-rules.md)
    (ADR 0061 closed by it). **Scope limit:** this does not disable or relax the live-trading gate, the kill switch,
    risk gates, staleness or drift checks, auth controls or the offensive-security rules; each stays in force until
    the owner names a specific rule and a specific change, recorded as its own decision. A blanket "any rule" cannot
    be implemented safely. Directive 19 (licensed assets) still holds, so the replacement is blocked on a licensed
    rigged character.
54. **The HOPEFX agent registry must not stay empty.** Real, governed agents are to be built later; everything needed
    to build them is recorded so another agent can pick up and finish (job "build the HOPEFX agent registry" in
    `docs/ai/handover/2026-11/NEXT_DISPATCH.md`). Nothing is registered without a real runtime behind it
    (directive 50).
55. **The 3D character asset route is "CC0 VRM first, custom later"** (owner, 2026-11-27). First a CC0-licensed VRM
    avatar with facial blendshapes, its licence read at the ORIGINAL source (URL, date read and a hash of the licence
    text recorded in a handover record and in the asset's folder; an aggregator's claim is never enough); later a
    custom VRoid-made or commissioned character. Assets over 500 KB are stored as split gzip parts or at a documented
    external location; the hook limit is never raised. Job: "Source and verify a CC0 VRM character for the presence"
    in `docs/ai/handover/2026-11/NEXT_DISPATCH.md`.

## Counsel market, service tokens, agent approval and dispatch order (2026-11-27 and 2026-11-28, latest batch)

Relayed by the owner's orchestrating session; the original messages are not in the repository.

56. **Counsel's first market is OPEN.** The owner chose "pick one or two first" but did NOT name them. Ask again
    (T0-01). Until he names them the legal fact drafts under `docs/ai/research/2026-11-27/legal-fact-drafts/` stay
    market-agnostic, and "All" still cannot scope a legal review.
57. **The six routes with a real unauthenticated caller must REQUIRE A SERVICE TOKEN:** `/metrics`,
    `/health/invariants` and the four API-docs routes. NEXT_DISPATCH job 14. The token is stored as a secret, never in
    the repository. The Prometheus scrape config and `scripts/invariant_soak.py` are the callers to reconfigure.
58. **Agent-spec approval while no second person exists: the owner approves.** Recorded as SELF-APPROVAL through the
    fail-closed owner-account pin (`security/owner_account.py`: superadmin plus fresh 2FA), every such approval marked
    `self_approved` and reviewed weekly. It EXCLUDES anything financial or live-trading (no order, money or risk-limit
    tool is ever approved this way; directives 15 and 17 stand). **Fact:** nothing calls the owner-account check yet
    (`grep -rln owner_account --include=*.py .` finds only `security/owner_account.py` outside tests, 2026-11-27), so
    job 11 must wire that call first. This is the recorded decision directive 40 and job 11 said was needed for the
    "approver other than the owner" rule; it narrows that rule for agents that are neither financial nor live-trading (the owner's words: excluding anything financial or live-trading).
59. **Dispatch order: "I pick everything you listed".** Run these jobs ONE AGENT AT A TIME, in this order: (1) the
    unknown-fill bypass options (job 6, design only), (2) service token on the six routes (job 14), (3) build the
    agent registry (job 11), (4) source and verify a CC0 VRM character (job 13), (5) React port of the presence world
    (job 1). The order and a status column are in `docs/ai/handover/2026-11/NEXT_DISPATCH.md`.
60. **Internal market data plant FIRST (stages 0 to 3); no external data business now** (owner, 2026-11-27/28). The owner
    posted a 7-phase "HOPEFX Institutional Market Data Network" plan (audit; independent collection; ticker plant;
    proprietary warehouse; AI/risk/execution integration; external API/distribution business; distributed low-latency
    infrastructure and asset expansion; proposed stack Rust/C++ feed handlers, NATS JetStream, optional Redpanda,
    TimescaleDB, Postgres, Redis, S3-compatible archive, FastAPI, WebSockets, Prometheus, Grafana, Docker, Terraform;
    the original message is not in the repository). His decision: build the INTERNAL plant (stages 0 to 3) inside the
    existing stack, XAUUSD first; sell and redistribute nothing. Stages 4 (external API) and 5 (NATS/Redpanda,
    regions, low latency, other assets) are LATER, need counsel and licences first, and only on measured need.
    The owner was told the biggest blocker is licensing, not engineering. NEXT_DISPATCH job 15.
    **Correction (recorded with directive 62):** the file counts used in NEXT_DISPATCH job 15 (`data/` 210, `data_layer/`
    59, `market_data/` 7, `brokers/` 38, `backtesting/` 28, TimescaleDB mentioned in 15 files, FIX 46, Twelve Data 45,
    API-key code 402) are NOT the owner's figures. They came from the assistant's own grep of file MENTIONS on
    2026-11-27: counts of files that mention a term, not proof that anything works. They stay UNVERIFIED as measures of
    working code; stage 1 of job 15 replaces them with measured results.
61. **If the unreconciled-fill flag store or database is unreadable, STOP ALL NEW ENTRIES on the shared broker (fail
    closed); closes and stop-loss/take-profit exits stay allowed** (owner, 2026-11-28). This is the answer to the one
    question in `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md` (section 7). Recording it builds
    nothing.
62. **BUILD OPTION C** (durable per-symbol flag plus the same helper on every non-gate path; see
    `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md`) **AFTER the five queued jobs** (owner, 2026-11-28).
    NEXT_DISPATCH job 16 and ORDER row 7. The rollout never loosens the existing block; live trading stays disabled
    (DIR 17).

## Standing agent brief (2026-11-30)

63. **Standing brief for all agents** (owner, via session question dialog, 2026-11-30). Applies to every agent from
    this date. Recorded verbatim:

    Owner policy: "Don't delete or remove anything. If something more advanced serves the same purpose, switch to the stronger one." Here "stronger" means **measured better on the same test, in this repo**, not newer or bigger.

    1. **Inventory first.** Find what already exists for this purpose: the capability registers, the CLAUDE.md routing table, the code. Run it. A file name or a doc is not proof.
    2. **Research at the source.** Use Hugging Face, the original paper and the upstream repo. Every claim needs a URL you opened, labelled read-at-source, secondary or unverified. Fill in nothing from memory.
    3. **Licence before download.** Read the LICENSE file or card text, not just the Hub tag.
       - Apache, MIT, BSD and CC-BY are allowed.
       - Custom licences (Llama, Gemma, OpenRAIL, NVIDIA Open, LFM) go to the owner, case by case.
       - Non-commercial models: never. Non-commercial eval sets: internal scoring only, after a licence check.
       - A derived dataset inherits its parent's terms.
       - **Named owner exception:** the HF trading-data mirrors are approved for use everywhere, with the risk accepted by the owner on 2026-11-30. Record provenance and validate them anyway.
    4. **Test the candidate beside the incumbent.** Name the test first, then report both numbers on the same inputs.
    5. **Replace only on a measured win.** The incumbent stays as the fallback. Nothing is deleted. A candidate that is unmeasured or lost stays off, and the report says so.
    6. **Gates never move.** This covers risk gates, the kill switch, staleness/drift checks, the skill check, the frozen split from 2024-07-10, approver≠proposer and the §A22 egress policy.
    7. **Nothing leaves our boundary and nothing is paid for** — no uploads, HF Jobs, Spaces or endpoints — without the owner's approval for that run. Trading data, user data, credentials, Dukascopy and CANDOR never go to an HF bucket.
    8. **Artifacts are pinned and fetched, never committed.** Run `df -h /` first. Never let free space drop below 4 GB.
    9. **Test-first.** Each new test must fail before the change and pass after. Run the full suite and lint before reporting.
    10. **A hook or permission refusal means stop and report.** Never work around it. Owner decisions go back as multiple-choice questions with a recommendation.
    11. **The report lists what was not done or not verified.**

## Terminal containment and escape response (2026-11-30)

64. **The one-VM superadmin terminal gets layered containment and an automatic escape response** (owner, via session
    question dialog, 2026-11-30; [ADR 0067](../decisions/0067-layered-containment-and-escape-response-for-the-one-vm-superadmin-terminal.md),
    extends ADR 0065, does not supersede it). Chosen: gVisor box with no secrets, network off and a read-only root; a
    vault (dedicated unprivileged user, own cgroup, seccomp, AppArmor or Landlock, own network namespace with no route
    to the database or brokers; broker and database credentials never plaintext on disk, unlocked only inside the API
    process); Tetragon or Falco eBPF detection with Tetragon's in-kernel SIGKILL as the primary response, plus canary
    tokens; on a trigger: kill the runner, cut its network, revoke all terminal sessions and agent credentials, trip the
    terminal kill switch AND refuse NEW orders platform-wide until the owner clears it with fresh 2FA, with open
    positions keeping their stop-loss and take-profit and NOT force-closed (the owner rejected "terminal only" and "full
    kill switch plus flatten"); an off-host append-only hash-chained witness with a dead-man heartbeat (a missed
    heartbeat alerts and locks the terminal); guards trust kernel-verified identity plus a fresh 2FA bound to the action,
    never a bearer token alone. **Design only; nothing is built.** Feasibility depends on the read-only VPS check of
    directive 39, which is extended to also report eBPF/BTF kernel support (still check only, build nothing). Open:
    the off-host sink, heartbeat parameters, the vault key mechanism, and whether host eBPF can see inside gVisor.
    Until the pinned owner account is confirmed (ADR 0065 item 2), the alarm clear fails closed for everyone. Every
    risk gate, kill switch, staleness and drift check, the live-trading-disabled rule and ADR 0022 are unchanged.
    *Answered later 2026-11-30 ([ADR 0068](../decisions/0068-owner-answers-to-adr-0067-s-open-points-heartbeat-pinned-account-and-gvisor-visibility.md),
    extends ADR 0067):* a missed heartbeat only locks the terminal and alerts the owner; new orders stop only on a
    canary key used or a Tetragon enforcement event. The pinned owner account is verified at first deploy (exists,
    superadmin role, 2FA enrolled); if any check fails the terminal stays disabled, which supersedes the "alarm clear
    fails closed for everyone" sentence above. Host eBPF probably sees only the gVisor sentry; gVisor's own runtime
    monitoring is the unverified candidate in-sandbox detector.

## Data, Gate C and the ML target (2026-12-04)

65. **Dukascopy: owner risk acceptance for LOCAL training and evaluation** (owner, via session question dialog,
    2026-12-04). A named risk-acceptance under directive 63.3, like the Hugging Face trading mirrors; **not a licence
    waiver**, and Dukascopy's terms (personal, non-commercial, no databases) are unchanged. Still in force: the files
    stay out of git; no Hugging Face bucket or other external storage (63.7); no hosted or CI use; no redistribution;
    provenance and validation are recorded. Open question for a lawyer: whether training a trading model is
    non-commercial use. The 2026-11-30 decision about git stands; this adds local training use only. No code or test
    changes for it. (MASTER_OUTSTANDING §A28.8)
66. **Gate C stays CLOSED until a pre-registered candidate exists**: one named candidate, with its success criteria
    written first; the frozen split is then given to it once. The frozen split from 2024-07-10 does not move.
    (MASTER_OUTSTANDING §A28.9)
67. **ML target: volatility first; direction only as a pre-registered experiment** under the existing approved scope
    (`ml/benchmark/harness.py::APPROVED_TRAINING_SCOPE`, commit 4460634a3). Reading with directive 41: the volatility
    forecast is the product use; direction is the labelled research lane, now limited to pre-registered experiments on
    development rows, and nothing is registered unless it beats the base rate with an AUC lower bound above 0.5.
    (MASTER_OUTSTANDING §A28.10)

## Merge, research, order safety, approvals and code quality (2026-12-06)

Owner answers of 2026-12-06 (session pop-ups), recorded by an agent; the owner made the decisions. Source:
`owner_decisions_2026-12-06.md` in the session scratchpad. Each entry names its scope. Nothing here weakens a risk gate,
the kill switch, a staleness or drift check, or the frozen split; live trading stays disabled until the release gates and
the owner's separate activation. Tracked as open work in MASTER_OUTSTANDING §A31.

### Merge

68. **Gates D and M (ML must beat baseline) merge failing.** They are expected, known-red failures at merge time and
    clear only when a model with measured edge is registered. They are recorded as such in MASTER_OUTSTANDING and are
    **not weakened** (scope: the merge of PR #420; gate logic unchanged).
69. **CI evidence for PR #420 is local CI**, `scripts/local_ci.py` on Python 3.12 and 3.11, with the hash-chained
    records; hosted CI is billing-blocked. **The owner performs the merge himself** (scope: PR #420 only).

### Data, models and research

70. **`huggingface_hub` is upgraded after the merge**, pinned, lockfile refreshed, full suite on 3.11 and 3.12
    (scope: dependency pins; not before the merge).
71. **A Hugging Face write token is approved**: fine-grained, scoped to the HOPEFX backup bucket only, requested through
    the secure credential form at the first approved backup run. Directive 63.7 still applies: each upload needs its own
    per-run approval, and trading data, user data, credentials, Dukascopy and CANDOR never go to an HF bucket.
72. **Third-party datasets: any validated dataset may be used for research measurement; a model trained on it may be
    registered only if the licence permits commercial use** (scope: all third-party datasets; refines directive 63.3,
    the named exceptions for the HF trading mirrors and Dukascopy are unchanged).
73. **Gate C: the frozen test window (from 2024-07-10) stays SEALED.** The next research adds macro features (real
    yields, dollar index, CPI/NFP/FOMC calendar, joined only after publication time). The window is then opened ONCE,
    for the single best pre-registered candidate (extends directive 66).
74. **Cross-asset and macro research approved** (owner, 2026-12-06, asked why the gold model uses gold alone):
    (a) other markets as gold predictors, in research only: a dollar proxy from EUR/JPY/CHF, silver, BTC and rolling
    correlations, all lagged to avoid timezone look-ahead; (b) macro data: real and nominal yields (FRED DGS10, DFII10,
    T10YIE, DGS2), the broad dollar index (DTWEXBGS) and CPI (CPIAUCNS, non-seasonally-adjusted because it is not
    revised, joined only from its release/availability date). Both are measured in a pre-registered research run
    (scope: research only; registers nothing; no result is recorded here).

### Order, session and account safety

75. **Proved 2FA is required on ALL user-initiated LIVE order paths** (engine, SmartRouter, mobile, copy-trading, hedge
    routes). Paper is unaffected; automated engine paths are covered by the live-trading gate (scope: live order
    routes; decided, not built).
76. **Market-data WebSocket authentication: a short-lived (30 s), single-use ticket** from an authenticated endpoint,
    passed in the URL; `?token=` carrying a JWT is retired (scope: market-data WebSocket; decided, not built).
77. **Kill switch: clearing stays explicit** (operator action plus fresh 2FA). The authority-ladder `deactivate` must
    NOT clear it; pin that with a test and a CLAUDE.md note (scope: kill switch and `ai/authority`; extends directive 64
    and ADR 0060 answer 7; decided, not built).
78. **`Idempotency-Key` is REQUIRED on every order route, paper and live.** The owner chose the stricter option than
    recommended; every client must send it, and the frontend is changed in the same change (scope: all order routes;
    decided, not built).
79. **Hedge route: gated like `POST /orders`** (risk checks, ledger, `Idempotency-Key`); on netting venues (OANDA) it is
    labelled a close (scope: `POST /positions/{id}/hedge`; decided, not built).
80. **Balance authority: the ledger**, after a reconciliation against broker and payments; then switch the
    `/billing/balance` display and enable `WITHDRAWAL_DEBITS_LEDGER`. Until then withdrawals stay off the ledger
    (scope: wallet and billing; ADR 0021, `BALANCE-SOURCE-SPLIT`).
81. **Route collisions: the React pages win for `/docs`, `/pricing` and `/status`; Swagger moves to `/api/docs`**
    (scope: server route table; decided, not built).

### Approvals

82. **Self-approval is for ONE named owner account only; other superadmins keep two-person approval** (owner,
    2026-12-06, "ADR 0060 amendment"). This confirms what ADR 0062 item 6 already decided (it narrowed ADR 0060 answer 1)
    and ADR 0065 section 2 pinned; no new ADR was needed. The account is still UNVERIFIED and unwritten to protected
    configuration, so self-approval and kill-switch clearing still fail closed for everyone until it is (scope: all
    self-approval sites listed in `docs/security/OWNER_SELF_APPROVAL.md`; never financial, model-promotion,
    trading-intervention, HRI, AI-code-quorum, authorized-scan or red-team-closure sites).

### Code quality and defects

83. **Code analyzer: narrow the `nan_leak` rule** (pandas skipna aggregations, concat/merge, boolean-mask counts), each
    narrowing with a test proving real leaks are still caught; reason-marker the remaining false positives; the gate
    stays at zero findings. When the held-back `ml/advanced_features.py` reformat lands, the `# lookahead-ok` marker
    must be put back on the shift line at :596 and :700 (scope: `security/code_analyzer.py`).
84. **`ai/agent/credentials.py`: fix both now.** `revoke()` and the audit persistence fail closed, the constructor load
    fails closed, and the two signing-key writes are deleted; tests fail first (scope: `ai/agent/credentials.py`).
85. **Verified defects fixed test-first:** `ai/verification/evidence.py::_check_registry_entry` was always False
    (real defect 1); B1 osiris SSRF userinfo bypass; B2 emailosint configured check; B3 deepeval context included the
    response; B4 redteam coverage summary read from the wrong place; B5/B6 workspace store eviction drift and a `clear()`
    that dropped `maxlen`; B7 `trigger_backup` reported ok with nothing backed up. Follow-up, not decided: the
    `ml/drift_detector.py` accepted-symbol set empties when the registry entry cannot be read.
86. **Admin gate: speed up the slow tests** (health-probe connect timeouts near zero in tests); the budget is unchanged.
87. **The presence worktree `claude/fix-presence-page`** (commit `ffb69a19e` plus uncommitted `api/ai_core.py` and
    a presence-risk-headroom test, neither in this tree): **leave for later.**
88. **Research aim switched from gold direction to volatility** (2026-12-06). OANDA M1 and Dukascopy ticks may be
    used for research only: their licences are unverified, so nothing trained on them is registered.
89. **Volatility sizing goes into the risk manager**: a symmetric factor (target / forecast), capped at 2.0x, inside
    the existing position and loss-at-stop caps. The switch `RISK_VOL_TARGETING_ENABLED` defaults OFF and is enabled
    only after a daily-bar re-test with costs passes. **That re-test (T10) FAILED on drawdown (27.2% vs 26.5%
    unsized), so the switch stays off until an intraday feed exists** (`scripts/research/gold_vol_2026_12_06/RESULTS.md`).
90. **Stop gold direction-model work.** Risk first. Pre-register a cost-included multi-market time-series
    trend-following test (weeks to months horizon). Not yet run.
91. **Intraday feed: OANDA v20**, pursued only after OANDA's WRITTEN confirmation that internal storage and
    risk/feature computation are permitted; internal use only, no display or redistribution to users. A `data_feed/`
    client is to be built and kept off until that confirmation. The owner sends the request. Not built.
92. **The data platform build and the page design work are still owed** and must not be dropped. Sources:
    `docs/ai/DATA_PLAN_MULTI_SYMBOL.md`, `ai/data_platform/`, MASTER_OUTSTANDING §A29;
    `docs/audit/FRONTEND_HANDOVER.md` and `docs/audit/plans/2026-09-15-frontend-ultra.md` (Tasks 3 to 11 open).
93. **Fix the `ml/mtf_features.py` look-ahead** (done, commit `0410410d0`).

## Merge order, community, chat models, presence and housekeeping (2026-12-07)

Owner answers of 2026-12-07 (session pop-ups), recorded by the orchestrating agent; the owner made the decisions.
Nothing here weakens a risk gate, the kill switch, a staleness or drift check, or the frozen split. Tracked in
MASTER_OUTSTANDING §A32.

94. **Merge order: #421, then #422, then #423.** The orchestrator resolves conflicts between merges; the owner merges
    (scope: those three PRs).
95. **Corpus pins for #423 are approved by the owner after reading the orchestrator's drift review** — approved in
    session 2026-12-07 and applied by the orchestrator with `corpus_pins.py --reapprove` (actor: the owner) in commit
    `f52f913f0`, PR #424. No other agent runs `--reapprove` (scope: `page_catalogue`, `document_registry`).
96. **Community: foundation first** — database storage; moderation (report, mute, ban, slow mode); message length and
    flood limits; privacy fixes (DM recipient must exist, no raw user ids on the online list, support-room access); then
    membership, search and mentions; market context rail and AI participant later (scope: Community; decided, not built).
97. **The assistant uses every available model** — the owner's own models and Ollama — routed by availability with
    failover; hosted egress stays local-only per §A28.5 (scope: chat; built on `claude/chat-latency`; not built).
98. **GitHub billing is the owner's to fix;** until then CI evidence is local runs (scope: CI evidence).
99. **The owner disconnects the repository from Cloudflare "Workers Builds"** (scope: that Cloudflare project).
100. **`claude/hf-adoption-2` and `claude/dep-security` are rebased and opened as one PR each after #421 to #423 merge**
     (scope: those two branches).
101. **The owner deletes the 38 listed branches** (8 merged, 30 duplicates); agents do not delete branches.
102. **Presence: ADR 0061 option (a) — the rigged 3D character replaces the artwork**, superadmin only, no fabricated
     thinking, speaking or acting, licensed models before shipping (Mixamo-derived models for private review only,
     ADR 0060). Confirms ADR 0066 (scope: the presence; decided, not built).
103. **The C1 reformat lands file by file** as each file's lint and coverage debt is paid; no big-bang commit.
104. **Upgrade the npm dependencies with known vulnerabilities in `dashboard/` and `mobile-app/`** (decided, not built).
105. **Market data: wait for OANDA's written permission** (directive 91); the owner sends the drafted request; no feed
     is bought now; intraday charts keep saying unavailable, with the reason.
106. **Community: explicit grant only.** Admin and superadmin accounts are NOT community moderators or support staff
     by their role. Every moderator or support right is an explicit, audited grant. Bootstrap: a superadmin may grant
     (audited) but holds no moderator power itself until granted (scope: Community; built 2026-12-07).
107. **Community: only a superadmin can sanction staff.** A moderator cannot mute or ban an admin or superadmin account;
     only a superadmin can, audited. Self-sanction stays refused (scope: Community; built 2026-12-07).
108. **Community: a global ban keeps support open.** A globally banned user loses public rooms and DMs, and can still
     read and post in their own support room with staff (scope: Community; built 2026-12-07).
109. **Community: a superadmin may grant itself the moderator or support right, with a fresh 2FA step-up.** Only with
     a TOTP code verified at that moment (ADR 0060 pattern: superadmin role + fresh TOTP at approval); without it the
     self-grant is refused. The grant and its audit entry carry `self_approved`, and self-approved grants are listable
     for the weekly review ADR 0060 describes. Granting others is unchanged (scope: Community; built 2026-12-07).
110. **Assistant fine-tune: download and LoRA-train Qwen3 S, M and L on the owner's Colab A100** (owner, voice,
     2026-12-14 06:28-06:30 UTC: "approve everything we need to run it", training data "both" — platform material and
     trading records — and "make use of everything we have including ... hugging face"). Recorded in
     `ml/model_manifest/owner_approvals.json` (approval id `owner-2026-12-14-colab-assistant-lora`): Qwen3-4B, Qwen3-8B,
     Qwen3-32B and Qwen3-30B-A3B at their pinned revisions (LICENSE sha256 = the Apache-2.0 text read 2026-12-03);
     Qwen3-235B (XL) stays unapproved because it cannot train on one 40 GB GPU. Hugging Face data only when its card
     licence is apache-2.0, mit, cc-by-4.0 or cc0-1.0 and not gated or excluded; no web scrape, no share-alike or
     non-commercial data. The model explains the platform; it is not registered, promoted or wired into signals, orders
     or risk. The frozen split from 2024-07-10, directive 65, directive 90, Gate M and promotion rules are unchanged
     (scope: assistant; built 2026-12-14, not yet run).
111. **A second Hugging Face write token is approved, for the assistant's model repo only** (owner, in the app,
     2026-12-19 00:10 UTC: "Approve the token", answering whether the assistant gets a write token for the
     hopefx-assistant repo). Fine-grained, scoped to the one private model repo `<owner>/hopefx-assistant`, kept in
     Colab secrets as `HOPEFX_HF_ASSISTANT_WRITE_TOKEN`; the server gets a separate read-only token. The owner creates
     the repo and both tokens himself. This widens directive 71 by that one repo and nothing else. Directive 63.7 still
     applies: each upload needs its own per-run approval line, the repo must be private, and only a model trained on
     boundary-clean data (no trading data, user data, credentials, Dukascopy or CANDOR) may be uploaded
     (scope: assistant; draft PR #555; nothing uploaded yet).
