# Next dispatch: ready-to-run jobs after the 2026-11-27 queues

Status: a dated handover record (tier T3), written at the close of the platform queue
(`WORK_QUEUE_PLATFORM.md`). Any agent can pick up one job below without the conversation that produced it. Each job
names its goal, a self-contained prompt, a model suggestion, the files, the tests required, its safety rules, what it
depends on and what needs the owner.

**Rules for every job.** Work in a fresh worktree from `origin/claude/brave-hamilton-f9ih9s`; push only to that
branch; never force, never `--no-verify`, never skip a hook; commit and push after each job with its evidence. Read
`CLAUDE.md` first and use the skills it names (flow-by-flow, test-driven-development, verification-before-completion;
hopefx-money-precision, hopefx-invariants, hopefx-dead-controls and threat-modelling where they apply). Live trading
stays disabled (DIR 17). Never weaken a risk gate, kill switch, auth control, staleness or drift check, or a ratchet.
Every behaviour change ships with a test that fails on the tree before it. Mark anything not executed UNVERIFIED.
Environment used by the last agents: `PATH=/tmp/ci-venv/bin:$PATH`, redislite at
`/tmp/consol-logs/redis_server.py`, `COVERAGE_MODULE_TIMEOUT_SECONDS=900` when a coverage hook times out. Touching a
module runs its coverage gate (80%); several modules sit below it on the tip (for example `api/social_feed.py` was
63%), so budget for tests that raise them.

Model suggestion follows CLAUDE.md's routing table: heavy (architecture, hard bugs, review), medium (edits, tests,
docs), light (lookups).

---

## Execution ORDER (owner, 2026-11-27: "I pick everything you listed"; directive 59)

Run these ONE AGENT AT A TIME, in this order. Update the status column in the same commit that changes it. The other
jobs (2 to 5, 7 to 10) keep their place and are not scheduled by this order.

| # | Job | Status | Note |
|---|---|---|---|
| 1 | Job 6: the unknown-fill bypass, options first | IN PROGRESS | design record only: `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md`; the build waits for the owner's choice |
| 2 | Job 14: service token on the six open routes | TODO | |
| 3 | Job 11: build the agent registry | TODO | wire the owner-account check first (directive 58) |
| 4 | Job 13: source and verify a CC0 VRM character | TODO | |
| 5 | Job 1: React port of the presence world | TODO | |

---

## 1. React port of the presence world, replacing the AI presence page in AI Core

* **Goal.** Port the approved flow prototype (`docs/ai/prototypes/presence-world/`) into the React app as the AI
  presence page inside AI Core (superadmin only), replacing the current presence page (directives 49, 18, 22).
* **Prompt.** "Port the presence world prototype to React per `docs/ai/prototypes/presence-world/PORT_PLAN.md` and
  `MOCK_TO_REAL.md`. It replaces the AI Core presence page (directive 49; flow prototype approved). Everything shown
  must be real and measured (directive 50): bind only the routes `MOCK_TO_REAL.md` maps; show 'Unmeasured' with the
  reason for anything else; do not show plugin agents, skill leases or mock proposals. Use the existing built-in 3D
  figure as the face; the rigged character (directive 44) is blocked on a licensed asset, so leave a typed slot for
  it. No WebGL: text status only. Test-first with vitest; keep PageShell/PageSurface, density tokens, colour/size/emoji
  ratchets and accessible names green."
* **Model.** Heavy for the plan and review, medium for the build.
* **Files.** `frontend/src/hub/`, `frontend/src/pages/` (AI Core), `frontend/src/lib/presenceLayout.ts`,
  `frontend/src/hub/presenceSignals.ts`, `api/ai_presence_signals.py`, `api/ai_core.py` (presence route).
* **Tests.** Vitest per panel (real route fixture -> rendered value or 'Unmeasured'), the existing presence tests,
  `nav_hub_reachability`, `no_page_is_a_dead_end`, the four frontend ratchets, `tsc --noEmit`.
