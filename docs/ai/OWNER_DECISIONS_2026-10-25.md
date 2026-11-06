# Owner decisions and their status (2026-10-25)

A record of each decision the owner made on the backlog, what was implemented,
and what is still open. Each row names the commit or file that carries it. Nothing
here is claimed as done unless the row says so.

## Decisions taken

| Item | Decision | Status | Where |
|---|---|---|---|
| Improve loop (backlog §2, `ai/improve`) | Wire it, do not delete. Operator route and a 3-D room. | Done for the route and room. The loop still stays off unless `AI_IMPROVE_CYCLE_HOURS` is set. | `api/admin_improve.py`; superadmin tab "Self-Improvement"; gate `improve_operator_halt_fails_closed` |
| CI dependency install (Group 2 item 16) | Install from a hashed lock. | Done in workflows. The first runner install is the real check: `hdwallet` and `ed25519-blake2b` need `Python.h`, which the build sandbox lacked. | `requirements-ci.lock.txt`; `tests/unit/test_requirements_ci_lock.py`; `docs/ai/SBOM.md` |
| Registry scope (Group 3 Ch 2) | Register every repo-authored document, including `.claude/`. | Done for scope. 45 stale references in skill files (paths and links) were rewritten to say the file is not in this repo. None were invented. | `scripts/docs_registry.py`; `docs/REGISTRY.toml` |
| Unowned documents | T0 and T1 to the owner. T3 and T4 exempt. T2 to named maintainers. | Done for T0, T1 and T3/T4. T2: on 2026-10-30, the owner directed repository-account ownership (`hacklove340`) for the 75 previously unowned T2 records. Named subject maintainers remain a separate follow-up. | `scripts/docs_registry.py` (`OWNED_TIERS`); the 161 new `.claude/` documents are interim `hacklove340` |
| `e2e` tier (Group 2 item 14) | Nightly job. The broker container was not needed: measured 155 pass, 6 skip, 0 fail with no broker. | Done: `e2e` job added to `slow-tests.yml`. First CI run pending. | `.github/workflows/slow-tests.yml` |
| Frontend unreached modules (backlog §2) | Wire everything: each module has a purpose. | **Not done in this record.** Nine modules and five symbols are still unreached. Each needs a mounted integration point and a test. | `docs/ai/CAPABILITY_CALLER_INSPECTION.md` |

## Still open, owner input needed

- **T2 maintainers.** The 75 formerly unowned T2 registry records now carry
  `hacklove340` as the accountable repository owner. Name subject maintainers if
  a more granular handoff is required; the 161 interim `.claude/` records also
  still need maintainers.
- **Frontend wiring.** Confirm the integration point for each of the nine modules,
  or accept that they will be wired one per change.

## Not owner decisions, still open

- Sections 4 to 6 of the backlog (Group 2 platform gaps, Group 3 knowledge gaps,
  Group 4 invariants). They are multi-session programmes. See `scripts/backlog_report.py`.
- `strict=True` on the zip calls in `scripts/run_full_causal_backtest.py`: both calls
  already use it, and ruff rule B905 is enabled. Closed.
- MTF lag tightening (`5f6d9c7`). Still open, and an owner call: the higher-timeframe
  value lags a median of 10 days (weekly) and 45 days (monthly) versus about one day
  less under a rule that uses only bars closed before the decision day. Recommended:
  keep the conservative shift. It is not a leak, and the tighter rule is the one that
  could reintroduce one.
- Closed 2026-10-25: `available_at` for higher-timeframe alignment. The daily path
  resamples daily bars labelled at period end and shifts by one completed period
  (`ml/mtf_features.py`). No intraday bar reaches that path. The vendors stamp bars at
  open (Twelve Data: bar open time; Polygon/Massive: window start). Sources: the two
  API documents fetched in this session.
- Closed 2026-10-25: the fresh promotion-subset run. The promotion gate tests
  (`test_candidate_model_gate`, `test_ai_evals_gate`, and the rest of the unit suite)
  ran on the final tree: 29,257 passed, 0 failed.

## Decisions added 2026-10-25 (this round)

Each is recorded with its recommended option. None has been taken without the owner.

1. **`hub/flag.ts` — what `VITE_HUB_ENABLED` gates.** Recommended: keep the landing
   unconditional, as `ai_core_opens_on_presence.test.tsx` records, and correct
   `flag.ts`'s comment and test. The alternative is to make the landing read the flag,
   which reverses a recorded decision.
2. **`selectRenderer` and the renderer table (`hub/projection.ts`).** The table
   claims no WebGL backend exists, but the presence mounts a Three.js scene. Recommended:
   make WebGL availability a runtime feature check and have `PresenceStage` use
   `selectRenderer('webgl')`. The alternative is to delete `selectRenderer` and the table.
3. **Coverage scope and floor.** See `docs/ai/COVERAGE_ANALYSIS_2026-10-25.md`.
   Recommended: add packages to scope one at a time, each only when it reaches 70%.
   Starting with `security/`.
- Owner-blocked, report only: A0, A20 steps 2–3, A13 retrain, VPS access.

