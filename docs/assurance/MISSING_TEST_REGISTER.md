# Missing-test register

What the branch does not test, measured rather than remembered. Derived from
`artifacts/requirements_traceability.json` (`scripts/requirements_traceability.py --generate`).

- requirements indexed: **1530**

## By kind and status

| kind | status | count |
|---|---|---|
| constraint | COVERED | 41 |
| gate | COVERED | 24 |
| invariant | COVERED | 345 |
| route | ABSENT | 261 |
| route | COVERED | 646 |
| route | WEAK | 213 |

## P0 routes

- **P0 WEAK: 0** · **P0 ABSENT: 0** · route COVERED: 646

Every P0 route is cited at its declared path by a test that runs it. That is the recent work: 213 P1 routes are still WEAK and 261 ABSENT, and the gap between those words is the gap between "a test names the handler" and "a test calls the endpoint".

WEAK, all levels: **213** · ABSENT: **261** · indexed items: **1530**.

`ABSENT` is dominated by static pages, admin conveniences and read-only feeds, and it is kept
listed rather than re-classified as unimportant: "absent" is the number the release decision
turns on. The full table is `docs/TESTING_TRACEABILITY.md`.

## The first twenty WEAK routes, and what one line does about them

| route | cited by |
|---|---|
| `DELETE /alerting/fired/{event_id}/acknowledge` | `test_an_acknowledgement_is_recorded_or_refused.py` |
| `DELETE /api/settings/api-keys/{key_id}` | `test_a_superadmin_control_without_a_store_does_not_claim_success.py`, `test_whitelabel_api_auth.py` |
| `DELETE /register-push` | `test_device_tokens_survive_a_restart.py` |
| `DELETE /reporting/reports/{report_id}` | `test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py`, `test_db_store_delete_keys_and_failures.py` |
| `DELETE /reports/{report_id}` | `test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py`, `test_db_store_delete_keys_and_failures.py` |
| `DELETE /security/blocked-ips/{ip}` | `test_a_superadmin_control_without_a_store_does_not_claim_success.py` |
| `DELETE /teams/{team_id}/members/{member_id}` | `test_community_store_rules.py`, `test_phases_17_26_extended.py` |
| `DELETE /tenants/{tenant_id}` | `test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py`, `test_phase_20_26.py` |
| `DELETE /tenants/{tenant_id}/features/{feature}` | `test_phase_20_26.py` |
| `DELETE /whitelabel/tenants/{tenant_id}` | `test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py`, `test_phase_20_26.py` |
| `GET /actions/{action_id}` | `test_devices_operative_api.py` |
| `GET /affiliate/{affiliate_id}/referrals` | `test_affiliate_commissions_conserve.py` |
| `GET /affiliate/{user_id}` | `test_affiliate_payout_truthfulness.py`, `test_money_and_access_boundaries.py` |
| `GET /alerting/fired` | `test_an_incident_is_not_an_empty_store.py`, `test_an_unreachable_redis_is_not_replaced_outside_development.py` |
| `GET /alerting/fired/{event_id}` | `test_an_incident_is_not_an_empty_store.py`, `test_an_unreachable_redis_is_not_replaced_outside_development.py` |
| `GET /alerting/history` | `test_an_incident_is_not_an_empty_store.py`, `test_an_unreachable_redis_is_not_replaced_outside_development.py` |
| `GET /alerting/rules` | `test_the_startup_gate_serves_both_forms_of_a_namespace.py` |
| `GET /alerting/rules/{rule_id}/incidents` | `test_an_incident_is_not_an_empty_store.py` |
| `GET /api/admin/settings/performance` | `test_all_strategies_extended.py`, `test_enhanced_backtest_engine.py` |
| `GET /api/advanced/ab-tests/{test_id}` | `test_ml_ab_testing.py` |

Closing one is not a new test suite: it is a declaration in the file that already tests the
handler, asserting `(method, prefix + declared) in _routes_for(router)`. Five routes moved
ABSENT → COVERED that way in one sitting, in
`tests/integration/test_declared_route_paths_for_money_and_halt.py`.

## Gaps no artifact will show you

- **No mutation testing and no coverage threshold.** A suite can be fully statement-covered
  and still assert nothing; `WEAK_TEST_REGISTER.md` is the closer proxy today.
- **No real PostgreSQL or Redis in the gates.** `pgserver`, `fakeredis` and redislite carry most
  of the suite, so anything depending on server-side constraints, isolation levels or replica
  behaviour is untested by construction.
- **No live broker.** Fills, rejects, partial fills and reconciliation run against doubles; the
  venue evidence this branch accepts comes from a committed public dataset (owner ruling).
- **No browser.** The frontend has a Vitest suite but no rendering integration with these APIs,
  so the empty-state and stale-data bugs found backend-side have no UI counterpart.
- **Marketplace subscriptions record nothing.** `monetization/marketplace.py` keeps purchases in
  an in-process dict keyed by purchase id, and its SQL table is reachable only through
  `check_access(user_id, strategy_id)`, which cannot be enumerated; nothing writes the
  `marketplace:purchases:{user_id}` key the page reads. The routes now refuse honestly instead
  of inventing an empty state — the feature itself is still unwired. Tracked as
  `MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED`.
- **The superadmin risk override is not enforced.** `superadmin:nuclear:risk_override` is read
  only by the status page; the control now says `enforced_live: false` instead of pretending.
  Tracked as `SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED`.
- **The stored TOTP secret is plaintext.** `_set_secret` encrypts for the in-memory copy and
  writes the plaintext to the store that `_get_secret` prefers. Owner-held as
  `TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE`, because the migration is the risk, not the edit.
- **Pre-existing red clusters, quoted rather than fixed.** `test_docs_registry` (15 unregistered
  documents), `gate_d_model_accuracy` (no trade evidence for the promoted model),
  `test_ai_supply_chain.py::test_recorded_scan_of_the_committed_model_artifacts`,
  `test_recommendation.py::test_catalogue_is_the_platform_page_catalogue`,
  `test_shadow_execution.py::test_the_real_write_actions_are_still_unimplemented`,
  `test_robust_predictor_branches.py` (17), `test_model_loaders_reach_the_integrity_gate`,
  `test_audit_caller_inventory.py` (one unclassified gateway call), `test_ibkr_broker.py`,
  `test_operator_interventions_are_authorized.py`, `test_prop_firm_http_timeout.py` and
  `test_ml_advanced_feature_engineer.py` (30 failed, `.rolling` called on an ndarray). None of
  them touches the modules this programme repaired, and none was silenced: a register that only
  lists the green parts is a brochure.

