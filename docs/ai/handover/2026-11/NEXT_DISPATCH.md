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
* **Owner.** Supply or approve a ship-licensed rigged character with facial blendshapes (T1-08). Accept ADR 0061
  through the ADR procedure so its outcome file can be written.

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

## 11. Owner-only actions (nothing for an agent)

* Fix GitHub billing so hosted CI can run (T1-01); hosted CI has never run on this branch.
* Confirm `Hopefx` is the account's authenticated subject and a superadmin with TOTP step-up, then write it to
  `/etc/hopefx/owner_account` on the host (T1-02; see `security/owner_account.py`).
* Authorise and run (or have run) the read-only `/dev/kvm` and gVisor check on the VPS (T0-08); name the off-host
  session-hash anchor sink.
* Give host access for the timed restore drill (T1-09).
* Open the one merge PR to `main`, verified by local CI on 3.11 and 3.12 (T1-06).
* Name a decision for the 21 routes left UNDECIDED and for the 6 with real unauthenticated callers (`/metrics`,
  `/health/invariants`, the API docs), listed in `WORK_QUEUE_PLATFORM.md`.
* Give counsel a first market: "All" cannot scope a legal review (T0-01).
* Retire the old published prototype link (T2-05).
* Engage counsel for the scoped review (T0-03) with `legal-fact-drafts/`.
