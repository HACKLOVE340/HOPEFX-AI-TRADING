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
| 1 | Job 6: the unknown-fill bypass, options first | DONE (design) | `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md` (recommends option C); the owner answered (directives 61, 62): the BUILD is job 16, row 7 |
| 2 | Job 14: service token on the six open routes | IN PROGRESS | |
| 3 | Job 11: build the agent registry | TODO | wire the owner-account check first (directive 58) |
| 4 | Job 13: source and verify a CC0 VRM character | TODO | |
| 5 | Job 1: React port of the presence world | TODO | |
| 6 | Job 15: internal market data plant (stages 0-3) | TODO | after the five above (directive 60); stage 0 is owner-only |
| 7 | Job 16: build option C, the durable unreconciled-fill block | TODO | after row 6 (directives 61, 62); fail closed on store outage |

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

* **Status.** Options written 2026-11-27: `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md`. It also found a
  spelling bypass on the covered path (`XAUUSD` passes while `XAU_USD` is blocked) and that a restart ends the block.
  The owner answered (directives 61, 62): fail closed, build option C after the five queued jobs; the build is job 16.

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

## 15. Internal market data plant, stages 0 to 3 (directive 60)

* **Goal.** Build HOPEFX's own validated, replayable market data store for its AI, risk and backtests, inside the
  existing stack, XAUUSD first. Sell and redistribute nothing.
