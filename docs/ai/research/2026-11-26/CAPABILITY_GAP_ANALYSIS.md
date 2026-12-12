# HOPEFX capability gap analysis: what the platform is missing (2026-11-26)

Status: a dated research record (tier T3, draft). Research and documentation only: no code was changed, no
register was regenerated, nothing was activated. Live trading stays disabled; this document does not authorise it
and does not recommend weakening any risk gate, kill switch, staleness or drift check, the egress rules or the
isolated-security-tools rule (OWNER_DIRECTIVES directive 17).

Measured on worktree HEAD `752ecf1fc` (the tip of `origin/claude/brave-hamilton-f9ih9s` at the time of the fetch), on
2026-11-26, on Python 3.13 without the optional runtime packages (no `aiohttp`, `fastapi`, `alembic`, `torch`,
`transformers`). Several repo scripts therefore print "UNMEASURED/cannot import" for the probes that need them; those
are listed in the UNVERIFIED section, not counted as passes.

Reading rules used throughout:

* Every repo claim cites a path or a command in section (e). A line number is a line in the file at HEAD.
* Every outside claim cites a source `[S#]` read on 2026-11-26 (section e lists URL and what was read) or says
  UNVERIFIED. Fetched pages were treated as data. Several pages were read through a scraping cache whose own
  `cachedAt` stamps were 2026-11-25 to 2026-11-26.
* Sizes (S/M/L/XL) are a guess, labelled as such. "Owner decision" means the choice is not an engineering one.
* Where a document and a script disagree, the script wins and the disagreement is recorded in section (d.3).
* Items already tracked as OPEN/PARTIAL/OWNER in `docs/audit/CORRECTION_REGISTER.md` are referenced by id and not
  re-described.

---

## (a) One-page summary

### What the platform is today (measured, not claimed)

HOPEFX is a very large, heavily self-instrumented FastAPI + React platform whose measured state is "much code
located, little proven running".

| Measure | Value | Source (command in section e) |
|---|---|---|
| HTTP routes the real app mounts | 2,776: 2,433 token, 300 anonymous, 19 closed, 13 webhook, 11 self; 612 require 2FA, only 8 require KYC (order, withdraw, hedge routes) | `docs/ROUTE_AUTH_MATRIX.json` read with Python |
| Backend API modules | 105 entries in `api/` | `ls api` |
| Sidebar destinations | 63 `{ path:` entries in `navConfig.ts` (CLAUDE.md says 61; the 2-entry difference was not traced) | `grep -c` |
| Routed pages that reach live data | 84 of 88 (79 fetch themselves, 5 via a child or the store); 4 static: DocsPage, PrivacyPolicy, TermsAndRiskDisclosure, WorkspacePrototype | `frontend_data_reachability.py` |
| Spec capabilities (capability registry) | 233 rows, 233 "live", 0 staged, 223/233 evidence paths resolve, 10 unmeasured here | `backlog_report.py` section 1 |
| Live capabilities with no production caller | 3 flagged (screen, not verdict) | `backlog_report.py` section 2 |
| AI domains (60-domain register) | 57 PARTIALLY_IMPLEMENTED, 3 EXPERIMENTAL, 0 verified | `ai_domain_capabilities.py --check` |
| Original 320 capabilities (crosswalk) | 320 PARTIALLY_IMPLEMENTED, 0 verified, 746 evidence paths resolve | `ai_capability_crosswalk.py --check` |
| Spatial capabilities | 16: 1 built, 9 partial, 6 planned | `spatial_capabilities.py` |
| AOS invariant conformance | 26 invariants: 4 covered, 14 partial, 8 absent | `aos_conformance.py` |
| Group 4 constitutional invariants | 21 recorded, 11 not yet AVAILABLE | `backlog_report.py` section 6 |
| Correction register | 200 findings: 16 OPEN, 2 PARTIAL, 3 OWNER, 2 UNVERIFIED, 177 FIXED (re-measured 2026-11-27 with `PATH=/tmp/ci-venv/bin:$PATH`; was 198 / 15 OPEN when written) | `correction_register.py` |
| Registered documents | 966 before this document was registered (967 after), 0 without an owner, 1 stale reference | `backlog_report.py` section 3 |
| Live capabilities with no production caller (the 3 flagged) | `vision.no_retention` (vision_interpret), `vision.pointing` (pointingPoint), `arch.discovery_is_not_capability` (AppSurface); a symbol-matching screen that misses aliases | `backlog_report.py` section 2 |
| The 8 AOS invariants that are ABSENT | AOS-GOV-141 representation never grants authority; AOS-COG-075 canonical intent identity; AOS-CAP-070 capability metadata compilation; AOS-SEC-124 capability compiler integrity; AOS-EVID-044 hook success is not evidence acceptance; AOS-EVID-047 multi-clock alert semantics; AOS-EVID-016 propagation is not causation; AOS-STATE-030 timestamp semantics per consumer | `docs/ai/specs/AOS_INVARIANT_REGISTER.toml` |
| `docs/ai/MASTER_OUTSTANDING.md` | 10,038 lines; section A holds owner decisions A0-A26 (heading list read: 7 struck through as DECIDED: A2, A3, A16, A17, A22, A23, A24; A1, A6, A21 carry recorded decisions; the rest open or partly open); not read end to end | `grep -n` of the headings |
| `docs/ai/PROGRAMME_PLAN.md` | A 2026-09-09 snapshot (21,732 backend tests passing, 14 of 14 CI gates, 3 dependency advisories with no fix); superseded by today's scripts where they overlap; the advisories are carried as S-05 | section 1-2 of the file |
| `ARCHITECTURE.md` | Canonical module map and Component Status table; the table is optimistic against the register (see d.3); PPO live-forex agent "weights not trained", TimeGAN "never run", C++ shim "not compiled", live broker credentials "not configured" | sections "Component Status", "ML Model Facts" |
| `docs/API_ENDPOINTS.md` | Generated from routers (1,364 lines); the Auth column is a static read, not a probe; the route matrix above is the stricter source | file header |
| Gate injection evidence | 45 gates, 45 proven able to fail | `gate_evidence.py --check` |
| Lint / format debt | 383 ruff errors, 245 files unformatted (open: LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE) | `ruff check .`, `ruff format --check .` |
| Hosted CI | has never executed a step (CI-GATES-NEVER-RAN, F95, both OWNER) | correction register |
| Presence-world prototype | 81 remaining rows, 32 need an owner decision, everything in the prototype is mock | `docs/ai/prototypes/presence-world/REMAINING.md` |

"233 live" and "0 verified" are not contradictory: the capability registry counts capabilities whose code and
evidence path were located; the two AI registers refuse `VERIFIED_EXISTING` without `runtime_evidence`, and none has it.

### Counts of this analysis

62 gaps in 10 domains (user 5, trading 7, AI 11, data 6, risk and compliance 6, business 4, operations 8, security 5,
developer 4, presence and devices 6). Tier split: foundation 19, differentiator 26, later 17 (section c).
Owner decision needed: 39 of 62. Safety or legal sensitivity: 33 of 62. The counts are computed from the table in
section (b) by the command recorded in section (e).

### The 15 most important gaps

1. R-01 No jurisdiction and licensing map; the Terms page is generic. Everything legal depends on it.
2. D-01 No licensed intraday XAUUSD source. The instrument the platform exists for has no 1h data without a live feed.
3. O-01 Hosted CI has never run; every "gate passes" statement is local evidence only (tracked: CI-GATES-NEVER-RAN, F95).
4. U-02 No self-service data export, and "delete account" removes only the user row.
5. U-01 No passkeys (WebAuthn); TOTP only, on a platform that moves money.
6. U-03 KYC is wired but not demonstrably operational (provider credentials, F198 direct-navigation 404 open).
7. B-01 Subscription and entitlement state is in process memory (comment in `monetization/subscription.py:305`).
8. D-05 No recorded backup-restore drill, for a platform with a money ledger.
9. A-01 Zero AI capabilities have runtime evidence; 60 domains and 320 capabilities are all "partial".
10. A-02 Jailbreak, moderation and red-team modules exist but are not on the chat path.
11. A-08 No written classification of each AI feature against the EU AI Act.
12. R-04 No DPIA or record of processing activities.
13. R-02 AML screening code exists; no programme evidence (risk assessment, escalation, list freshness).
14. T-03 Copy-trading page carries no "capital at risk / not investment advice" wording.
15. S-05 Three dependency advisories with no fix version (ecdsa on the deposit-address path, chromadb, nltk), last assessed 2026-09-09.

### Gaps that are risks rather than missing features

