# Route truthfulness sweep

Every route handler under `api/` is read by `scripts/audit_route_truthfulness.py` for five
ways a response can be disconnected from what happened. Run it with
`.venv/bin/python scripts/audit_route_truthfulness.py`; the ratchet that keeps the count at
zero is `tests/integration/test_route_truthfulness_ratchet.py`.

- unexplained findings: **0**
- handlers exempted by name, each with a recorded reason: **35**

A finding is an open defect. An exemption is a decision somebody made and wrote down. The
list is not a way of hiding failures: the ratchet test fails if an exemption stops describing a
handler that exists and still trips a classifier, so the list has to shrink as the code
improves.

## Exemptions on record

| handler |
|---|
| `api.advanced_trading::get_cot_gold` |
| `api.billing::get_balance` |
| `api.billing::get_transactions` |
| `api.billing::seed_wallet` |
| `api.brain::generate_strategy` |
| `api.chat::ai_chat` |
| `api.chat::ai_chat_stream` |
| `api.journal::get_stats` |
| `api.ml::get_feature_importances` |
| `api.ml::predict` |
| `api.ml_anomaly::fit_anomaly_detector` |
| `api.ml_anomaly::retrain_anomaly_detector` |
| `api.monetization::get_affiliate` |
| `api.monetization::list_strategy` |
| `api.monetization::purchase_strategy` |
| `api.performance::account_performance` |
| `api.performance::export_performance` |
| `api.portfolio::factor_risk_report` |
| `api.portfolio::tick_feed_execution_status` |
| `api.prop_firm::prop_firm_status` |
| `api.social_feed::_copy_performance` |
| `api.superadmin.diagnostics::get_diagnostics_summary` |
| `api.superadmin.ml_ai::get_ml_metrics` |
| `api.superadmin.ml_ai::get_model_explainability` |
| `api.superadmin.nuclear_controls::get_nuclear_status` |
| `api.superadmin.overview::get_overview` |
| `api.superadmin.platform::get_engine_status` |
| `api.superadmin.system_health::run_job_now` |
| `api.tca::get_stats` |
| `api.trading::get_account` |
| `api.trading::get_performance_summary` |
| `api.trading::get_risk_alias` |
| `api.trading::get_risk_metrics` |
| `api.trading::get_trading_signals` |
| `api.ws_public::public_signals` |

The reason for each lives in `ALREADY_HONEST` beside the entry, in the script, so the
justification and the exemption cannot drift apart.