* **Prompt.** "Work the stages in order and stop at each owner gate.
  Stage 0 (owner and legal, no engineering): the owner names the first licensed XAUUSD source(s) and budget (decision
  T1-04: 'any data provided', but each provider's display and redistribution terms are read first and recorded);
  counsel is engaged (T0-01 chose software/analytics vendor; becoming a data vendor is a different activity).
  Stage 1, audit (documentation only; reuse before build): map `data/` (210 files), `data_layer/` (59),
  `market_data/` (7), `brokers/` (38) and `backtesting/` (28), including `tick_store.py`, `orchestrator.py`,
  `depth_of_market.py`, `time_and_sales.py`, `real_time_price_engine.py`, `tick_feed.py`, `mt5_live_feed.py`; check
  where TimescaleDB is referenced (15 files: verify it is actually used or only mentioned), Prometheus/Grafana, FIX
  (46 files) and Twelve Data (45 files). The file counts (and the 15 TimescaleDB mentions and 402 API-key-code files) are NOT the owner's figures: they came from the assistant's own grep of file MENTIONS on 2026-11-27, counts of files that mention a term and not proof that anything works; UNVERIFIED as measures of working code. Produce a
  dependency register (what data, auth, payment, redistribution rights, replaceable, failure behaviour) and a
  reuse-versus-build register, citing file paths and measured results, not file-mention counts.
  Stage 2, data plant v0 in the CURRENT stack (Python, Postgres/TimescaleDB, Redis; no NATS, Kafka, Redpanda, Rust,
  kernel bypass, co-location or multi-region unless a measured need is shown): a provider adapter contract with
  provenance on every observation (source id, exchange timestamp, local receipt timestamp, sequence, instrument
  identity, quality status); SEPARATE instrument classes that can never be mistaken for one another (XAUUSD spot
  observations, COMEX gold futures, other gold instruments, HOPEFX-derived indicators); a quality engine (stale price,
  missing or duplicate messages, abnormal spread, outlier, timestamp inconsistency, source disagreement, feed
  interruption, market-session inconsistency) wired into the existing risk and staleness gates as a hard refusal
  (never silently serve stale data, never weaken an existing gate); a tick and candle store (1m/5m/15m/1h/1d) with
  retention, integrity checks and dataset versioning; a deterministic replay engine that preserves original event
  timestamps and cannot look ahead (test-first: replay determinism, injected gaps and duplicates, a look-ahead
  guard); at least two sources kept side by side, any composite clearly labelled and never an unweighted average.
  Spot gold is OTC: there is no exchange feed for it. Any COMEX data needs a licence directly from CME even for
  internal non-display use (CME Non-Display licensing FAQ, updated Jan 2025: all non-display use must be licensed
  under an Information License Agreement; read at the owner's relay, UNVERIFIED here), so do NOT ingest COMEX data
  until the owner has that licence.
  Stage 3: integrate AI, risk, backtest and execution consumers through documented, validated data contracts;
  execution stays a separate system and live execution stays disabled.
  Later, not in this job: stage 4 (external API, only for data HOPEFX has rights to; reusing the existing key and
  billing code if suitable: UNVERIFIED) and stage 5 (NATS or Redpanda, regions, low latency, other assets: only on
  measured need). Both need counsel and licences first."
* **Rules.** Market data, market intelligence and trade execution stay three separate services. No promise of zero
  external cost. 'No mandatory commercial API key' means no key embedded in the app; a licensed source still has
  contract credentials (kept as secrets, never in the repository). Spot gold trades about 24 hours on weekdays, not
  24/7 (general knowledge, UNVERIFIED here). Keep a project register of every requirement, test, dependency and issue
  in the repository: proposed at `docs/ai/data-plant/REGISTER.toml` (one row per item with status and evidence),
  registered in `docs/REGISTRY.toml`, checked by a small script so it cannot drift.
* **Model.** Heavy for stage 1 and the contracts, medium for the build. **Files.** `data/`, `data_layer/`,
  `market_data/`, `risk/` (read only until reviewed), `backtesting/`, a new `docs/ai/data-plant/`.
* **Tests.** replay determinism, injected gaps and duplicates, look-ahead guard, stale data refused by the existing
  gates, instrument classes cannot be confused, composite never an unweighted average.
* **Safety.** No existing gate weakened; no redistribution; live execution disabled (DIR 17).
* **Depends on.** Stage 0. **Owner.** Name sources and budget; engage counsel; a CME licence only if COMEX data is
  wanted. The owner was told the biggest blocker is licensing, not engineering.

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

## 16. Build option C: the durable unreconciled-fill block (directives 61, 62)

* **Goal.** Close `UNRECONCILED-FILL-BLOCK-BYPASSABLE` (P1) with option C of
  `docs/ai/research/2026-11-27/UNRECONCILED_FILL_BLOCK_OPTIONS.md`: a durable per-symbol flag read by the gate, plus the
  same helper on every order path that does not call the gate. The owner decided (directive 61) that an unreadable flag
  store or database STOPS ALL NEW ENTRIES on the shared broker (fail closed); closes and stop-loss/take-profit exits stay
  allowed. Run after the five queued jobs (directive 62).
* **Prompt.** "Read the options document in full (sections 1 to 7) and `python scripts/correction_register.py --id
  UNRECONCILED-FILL-BLOCK-BYPASSABLE`. Build option C test-first in this order, one commit each, never loosening the
  existing block (never remove the in-memory check, never add an automatic release):
  (1) Canonical-symbol spelling fix FIRST, alone: key `TradeExecutor._unreconciled_fill_ids` on the canonical symbol
  (`risk/pre_trade_gate.py::_canonical_symbol`) for write and read; failing test: a priceless `XAU_USD` fill, then
  `execute_signal` with `XAUUSD` must refuse (today it fills); also `xau_usd`.
  (2) A DEDICATED table `unreconciled_fills` with an alembic migration (`scripts/schema_migration_check.py --check`):
  `id`, `account_id`, `order_ref`, `symbol_raw`, `symbol_canonical`, `side`, `quantity` (text, exact), `commission`
  (text, nullable), `recorded_at`, `resolved_at`, `resolved_by`, `resolution_source`, `trace_id`; unique
  `(account_id, order_ref)`; a partial index on `symbol_canonical` where `resolved_at IS NULL`; nothing deleted. Do NOT
  reuse `unconfirmed_fill_traces` (it holds non-price failures and its write is best effort, a fail-open). The helper
  `risk/unreconciled_fills.py::symbol_block(symbol)` returns a block on ANY read error (fail closed, directive 61).
  Write the row in the same step that tracks the priceless fill; if the write fails still track the position, set the
  in-memory block, raise CRITICAL and mark the global position-state latch. No negative cache; a positive (blocked)
  result may be cached for a few seconds. Land it dark (written, not yet read).
  (3) LISTABLE and RELEASABLE through the existing reconcile route (`api/superadmin/fill_reconciliation.py`, superadmin
  plus 2FA): the list route reads the union of tracker and store; `reconcile` looks the id up in the tracker, else in the
  store, attaches the price, posts the fill once (`_post_trade_to_ledger`, `trade_open`) from the stored fields and
  resolves the row. Add an age figure to the list and an alert if a flag outlives N hours. Never an automatic release;
  the global-latch reconciler (`core/position_reconciler.py:162`) must not release it.
  (4) Read it in `PreTradeGate.check` (new check `unreconciled_fill` in `GATE_CHECKS`, with a `docs/GATE_EVIDENCE.toml`
  row proving it can fail) and `RiskManager.validate_trade`, UNIONED with the in-memory block.
  (5) The same helper on each non-gate path, one commit each, in order of exposure: `api/trading.py::_apply_risk_checks`
  (REST, hedge, GraphQL, `/api/v1/orders`), `core/signal_engine.py::_assess_risk_and_size`, `brain/brain.py::_risk_permits`,
  the three advanced-order routes (`api/advanced_orders.py:166,208,250`), copy trading
  (`social/copy_trading.py:156`, `social/copy_trading_engine.py:271`), then mobile, OMS, legacy, `brokers/manager.py` and
  `risk/orchestrator.py` once READ (UNVERIFIED today).
  (6) REPLACE the register probe `_p_unreconciled_block_bypassable` (`scripts/correction_register.py`, a substring match
  on five files) with an AST check over every order-opening call site, plus a matrix rule in
  `tests/unit/test_order_route_gate_matrix.py`: a call site must call the helper or be exempt with a checkable reason.
  Only then may the finding read FIXED.
  Failing-test sketches (each fails on today's tree; run each first and keep the failure output): every spelling
  refused; the gate refuses a blocked symbol with and without a position source; REST/hedge/GraphQL refuse before
  `_route_to_broker`; signal engine, brain, stop-limit and OCO routes, copy trading refuse; the block survives a restart
  (new `PositionTracker()`); reconcile works with the position only in the store; an unreadable store blocks entries and
  a close still passes; a protective exit is never blocked; a second worker sees the block (two sessions, one database);
  `clear_position_state_unknown([])` leaves the symbol blocked; the AST matrix test. Measure the one indexed read on
  the hot path before enabling (UNVERIFIED in the options document); on async paths use `asyncio.to_thread` rather than
  caching a clear."
* **Model.** Heavy. **Files.** `execution/trade_executor.py`, `execution/position_tracker.py`, `risk/pre_trade_gate.py`,
  `risk/manager.py`, a new `risk/unreconciled_fills.py`, `database/models.py` plus an alembic migration,
  `api/superadmin/fill_reconciliation.py`, `api/trading.py`, `core/signal_engine.py`, `brain/brain.py`,
  `api/advanced_orders.py`, `social/`, `scripts/correction_register.py`, `docs/GATE_EVIDENCE.toml`.
* **Tests.** the list above; the route, cross-tenant and order-gate matrices stay green; `alembic heads` stays single.
* **Safety.** hopefx-invariants, hopefx-dead-controls, hopefx-money-precision (exact text quantities); the block may only
  get stricter; closes and protective exits stay allowed; live trading stays disabled (DIR 17).
* **Depends on.** the five queued jobs (rows 2 to 6). **Owner.** none (decided, directives 61 and 62); staged rollout.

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
* Agent-spec approval is decided (directive 58: owner self-approval via the owner-account pin, excluding anything financial or live-trading).
  Still the owner's: set the pin file on the host (`/etc/hopefx/owner_account`) and review the `self_approved` list
  weekly (job 11).
* Approve the CC0 VRM asset and its recorded licence (job 13).
* Engage counsel for the scoped review (T0-03) with `legal-fact-drafts/`.
* For job 15: name the first licensed XAUUSD source(s) and a budget (T1-04); engage counsel on the data-vendor question;
  obtain a CME Information License Agreement only if COMEX data is wanted.

## Job 17: profile, then Rust for measured hot paths only (owner, 2026-11-27)

Owner wants Rust where code is slow. Rule: no path moves until a profile proves it is slow.
1. Model: sonnet. Profile with cProfile/py-spy on realistic load: tick ingestion (`data/`, `data_layer/`), price engine, signal engine, backtests (`backtesting/`), feature builds (`ml/`). Write measured timings to `docs/audit/evidence/` (no invented numbers).
2. Rank by share of wall time, and by whether the time is CPU (Rust helps) or I/O and broker round trips (Rust does not).
3. For each CPU-bound hotspot over an agreed threshold: a PyO3/maturin extension with the SAME function signature, Python fallback kept, parity tests (same outputs on recorded data), before/after benchmark. Money maths stays Decimal-safe (`hopefx-money-precision`).
4. Never touch risk gates, kill switch, staleness or drift checks. Build and CI must still pass without a Rust toolchain (extension optional, falls back to Python).
5. Owner decision needed first: allow a Rust toolchain in CI and the Docker image. Do not add it silently.
Depends on: nothing; run after job 14. Push after each hotspot.

## Job 18: close the reference gaps, capability and design (owner, 2026-11-27)

Owner wants every useful capability from the references, and the 19-topic AI list (LLM fundamentals, model architectures, reasoning, SFT/RLHF/DPO, LoRA, inference optimisation, context engineering, memory, RAG, agent protocols/frameworks, harness, cloud AI, system design, token/cost optimisation, observability, evals, AI security/LLMOps), built where the platform needs them.
Sources: `docs/ai/research/REFERENCE_REGISTER_91.md` (R-01..R-91), `docs/ai/REFERENCE_UTILIZATION.md` (measured file:line per reference, already ranked), `DESIGN_REFERENCES_2026-10-23.md` (style/design), `PINNED_REFERENCE_GAP_MAP_2026-10-23.md`, `CAPABILITY_REACHABILITY_2026-10-23.md`, `docs/ai/specs/AI_60_DOMAINS.toml`, `AI_320_CAPABILITY_CROSSWALK.toml`.
Steps (one agent, push per item):
1. Model: opus for triage, then sonnet per item. Map the 19 topics onto the 60-domain register; list each as present (with evidence path) / partial / missing. Check "evaluation and reliability" (agent evals, LLM-as-judge) first.
2. Triage every R-NN row and design reference into: needed for a gold trading platform / not needed / owner decision. Judge by purpose, not by topic list length. Write the triage to `docs/ai/research/<date>/REFERENCE_GAP_TRIAGE.md` with reasons.
3. Build only the "needed and missing" ones, test-first, behind existing governance (ToolBus, AgentSpec, guardrails). Register evidence per CLAUDE.md rules; `VERIFIED_EXISTING` needs runtime evidence. A capability that cannot run here (GPU, hosted model) is recorded as contract-only, never as done.
4. Design references: apply through the token layer only (index.css tokens, no literals); run the colour/size/emoji ratchets.
5. Never touch live-trading gates, risk, kill switch. No fabricated results.
Pitfalls: `REFERENCE_UTILIZATION.md` found docs claiming code that did not exist (research/validation/); verify by running, not reading. Ask the owner (pop-up with recommendation) for anything in "owner decision".

## Job 19: microkernel (plugin) architecture review (owner, 2026-11-28)

Owner explained the pattern: a small core that coordinates and exposes extension points, plugins that add capability, a versioned plugin contract, and a registry for discovery. Not the same as microservices (plugins share the process and ship together). Risks to design for: plugin/core version mismatch, and security (permissions, trust, isolation, dependency vulnerabilities).
This is a DESIGN review, not a rewrite. Model: opus. Output: `docs/architecture/microkernel-review.md`.
1. Inventory what is already plugin-shaped: `ai/frameworks/` adapter registry, `ToolBus`, `ai/agent/registry.py`, `core/router_registry.py`, data feeds, brokers (`docs/architecture/capability-adapters.md`). For each: has a contract? a registry? versioning? an approval step?
2. List edges with no contract or registry (data sources, brokers, strategies, exporters) and propose one versioned interface each.
3. Fixed core, NOT pluggable: risk manager, kill switch, staleness and drift gates, order and invariant checks, auth. A plugin must not be able to bypass them.
4. Plugin safety rules: approval before load, least privilege, no plugin on the order path without the same gates, version check at load, fail closed. Isolation (separate process) for anything third-party.
Owner decision before any build. Depends on: nothing; after the safety jobs.

## Merge landed; two verifications left open — 2026-11-28

`63c0e2aef` is the merge of `origin/claude/brave-hamilton-f9ih9s` (36d87ebb0, 8,624 commits) into
this lineage. Its message carries the resolutions and the four product fixes the merged tree forced;
nothing here repeats it. What is NOT finished, and why:

1. **A verification batch has unidentified reds.** The last 19-path run (`test_superadmin`,
   `test_two_factor`, `test_security`, `test_auth_coverage_ext`, `test_auth_flow`, `test_api_routing`,
   `test_api`, `test_risk_enforcement_routes`, money-path files, the nucleus/approval files,
   `test_correction_register_gate` with its whole-suite test deselected) reached ~85% with 5 `F`s
   when the sandbox reset killed it, so the `-rf` summary never printed. `test_two_factor`,
   `test_security` and `test_auth_coverage_ext` are green alone (74 passed), so the five are elsewhere.
   Treat them as UNMEASURED, not passed. Re-run that selection and read the FAILED lines first.
2. **The coverage gate over the merge's own modules, and local_ci on 3.11/3.12, were not run to
   completion.** The gate input is the 22 production `.py` files from
   `git diff -m <write-tree> HEAD MERGE_HEAD` — not the 63 that `git diff --cached` reports for a
   merge, and planning around 63 buys a run that hits the total-budget FAIL path. Pass
   `COVERAGE_MODULE_TIMEOUT_SECONDS=600` or better 900: `app.py` (339 test files) and `auth/service.py`
   (36) both timed out at the default.
3. **The test venv is outside the repository and the sandbox does not persist it.** `/home/user/venvs`
   was empty after the reset, which is what stopped (1). Rebuild it before anything else, and expect to
   rebuild it after any reset: `python3 -m venv /home/user/venvs/hopefx`, then
   `grep -viE '^[[:space:]]*(quickfix|ed25519[-_]blake2b|hdwallet)\b' requirements.txt > requirements.txt.tmp`
   and the same filter on `requirements-dev.txt` with its `-r requirements.txt` line rewritten to
   `-r requirements.txt.tmp` — the filtered copies must sit at the repo ROOT, because a `-r` path is
   relative to the including file. Install `requirements.txt.tmp` then `requirements-dev.txt.tmp` with
   `--prefer-binary`. `quickfix` and `ed25519-blake2b` need `Python.h`, which this box does not have, so
   any test importing them is UNMEASURED here rather than green; `hdwallet` is not needed by
   `api/billing.py` (only a comment mentions it) and its own import chain wants pycryptodome.

Standing, unchanged by the merge: `DATA-STALE-HISTORY` is OPEN, `gate_d_model_accuracy` is red by
design (20/21 runnable gates pass; `docs/audit/THE-THREE-REMAINING-FINDINGS.md` states the count and
`tests/unit/test_the_blocked_findings_document_stays_true.py` now derives it from the sweep instead of
a literal), and **LIVE TRADING REMAINS NO-GO**.

Note for the log reader: `c9124c89e` ("x") is an empty commit this session created by a mistyped
guard after `8253f1b53`. It changes no file and hides nothing; it stays in the history rather than
being removed with a force-push, because this branch is append-only by rule. Nothing downstream
depends on it.
## Register work order: two fixes are not yet ledger entries — 2026-11-28

Both landed in `63c0e2aef` and both are tested. Neither is a `FINDINGS` entry, which means the
ratchet cannot see them and a future refactor can undo either one with only a test failure to say
so — no gate, no register line, no queue. Fix this first once `venv_rebuild.sh` reports
`DONE_RC=0`, and add both entries in ONE edit so `--write` runs once (~10 min) rather than twice.

**1. `REVOCATION-REDACTION-MISSED-THE-QUERY-STRING-CREDENTIAL` (was FIXED, unrecorded).**
`auth/service.py::_redacted` knew the `:password@` and `user:pass@` grammars only, so
`redis://host:6379?password=…` — accepted by redis-py, emitted by managed providers — reached
`logger.debug` and the readiness payload whole while every `user:pass@` test passed for months.
Probe design (`_p_revocation_redaction_covers_every_spelling`): read the `_redacted` source segment
out of the file by AST and require three things in it — a `[?&](?:password|auth|token|secret)=`
style substitution, a `sub(` call, and a by-value replacement of `REDIS_PASSWORD`. Report UNVERIFIED
when the source is unreadable, never a silent pass: a probe that greps nothing passes vacuously,
which is the defect class this register was built to catch. Keep asserting the HOST survives in the
companion tests — an operator shown only `***` cannot say which of two hosts failed.

**2. `POSITION-ROUTE-OWNERSHIP-ANSWER-BEHIND-THE-RISK-REFUSAL` (was FIXED, unrecorded).**
`PATCH /api/trading/positions/{id}` ran `_run_modify_risk_check`, whose first act is to resolve the
account's risk authority, so a probe of another user's position id got 503 "risk manager
unavailable" — confirming the request reached a risk gate while hiding the truth that the id is not
in the caller's book. Now: an exposure the venue's own book does not contain answers 404 on the
position route, and the authority 503 is reclassified to 404 ONLY when the read proves absence, so a
failed read can never invent a 404 and an ambiguous book keeps the gate's refusal. The order route
still answers 503, where an unidentified exposure is a measurement problem and not an ownership
claim. Probe design: AST-walk `api/trading.py` and assert (a) `modify_position` passes
`position_route=True`, (b) `_run_modify_risk_check` raises 404 on the `position is None and
position_route` branch, and (c) the reclassification branch is guarded by the absence-proof helper —
the third is the one that fails loudly if someone "simplifies" the 404 into an unconditional one.

Neither entry should carry a status the probes did not measure. If a probe cannot read the tree,
the answer is UNVERIFIED with the reason in the evidence field.

## The interrupted batch's reds are named — 2026-11-28 (later)

`./venv_rebuild.sh` completed (`IMPORTS_OK`, `DONE_RC=0`), which let the killed 19-path selection run
again. The failures are not spread across the suite: they are inside `tests/unit/test_two_factor.py`,
in two adjacent classes — `TestVerifyBackupCode` (valid code returns true, case-insensitivity, the
code is consumed after use, an invalid code returns false, a failed attempt does NOT consume it, and
an empty backup-code list returns false) and `TestPersistenceHelpers` (`set_and_get_secret`,
`del_secret_removes_it`, `set_and_get_enabled`, `set_and_get_backup_codes`). Both classes are about
the same thing: durable backup-code state for one user, read back after a write. That makes a merge
cause plausible rather than ten unrelated flakes — the lineage's durable-first 2FA write ordering met
trunk's `api/two_factor.py` persistence helpers, and one of the two now wins where the test expects the
other. Start by A/B-ing this file against BOTH parents (`git show 50b08d3:tests/unit/test_two_factor.py`
and `git show 36d87ebb0:tests/unit/test_two_factor.py`): if it reproduces on trunk alone it is inherited
and belongs in the register as a finding, not as a merge bug; if it reproduces only on the merged tree,
the resolution of whichever side owns `_set_secret`/`_get_backup_codes` is the thing to re-examine. Do
not "fix" the tests before that comparison — a red that predates the merge is a fact about trunk, and
editing the assertion to green it destroys the only evidence of it.

## Two_factor reds repaired; five remain, and they are a different question — 2026-11-28

`tests/unit/test_two_factor.py` is green (31 passed). The A/B settled it: that file is byte-identical
to BOTH parents, `api/two_factor.py` and `api/db_store.py` are identical to the lineage side, and no
`tests/conftest.py` in either parent stubs the store — so the reds were NOT merge-induced. They were
this lineage's own gap: `db_set_or_refuse` landed on the 2FA write path without giving the persistence
and backup-code tests a store to write into, so they failed on the 503 refusal instead of on the
comparison they were written to make. The fix is a `durable_store` fixture (in-memory, **copies on
read and on write** — a fake that hands back the stored object lets a test mutate what the store
"persisted" and still pass) plus `test_a_secret_that_cannot_be_recorded_is_refused_rather_than_held`,
which keeps the refusal itself under test so nobody "simplifies" the helpers back to best-effort
`db_set` and keeps every other test green.

Five failures remain, and they are a policy question rather than a fixture gap. Same A/B discipline
applies — reproduce each on `50b08d3` and on `36d87eb` before touching an assertion:

* `tests/integration/test_api_routing.py::TestMLEndpoints::test_ml_health_endpoint`
* `tests/integration/test_api_routing.py::TestMLEndpoints::test_ml_accuracy_endpoint`
* `tests/integration/test_api_routing.py::TestWebSocketStatsEndpoint::test_ws_live_stats_endpoint`
* `tests/unit/test_api.py::TestTradingEndpoints::test_get_risk_metrics`
* (one further `test_api.py` case in the same family)

The hypothesis, stated so it can be disproved rather than assumed: these are routes that refuse instead
of fabricating, tested by assertions written when they returned a plausible number. `/ml/accuracy` is
the sharpest case — trunk's `30d097c28` deleted `ml/saved_models/advanced_oos_meta.json`, so with no
evaluation file present the honest answer is a refusal, and this session deliberately did NOT re-land
the `_metric_first` / `_LIVE_RATIO_MIN_SAMPLES` hardening that would have made the endpoint answer
nulls-with-a-reason instead. If the A/B shows the route is right, the test changes and the register
entry for `ML-ACCURACY-PUBLISHED-UNMEASURED-AS-ZERO` is what records why. If it shows the route is
wrong, that is a money-path fix, not a test edit. Either way, do not "fix" the assertion first.