R-01, R-04, R-06 (legal posture), U-02 (erasure semantics versus financial record retention), B-01 (entitlement loss on
restart), D-05 (no restore proof), O-01 (no hosted CI), S-05 (unfixed advisories), A-02 (unguarded chat path),
T-02 and T-03 (performance claims and copy-trading disclosures), D-01 (no data for the core instrument).
Everything else is product breadth. Roughly one in five gaps is a risk, which is why section (c) puts risks into the
foundation tier ahead of any new feature.

---

## (b) Gap table

Columns: id (the letter prefix is the domain: U user, T trading, A AI, D data, R risk and compliance, B business, O operations, S security, E developer, P presence and devices; each domain has its own table); missing capability; what the repo has now (path); evidence of absence (command or file);
what comparable platforms or standards offer (source, date read 2026-11-26, or UNVERIFIED); why it matters here;
size (guess); dependencies; safety or legal sensitivity; owner decision; suggested first step; tier
(F foundation, D differentiator, L later).

Each domain is its own table so the cells stay readable. "Evidence of absence" commands are exact; a command that found
something is reported as present, and the row says what is still missing. Source numbers `[S1]`..`[S22]` are in
section (e).

### Domain 1: user lifecycle

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| U-01 | Passkey (WebAuthn) sign-in and a phishing-resistant authenticator option | TOTP in `api/two_factor.py` (backup codes present, `TwoFactorSetup.tsx`); sessions list and logout-all in `auth/router.py:1046,1054` | `grep -rIli "webauthn\|passkey\|fido2" --include=*.py --include=*.ts --include=*.tsx .` returned no file outside docs | W3C WebAuthn Level 3 is a Recommendation, date shown 25 Aug 2026, "phishing-resistant sign in" [S2]. NIST SP 800-63B: at AAL2 an application "must offer a phishing-resistant authentication option"; syncable authenticators "SHALL NOT be used at AAL3" [S3] | Account takeover on a money-moving platform is the most direct loss path; TOTP can be phished | L (guess) | `auth/service.py`, recovery flow, frontend settings | yes: authentication surface, cannot weaken existing 2FA | yes: target assurance level, whether passkeys may replace or only add | ADR choosing the AAL target and a vetted library; failing-first test that a password-only login still cannot reach order routes | F |
| U-02 | Self-service data export and a defined erasure behaviour | Superadmin-only export and erase: `api/superadmin/gdpr.py:151,202`; consent log `:233`; `DELETE /api/auth/account` in `api/settings_extended.py:489`; per-feature journal export `api/journal.py:647` | `grep -rn -E "/me/(export\|delete\|erase)\|account/(delete\|export)\|data-export" api/*.py` finds only the sub-account delete and the account delete above. The delete handler runs `session.delete(user)` (`settings_extended.py:489-512`) while its docstring says "all associated data". `database/models.py` declares 22 `user_id`/`owner_id` columns but only 9 foreign keys to `users.id` (8 `ondelete="CASCADE"`, 1 `SET NULL`; `grep -n 'ForeignKey("users'`), so rows in tables without a foreign key are left behind; which tables is not listed here | GDPR Regulation (EU) 2016/679: Art. 17 gives a right to erasure "without undue delay" where a listed ground applies, and Art. 17(3) lists exceptions (public-health exception seen in the text); Art. 15 access and Art. 20 portability headings exist; the exact text of 15 and 20 was not captured cleanly [S4]. Which exceptions cover financial and AML records is a lawyer question | A user cannot obtain their own data without an admin; deleting a user row can orphan or destroy records a regulator expects to be kept | M (guess) | R-03 retention schedule, R-01 jurisdictions | yes: privacy law versus record keeping | yes: retain, anonymise or delete per record class | Lawyer-confirmed matrix: record class (ledger, KYC, orders, journal, chat memory) to keep, anonymise or delete; list the 13 user-keyed columns without a foreign key; then a test that deletion leaves no readable PII in rows not required by law | F |
| U-03 | KYC that is demonstrably operational end to end | `compliance/kyc_provider.py` (Sumsub, Onfido; mock refused in production, lines 703-719), `api/kyc.py`, KYC gate on 8 routes only (orders, hedge, withdraw) | Correction register F198 (OPEN P1): `/kyc` returns raw JSON 404 on direct navigation. No record of a sandbox applicant run: `ls docs/audit/evidence \| grep -i kyc` returned nothing | FATF Recommendations are the international AML/CFT framework, page says last updated June 2026; customer-due-diligence detail was not on the page read [S19]. Provider onboarding specifics: UNVERIFIED | Withdrawals and fiat flows need verified identities; the page exists but proof of use does not | M (guess) | provider account and keys, R-01, R-02 | yes: identity data, regulatory | yes: provider, supported countries | Owner picks provider; one sandbox applicant run recorded as evidence; fix F198 by id | F |
| U-04 | Localisation (translated UI, locale formats, RTL) | `frontend/src/lib/locale.ts` only | `grep -c "i18next\|react-intl" frontend/package.json` gives 0; no translation catalogues found | UNVERIFIED (no outside source read) | Gold is held and traded globally; today the UI is English only (per package list) | L (guess) | content owner, translation process | no | yes: which markets and languages | None until markets are chosen (R-01) | L |
| U-05 | Accessibility conformance evidence against WCAG 2.2 | Lint holds unnamed controls at zero (`frontend/a11y-debt.json`, F172 FIXED), reduced-motion handling, `ui-ux-pro-max` checklist | `grep -rli wcag docs frontend/src` hits only planning and inventory docs; no conformance report or audit result file | WCAG 2.2 is a W3C Recommendation dated 12 Dec 2024 and adds Focus Not Obscured criteria [S10] | Trading UIs are dense; keyboard and focus failures are hidden by mouse-only testing | M (guess) | Playwright run on top routes | no (legal accessibility duties by market: UNVERIFIED) | no | Automated axe run over the ten busiest routes, result committed under `docs/audit/evidence` | D |

### Domain 2: trading product beyond execution

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-01 | User-facing realised P&L statements for tax and annual reporting (fees, cost basis, tax-year cuts) | `api/pnl_dashboard.py`, `api/journal.py` export, platform-side `api/superadmin/financial.py:331` tax reports (platform revenue, not user gains) | `grep -rIli "tax lot\|realized gain\|wash sale" --include=*.py .` found nothing outside tests; `grep -i "monthly statement\|account statement" api payments` found nothing | Broker tax statements (for example Interactive Brokers): UNVERIFIED, page not read | Traders need a defensible record; the platform already holds fills and fees | L (guess) | R-01, accountant | yes: tax rules differ per country | yes: scope (export only versus formatted forms) | Export-only CSV of closed trades with entry and exit commission, no tax formulas | D |
| T-02 | Independently verified track records for marketplace listings, copy leaders and leaderboard | `monetization/marketplace.py` (SQLite), `monetization/marketplace_submission.py`, `social/leaderboards.py`, `api/monetization.py:707-942`; listing field `performance_stats` (`social/marketplace.py:32`) | Correction register F240 OPEN (no prospective forward-paper campaign; 0 bars observed) and EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA (OWNER): the 600-trade bar cannot be reached | eToro pays copied traders through a Popular Investor Program and states "Your capital is at risk" [S12] | A marketplace of AI strategies is a promise about performance; the platform cannot yet prove any | L (guess) | F240, T-04, R-06 | yes: performance claims are financial promotion | yes | Label every listing metric as backtest, paper or live-verified and refuse to display unlabeled figures | D |
| T-03 | Investor protections and risk wording on copy trading | `social/copy_trading_engine.py`, `social/advanced_copy_trading.py`, `api/copy_trading.py` (my copies, pause, resume, stop; plan gate F4-01b) | `grep -rIln -i -E "capital is at risk\|not investment advice\|your capital\|can lose\|risk warning" frontend/src` matched only `TermsAndRiskDisclosure.tsx` and unrelated hub projection files; `TermsAndRiskDisclosure.tsx:97` has a general warning only | eToro CopyTrader: copier may set a stop loss, add or remove funds, pause; page says "Your capital is at risk" and "Copy Trading does not amount to investment advice" [S12] | Copying is the highest-harm retail feature; wording and per-copy limits are expected | S-M (guess) | R-01 wording, lawyer | yes | yes: wording per jurisdiction | Lawyer-approved text rendered on the page with a test; measure whether per-copy stop loss exists (UNVERIFIED) | F |
| T-04 | Recorded strategy promotion: backtest to walk-forward to forward paper to human approval (live remains disabled) | Strategy dry-run gate `backtesting/strategy_dry_run.py`, `core/strategy_dry_run.py`; model promotion desk `ml/loop/promotion.py`; `docs/runbooks/forward-paper-campaign.md`; walk-forward page | The promotion desk handles model challengers; no equivalent record for strategy code (`grep -rIl PromotionDesk --include=*.py .` shows only model code: `ml/loop/promotion.py`, `ml/loop/regression_promotion.py`, `scripts/learning_cycle.py`, `scripts/retrain_model_bundle.py`); F240 OPEN | QuantConnect lists paper trading plus many brokerages for live deployment; pre-deployment checks were not on the page read [S13] | Without an evidence trail a strategy can reach users on a single backtest | L (guess) | F240, T-02 | yes: ends at live trading, which stays off | yes | Design note only, reusing the `ml/loop` pattern | D |
| T-05 | Gold-specific event research: reaction of XAUUSD to CPI, NFP, FOMC, real yields, dollar index | `api/calendar.py` (Finnhub primary, keyless fallback), FOMC and post-event overrides held in memory (`api/calendar.py:262,292`), macro feeds `data_layer/feeds/macro/{fred,wgc,imf_gold}.py`, `api/macro.py` | `grep -n -i "event.\?study\|reaction" api/calendar.py` finds only the override store, no statistics endpoint | TradingView advertises macroeconomics, yield curves, screeners and alerts [S11] | This is where an AI gold platform can differ from a general charting site | M (guess) | D-01 for intraday windows | no | no | One notebook-style script producing per-event average move on daily bars; publish only with labelled sample size | D |
| T-06 | Link from each journal entry to the AI decision record that produced the trade | `api/journal.py` (788 lines), `ai/ledger/decisions.py`, `ai/learning/decision_capture.py` | `grep -n -i decision_id api/journal.py` returned nothing | UNVERIFIED | Post-trade review of "why did the AI say this" needs the join | S-M (guess) | decision capture in production | no | no | Add the key to the journal model behind a migration test | D |
| T-07 | Education and research content as an owned, maintained product | `api/tutorials.py` (518 lines), `/academy`; F201 FIXED (no page advertises unavailable courses) | n/a: this is a content-production decision, not a missing file | UNVERIFIED | A learning surface without owners decays into advertised-but-empty pages (F201 was this) | XL (guess) | content owner | yes: investment-education claims | yes | None until an owner and a review rule exist | L |