* **Safety.** Superadmin only (`PRESENCE_ROLE`); no action buttons that reach trading; no new hosted-model egress.
* **Depends on.** Nothing for the world; a licensed rigged character for the face swap.
* **Owner.** Supply or approve a ship-licensed rigged character with facial blendshapes (T1-08). ADR 0061 is closed
  by ADR 0066 (accepted 2026-11-27: the character replaces the artwork; fallback the built-in 3D figure; text status
  without WebGL; ADR 0045 superseded; the owner's override is scoped to the 3D-replacement rules only).
* **Tests that pin the artwork as the presence face and must be re-homed (not deleted) in the change that swaps the
  face** (found with `grep -rl -E "library-gold-head|composition=\"stage\"|PresencePicture|presence_picture|LibraryGoldHead|artwork" frontend/src/test`,
  13 files on 2026-11-27): `presence_picture.test.tsx`, `presence_picture_hotspots_go_somewhere.test.tsx`,
  `library_gold_head.test.tsx`, `library_head_attention.test.tsx`, `presence_reference_cards.test.tsx`,
  `presence_life.test.tsx`, `presence_demo.test.tsx`, `presence_budget_and_headroom.test.tsx`,
  `presence_feed_age_is_reported.test.tsx`, `presence_agents_and_market_are_measured.test.tsx`,
  `hub_projection_reaches_the_plane.test.tsx`, `floating_controls_do_not_collide.test.tsx`,
  `mobile_transcript_passes_taps.test.tsx`. Read each first: some only mention the artwork in passing; the ADR 0045
  overlay-geometry pins (outcome 0045) are the ones the swap invalidates. Also update `frontend/src/hub/AGENTS.md`
  when the swap lands.

## 2. Edge-evidence note (documentation only)

* **Goal.** A research note (the agent names it) mapping the owner's five pasted passages to what the repository has
  and listing the gaps. Topics: limit-order queue position (birth-death / queue-reactive fill probability),
  candlestick patterns arising from random price moves, machine-learning pattern recognition versus prediction, a
  study of 10,000 engulfing patterns, and candlestick versus random-entry testing.
* **The verbatim passages are NOT in the repository.** They exist only in the 2026-11-27 owner conversation. The
  owner must re-paste them to the agent; the agent must not reconstruct or paraphrase them from memory.
* **Prompt.** "Using the passages the owner pastes (quote them; do not invent any), write a dated T3 note mapping each
  claim to repo evidence: `ml/validation/` (selection bias, purged CV, DSR), the backtesting fill model
  (`backtesting/`), the paper broker (`brokers/paper_trading.py`), `data/depth_of_market.py`, and any random-entry or
  Monte Carlo benchmark (`ai/forecast/` simulation, backtesting Monte Carlo). For each: what exists (file:line), what
  is missing, and the test that would measure it. No code changes."
* **Model.** Medium. **Files.** as named. **Tests.** none (docs); `scripts/docs_registry.py --check`.
* **Safety.** Documentation only; no performance claim without a source. **Depends on.** The owner re-pasting.
* **Owner.** Re-paste the five passages.

## 3. Account erasure and self-service export (T0-04, directive 38)

* **Goal.** A per-table erasure matrix (anonymise personal fields; keep financial, KYC and audit records) and a
  self-service export of the user's own data; fix `DELETE /api/auth/account` (`api/settings_extended.py:489-512`),
  whose docstring promises "all associated data" while it runs `session.delete(user)`.
* **Prompt.** "Draft the per-table matrix from `docs/ai/research/2026-11-27/legal-fact-drafts/personal_data_map.md`
  as a DRAFT for counsel; implement anonymisation behind the existing route and an export route for the caller's
  own data, test-first. Retention periods are counsel's: leave them as named constants marked pending counsel. Never
  delete ledger, KYC or audit rows; the audit hash chain must still verify after erasure."
* **Model.** Heavy (data and money records). **Files.** `api/settings_extended.py`, `database/models.py`,
  `database/user_models.py`, a migration if columns change.
* **Tests.** Erasure leaves no readable personal field outside the kept records; ledger and audit chain verify;
  export returns only the caller's rows; another user's export is refused.
* **Safety.** hopefx-money-precision; no ledger row is altered. **Depends on.** none to start.
* **Owner.** Counsel signs off the matrix and periods.

## 4. Mean-reversion stop inversion: measure, then fix (T1-12, directive 48)

* **Goal.** Measure whether the band-anchored stop still lands on the wrong side of the entry (MO:A19 measured 990
  broken stops of 3,000 windows), then refuse such signals.
* **Prompt.** "Reproduce MO:A19 item 1 on the tip by running the mean-reversion strategy over ranging windows and
  counting inverted stops. If present, write a failing test and make the strategy refuse the signal when the stop
  would invert (fail closed). Do not change stop distances for valid signals."
* **Model.** Medium. **Files.** `strategies/` (mean reversion), its tests. **Tests.** inverted-stop refusal; valid
  stops unchanged. **Safety.** live strategy signals stay off (MO:A18). **Depends on.** none. **Owner.** none.

## 5. pip-audit re-run and the ecdsa decision (T1-11, directive 47)

* **Goal.** Re-measure dependency advisories; move `ecdsa` off the request path if deposit addresses are live; write
  the reasons for accepting `chromadb` and `nltk` if they are not on a request path.
* **Prompt.** "Install and run `pip-audit` against `requirements.lock`; record the output as evidence. Trace whether
  `hdwallet`/`ecdsa` is imported on any request path (deposit addresses) and whether those routes are live. Propose
  the move with a test, or record why not."
* **Model.** Medium. **Files.** `requirements*.txt`, `requirements.lock`, the deposit-address code.
* **Tests.** an import-path test if code moves. **Safety.** use `scripts/refresh_security_lock.py` rules; no
  downgrades. **Depends on.** network access to PyPI. **Owner.** confirm whether deposit addresses are live.

## 6. UNRECONCILED-FILL-BLOCK-BYPASSABLE (P1): options first, then build

* **Goal.** Write the two options for the owner (per-path checks on every order path versus one shared durable
  per-symbol flag read by the risk manager), then build the chosen one test-first.
* **Prompt.** "Read `python scripts/correction_register.py --id UNRECONCILED-FILL-BLOCK-BYPASSABLE`. Write a short
  options note with the paths that bypass the block today, each option's failure modes, and a recommendation. Stop
  for the owner's choice. Then implement it with a test per bypass path that fails first."
* **Model.** Heavy. **Files.** `execution/trade_executor.py`, `risk/manager.py`, position tracker, order routes.
* **Tests.** every order path refuses while a symbol has an unreconciled fill; the block survives a restart.
* **Safety.** hopefx-invariants, hopefx-dead-controls; the block may only get stricter. **Depends on.** none.
* **Owner.** choose the option.

## 7. EWMA volatility forecast and VaR backtest (T1-05, directive 41)

* **Goal.** A calibrated EWMA volatility forecast, judged by a VaR backtest (Kupiec and Christoffersen), proposed
  for risk sizing behind its own review; plus a labelled direction-research lane that registers nothing until a
  model beats the base rate with an AUC lower bound above 0.5.
* **Prompt.** "Implement the forecast and the VaR backtest as research code with tests; report coverage results.
  Do not wire it into sizing: write a review note and stop. Nothing may loosen a limit or a gate."
* **Model.** Heavy. **Files.** `ml/`, `risk/` (read only until reviewed), `ml/validation/`.
* **Tests.** forecast on synthetic GARCH-like data; Kupiec/Christoffersen statistics against known cases.
* **Safety.** risk-metrics-calculation; no gate weakened; freshness gate unchanged. **Depends on.** clean data
  (`ml.cached_series.CLEAN_SINCE`). **Owner.** approve the review before any sizing change.

## 8. Re-run the four unexplained prototype driver failures

* **Goal.** Run `tm20`, `tm27`, `tm28` and `tm29` alone (not in the batch) and record whether each fails on its own,
  with the reason.
* **Prompt.** "In `docs/ai/prototypes/presence-world/source/proto/`, run each of tm20, tm27, tm28, tm29 alone per
  `docs/ai/prototypes/presence-world/DRIVERS.md`; record pass/fail and cause in `docs/ai/prototypes/presence-world/DRIVERS.md`. Change no assertion to make it pass."
* **Model.** Light or medium. **Tests.** the drivers. **Depends on.** a headless browser. **Owner.** none.

## 9. Correct REMAINING A-4 and WIRING_CONTRACT G3 ("no market source")

* **Goal.** Execute `GET /api/ai-core/presence` on a running app and correct both documents from what it returns
  (the shipped presence reads a measured market symbol per `api/ai_core.py:907`, `:980`, UNVERIFIED by execution).
* **Model.** Light. **Files.** `docs/ai/prototypes/presence-world/REMAINING.md` (row A-4). `WIRING_CONTRACT.md` (G3) is
  cited by REMAINING.md but is not in the repository (`git ls-files` finds no such file), so only REMAINING.md can be
  corrected here.
* **Tests.** none (docs). **Depends on.** running the app with a superadmin token. **Owner.** none.

## 10. Remaining owner decisions as pop-ups

* **Goal.** Present T2-01, T2-04, T2-06 to T2-17 and T3-01 to T3-20 from
  `docs/ai/research/2026-11-27/OWNER_DECISION_LIST.md` to the owner in short batches (one question, options A/B/C),
  and record each answer like the 2026-11-27 batches (answers file section, numbered directive, queue note).
* **Model.** Medium. **Owner.** answer them.

## 11. Build the HOPEFX agent registry (directive 54)

* **Goal.** The registry (`ai/agent/registry.py`, empty by default; one agent registered at startup) must not stay
  empty. Register real, governed `AgentSpec`s through a startup path like
  `ai/agent/specs/chat.py::ensure_chat_agent` (called from `app.py`): each with an owner, a tier from `ToolRisk`,
  tools taken from `ai.departments.all_actions()`, a budget, a timeout and a stop condition, approved by someone
  other than the owner under the current rule (`resolve_for_execution` refuses anything unapproved) unless the owner
  changes that rule by a recorded decision.
* **Rule.** Nothing is registered that has no real runtime behind it (directive 50). An agent whose department has
  no implemented, tested actions is not registered; it is listed as "planned" in a document instead.
* **What each department agent should be.** One agent per department in `ai/departments/__init__.py` that has real
  actions: `markets_execution`, `risk_compliance`, `research_intelligence`, `platform_engineering`,
  `news_intelligence`, `voice_interface`, `notification_ops`, `data_ops`, `system_ops`, `vision_ops`, `memory_ops`,
  `assistant`, `design`, `marketing_content`, `social_comms`, `corporate_finance`, `legal`, `client_operations`,
  `redteam` (19 on 2026-11-27). Start READ_ONLY (as the chat agent is); a department whose actions move money,
  orders or risk limits gets no write tool (live trading stays disabled; directive 15 keeps limits with a person).
  Map them to the presence world's departments so the world shows only registered agents.
* **Prompt.** "Read `ai/agent/registry.py`, `ai/agent/specs/chat.py`, `ai/departments/`, `ai/agent/loop.py` and the
  CLAUDE.md rows on agents. For each department, list its implemented actions and their `ToolRisk`. Write
  `ai/agent/specs/<department>.py` with an `ensure_<department>_agent` for each department that has real read-only
  actions, register them at startup next to `ensure_chat_agent`, and leave the approval step to the configured
  approver (do not self-approve; do not invent an approver identity). Test-first."
* **Model.** Heavy for the design, medium for the specs.
* **Tests.** each spec's tools are a subset of its department's actions; tier matches the riskiest tool; an
  unapproved spec is refused by `resolve_for_execution`; `run_loop(agent_id=...)` denies a tool outside the spec;
  no spec carries a tool that reaches orders, money or risk limits; startup registration is idempotent.
* **Dependencies.** A second approver is blocked (T1-03, directive 40), so specs that need two-person approval stay
  unapproved; the pinned owner account (`security/owner_account.py`, value not yet set on the host); `PRESENCE_ROLE`
  for anything the presence shows.
* **Owner.** DECIDED (directive 58, 2026-11-27): while no second person exists the owner approves read-only specs as
  SELF-APPROVAL through the owner-account pin (superadmin plus fresh 2FA), each marked `self_approved` and reviewed
  weekly; nothing financial or live-trading is approved this way. **First step of this job:** nothing calls
  `security/owner_account.py` yet (`grep -rln owner_account --include=*.py .` outside tests finds only that file), so
  wire a fail-closed call (pin unset or unreadable refuses) into the approval path, test-first, before any spec is
  approved; `AgentRegistry.approve` still refuses owner == approver today (`ai/agent/registry.py:244-245`), so the
  self-approval path must be an explicit, audited, separate route, not a relaxation of that check. Still the owner's:
  confirm the department list.

## 14. Service token on the six open routes (directive 57)

* **Goal.** `/metrics`, `/health/invariants` and the four API-docs routes require a SERVICE TOKEN, and the undecided
  anonymous-route ceiling falls by exactly what is closed (WORK_QUEUE_PLATFORM item 3; `UNDECIDED_CEILING` was 27).
* **Prompt.** "Read `docs/ai/handover/2026-11/WORK_QUEUE_PLATFORM.md` (T0-02), `scripts/route_auth_matrix.py` and
  `tests/unit/test_route_authorization_matrix.py`. Make `/metrics` and `/health/invariants` require a service token
  (a bearer secret read from the environment, compared in constant time, refused when unset: fail closed). For the
  four API-docs routes (`/docs`, `/redoc`, `/openapi.json` and the fourth the matrix lists; name them from the
  matrix) first confirm from the code whether `APP_ENV=production` already disables them; if so record that and
  leave them; otherwise make them token-only. Reconfigure the callers you can in the repository: the Prometheus
  scrape config (find it with grep; add the token through a credentials file or `authorization` block that reads a
  secret path, never a literal) and `scripts/invariant_soak.py` (send the header, read the token from the
  environment). The token is a secret: never in the repository, `.env.example` carries a placeholder name only.
  Test-first: anonymous and wrong-token requests get 401/403 on each route (failing on today's tree), the right
  token passes. Keep the route matrices green and lower `UNDECIDED_CEILING` by the number closed; do not relabel."
* **Model.** Medium. **Files.** `api/`, `core/router_registry.py`, `scripts/invariant_soak.py`, the Prometheus
  config, `scripts/route_auth_matrix.py` baseline, `docs/API_ENDPOINTS.md` (regenerated).
* **Tests.** per-route anonymous refusal, wrong token refusal, unset-secret refusal, right token success; the route
  matrices; `scripts/route_auth_matrix.py --check`.
* **Safety.** hopefx-dead-controls (trace that the dependency runs on the mounted route, not just the router); no
  existing gate weakened; secrets only by environment.
* **Depends on.** none. **Owner.** Provision the token on the host and in the Prometheus config; restart scrapers.

## 13. Source and verify a CC0 VRM character for the presence (directive 55)

* **Goal.** Find, verify and integrate a CC0-licensed VRM avatar with facial blendshapes as the presence face (ADR
  0066), with the built-in 3D figure as the fallback; a later job covers a custom character.
* **Prompt.** "(1) Shortlist CC0 VRM avatars with facial blendshapes. Candidates seen only as search excerpts on
  2026-11-27, all UNVERIFIED: Polygonal Mind '100 Avatars' CC0 series (via vtubeme.com), catalogue listings on
  shapeweld.com and opensourceavatars.com, Microsoft Rocketbox (listed on shapeweld.com; check its actual licence).
  (2) For the chosen asset, read the licence at its ORIGINAL source (the author's or publisher's page or repository),
  never an aggregator; record the URL, the date read and a sha256 of the licence text in a dated record under
  `docs/ai/handover/` and in the asset's folder. (3) List the model's blendshape names and check them against the
  viseme and expression mapping the presence needs (ARKit-style or VRM presets); record gaps. (4) Integrate through
  `@pixiv/three-vrm` (MIT per the 2026-11-13 evaluation; confirm the version's licence) with the built-in 3D figure
  (`frontend/src/hub/LivePresence3D.tsx`) as the fallback and a text status without WebGL, test-first. Store any file
  over 500 KB as split gzip parts or at a documented external location; never raise the hook limit. Re-home the
  picture tests listed in job 1 in the same change that swaps the face."
* **Model.** Medium for sourcing and licence reading; heavy for the integration review.
* **Files.** a new asset folder under `frontend/src/assets/`, `frontend/src/hub/`, `frontend/package.json` (loader),
  the handover licence record.
* **Tests.** loader falls back to the built-in figure when the asset fails; text status without WebGL; visemes come
  only from real audio on `speechBus.ts`; no fabricated activity (directive 50); bundle and file-size limits; the
  four frontend ratchets.
* **Safety.** Licensed assets only (directive 19); no AI-generated mesh as the shipped face (no rig, unclear
  ownership); superadmin only.
* **Dependencies.** ADR 0066 (accepted); job 1 (the port). **Owner.** Approve the chosen asset and its recorded
  licence.
* **Later job.** A custom character made in VRoid or commissioned, with a written licence assigning the rights the
  platform needs; same verification and integration steps.

## 12. Owner-only actions (nothing for an agent)

* Deploy order: run `alembic upgrade head` (migration `v2s3t4r5i6p7`, T0-07) before deploying the branch, or every
  user reads as `free` (fail closed).

* Fix GitHub billing so hosted CI can run (T1-01); hosted CI has never run on this branch.
* Confirm `Hopefx` is the account's authenticated subject and a superadmin with TOTP step-up, then write it to
  `/etc/hopefx/owner_account` on the host (T1-02; see `security/owner_account.py`).
* Authorise and run (or have run) the read-only `/dev/kvm` and gVisor check on the VPS (T0-08); name the off-host
  session-hash anchor sink.
* Give host access for the timed restore drill (T1-09).
* Open the one merge PR to `main`, verified by local CI on 3.11 and 3.12 (T1-06).
* Name a decision for the 21 routes left UNDECIDED, listed in `WORK_QUEUE_PLATFORM.md`. The 6 with real
  unauthenticated callers are decided (directive 57: require a service token, job 14); the owner still provisions the
  token on the host and in the Prometheus config.
* Give counsel a first market: "All" cannot scope a legal review (T0-01). The owner chose "pick one or two first"
  but did not name them (directive 56): **OPEN, ask again.**
* Retire the old published prototype link (T2-05).
* Agent-spec approval is decided (directive 58: owner self-approval via the owner-account pin, read-only agents only).
  Still the owner's: set the pin file on the host (`/etc/hopefx/owner_account`) and review the `self_approved` list
  weekly (job 11).
* Approve the CC0 VRM asset and its recorded licence (job 13).
* Engage counsel for the scoped review (T0-03) with `legal-fact-drafts/`.
