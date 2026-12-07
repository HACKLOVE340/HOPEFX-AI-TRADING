# Retention matrix (DRAFT, not legal advice)

"Today" is what the code does, found by reading it; "planning default" is a number the owner set or that is already
decided elsewhere; "counsel" is what needs a legal answer. No figure here is final until counsel and the privacy
impact assessment confirm it. Account erasure per record class is decision T0-04, which is not answered yet.

| Record class | Where | Today | Planning default | Counsel |
|---|---|---|---|---|
| Account identity (email, username, password hash) | `users` | kept until `DELETE /api/auth/account` deletes the row (`api/settings_extended.py:489-512`) | none set | how long after closure, and what must be kept |
| Login attempts (email, IP) | `login_attempts` | no purge job found (UNVERIFIED) | none set | retention limit for security logs |
| Sessions | `user_sessions` | no purge job found (UNVERIFIED) | none set | |
| KYC records | `kyc_records`, `users.kyc_*` | no purge job found (UNVERIFIED) | none set | statutory KYC retention period per market |
| AML alerts | `aml_alerts` | no purge job found (UNVERIFIED) | none set | AML record retention period per market |
| Wallet ledger | `wallet_transactions` | kept (ledger) | none set | financial-record retention period |
| Orders, trades, positions, fills | `orders`, `trades`, `positions`, fill CSVs | kept | none set | trading-record retention (if any applies to a software vendor) |
| Audit log | `audit_log` (hash chain) | append-only; deleting rows breaks the chain | none set | how long, and how to honour erasure without breaking tamper evidence |
| Chat and AI memory | `ai_operator_memory*`, `ai_department_memory`, `memory_category_entries` | kept until removed through governed memory routes | none set | lawful basis and retention for free-text memory |
| Gateway audit | `ai/gateway/audit.py` | keeps a SHA-256 of the prompt, never the prompt (per `ai/gateway/retention.py` docstring) | none set | |
| Terminal session recordings (not built) | ADR 0060 | not built | 1 year (DIR 14, ADR 0060) | confirm |
| Camera evidence clips (not built) | design only | no frames stored | **7 days**, owner-only, audited, consent until revoked (directive 32) | confirm the period and lawful basis; DPIA first |
| Stripe webhook event ids | `stripe_webhook_events` | kept, not purged (2026-11-27) | none set | none expected (ids only) |
| Backups | `docs/runbooks/database-restore.md` | RPO 24 h, RTO 4 h decided (MO:A1); backup retention period UNVERIFIED | none set | erasure in backups |