### Domain 3: AI platform

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-01 | Runtime evidence for any AI capability | Registers `docs/ai/specs/AI_60_DOMAINS.toml`, `AI_320_CAPABILITY_CROSSWALK.toml`; `scripts/local_ci.py` evidence chain | 60 domains: 0 verified; 320 capabilities: 0 verified (both scripts print it); `VERIFIED_EXISTING` is refused without `runtime_evidence` | NIST AI RMF organises work as Govern, Map, Measure, Manage; AI RMF 1.0 released 26 Jan 2023; GenAI Profile NIST-AI-600-1 released 26 Jul 2024 [S6] | The platform advertises breadth; none is proven running | M (guess) | local CI interpreters, O-01 | no | no | Pick three (retrieval chat, ToolBus gating, decision capture), record `local-ci` runtime evidence, flip those rows only | F |
| A-02 | Input-side jailbreak and moderation checks on the live chat path | `ai/redteam/{jailbreak,moderation,adversarial}.py`; `ai/guardrails/untrusted.py` wired into tool results | `grep -n -E "redteam\|jailbreak" api/chat.py ai/assistant/*.py` returned nothing; CLAUDE.md (branch copy) says "not wired into the chat path". Fencing of retrieved and tool text IS wired (`ai/assistant/knowledge.py:37,546` use `ai.guardrails.untrusted.guard`); `ai/guardrails/output.py` was not traced | OWASP LLM Top 10 (2025): LLM01 prompt injection, LLM05 improper output handling, LLM06 excessive agency, LLM10 unbounded consumption [S7] | Chat can look things up as the signed-in user; an injected instruction is the realistic attack | M (guess) | none | no (adds a guard, weakens nothing) | no | Failing-first test: a known injection string reaches the model unflagged today; wire detection and make the test pass | F |
| A-03 | Prompt and system-prompt versioning with an evaluation gate | `ai/assistant/knowledge.py`, `platform_facts.md`; evals in `ai/evals/` | `grep -rIli "prompt_version\|prompt registry\|PromptRegistry\|prompt_hash" --include=*.py ai` matches only `ai/redteam/capabilities.py` | MLflow site lists "prompt management", "agent evaluation" and "LLM tracing"; registry has versioning, aliasing, lineage [S17] | A prompt edit is a behaviour change with no record or regression run | M (guess) | A-11 eval set | no | no | Hash and store the prompt text with each chat answer record | D |
| A-04 | AI-specific incident procedure (wrong answer, leaked context, runaway tool use) | 13 runbooks in `docs/runbooks/`, none AI-specific; backlog Group 2 item 11 (incident declaration, timeline, postmortem) open | `ls docs/runbooks` | NIST AI RMF Manage function and GenAI Profile [S6]; OWASP LLM02 sensitive information disclosure [S7] | AI incidents differ from outages: the harm is content and actions | S (guess) | O-04 | no | no | One runbook with kill steps that use existing switches (`CHAT_TOOLS_ENABLED=false`) | F |
| A-05 | Model inventory with materiality tier, validation owner and independent review | `ml/model_registry.py`, `ml/oos_skill.py`, `ml/component_skill_ledger.json`, `ml/experiment_tracker.py`; open NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET, MODEL-166-DAYS-OLD | `grep -rIli "SR 11-7\|model risk management" --include=*.py --include=*.md .` found nothing | Federal Reserve SR 26-2 revised guidance supersedes SR 11-7 (issued 4 Apr 2011); principles on inventory, validation, governance; it says it "does not set forth enforceable standards"; scope is banking organisations, applicability to this platform UNVERIFIED [S1] | The platform makes quantitative claims; a model with no skill was correctly refused registration (CLAUDE.md WP-1) | M (guess) | A-01 | no | yes: adopt a framework or not | One table: model, purpose, materiality, last validation, validator, status | D |
| A-06 | A single versioned feature definition registry (train and serve parity) | `ml/feature_set.py`, `ml/features/`, `ml/macro_features.py`; drift guard ADR 0019 | Open: NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET (served model fitted on 193 features, no artifact declares `feature_set_version=2`). `grep -rIl FeatureStore` finds only `config/settings.py` | Feast: central feature definitions, offline and online stores, point-in-time correct joins [S16] | CLAUDE.md records that most of today's drift z is zero-filled features: skew, not drift | L (guess) | open register id above | no | no | Do not build a store; write feature definitions as data with a version and a serve-time completeness check | D |
| A-07 | One durable review inbox for AI proposals (approvals, improvements, skills, memory) with approver not equal to proposer | `ai/tools/bus.py` approvals; `ai/authority/ladder.py:89` issue_approval called from `api/nucleus.py:647`; `ai/improvement` (in memory, no caller); `ai/skills_learning` (in memory); `docs/runbooks/approval-storage.md` covers scan approvals only | `grep -rIn issue_approval --include=*.py .` shows the ladder and one route only; REMAINING.md C-4 claims no production caller for the ToolBus form (UNVERIFIED on tip, see d.3) | NIST AI RMF Govern function [S6] | Many modules say "a human approves"; no single place where one does | L (guess) | A-01 | yes: approvals gate actions | yes: who approves, how 2FA binds | Inventory every approval type and its store; no new UI yet | D |
| A-08 | Written classification of each AI feature against the EU AI Act | `ai/assistant/retrieval.py` labels retrieval answers "Answered by local retrieval, not a language model" (per CLAUDE.md) | `grep -rIl -i -E "AI Act\|2024/1689" --include=*.md --include=*.toml .` matched only unrelated words ("Actions") outside this document | EU AI Act page: four risk levels; entered into force 1 Aug 2024; prohibitions from 2 Feb 2025; general-purpose model rules 2 Aug 2025; Annex III high-risk rules extended to 2 Dec 2027 after the "AI Omnibus"; users must be told they are interacting with a machine and generated content must be identifiable [S5] | Signals, chat, KYC-assist and perception each may fall in a different tier; unknown today | S doc, then legal (guess) | R-01 | yes | yes | Table of features by tier with the lawyer's answer; no code | F |
| A-09 | Vision and multimodal capability that runs in production | `ai/vision/` (LocalStatsProvider, no model), `ai/perception/providers.py` (optional packages and pinned weights); `api/ai_presence_signals.py` reports vision availability | `ai.perception.contract.process_registry()` has no provider by default (CLAUDE.md); measured 2026-11-09: toxicity hate F1 0.41, hand and face accuracy UNMEASURED (`docs/audit/evidence/perception-providers-2026-11-09.json`, not re-run here) | UNVERIFIED | Charts and camera features depend on it; today it is a contract | XL (guess) | P-01 consent design | yes: faces, consent | yes | None before P-01 | L |
| A-10 | Ability to train or fine-tune anything on this host | `ml/finetune/`, `ml/governed_training/` (contracts, refuse without packages), CPU trainers `ml/trainers/` | `python -c "import torch"` and `import transformers` both fail here; CLAUDE.md says the same for peft | UNVERIFIED | No model beat the base rate on CPU (CLAUDE.md WP-1); GPU or hosted training is an owner choice | XL (guess) | `docs/ai/research/2026-11-25/HARDWARE_PORTABLE_COMPUTE.md` | no | yes: hardware and spend | None; see the research note | L |
| A-11 | Labelled evaluation set built from real use for retrieval, memory and chat | `ai/assistant/retrieval.py`, `ai/assistant/rerank.py` (off: no feedback exists), `ai/evals/memory_eval.py` | CLAUDE.md: "No real feedback exists yet, so it is off in practice" | MLflow lists evaluation and tracing as first-class [S17] | Without labels the rerank is dead code and prompt changes are unmeasured | M (guess) | A-03, consent for storing prompts | yes: user text | yes | Define the feedback event and its privacy treatment before collecting | D |