## Decisions added 2026-10-25 (vault and lock review)

4. **Master-key rotation for the vault.** Recommended: implement it as a re-wrap of
   every stored secret under a new master key, with tests. Needs explicit approval,
   because it changes stored credentials. Until then the docs say rotation is not done.
   **Status: owner chose the recommendation. Implemented as `KeyManager.rotate` and
   `APICredentialManager.rewrap_all` (all-or-nothing, tested).**
5. **Wiring the vault.** No production module imports `HSMVault`. Recommended: wire it
   into `security/key_manager.py` after the fixes in `COVERAGE_ANALYSIS_2026-10-25.md`
   are reviewed, or delete it.
   **Status: owner chose wiring. Implemented: the required `key_manager` startup
   component, with the production guard reading `APP_ENV`. See COVERAGE_ANALYSIS Follow-up 2.**

6. **The AI Hub presence flag (`VITE_HUB_ENABLED`).** No page reads it. The Super Admin
   sees the Presence tab first whatever its value (`ai_core_opens_on_presence.test.tsx`).
   The comment in `frontend/src/hub/flag.ts` claimed otherwise, and has been corrected.
   Options: (a) gate the presence on the flag, which changes what the Super Admin sees
   first; (b) retire the flag and its `.env` lines. **Recommended: (b).** The presence is
   the decided startup view, and a flag nothing reads misleads whoever sets it next.
   Owner decision required before either change.

7. **`security/production_config.py` (`ProductionConfigManager`).** Nothing imports it, and
   no test does. It requires `HOPEFX_ENCRYPTION_KEY` and `HOPEFX_SALT`, which the app
   never reads. `.env.production.example` wrongly named it as the reader, and that claim
   is corrected. Wiring it in would make new variables hard requirements for production boot.
   It also checks things `init_env` does not: `DEBUG` off, a non-localhost database, HTTPS
   API base URL. `init_env` already enforces the JWT secret and `CONFIG_ENCRYPTION_KEY`.
   Options: (a) delete it, after porting the DEBUG, database host and HTTPS checks into
   `init_env`; (b) wire it in as-is, which adds new production requirements and needs a
   matching env change. **Recommended: (a).** It is not reached, and the checks worth keeping
   belong in the path that actually runs.

## 2026-10-26 resolutions

Each entry below records the owner's answer, what was built, and what is still open.

**Decision 6: AI Hub presence flag (`VITE_HUB_ENABLED`).** Owner answer: keep it as a gate,
scoped to the AI Hub navigation entry only. The flag does not change startup. The Super Admin
still lands on the Presence tab.
- Built: `visibleHubs(flagOn)` in `frontend/src/components/sidebar/navConfig.ts` removes the
  AI Hub from the sidebar when the flag is off. `Sidebar.tsx` uses it.
- Tests: `frontend/src/test/hub_flag_gates_sidebar.test.ts`. Injection on a copied tree (dropping the
  filter) fails the "drops the AI Core hub when the flag is off" case.
- Open: none.

**Decision 7: `security/production_config.py`.** Owner answer: port, then delete.
- Built: `production_env_problems()` in `core/startup_factories.py` checks DEBUG off, a non-localhost
  `DATABASE_URL`, an HTTPS `API_BASE_URL` when set, and `SECURITY_JWT_SECRET` of at least 32 characters
  without a `CHANGE_ME` prefix. `init_env` runs it when `APP_ENV=production` and exits on failure.
- Deleted: `security/production_config.py` (`git rm`). Its line in `docs/COVERAGE_UNMEASURABLE.txt`
  is removed.
- Note: `.env.production.example` ships `SECURITY_JWT_SECRET=CHANGE_ME_64_hex_chars`. An untouched
  template now fails the check. That is intended.
- Tests: `tests/unit/test_production_env_checks.py` (17 cases).

**Approval path (fix PR failure).** Owner answer: `approval_failed`.
- Finding: the live route, `api/security/fixes.py`, already enforces two-approver quorum. The
  single-admin approve lived only in the `security/global_fortress.py` duplicates. Those now refuse
  with 410.
- Renamed: `approval_complete_pr_failed` is now `approval_failed` in the backend, `FixApprovalQueue.tsx`
  and the tests.
- Tests: `tests/unit/test_fixes_router_pr_failure_keeps_fix_pending.py`. Gate row
  `shadow_fix_approval_refuses_without_quorum`.

**Item 4: TOTP secrets at rest.** Owner answer: approved, with a dry run first.
- Built: one codec, `core/totp_secret_codec.py`, used by `auth/service.py` and `api/db_store.py`.
  The migration is `scripts/migrate_totp_secrets_to_vault.py`. Runbook: `docs/runbooks/totp-secret-vault-migration.md`.
- Status: code and tests are done. The migration has **not** been run against a database. That is an
  operator step: dry run first, then `--apply --backup`.
- Gate row: `totp_secret_codec_refuses_plaintext_and_temp_key_writes`.

**Item 3: rotation CLI.** Not built. It waits for item 4 to be applied.
