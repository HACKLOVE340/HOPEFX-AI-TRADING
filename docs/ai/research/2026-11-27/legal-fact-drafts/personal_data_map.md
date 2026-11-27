# Personal-data map (DRAFT, not legal advice)

Market-agnostic draft for the record of processing and the DPIA (T0-03, directive 29). Built from the ORM models
(`database/user_models.py`, `database/models.py`) and the routes named below. "Who can read" names the code path;
whether deployed operators follow it is UNVERIFIED. "Retention today" describes what the code does, not a policy.

## Tables holding personal data

| Table (model) | Personal data held | Source | Who can read (code) | Retention today |
|---|---|---|---|---|
| `users` (`database/user_models.py::User`) | email, username, password hash, role, status, email-verify and reset tokens, TOTP flag, KYC status and dates, KYC rejection reason, KYC document type, plan, trial end date, country, last login time and IP | registration, login, KYC, billing | the user (own record); admin/superadmin user routes | until account deletion; `DELETE /api/auth/account` calls `session.delete(user)` (`api/settings_extended.py:489-512`); which dependent rows are removed with it is not listed (decision list T0-04) |
| `user_sessions` (`UserSession`) | session tokens, client metadata | login | auth layer | UNVERIFIED (no purge job found by this draft) |
| `login_attempts` (`LoginAttempt`) | email, IP address, success, failure reason, time | login | brute-force protection | UNVERIFIED (no purge job found by this draft) |
| `kyc_records` (`database/models.py:1525`) | user id, KYC status, document type, verification method, dates, rejection reason | KYC flow (`api/kyc.py`, `compliance/kyc_provider.py`) | KYC routes; admins | UNVERIFIED |
| `aml_alerts` (`database/models.py:2382`) | user id, username, amount, currency, description, reviewer notes | AML gate (`compliance/aml.py`) | admins | UNVERIFIED |
| `wallet_transactions` (`WalletTransaction`, `database/models.py:851`) | user id, amounts, payment references (e.g. Stripe ids) | deposits, withdrawals (ADR 0021) | the user; admins | kept as a ledger (no deletion path found) |
| `audit_log` (`AuditLogEntry`, `database/models.py:888`) | actor (user id), action, JSON payload, hash chain | every audited action | admins | append-only hash chain (deletion would break the chain) |
| `trade_journal`, `trades`, `orders`, `positions` | user id, trading activity, journal notes and tags | trading and journal | the user; admins | UNVERIFIED |
| `support_tickets`, `support_messages` | user id, free-text messages | support | the user; support staff | UNVERIFIED |
| `ai_operator_memory`, `ai_operator_memory_proposals`, `ai_department_memory`, `memory_category_entries` | operator id, free-text memory entries (`entry_json`) | AI assistant memory | the operator (memory routes scope to the caller) | UNVERIFIED |
| `learning_experience_events` | tenant-scoped component events | AI learning loop | internal | append-only |
| `user_profiles`, `follows` | display name, profile fields, social graph | social features | public profile routes (`api/profiles.py`) | UNVERIFIED |
| `api_keys` | user id, hashed key | API key management | the user | UNVERIFIED |
| `gdpr_requests` | user id, request type, status | GDPR request handling | admins | UNVERIFIED |
| `crypto_payments`, `chargebacks`, `billing_history`, `tax_reports` | user id, payment amounts, provider references | billing | the user; admins | UNVERIFIED |
| `affiliates`, `affiliate_referrals`, `affiliate_payouts` | user ids, referral attribution, payouts | affiliate programme | the affiliate; admins | UNVERIFIED |
| `email_suppressions` | email address | email delivery | email service | UNVERIFIED |
| `stripe_webhook_events` | Stripe event ids only (no card data) | Stripe webhooks | internal | not purged (added 2026-11-27, T0-07) |

## Data that leaves the host (cross-border flows)

| Flow | What leaves | Code | Default |
|---|---|---|---|
| Hosted AI vendors | user chat text and context sent to a hosted model | `ai/gateway/providers.py` (anthropic, openai keys), `ai/gateway/vendors.py` (8 OpenAI-compatible vendors: moonshot, qwen, deepseek, mistral, groq, xai, openrouter, together) | blocked until a superadmin saves the egress policy (ADR 0064, MO:A22); zero-retention routing is opt-in (`AI_ZERO_RETENTION`, `ai/gateway/retention.py`). Vendor retention terms are contracts the code cannot check |
| KYC providers | identity documents and personal data | `compliance/kyc_provider.py` (Sumsub, Onfido; the mock is refused in production) | needs provider keys; no sandbox run recorded (GAP:U-03) |
| Sanctions screening | full name, date of birth, country | `compliance/kyc_provider.py::RefinitivScreener` (World-Check One API) | skipped without `REFINITIV_API_KEY` (returns `screened=False`) |
| Payments | payment details handled by the provider; ids returned | Stripe (`monetization/stripe_integration.py`, `api/billing.py`), Flutterwave (`api/billing.py`) | provider-hosted checkout |
| Error and trace telemetry | request metadata | `monitoring/sentry_config.py` | UNVERIFIED whether a DSN is configured in deployment |

Where each processor is located, and the transfer mechanism for each, is UNVERIFIED here: the repository holds no
processor contracts.

## Camera and biometric-adjacent data

* The consent store defaults to process memory: `ai/privacy/consent.py` sets `_STORE = _MemoryStore()` and offers
  `set_store()`; grants and revocations are lost on restart unless a deployment installs a durable store.
* No camera frames are stored by the code found in this draft. Owner decision T0-06 (directive 32) allows 7-day
  evidence clips as a planning default, and gates any storage build on the DPIA and counsel.