### Domain 4: data platform

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D-01 | A licensed intraday XAUUSD source | Daily and weekly bundled history; yfinance ticker deliberately empty (Yahoo delisted it, per CLAUDE.md); `data/real_time_price_engine.py` | CLAUDE.md section "Why do the terminals show flat candles, and nothing at 1h?": the endpoint returns 503 for XAUUSD intraday without a live feed | Alpaca paper accounts "only entitled to receive and make use of IEX market data" [S14] (shows how data entitlement limits a sandbox; not a gold source) | The instrument the platform is built around has no intraday data; five of six chart symbols do | M (guess) | vendor choice, licence | yes: data licence and redistribution | yes: vendor and cost | Owner shortlists vendors; evaluate licence terms for redistribution before technical work | F |
| D-02 | Machine-readable data contracts per feed (schema, freshness, quality, owner) | `data_layer/` orchestrator, `scripts/clamp_ohlc.py`, one prose contract `docs/ai/MULTI_TIMEFRAME_DATA_CONTRACT.md` | `grep -rIl -i "data.\?contract" data_layer ml scripts docs` finds that one doc and two unrelated | A data contract defines ownership, structure, semantics, quality and terms of use; Open Data Contract Standard led by Bitol, a Linux Foundation project [S22] | Training on bad bars already happened once (register: DATASET-FAILS-ITS-OWN-AUDIT, UNVERIFIED here) | M (guess) | none | no | no | Write the contract for one feed (XAUUSD daily) and enforce it in the existing gate | D |
| D-03 | Lineage emitted in a standard format | `ml/experiment_lineage.py`, hash-chained JSONL under `data/lineage/`, `.github/workflows/ml-lineage.yml` | `grep -rIli openlineage --include=*.py --include=*.txt --include=*.yml .` returned nothing | OpenLineage: dataset, job and run entities, LF AI and Data graduate project [S18] | Own format already works inside the repo; standard form only helps when an external catalogue exists | M (guess) | external catalogue | no | no | None until a catalogue exists | L |
| D-04 | A warehouse or lake that anything reads | `ai/data_platform/{bigdata,warehouse,lake}.py` (stdlib, single host) | CLAUDE.md: "nothing reads platform data" | Feast offline versus online split [S16] (pattern only) | Analytics queries over decisions and fills currently go through the app database | L (guess) | A-06 | no | no | None | L |
| D-05 | A restore time measured against the decided 4-hour RTO on a production-sized database | `database/restore.py` (verifies before restoring), round trip proven in tests (SQLite in the fast suite, a real `pg_dump` into PostgreSQL 16.13 in the integration suite), `docs/runbooks/database-restore.md`, `rollback-state-recovery.md`; DECIDED 2026-10-24: RPO 24 hours, RTO 4 hours (MASTER_OUTSTANDING A1, line ~1640) | A1 itself says: "Whether a verified snapshot restore finishes inside 4 hours has not been measured on a production-sized database"; no scheduled drill in code or workflows (`grep -rIli "restore.\?drill\|dr.\?drill\|game.\?day" --include=*.py --include=*.yml --include=*.yaml --include=*.toml .` found nothing) | Google SRE: SLOs and error budgets define how much failure is acceptable [S9] | A ledger whose restore time is unmeasured is an unmeasured risk; the decision exists, the measurement does not | S (guess) | a production-sized backup | yes: data loss | no (RPO and RTO already decided) | One timed restore of a production-shaped backup into a scratch database, result recorded | F |
| D-06 | Inventory and gaps of gold-specific alternative data | WGC, IMF gold, FRED feeds `data_layer/feeds/macro/`, COT in `api/analysis.py`, `api/macro.py` | Breadth versus ETF holdings, central-bank buying, positioning: not checked here (UNVERIFIED which exist beyond the three feeds) | UNVERIFIED | A gold platform lives or dies on the macro set | S (guess) | D-01 | no | no | One table: dataset, source, licence, freshness SLA, used by | D |

### Domain 5: risk and compliance

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R-01 | Per-jurisdiction regulatory and licensing map | `frontend/src/pages/TermsAndRiskDisclosure.tsx:23,25,151` (generic jurisdiction clauses), `compliance/regulatory_reporter.py`, `compliance/auditor.py` (mention MiFID) | `ls docs \| grep -i "complian\|regul\|legal\|licen"` printed nothing, and no `path =` line in `docs/REGISTRY.toml` matches regulat, jurisdiction, licen or retention | No regulator page was read; UNVERIFIED. FATF [S19] is the AML framework only | Whether this is a signal service, a broker, a copy-trading operator or a software vendor decides everything | L (guess), legal | none | yes | yes | Give counsel the question list in section (d.2); no code | F |
| R-02 | AML programme evidence | `compliance/aml.py` (306 lines), `compliance/kyc_provider.py` (World-Check, plus a local OFAC SDN snapshot used when the API is down, lines 15-18), `payments/compliance.py`; AML screened twice on the withdrawal path (CLAUDE.md) | No written risk assessment, no escalation or suspicious-activity workflow, no record of snapshot date (not found; UNVERIFIED) | FATF Recommendations: framework for combating money laundering and terrorist financing, last updated June 2026 [S19] | Fiat deposits and withdrawals exist; the debit side is off by default (ADR 0021) | M (guess) | R-01 | yes | yes | Record snapshot age in the screening result and surface it | F |
| R-03 | Record retention schedule and legal hold | Superadmin retention-policy endpoints `api/superadmin/gdpr.py:282`; backlog Group 2 item 21 "Retention and classification policy" open | backlog_report section 4 | GDPR Art. 17 exceptions [S4] | Erasure (U-02) and retention pull in opposite directions without it | M (guess) | R-01 | yes | yes | Same matrix as U-02 | F |
| R-04 | DPIA and record of processing activities | `docs/` privacy and consent log code only | `grep -rIl -i -E "dpia\|ropa\b\|records of processing\|data protection impact assessment" --include=*.md --include=*.toml .` matched only this document; no `path =` line of `docs/REGISTRY.toml` names a DPIA, ROPA, retention, regulatory or jurisdiction document | GDPR [S4] (the regulation requires processing records and impact assessments in certain cases: exact articles were not captured, UNVERIFIED) | Chat memory, KYC, camera design and AI profiling all process personal data | M (guess) | R-01 | yes | yes | Draft ROPA from the data model (users, KYC, chat memory, voice, consent) for counsel | F |
| R-05 | Best-execution evidence pack | `api/tca.py`, `brokers/smart_router.py`, `compliance/regulatory_reporter.py` | No periodic report artifact found | MiFID II best-execution text: UNVERIFIED, not read | Only relevant if a regulated activity is chosen (R-01); live trading is off | L (guess) | R-01, live execution | yes | yes | None | L |
| R-06 | A review process for financial-promotion style claims (performance, AI accuracy, leaderboard, marketplace) | Static pages, leaderboard, marketplace | No process document found | eToro shows capital-at-risk language beside performance features [S12] | AI-accuracy claims are the easiest to get wrong; EVIDENCE-BAR register entries show the platform itself cannot yet prove edge | S (guess) | R-01, T-02 | yes | yes | Rule: no performance figure without a label and a source route (the repo already enforces this on AI pages by test) | F |

