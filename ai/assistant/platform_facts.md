# HOPEFX platform facts for the AI assistant

<!--
Read at request time by ai/assistant/knowledge.py and handed to every model that
answers a question on an AI page. Every statement here was checked against the
code on 2026-10-22; the file/variable that proves it is named in brackets so a
reader can re-check it, and so a statement that stops being true is findable.

Rules for editing:
* State only what the code does today. A planned feature is not a fact.
* Name a number only when it is a code default, and say it is a default.
* Each `## ` heading is one retrievable section; keep each one self-contained.
-->

## What HOPEFX is

HOPEFX is an AI-assisted trading platform focused on XAUUSD (spot gold). It has a
Python/FastAPI backend and a React web app. It combines machine-learning signal
models, a risk manager that gates every order, and execution through a broker
adapter. Paper trading is the active mode; live trading with a real broker is
gated off unless an operator deliberately enables it. [run.py, app.py]

## Paper trading and live trading

The default deployment initialises paper trading (simulated money) with the
autonomous engine idle. Paper engine auto-start requires explicit
`ENGINE_AUTOSTART=true`. Personal paper trading needs no external broker
credentials. Shared-engine fills are shown in Superadmin → Trading Engine,
separately from personal trade history. Live trading requires
two explicit switches (`ENGINE_AUTOSTART=true` and `LIVE_TRADING_ENABLED=true`)
plus the kill switch and deployment gates, so a fresh install cannot trade real
money by accident. [core/startup_factories.py, CLAUDE.md "App startup
carries a trading engine"]

## Risk management and the kill switch

Every order passes a pre-trade risk gate before it reaches a broker. The default
maximum risk per trade is 1% of account equity (`MAX_RISK_PCT_PER_TRADE`,
default 0.01). The risk manager also tracks drawdown and daily loss limits and
computes VaR/CVaR and Kelly-based sizing. The kill switch halts trading
immediately: no new orders are accepted until an operator resets it. It can be
reached from Settings and from the trading screens. [risk/pre_trade_gate.py,
risk/manager.py, risk/risk_manager.py]

## Prop-firm mode

Prop-firm mode applies a challenge's rules (daily loss and maximum drawdown) to
trading, and the Prop Firm page (/prop-firm) shows progress against them. The
shipped configuration enables an FTMO-style ruleset. [prop_firm_mode.json]

## The machine-learning models

Trade signals come from trained ML models (gradient-boosted trees and an
ensemble), served by the live inference engine. Inference is refused when the
registered model is older than `MODEL_MAX_AGE_DAYS` (default 30 days) while
`STALE_MODEL_BLOCK` is on (default) — an out-of-date model blocks rather than
trades. Model age is taken from the artifact's registered hash, not its file
timestamp. Feature drift is monitored as well. These ML models are separate from
the language models that answer chat. [ml/inference_engine.py]

## How AI answers are routed (the model gateway)

Every language-model call goes through one gateway. Each kind of work has an
ordered chain of models: `reasoning` (chat, strategy generation), `fast`,
`vision` (images) and `embedding`. If a model cannot answer because of a
transport failure, rate limit, outage or missing model, the next model in the
chain is tried. A refusal, a guardrail rejection or a spend-limit denial is an
answer and is NOT retried on another vendor. Hosted vendors include Anthropic,
OpenAI, Google and several OpenAI-compatible vendors; a local model served by
Ollama joins the chain when it is running, and leads it when no hosted vendor
has an API key. Every call is checked against a spend ceiling before it is made,
screened by input and output guardrails, and recorded in an audit log.
[ai/gateway/chain.py, ai/gateway/client.py]

## Changing which model answers

A superadmin changes the model chain on the AI Core page (/ai-core): the order
of models per role, the local (Ollama) model, local-first or local-only mode.
The change applies to every AI page — the assistant, the support widget,
strategy generation and the generation console — because they all resolve the
same chain. API keys are set in the server environment, never in the browser.
[api/superadmin/platform.py, ai/gateway/chain.py]

## The AI Assistant and images

The AI Assistant (the Assistant tab at /ai-workspace?tab=assistant) is the platform's general-purpose conversational
AI. It can answer ordinary knowledge, reasoning, writing, planning, software,
business and research questions as well as questions about HOPEFX, trading and
the user's supplied context. Trading is a specialist domain, not its conversational
boundary. A user can attach an
image (PNG, JPEG, WebP or GIF, up to 5 MB each, four per message); it is sent to
the vision chain. If no model that can see images is configured, the assistant
says so instead of answering without looking. Conversation history is kept per
user and per session and is never shared between users. Each user has a daily
AI request allowance (`AI_DAILY_LIMIT_PER_USER`, default 200 per rolling 24
hours; administrators are exempt). [api/chat.py, api/brain.py, core/ai_quota.py]

## AI Strategy Generator

The AI Strategy tab (/ai-workspace?tab=strategy) turns a plain-English idea into a Python
strategy class (`GeneratedStrategy`, a subclass of `BaseStrategy`). Generation is
restricted to administrators because each request spends model budget. Running
model-written code on the server is OFF by default
(`LLM_CODE_EXECUTION_ENABLED=false`): with it off, the generated code is checked
statically (syntax, banned imports and calls, required class and methods) and
returned for review without being executed or backtested. With it on, the code
is compiled in a sandbox and backtested on recent candles. Deploying a strategy
registers it through the dynamic strategy registry, which validates it again,
and activates it on paper when the broker is the paper broker.
[brain/llm_agent.py, api/brain.py]

## Chart AI and pattern detection

The AI Chart tabs (/ai-workspace?tab=chart and ?tab=dashboard) annotate price charts with
analysis from the ML inference engine (prediction, confidence, feature
importances, data-quality and drift warnings). That analysis is an ML model, not
a language model. [api/trading.py, analysis/chart_analysis.py]

## Plans and access

Pages are unlocked by plan: free, starter, professional, enterprise and elite.
Some pages are for administrators or superadmins only (for example AI Core,
Admin, Audit, Security, Observability, ML-Ops). Administrators bypass plan
gates. [frontend/src/components/sidebar/navConfig.ts, frontend/src/lib/subscription.ts]

## Wallet and payments

Card deposits are taken by Stripe; a confirmed payment credits the user's wallet
ledger exactly once. Withdrawals are screened for anti-money-laundering rules.
[api/billing.py, api/payments.py]

## Running a local model with Ollama

The platform can run a local language model with Ollama so the AI works without
any vendor API key and without sending prompts off the machine. Set
`LOCAL_MODEL_AUTOSTART=true` and list models in `LOCAL_MODEL_NAMES` (for example
`llama3,llava`) to have the server start Ollama and pull them at startup;
`scripts/install_ollama.sh` installs it. Point `OLLAMA_BASE_URL` at a server on
another host. A vision-capable local model (llava, llama3.2-vision, ...) lets the
assistant read images locally; set `OLLAMA_VISION_MODEL` to choose one.
[ai/local_model.py, ai/gateway/adapters.py]


## Broker-free personal paper lifecycle — 2026-10-05

Personal paper accounts resolve without a shared broker or external credentials.
Orders, open positions, balance/equity, partial/full closes and closed outcomes
come from the authenticated user's account. Opposite fills reduce, flatten or
reverse exposure; realized history includes both entry and exit commission.
Price-engine callbacks enforce stored stop-loss/take-profit protection and
preserve quote timestamps. The size gate reads the user's paper quote when the
shared engine is absent. Standard risk assessment uses each paper account's
starting capital and equity rather than the shared engine baseline. Configured
limits, the deployment-wide halt and CVaR gate remain enforced. Failed paper-account creation refuses shared-book
fallback; measured zero balances stay zero. Redis restores orders, brackets,
entry fees and closed outcomes, and paper working state has no expiry.

The normal order route is market-only; it rejects limit/stop requests with 422
instead of silently filling them at market. The advanced-order route retains
its separate lifecycle. Broker status distinguishes an offline simulation from
an active market-data feed. Personal paper fills now require a fresh market-data quote by default;
`PAPER_RAISE_ON_STALE=false` explicitly permits static offline demos. Cash balance
changes on realized P&L or fees; open marks change equity. Personal performance,
weekly counts, equity curves and exports derive from the same account as Positions
and Recent Trades. Closed trades alone count as performance trades. The startup
signal loop may execute orders only when `ENGINE_AUTOSTART=true` as well as
`SIGNAL_ENGINE_AUTO_TRADE=true`. Memory-only accounts do not survive restart.

Verification and remaining limits are recorded in
`docs/audit/evidence/paper-lifecycle-2026-10-05.json`. This change does not certify
the alternative paper engine, multi-worker coherence, atomic recovery during
a Redis outage, full CI, deployed browser behavior, or live trading.

## Shared machine learning and reinforcement learning

HOPEFX's shared ML/RL lifecycle is provenance-backed: a supervised ML model
produces purged walk-forward out-of-fold (OOF) predictions and uncertainty for
PPO training, and PPO records its 38-value market/position/ML-signal state and
action as linked experience events. The final out-of-sample (OOS) block is
reserved for one evaluation pass and is never used to fit the policy. The
candidate manifest binds the dataset and raw-candle snapshot to the code
revision, PPO artifact, final-OOS ML signal model, ordered feature names and
checksums. This is safe output/state sharing, not copying one model's weights
into another. [docs/ai/SHARED_ML_RL_TRAINING.md, ml/shared_learning.py,
ml/rl_agent.py, ai/learning/experience_store.py]

A trained PPO policy is review-only and cannot serve automatically. Activation
requires a superadmin token with verified 2FA, explicit leakage/final-OOS/risk-
and-cost/live-feed review, a written approval note, artifact-integrity checks,
and an expected-current-candidate check. The resulting activation is appended to
the tenant-scoped audit log and updates a tenant/symbol/timeframe serving pointer
atomically. A separate superadmin-plus-2FA deactivation route clears that pointer
with a compare-and-swap check, idempotency key and audit note; reactivation is a
separate reviewed operation. The separate review-only `/approve` flow creates an
immutable activation manifest for its explicitly addressed suggestion API; it
does not set the production pointer. No model is promoted by training or
evaluation. [api/ml_ops.py,
ml/shared_serving.py, ai/learning/experience_store.py]

When explicitly enabled and injected into the signal engine, shared PPO serving
uses only closed, timestamped OHLCV bars, the exact bundled ML feature contract,
the caller's verified position, clipped fractional unrealized return and holding
state (not account-currency P&L), ML probability/uncertainty, and
an availability bit. It checks the active candidate and both artifact hashes on
load, requires at least 100 valid bars for the market features, builds exactly 38
finite values, and durably links its ML prediction to its RL recommendation. If a
symbol is missing, history is short, or timestamps/features are incomplete, the
advisory is refused; it does not pad features, invent candles, or borrow another
symbol's history. Its output is advisory only: it does not place orders or
bypass StrategyBrain consensus, the kill switch, pre-trade risk checks, sizing,
or the existing approval gates. Tenant-specific advice uses only an injected
private sink and is not added to the global market-signal broadcast. The separate
NuclearSupervisor has a different
7-input/4-action contract and is not silently fed this PPO policy.
[core/signal_engine.py, ml/shared_serving.py, brain/nuclear_supervisor.py]

The AI Assistant can explain this lifecycle both when a language model is
available and in its keyless offline-text fallback; it describes the documented
system but does not activate policies, inspect another tenant's events, or
approve trades. The online assistant's read-only tools do not grant promotion or
trading authority. [ai/assistant/platform_facts.md, ai/assistant/service.py,
ai/assistant/knowledge.py]
