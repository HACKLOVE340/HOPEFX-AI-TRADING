# AI Core: what it can do, against the BOPS reference

**Date:** 23 October 2026. **Status:** measured register. Each row names the command or file that produced its status, so anyone can re-run it.

**Reference pins used:**
- BOPS: `OrgoAI/bops` at `62c7f98d8873707cf792ee518e06868d4f622cde`. Licence FSL-1.1-ALv2. **Patterns only.** No BOPS code, copy, or assets are reused. Any code reuse needs a legal review first.
- APEX-UI: `RubenM1990/APEX-UI` at `a8732fad1078a809cadfa810cb0d89cf4445dbed`. MIT. Layout pattern only, re-implemented.

## How the status was measured

1. Fetched each pinned reference from `codeload.github.com` and read its README sections on capabilities, channels, and roadmap.
2. For each BOPS capability, searched this repository with `grep -rli <term> --include=*.py`, excluding `tests/`, and read the matching modules to confirm what they do. A keyword hit alone was never counted as a capability.
3. Probed the read-only tool-bus actions with `build_tool_bus().invoke(...)`, recording real returns and timings.
4. Read the module docstrings for the orchestrator, the synthesis step, and the agent bus, to confirm what they promise.

Status values: **Present** (works and is tested), **Partial** (some of it works), **Outbound only** (sends but takes no input), **Missing** (no code found).

## Register