### Domain 6: business

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-01 | Durable subscription and entitlement state | `monetization/subscription.py` (manager), `monetization/stripe_integration.py`, `stripe_live.py`, `invoices.py` | `monetization/subscription.py:300-305`: `_subscriptions` and `_user_subscriptions` are dicts with the comment "in-memory - persist this in a shared store for multi-instance"; the file has no `db_store`, `sqlite` or `redis` reference; `api/billing.py:109-112` reads the singleton. Whether Stripe webhooks re-hydrate state after a restart was not traced or executed (UNVERIFIED), so this is a risk to test, not a proven loss | Stripe Billing records usage and subscriptions server-side [S15] (usage page read; subscription storage not) | A restart or second worker could forget who paid | M (guess) | BALANCE-SOURCE-SPLIT (PARTIAL) for the ledger side | yes: money and access | no | Failing-first test: restart the manager and assert a paid plan survives | F |
| B-02 | Tax on subscriptions and compliant invoices (VAT, sales tax) | `monetization/invoices.py`, Stripe integration | `grep -rIli "vat\|sales.\?tax\|stripe.\?tax\|automatic_tax" --include=*.py monetization payments api` found nothing | Stripe tax features: UNVERIFIED, page not read | Selling subscriptions across borders creates tax duties | M (guess) | R-01, accountant | yes | yes | Accountant's answer on where tax applies, then decide Stripe versus other | D |
| B-03 | Metered usage and credits for AI and API (with threshold alerts) | `ai/gateway/budget.py` per-user spend ceilings; per-user AI quota (CLAUDE.md) | Budgets are limits, not billing: `grep -rIl "ai.gateway.budget\|gateway/budget" --include=*.py monetization api` returned nothing, and `grep -rIl -i budget monetization` returned nothing | Stripe usage-based billing: record usage, credit grants, alerts when a customer exceeds a threshold, built on the Meters API [S15] | Hosted-model cost is variable; flat plans can lose money | M (guess) | owner pricing | yes: money | yes: pricing | Report usage per user per month from existing audit rows; no billing yet | D |
| B-04 | Affiliate payouts that persist and meet payee obligations | `monetization/affiliate.py` (dicts at `:434-436`, ledger startup factory `core.startup_factories.init_affiliate_ledger`), AFF-TIER FIXED | In-memory dicts as above; no payee identity or tax form handling found | UNVERIFIED | A payout is a legal event | M (guess) | R-01, B-01 | yes | yes | Verify what `init_affiliate_ledger` actually persists | L |

### Domain 7: operations

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| O-01 | Hosted CI that executes (a register pointer, not a new finding) | 23 workflow files under `.github/workflows/`; local substitute `scripts/local_ci.py` with hash-chained records | Tracked, not new: CI-GATES-NEVER-RAN and F95 (OWNER), GATES-UNOBSERVED (UNVERIFIED here) | SLSA Build L2 requires signed provenance "generated by a hosted build platform" [S8] | Every "the gate passes" is local; SLSA and signing (S-01) depend on it | S technical, owner action | billing and account | no | yes (account level) | See the two ids; nothing to add | F |
| O-02 | Progressive delivery with automated rollback | `docs/runbooks/rollback-state-recovery.md`, `k8s/`, `helm/`, `deploy.sh` | backlog_report Group 2 item 9 [High] open | UNVERIFIED | Trading path releases need a way back | L (guess) | O-01 | no | no | Per backlog item | D |
| O-03 | Public status page with subscriber notifications and incident history | `api/status.py` (JSON status routes, `/status` HTML), `/system-status` page; `/status` collides with the built React page (pinned in CLAUDE.md) | `grep -n -i "subscribe\|notify" api/status.py` returned nothing | Atlassian Statuspage: email, SMS and webhook notifications, component status, uptime history [S21] | Users need to know whether a bad quote is the platform or the market | M (guess) | O-04 | no | no | Decide hosted page versus in-app; history of incidents first | D |
| O-04 | Incident declaration, timeline and postmortem tooling | Skills only (`postmortem-writing`); backlog item 11 [Medium] | backlog_report section 4 | NIST AI RMF [S6] (AI side, A-04) | Incidents are the feedback loop the register itself lacks | S (guess) | none | no | no | Template plus one real past incident written up | D |
| O-05 | Error-budget policy and per-stage latency budgets | `monitoring/slo.py` (measurable targets), `monitoring/rules/alerts.yml`, alertmanager template with a PagerDuty path (`monitoring/alertmanager/alertmanager.yml.tmpl:6`); backlog items 8 and 13 open | Policy for what happens when a budget is spent: not found | Google SRE: SLI, SLO, SLA and error budgets; "a rate at which the SLOs can be missed" [S9] | Without a spend rule, SLOs are dashboards | S (guess) | O-03 | no | yes: trading-path degradation order (backlog 8) | One page: budget, owner, freeze rule | D |
| O-06 | One correlation key across metrics, traces, logs and changes | tracing middleware, `api/tracing.py`, Sentry config | backlog Group 2 item 5 [High] open | UNVERIFIED | Debugging a refused order across five stores is slow | M (guess) | none | no | no | Per backlog item | D |
| O-07 | Capacity forecasting and load-shed policy | `k6/`, `locust/`, `load-test.yml`, `scale-concurrency.yml` | backlog items 7, 12 | UNVERIFIED | Needed before growth, not before launch | M (guess) | O-05 | no | no | None | L |
| O-08 | Multi-region and failover | single-host default (`DEPLOYMENT.md`), `k8s/redis-cluster.yaml`, `chaos/controller.py` | No region failover document or test found | UNVERIFIED | Cost versus need is an owner call | XL (guess) | D-05 first | no | yes: cost | None until D-05 is done | L |

### Domain 8: security

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S-01 | Signed build artifacts with provenance | SBOM generated and strict-checked (`scripts/generate_sbom.py`), hashed CI lock; backlog item 16 | `grep -rIli "cosign\|sigstore\|slsa" --include=*.py --include=*.yml --include=*.toml .` matches only `ai/redteam/framework_mapping.py` | SLSA v1.0: Build L1 provenance, L2 signed provenance from a hosted platform, L3 hardened platform [S8]. Cosign keyless: short-lived Fulcio certificate bound to an OIDC identity, events logged in the Rekor transparency log [S20] | Model artifacts and images are the supply chain; today only sha256 manifests | M (guess) | O-01 | no | no | Wait for O-01; meanwhile extend `ai/supply_chain` manifest checks to images | L |
| S-02 | Third-party penetration test engagement and cadence | Own-host scan framework `security/authorized_scan/` (scope, two-person approval, kill switch, audit log); `docs/SECURITY_SCANS.md` | No external test report or schedule found in `docs/*.md` (`pentest` hits are test history in `docs/HARDENING_BACKLOG.md:122` and a tool name in `docs/audit/RED_TEAM_MASTER_SPEC.md:521`); a responsible-disclosure policy exists (`docs/SECURITY.md:292`) | UNVERIFIED | Self-scan is not independent review | S owner action | budget | yes: offensive activity stays outside the repo and the terminal image (directive 17) | yes | Owner contracts a vendor; the repo provides only scope and staging hosts | D |
| S-03 | Account abuse and fraud detection beyond rate limits | `payments/security.py`, fraud mentions in `api/billing.py`, `monetization/stripe_live.py` | Depth not measured: files match "fraud" but were not read (UNVERIFIED) | UNVERIFIED | Referral and leaderboard abuse is predictable | M (guess) | B-04, T-02 | no | no | Inventory what exists | D |
| S-04 | A written threat model covering the four trust boundaries | `threat-modelling` skill; `docs/SECURITY_SCANS.md` | `ls docs \| grep -i "threat\|stride\|attack"` printed nothing; threat models found are about the red-team tool (`docs/audit/RED_TEAM_OPERATIONAL_DOCUMENTATION.md` section 5) and a proposal (`docs/ai/REF16_AGENT_REGISTRY_UNIFICATION_PROPOSAL.md`), not the product's money path | OWASP LLM Top 10 as a checklist for the AI boundary [S7] | The skill exists; the product has none recorded | S-M (guess) | none | no | no | One model for the money path first | F |
| S-05 | Decisions on dependency advisories with no fix | `docs/ai/PROGRAMME_PLAN.md` section 2 (measured 2026-09-09): ecdsa PYSEC-2026-1325 on the deposit-address path via hdwallet; chromadb (embedded client only); nltk | Not re-measured here: `pip-audit` is not installed | n/a | A key-recovery timing attack on a payment path is a decision, not a patch | S-M (guess) | none | yes | yes: accept, move off request path or replace | Re-run `pip-audit` in the CI environment; record each as accept, mitigate or replace | F |

### Domain 9: developer and ecosystem

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| E-01 | Published API reference, versioning policy and SDK | `docs/API_ENDPOINTS.md` (generated, 1,364 lines), `docs/api.json`, `api.yaml`; `/docs` and `/openapi.json` disabled when `APP_ENV=production` (`app.py:230,234`); backlog item 20 [Low] | No SDK directory (`ls` shows none); 300 routes are anonymous (`ROUTE_AUTH_MATRIX.json`) | Alpaca: separate paper keys and base URL, documented paper limitations [S14] | Partners and power users need a stable surface | L (guess) | R-01 | yes: public API means support and liability | yes: whether a public API is wanted | Decide scope; if yes, publish a versioned subset | D |
| E-02 | Signed outbound webhooks for third-party consumers | Allow-listed outbound only to `discord.com`, `hooks.slack.com`, `api.telegram.org` (`api/settings.py:32-35`); inbound TradingView only (`api/webhooks.py`) | No subscription store for arbitrary URLs | Statuspage and TradingView both notify to external endpoints [S21][S11] | Egress is deny by default on purpose; a generic webhook reopens SSRF | M (guess) | owner approval of egress change | yes: egress rule | yes | None without sign-off | L |
| E-03 | Plugin or extension model for third parties | `ai/frameworks/` (internal adapters), `DynamicStrategyRegistry` for sandboxed strategies | `grep -rIli "entry_points\|PluginManager" --include=*.py .` shows setup.py and a dead-file gate only | UNVERIFIED | Running third-party code is the highest-risk feature in a money system | XL (guess) | S-02 | yes | yes | None without sign-off | L |
| E-04 | API keys scoped to paper only, and a documented sandbox | `APIKey` model with `scopes` JSON (`database/models.py:2336-2363`); personal paper accounts | What the scope vocabulary contains: not read (UNVERIFIED) | Alpaca: paper account has a different key and endpoint, default 100k balance, does not model market impact, slippage due to latency, queue position, regulatory fees or dividends [S14] | Lets developers build without any live path | S-M (guess) | E-01 | no | no | List the scope strings and add a paper-only one if missing | D |

### Domain 10: presence, spatial and devices

The full list lives in `docs/ai/prototypes/presence-world/REMAINING.md` (81 rows, 32 owner decisions, 2026-11-26).
Only the rows that decide whether these layers become real features are summarised here, by that file's ids.

| id | missing capability | repo now | evidence of absence | comparable | why it matters here | size | deps | sensitive | owner | first step | tier |
|---|---|---|---|---|---|---|---|---|---|---|---|
| P-01 | Stored camera consent, retention, access and audit design | Hard-coded `consented: true` at `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:161` (a client triage flag; server check is `ai/privacy/consent.py`); directive 23 | REMAINING.md D-1, D-2, D-4, D-7: "Not designed or built" | WCAG and GDPR [S10][S4] only as constraints; a camera design source was not read | Blocks every camera, vision and incident-evidence feature | M (guess) | R-04 | yes: biometric-adjacent data | yes | Owner approves the design in writing before any build | D |
| P-02 | Bind the presence to real routes (adapter, React port, shared poll) | Real signals route `api/ai_presence_signals.py` (superadmin), consumer `frontend/src/hub/presenceSignals.ts`; prototype is mock | REMAINING.md A-1..A-5, B-1..B-7, I-1; the adapter specification has no TypeScript | n/a | Turns the most distinctive screen from a design into a feature | L (guess) | flow-prototype approval, ADR 0061 | no | yes: layout choice, ADR 0061 option | Approve the flow prototype first (directive 5) | D |
| P-03 | Terminal host | ADR 0065 (one VM, gVisor, pinned account), outcome pending | REMAINING.md E-1..E-5: no route, gateway, runner or flag exists; gVisor never run | n/a | Heavy admin work currently uses fixed jobs (`api/admin_jobs.py`) by decision | L (guess) | owner provides host | yes: arbitrary code | yes | None until a host exists | L |
| P-04 | The 6 planned spatial capabilities | 1 built (assurance ladder), 9 partial | `spatial_capabilities.py`: planned are cap-06 video director, cap-09 design alternatives, cap-10 reality-to-3D, cap-12 spatial memory, cap-13 persistent digital twin, cap-14 XR layer | UNVERIFIED | None are on the critical path of a gold platform | XL (guess) | A-09 | yes: physical claims | yes | None | L |
| P-05 | Live device layer (twins, cameras, robots) | `ai/twin/` (no live sync), `ai/hri/` (executes nothing), `api/devices.py` (admin) | REMAINING.md A-10, D-3: no video route; `ai/hri` has no device or caller | n/a | Device commands are proposals only by design | XL (guess) | P-01 | yes: safety near humans | yes | None | L |
| P-06 | Geo-enrichment and geospatial provider decisions | `api/geospatial.py`, `api/security_dashboard.py` (attack feed A15) | REMAINING.md A-6, A-8, K-2 | n/a | Attack maps without coordinates show nothing real | S owner decision | none | no | yes | Owner decides provider approach; no keys in code | L |

---

## (c) Prioritised shortlist

Tiers are by reasoning, not by effort. The ordering inside a tier is the order to take them.

### Tier 1: foundation (19 items): risks and prerequisites first

Reasoning: each either closes a risk that can lose money, data or legal standing, or unblocks several later items.
None of them adds a user-visible feature, which is the point.

R-01 jurisdiction map; O-01 hosted CI (tracked ids); D-01 intraday XAUUSD source; U-02 data rights and erasure
semantics; R-03 retention schedule; R-04 DPIA and ROPA; U-01 passkeys; U-03 KYC readiness; B-01 durable subscription
state; D-05 restore drill; A-01 runtime evidence for AI; A-02 chat guardrails; A-04 AI incident runbook; A-08 AI Act
classification; R-02 AML evidence; R-06 claims review process; T-03 copy-trading protections; S-04 threat model;
S-05 advisory decisions.

Order: R-01 first (it sets the questions for U-02, R-03, R-04, R-06, A-08, T-03); D-05 and B-01 and A-02 and S-05 are
independent and cheap and can run in parallel.

### Tier 2: differentiators (26 items)

Reasoning: these are what make HOPEFX more than a trading app, but each is only credible on a foundation tier-1 item.

* Evidence-backed AI: A-03 prompt versioning, A-05 model inventory, A-06 feature definitions (after the open
  NO-SERVABLE-MODEL id), A-07 review inbox, A-11 labelled eval set, T-06 journal-to-decision link, T-05 gold event
  research.
* Trust surfaces: T-01 statements, T-02 verified track records, T-04 promotion record, O-03 status page, O-05 error
  budgets, U-05 accessibility evidence.
* Data and platform: D-02 data contracts, D-06 alternative-data inventory, B-02 tax on subscriptions, B-03 metering,
  E-01 API surface, E-04 paper-only keys, S-02 external pen test, S-03 abuse inventory, O-02 progressive delivery,
  O-04 incident tooling, O-06 correlation key, P-01 camera consent design, P-02 presence binding.

### Tier 3: later (17 items)

Reasoning: expensive, speculative or blocked on an owner decision that has not been made: U-04 localisation, T-07
education content, A-09 vision in production, A-10 training hardware, D-03 OpenLineage, D-04 warehouse, R-05
best-execution pack, B-04 affiliate payouts, O-07 capacity, O-08 multi-region, S-01 signing (needs O-01), E-02
webhooks, E-03 plugins, P-03 terminal, P-04 spatial, P-05 devices, P-06 geo.

Not on any tier because the register already holds them (do not re-plan here): NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET,
LIVE-EXEC-AUTH-GAPS, EXEC-ACCOUNTING-NOT-ONE-TRANSACTION, ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE, UNRECONCILED-FILL-BLOCK-BYPASSABLE, UNKNOWN-FILL-OPERATOR-UI (RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE is FIXED since 2026-11-26: `api/superadmin/fill_reconciliation.py`),
F240, F246, F198, F199, FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK, TRAINING-JOB-ORPHANS-NEVER-RECONCILED,
CACHED-SERIES-DESCRIBE-HIDES-REPAIR, ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS, LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE,
BALANCE-SOURCE-SPLIT, F61/F107, CI-GATES-NEVER-RAN, F95, EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA.

---

## (d) What looks present but is not, and what must not be built without sign-off

### d.1 Looks present, is not (each is a dead-control candidate; trace before relying on it)