| # | BOPS capability (reference) | HOPEFX today (evidence) | Status | What is blocking it / owner decision |
|---|---|---|---|---|
| 1 | Phone calls to a bot, talk live (AgentPhone webhook, `edge/` relay) | `grep -rli telephony` finds nothing. `twilio` appears in 2 files and no call path. | **Flagged, not live** | AgentPhone adapter built (`ai/telephony/agentphone.py`, `api/telephony_webhook.py`), off by default (`AGENTPHONE_ENABLED`). Signed webhook (HMAC-SHA256, 5-minute window, fails closed); inbound voice answers a fixed sentence and hangs up; no number is bought (no `/v1/numbers` call exists); no outbound call is exposed by any route. **Held by owner:** the number and monthly cost, then consent and recording rules per jurisdiction. Tests: `tests/unit/test_agentphone_adapter.py`. |
| 2 | Texts to a bot | SMS appears in 21 files, all outbound notifications. No inbound text handler found. | **Outbound only** | Needs the same vendor and webhook as row 1. Also US A2P 10DLC registration, per BOPS. |
| 3 | Email to a bot, it replies (own address) | `core/email_webhook.py` is a SendGrid **delivery-event** webhook, not inbound mail. SendGrid is used for outbound mail only. | **Missing** | **Owner decision:** a mailbox provider (BOPS uses AgentMail) and a domain. |
| 4 | Slack, Telegram, Discord: add the bot, it answers when mentioned, takes requests only from the owner | Telegram appears in 30 files, Slack in 14, Discord in 16. The only inbound handler was `notifications/telegram_bot.py`. | **Partial** (2026-11-04) | Telegram is wired to the shared rule and both defects are closed: the allowlist failed open (`if self.allowed_ids and …` skips the check when the list is empty, and it is empty by default — the bot answered any chat that found it) and `/pause` `/resume` `/stop` wrote with no tier at all (`/stop` closes every open position). `ai/chat/policy.py` classifies each command once against the server's tiers; `authorise()` refuses an empty owner map, `start()` refuses to run without an allowlist, `resume`/`stop` file a review task and reply "Asked, and nothing has run", `pause` runs because it only reduces exposure. `CHAT_OWNERS` maps `platform:sender` to the operator it acts for. 22 cases in `tests/unit/test_chat_commands_only_the_owner_writes.py`; gate row `chat_commands_require_the_owner_and_an_approval` with its mutation. **Still held by the owner:** which Slack and Discord apps to create — the policy and the allowlist are shared, the two adapters are not built, and no bot token, app id or webhook secret exists in this repository. |
| 5 | Talk to a bot by voice in the app | `frontend/src/hooks/useVoice.ts`, and `voice_interface` department. Tests exist. | **Partial** | Verify end to end in a browser before claiming it works. This is the one row I have not run. |
| 6 | A team of specialists that hand work to each other and report back | Agent bus (`ai/bus/`), orchestrator (`ai/agent/orchestrator.py`), 13 department modules, read-only council (`ai/council/`). | **Partial** (2026-11-04) | The thread half is built: `AgentBus` keeps a bounded (200), per-operator ring written by `publish()` and `deliver_remote()`, and `GET /api/ai-core/agent-thread` serves it scoped to the token's operator with `scope: "in-process"` stated. `frontend/src/components/ai/AgentThreadView.tsx` is mounted on the AI Core Overview tab and shows sender → recipient, the recommended action, the evidence references, and whether anything received it. A rejected (expired) publish is not recorded — it delivered nothing. 14 backend cases, 5 frontend cases; gate row `agent_thread_is_scoped_to_the_operator` with its mutation. **Remaining:** the bus is per process, so with `API_WORKERS > 1` the view is one worker's traffic and says so; and the orchestrator still has no caller from a live chat conversation (it runs from the scheduled/agentic path). |
| 7 | Memory per workspace, remembered across channels | `memory_ops` department: `recall_operator_memory`, `memory_health`, retention descriptions. | **Partial** | Memory exists per operator. Per-workspace scoping and cross-channel recall are not verified. |
| 8 | Connect apps: Gmail, Calendar, about 1,400 apps | `composio` / `gmail` / `google_calendar`: 0 matches. | **Missing** | **Owner decision:** a connector provider (BOPS uses Composio) and which apps matter for trading. |
| 9 | Look-ups: companies, people, phone numbers, news, hiring (treg-style data) | `fetch_market_news` and `score_geopolitical_risk` exist. No company or people lookup. | **Missing** | **Owner decision:** a data provider, and whether people lookups are permitted at all (privacy). |
| 10 | Bots work on real cloud computers, watch and take over the screen | `ai/sandbox/` runs code only. No desktop, no screen streaming. | **Missing** | Large infrastructure build (BOPS uses Orgo). Not started. |
| 11 | Routines, reminders, and watches on a schedule | 13 awareness watchers registered (`ai/awareness/watchers.py`). The self-improvement cycle and eval schedule are **off by default**. | **Partial** | Turning on the schedules starts paid model calls. **Owner decision** per schedule. |
| 12 | Draw and edit pictures in the chat | `frontend/src/components/ai/GenerationWorkbench.tsx` exists. No image-generation call found in `ai/` or `api/`. | **Partial** | Verify what the workbench calls. Image generation needs a provider and cost decision (spec §12 item 5). |
| 13 | Secrets kept out of the model's reach (BOPS: Keychain Vault) | `core/secrets_manager.py` exists. Not verified against the "no model sees them" claim. | **Present** (2026-11-04) | Closed: `ai/gateway/credential_guard.py` refuses a model request whose prompt carries a credential, at `ModelRequest.__post_init__` — the single choke point every text call passes through. Two mechanisms: key shapes (sk-…, ghp_…, AKIA…, Slack, Telegram, PEM, DB URL with password, bearer) and every value the secrets manager holds, so a credential with no recognisable shape is still caught. Fails closed, never echoes the value, and does not fire on ordinary prose. `tests/unit/test_no_credential_reaches_a_model.py` (15 cases); row `no_credential_reaches_a_model` with its mutation. |
| 14 | Reading runs at once; sending or paying asks first; "Just do it" for trusted actions still asks before paying | Tool bus risk tiers and approval flow (`ai/tools/bus.py`); `hub/actionPolicy.ts`; `ai/chat/policy.py`. | **Present** (2026-11-04) | The owner decided: reads run free; every write, send or payment asks. Enforced at one expression — `ToolPermissionRegistry._requires_approval` returns true for any tier above `READ_ONLY`, so a `paper_trading` tool (a paper order, a de-risk proposal, a code-change proposal) now refuses with `human_approval_required` and runs only with a registry-issued ref bound to the exact parameters. The frontend vocabulary gained its caller in `GovernedActionPanel` before this pass; the chat surface now classifies through the same tiers (`ai/chat/policy.py`), so a message cannot be a cheaper path than the app. ADR 0031, outcome 0031; gate rows `a_tier_above_read_requires_an_approval` and `chat_commands_require_the_owner_and_an_approval`, each with its mutation. |
| 15 | Zero data retention option (BOPS roadmap) | Not present. | **Missing** | Depends on provider choice. |

## Platform gaps found in the audit (not BOPS rows)

- The council's `scan_secrets` reading counts 1,451 candidates, mostly fixtures. It needs a triage rule before it is treated as a signal.
- The council's slow reads (`walk_code`, `check_broken_imports`, 8–11 seconds) are excluded from requests. They need a background refresh job.
- `ai/agent/synthesis.py` claimed "No department raised a concern" when nothing had been measured. Fixed in this session, with a regression test.
- `set_eval_report` runs in `ai/evals/runner.py`, but the scheduled eval loop (`ai/evals/schedule.py`) is never started by a process.

## Build order (recommended)

1. **Decisions first, all cheap to make:** rows 1, 3, 4, 8, 9, and 15 each need a vendor or policy choice. Nothing in them is safe to build without it.
2. **Verify, then claim:** rows 5, 12, and 13 need a browser or unit check before their status can change.
3. **Build inside the approval model:** rows 4 and 6, as read paths first. A command from Slack or Telegram may only ask, and must pass the tool bus's approval tiers.
4. **Last:** row 10, the desktop and screen infrastructure.

Nothing in this register changes runtime behaviour. Each build step above adds its own gate test and `GATE_EVIDENCE` row when it lands.