| # | It looks like | What is actually true | Evidence |
|---|---|---|---|
| 1 | 23 CI workflows | None has executed a step | CI-GATES-NEVER-RAN, F95 (OWNER) |
| 2 | "Delete account removes all associated data" | Handler deletes the User row; 9 foreign keys to users.id (8 CASCADE, 1 SET NULL) against 22 user-keyed columns | `api/settings_extended.py:489-512`; `database/models.py` grep |
| 3 | A KYC page and two providers | Direct navigation 404 (F198); no sandbox run recorded; gate on 8 routes | correction register; ROUTE_AUTH_MATRIX |
| 4 | 233 of 233 capabilities "live" | 0 of 60 domains and 0 of 320 capabilities have runtime evidence | `backlog_report.py`, both AI scripts |
| 5 | A2A messaging, credentials, recommend, forecast, automation | No production caller: `grep` of non-test code finds A2A 0 importers outside its module, recommend 0, forecast 0, credentials only inside A2A, automation only inside its own package | commands in e |
| 6 | Subscription manager | In-memory dicts with an in-code comment saying so | `monetization/subscription.py:300-305` |
| 7 | Red-team and moderation modules | Not on the chat path | grep in `api/chat.py`, `ai/assistant/` |
| 8 | Live OANDA and live execution | OANDA adapter PARTIAL; live execution binding returns True unconditionally for live mode per the register; live stays disabled | F61/F107, LIVE-EXEC-AUTH-GAPS |
| 9 | A served ML model | Shipped artifact older than its freshness limit; none matches the current feature set; the freshness gate correctly refuses | MODEL-166-DAYS-OLD, NO-SERVABLE-MODEL |
| 10 | The AI presence world | A mock prototype; 81 remaining rows | REMAINING.md |
| 11 | `/docs` and the API reference | Swagger and OpenAPI are off in production; `/docs`, `/pricing`, `/status` are pinned collisions between server pages and built React pages | `app.py:230,234`; CLAUDE.md |
| 12 | Marketplace and leaderboard performance figures | No verified forward evidence exists to back any performance number | F240; EVIDENCE-BAR-UNREACHABLE |
| 13 | Affiliate and subscription persistence | In-process dicts plus a startup factory whose scope was not traced | `monetization/affiliate.py:430-436` |
| 14 | Group 4 constitution | 11 of 21 invariants not yet AVAILABLE | `backlog_report.py` section 6 |
| 15 | AOS conformance | 8 of 26 absent | `aos_conformance.py` |

### d.2 Must not be built without owner and legal sign-off

1. Anything that activates, enables or graduates a user to live trading, or automates paper-to-live graduation (live stays disabled; OWNER_DIRECTIVES 17).
2. Any change that weakens a risk gate, kill switch, staleness or drift check, including raising limits to restore trading.
3. Generic third-party outbound webhooks or any user-controlled outbound HTTP (egress deny-by-default; E-02), and any plugin or third-party code execution (E-03).
4. Any offensive-security tooling in the repo or the terminal image (directive 17); a third-party pen test is run by the vendor, not built here (S-02).
5. Camera, face, voice-print or incident-video features before the P-01 design is approved (directive 20, 23).
6. The terminal before ADR 0065's host exists (P-03).
7. Hosted-model egress before a superadmin saves the egress policy (A22).
8. Performance, accuracy or "AI edge" claims in any user-visible surface (T-02, R-06).
9. Anything that gives tax, legal or investment advice, or generates tax forms (T-01).
10. Deleting or anonymising financial, KYC or audit records (U-02) before counsel's matrix exists.
11. Model-written strategy code beyond the existing dry-run gate; AI agents that execute orders.
12. Automatic promotion of any model or strategy (promotion stays human-approved).

What a lawyer must confirm (no legal advice is given here): which regulated activities the platform performs (signals,
copy trading operation, execution, custody of client money, software only) in each target market; whether a licence or
authorisation is required for each and for marketing into that market; investor-protection wording and local
restrictions (leverage, bonuses, retail warnings); copy-trading and marketplace rules; AML duties and record keeping
periods; which GDPR erasure exceptions cover ledger, KYC, audit and AI-decision records; whether a DPIA is required and
for which features; cross-border data transfer for hosted AI providers; EU AI Act classification of each AI feature and
the Article on informing users they interact with a machine; tax treatment of subscriptions, affiliate payouts and any
user statements; whether the Federal Reserve model-risk guidance [S1] or any local analogue applies to a non-bank.

### d.3 Documents that disagree with scripts (the script wins)

* `CLAUDE.md` says "70 of 73 routed pages reach live data, three static". `frontend_data_reachability.py` prints 84 of 88,
  four static (WorkspacePrototype added). The document is stale on that figure. Left unchanged here to keep this commit
  to one new document; recorded for the next documentation pass.
* `docs/ai/prototypes/presence-world/REMAINING.md` row C-4 says `issue_approval` has no production caller (UNVERIFIED on
  the tip). `grep -rIn issue_approval --include=*.py .` shows `api/nucleus.py:647` calling
  `ai.authority.ladder.issue_approval`. They may be two different functions (ladder versus ToolBus `ApprovalRef`); not resolved.
* `CLAUDE.md` says 61 sidebar destinations; `grep -c` counts 63 `{ path:` entries in `navConfig.ts`. Not traced.
* `ARCHITECTURE.md` section "Component Status" lists the XGBoost stacking ensemble as "Trained & deployed" with OOS accuracy 56.5%, and "Live broker credentials: Not configured". The same row says the registry state is quarantined and paper-only, and the register holds MODEL-166-DAYS-OLD and NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET as open; CLAUDE.md records no retrained direction model beating the base rate. The register and scripts win; the Component Status wording is optimistic.
* Several `correction_register.py` probes read UNVERIFIED here only because `fastapi`, `aiohttp` and `alembic` are not
  installed in this interpreter; they are not failures.

---

## (e) How this was measured

All commands were run on 2026-11-26 in `/tmp/wt-gaps` unless stated. "No output" means exactly that.

### Commands and results

| # | Command | Result |
|---|---|---|
| 1 | `git fetch origin; git worktree add -b landing/capability-gaps-2026-11-26 /tmp/wt-gaps origin/claude/brave-hamilton-f9ih9s` | HEAD `752ecf1fc` |
| 2 | `python scripts/backlog_report.py` | 233 rows, 233 live, 0 staged, 0 planned, 223/233 evidence resolves, 10 unmeasured; 159 rows screened, 3 flagged; 966 documents, 0 no owner, 1 stale reference; Group 4: 21 invariants, 11 not AVAILABLE; 12 verifiers resolve; 304 source titles, 0 missing. It printed import tracebacks for `aiohttp` (stderr) and continued |
| 3 | `python scripts/ai_domain_capabilities.py --check` | 60 domains, 57 partial, 3 experimental, 199 evidence paths resolve |
| 4 | `python scripts/ai_capability_crosswalk.py --check` | 320 capabilities, 16 domains, 320 partial, 746 evidence paths resolve |
| 5 | `python scripts/spatial_capabilities.py` | 16 capabilities: 1 built, 9 partial, 6 planned; 29 locators resolved |
| 6 | `python scripts/aos_conformance.py` | 26 invariants: 4 covered, 14 partial, 8 absent; 347 predicate definitions |
| 7 | `python scripts/frontend_data_reachability.py` | 84 of 88 pages reach live data; 4 static listed |
| 8 | `python scripts/correction_register.py` | 200 findings: OPEN 16, PARTIAL 2, OWNER 3, UNVERIFIED 2, FIXED 177 (re-run 2026-11-27; was 198 / OPEN 15 when written) |
| 9 | Python read of `docs/ROUTE_AUTH_MATRIX.json` | 2,776 routes; auth: token 2,433, anonymous 300, closed 19, webhook 13, self 11; 8 kyc, 612 two_factor |
| 10 | `grep -c "^  { path: '" frontend/src/components/sidebar/navConfig.ts` | 63 |
| 11 | `python scripts/doc_metrics.py --check` | 13 living documents, 50 stated figures, 0 drifted (before) |
| 12 | `ruff check .`; `ruff format --check .` | 383 errors; 245 files would be reformatted (before) |
| 13 | `python scripts/docs_registry.py --check`; `docs_freshness.py --check`; `gate_evidence.py --check` | registry clean; 0 blocking, 0 baselined; 45 gates, 45 proven able to fail (before) |
| 14 | `grep -rIli "webauthn\|passkey\|fido2"` (py, ts, tsx) | no output |
| 15 | `grep -rIl -E "i18next\|react-intl"` and `grep -c` on `frontend/package.json` | 0 |
| 16 | `grep -rIli "cosign\|sigstore\|slsa"` (py, yml, toml) | only `ai/redteam/framework_mapping.py` |
| 17 | `grep -rIli "tax lot\|realized gain\|wash sale"`; `grep "monthly statement\|account statement" api payments` | none outside tests; none |
| 18 | `grep -rIli "vat\|sales.\?tax\|stripe.\?tax\|automatic_tax" monetization payments api` | none |
| 19 | `grep -rIli "openlineage"`; `grep -rIl "data.\?contract" data_layer ml scripts docs` | none; one contract doc plus two unrelated |
| 20 | `grep -rIli "restore.\?drill\|dr.\?drill\|game.\?day" --include=*.py --include=*.yml --include=*.yaml --include=*.toml .`; `sed -n 1613,1648p docs/ai/MASTER_OUTSTANDING.md` | none; A1 text as quoted in D-05 |
| 21 | `grep -n -E "redteam\|jailbreak" api/chat.py ai/assistant/*.py` | none |
| 22 | `grep -rIli "prompt_version\|prompt registry\|PromptRegistry\|prompt_hash" ai` | only `ai/redteam/capabilities.py` |
| 23 | `grep -rIli "SR 11-7\|model risk management" --include=*.py --include=*.md .` (this document excluded) | none |
| 24 | `grep -n -i decision_id api/journal.py` | none |
| 25 | `grep -n -i "subscribe\|notify" api/status.py` | none |
| 26 | `grep -n -i "capital is at risk\|not investment advice\|lose money" frontend/src/pages/CopyTrading.tsx` | none |
| 27 | `grep -rIn issue_approval --include=*.py .` (non-test) | `ai/authority/ladder.py:89`, `api/nucleus.py:27,647,666` |
| 28 | Importer greps for `CredentialAuthority`, `A2AChannel`, `GovernedActionRunner`, `ai.recommend`, `ai.forecast`, `ai.twin`, `ml.validation` (non-test, outside own module) | credentials: only `ai/agent/a2a.py`; A2A: 0; automation: own package; recommend: 0; forecast: 0; twin: `ai/hri/proposals.py`; `ml.validation`: `ml/train_advanced.py`, `ml/benchmark/harness.py`, `ml/loop/regression_promotion.py` |
| 29 | `python -c "import torch"`, `import transformers` | both ModuleNotFoundError |
| 30 | `sed` on `monetization/subscription.py:300-305`, `monetization/affiliate.py:430-436`, `api/settings.py:25-40`, `api/settings_extended.py:480-520` | lines as cited |
| 31 | Read of `docs/ai/PROGRAMME_PLAN.md`, `docs/ai/prototypes/presence-world/REMAINING.md`, `docs/ai/OWNER_DIRECTIVES.md` directive 17 | figures as cited |
| 32 | Count script over this file's section (b) tables | recorded at the end of this section |

Check numbers before this document (baseline): `ruff check .` 383 errors; `ruff format --check .` 245 files; registry
clean; freshness 0 blocking; doc_metrics 0 drifted; gate_evidence 45/45. After-numbers are in the commit report.

### Sources read (22), all on 2026-11-26

| id | URL | What was read |
|---|---|---|
| S1 | https://www.federalreserve.gov/frrs/guidance/supervisory-guidance-on-model-risk-management.htm and https://www.federalreserve.gov/supervisionreg/srletters/SR2602.pdf | Search excerpts of the two pages: SR 26-2 revised model risk guidance supersedes SR 11-7 (4 Apr 2011); non-enforceable principles; inventory, validation, governance; scope banking organisations. The first URL guessed (`sr1107.htm`) returned 404 and was not used |
| S2 | https://www.w3.org/TR/webauthn-3/ | Title, status W3C Recommendation, date shown 25 August 2026, phishing-resistant sign in |
| S3 | https://pages.nist.gov/800-63-4/sp800-63b.html | AAL1-3, phishing-resistant requirement at AAL2, syncable authenticators not at AAL3 |
| S4 | https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679 | Regulation title, Art. 17 erasure sentence and exception list fragment; Art. 15 and 20 captured only as headings |
| S5 | https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai | Risk levels, dates, omnibus, transparency obligations |
| S6 | https://www.nist.gov/itl/ai-risk-management-framework | Functions, AI RMF 1.0 date, GenAI Profile date |
| S7 | https://genai.owasp.org/llm-top-10/ | The ten 2025 risks |
| S8 | https://slsa.dev/spec/v1.0/levels | Build L1-L3 |
| S9 | https://sre.google/sre-book/service-level-objectives/ | SLI, SLO, SLA, error budget definitions |
| S10 | https://www.w3.org/TR/WCAG22/ | Status and date; Focus Not Obscured |
| S11 | https://www.tradingview.com/features/ | Feature areas listed |
| S12 | https://www.etoro.com/copytrader/ | Copy controls, Popular Investor Program, risk wording |
| S13 | https://www.quantconnect.com/docs/v2/cloud-platform/live-trading | Live deployment, brokerages, notifications; pre-deployment checks not on page |
| S14 | https://docs.alpaca.markets/docs/paper-trading | Separate keys and endpoint, 100k default, unmodelled effects, IEX-only data |
| S15 | https://docs.stripe.com/billing/subscriptions/usage-based | Meters, credit grants, threshold alerts |
| S16 | https://docs.feast.dev/ | Offline and online stores, point-in-time joins; registry detail not on page |
| S17 | https://mlflow.org/docs/latest/ml/model-registry/ | Versioning, aliasing, lineage, annotation, stage transitions; site description lists prompt management and agent evaluation |
| S18 | https://openlineage.io/docs/ | Dataset, job, run model; LF AI and Data graduate project |
| S19 | https://www.fatf-gafi.org/en/publications/Fatfrecommendations/Fatf-recommendations.html | Purpose and "Last updated in June 2026"; CDD detail not on page |
| S20 | https://docs.sigstore.dev/cosign/signing/overview/ | Keyless signing, Fulcio, Rekor |
| S21 | https://www.atlassian.com/software/statuspage | Email, SMS, webhook notifications; component status; uptime history |
| S22 | https://datacontract.com/ | Data contract definition, ODCS, Bitol |

### Computed counts

Reproduce the totals in section (a) with this snippet (run from the repository root):

```python
import re, collections

t = open("docs/ai/research/2026-11-26/CAPABILITY_GAP_ANALYSIS.md").read()
sec = t.split("## (b) Gap table")[1].split("## (c) Prioritised")[0]
rows = [
    [c.strip() for c in l.strip().strip("|").split(" | ")]
    for l in sec.splitlines()
    if re.match(r"\| [UTADRBOSEP]-\d\d \|", l)
]
print(len(rows), collections.Counter(r[0][0] for r in rows), collections.Counter(r[-1] for r in rows))
print(
    "owner",
    sum(r[-3].lower().startswith("yes") for r in rows),
    "sensitive",
    sum(r[-4].lower().startswith("yes") for r in rows),
)
```

Result: 62 gaps; domains U 5, T 7, A 11, D 6, R 6, B 4, O 8, S 5, E 4, P 6; tiers F 19, D 26, L 17; owner decision
yes 39; sensitive yes 33. One of the 62 (O-01) is a pointer to open register ids, not a new finding.

### Checks after registering this document (doc-only change)

| Check | Before | After |
|---|---|---|
| `python scripts/docs_registry.py --check` | clean | clean |
| `python scripts/docs_freshness.py --check` | 0 blocking | 0 blocking |
| `python scripts/doc_metrics.py --check` | 0 drifted (50 figures) | 0 drifted (50 figures) |
| `python scripts/gate_evidence.py --check` | 45 of 45 proven | 45 of 45 proven |
| `python scripts/backlog_report.py` registered documents | 966 | 967 |
| `ruff check .` | 383 errors | 383 errors |
| `ruff format --check .` | 245 files | 245 files (the already-formatted count read 4,193 before and 4,194 after; not traced, the unformatted count is unchanged) |
| `detect-secrets scan` on this file and `docs/REGISTRY.toml` | not run | no findings |

---

## (f) UNVERIFIED list

1. Whether account deletion cascades to ledger, orders, KYC and chat memory (cascade definitions in `database/models.py` not traced).
2. Whether another layer persists `monetization/subscription.py` state, and what `init_affiliate_ledger` persists.
3. Whether a KYC sandbox applicant run has ever been recorded (checked by file name only).
4. The age of the local OFAC SDN snapshot used by `compliance/kyc_provider.py`.
5. Whether `social/copy_trading_engine.py` offers per-copy stop loss, copy amount and pause like [S12].
6. Which scope strings `APIKey.scopes` accepts.
7. The depth of fraud and abuse code in `payments/security.py`, `api/billing.py`, `monetization/stripe_live.py`.
8. Everything in the correction register marked UNVERIFIED (7 entries; probes need `fastapi`, `aiohttp`, `alembic`).
9. `docs/ai/PROGRAMME_PLAN.md` section 2 advisories are 2026-09-09 figures; not re-run.
10. Perception provider measurements (2026-11-09) were read from docs, not re-run.
11. All presence-world claims in `REMAINING.md` that it labels UNVERIFIED stay UNVERIFIED.
12. GDPR Art. 15 and Art. 20 text and the processing-record and DPIA articles: only the regulation title and the Art. 17 fragment were captured.
13. MiFID II best execution, tax statement practice at brokers, VAT treatment, any national regulator rule: no source read.
14. Applicability of Federal Reserve SR 26-2 to a non-bank (stated by the document as banking-organisation guidance).
15. Whether localisation, mobile store distribution (`mobile-app/`), and notification preference matrices have gaps: not measured.
16. The comparable-platform rows are limited to what each page stated on 2026-11-26; none was compared feature by feature.
17. The 63 versus 61 sidebar destination count difference.
18. Size estimates are guesses throughout.
