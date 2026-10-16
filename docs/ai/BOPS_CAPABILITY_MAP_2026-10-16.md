# Bops-to-HOPEFX capability map and Arena implementation queue

Date: 16 October 2026 (Africa/Lagos).
HOPEFX source baseline: `arena/340fc2bc-hopefx-ai-trading`, `f7c2cf580227c39ceadd053a42472c80ae0c44ba`.
Bops source baseline: `62c7f98d8873707cf792ee518e06868d4f622cde`.
Status: source-based comparison and proposed implementation queue, not a production parity certificate.

## Decision

HOPEFX has meaningful reusable agent infrastructure. The inspected code does not establish a Bops-equivalent complete computer-worker product. Reuse the existing routing, ToolBus, permissions, memory, jobs, events and panels; complete outcome-driven workflows instead of adding another agent-name catalogue.

The owner requested this comparison and its push to the existing Arena branch. The work packages below are actionable proposals within the existing expansion direction. Their presence here is not a claim that Arena has implemented them, that an agent has accepted an assignment, or that third-party services have been approved or provisioned.

## Evidence limits and vocabulary

**Source-confirmed** means inspected code provides the named structure or caller. **Partial** means relevant components exist but the complete Bops-like workflow was not established. **Unverified** is not a repo-wide absence claim. **Documented target** names an existing specification; **proposed extension** is an implementation task derived by this comparison.

Bops features below come from its pinned README and selected implementation files, not independent product tests. No Bops app was launched, no cloud computer provisioned and no email/phone task executed. No full HOPEFX bot, browser, live provider or capacity test ran for this comparison. Named specialists are roles, not evidence of independent persistent workers.

Bops's README says Free/Pro bots share one computer and Max offers up to three. Do not repeat the inaccurate idea that every Bops bot necessarily has its own dedicated computer. Its README also marks WhatsApp and a real phone driven by each bot as future work; these are not baseline shipped capabilities.

## Capability-by-capability map

| Bops capability | HOPEFX current source evidence | Existing document coverage | Arena implementation / proof needed |
|---|---|---|---|
| Main bot delegates to specialists | Partial: `ai/agent/orchestrator.py`, `runtime.py`, department registry, graph/bus and scheduled sweep. Ordinary chat planner offers a narrower read-only tool set. | Expansion F2: supervise a multi-agent research mission; shared invocation/results and lifecycle contracts. | BP-01: prove request → correct specialist assignments → bounded execution → scoped results → user answer. No unrestricted writes. |
| Bots operate cloud desktops | No equivalent complete provision-and-control flow established. Process isolation and device/job gateways are different capabilities. | Expansion §6 governed workers and §8.2 external connectors are relevant architecture, not an explicit released desktop service. | BP-02, proposed extension: reviewed computer provider adapter, session lifecycle, account isolation and bounded operations. Choose provider before integration; no automatic Orgo purchase. |
| Watch live screens, take over, hand back | Panel/vision/device foundations exist; no complete remote-desktop takeover and resume workflow established. | Expansion F2 supervision, §7 interaction and §8 external workflows provide broad coverage. | BP-02: define and prototype observe/pause/takeover/resume, lock agent input during human ownership, test disconnect/reconnect and stale sessions. Major UI needs repo approval workflow. |
| Use connected third-party apps | Partial: ToolBus, adapter broker and reviewed catalogue exist. The inspected `ai/capabilities/catalog.py` contains an Ahmia reference-only entry; it is not a broad execution catalogue. Broker connectors elsewhere are not this app catalogue. | EXT-041..045 explicitly cover connector availability, scoped reads/subscriptions, governed writes, quota and provenance. | BP-03: implement a small selected connector set; per-user OAuth/accounts, scope, revocation, typed operations and outcome reconciliation. An upstream catalogue size is not installed capability count. |
| Ask before consequential actions | Source-confirmed foundations: ToolBus and durable parameter/requester/scope-bound approval contracts. Ordinary chat rejects mutating tools. | Expansion §6.2 and EXT-043/107. | BP-03: demonstrate actual connector dispatch only after exact approval; deny changed parameters, expiry, replay and revocation. Preserve stronger existing trading protections. |
| Persistent memory across channels | Partial: operator/session conversation writers and memory tiers exist. Cross-channel identity continuity is not established. | Expansion §3 memory inventory and shared result/context contracts; Group 1 persistent intelligence specification. | BP-04: map verified identities to one authorised workspace, test retention, deletion and correct recall across chosen channels; never merge users by name alone. |
| Email a bot a task and receive results | Platform email facilities do not establish a dedicated AI-worker mailbox. Equivalent complete workflow not found in inspected paths. | General external connector direction covers parts; dedicated bot inbox provisioning/intake requires an explicit extension. | BP-05: verified sender, inbound signature checks, threading, attachments, duplicate delivery, prompt-injection handling and permissioned outbound replies. |
| Give a bot a phone number; SMS/calls | Browser voice/STT/TTS and voice-policy reporting are not telephone provisioning or SMS. Telephone task execution remains unverified. | General multimodal direction and EXT-055 do not themselves implement a phone channel. Dedicated telephony is a proposed extension. | BP-06: provider/number choice, caller verification, signed events, live interruption/handoff, consent/retention, task/result delivery and costs. |
| Slack/Telegram/Discord task channels | Telegram command controller has startup wiring. Discord implementation is a signal-posting webhook. Neither proves general conversational multi-channel delegation. Slack task intake was not established here. | Expansion external integrations and shared task contracts provide broad scope. | BP-04: choose a first channel; verify user/workspace identity, message deduplication, task linkage and same-channel result delivery. Distinguish signals/commands from AI-worker conversations. |
| Routines, reminders and screen watches | Partial: watchers, event-trigger queues/dispatcher and startup wiring exist. Watcher observations produce proposals; they do not directly grant execution authority. | EXT-036..040 monitoring/attention and F1/F3 workflows; §6 live observation contract. | BP-07: prove a user-defined supported watch/routine from registration through restart, trigger, authorised task and result; apply cooldown, expiry, missed-event and failure policies. Arbitrary desktop-screen watching is separate. |
| Local Mac browser/apps and login vault | A personal developer agent SDK exists under tooling; it is explicitly outside product runtime. No equivalent product desktop bridge and login-vault flow established. | General device/connector architecture is relevant; local desktop control and secret handling need their own explicit product contract. | BP-08, proposed extension: opt-in local companion, capability negotiation, revocation and audited scoped control. Never expose credentials to a model or reuse a developer tool as a customer runtime. |
| In-chat files, images and generated outputs | Media panels and source validation exist. ManimGX validator/supervisor are staged with no real worker or production caller. | EXT-046..059, F6, and `docs/ai/MANIMGX_AGENT_HANDOFF.md`. | BP-09: real authorised generation job → protected artifact → preview/playback/export. Label illustrative data; prove cancel/failure; retain narration/3D backlog. |
| Cost, quotas and usage | Budget/quota and job/kit foundations exist; whole external-task cost and capacity proof remains open. | EXT-044 and §6 invocation budgets/capacity. | BP-10: reserve/reconcile actual provider use, enforce limits across workers and retries, show unavailable measurements honestly. |
| Supervision and recovery | Operator workspaces, jobs, private progress events and audit boundaries exist. End-to-end failover/ownership correctness must be demonstrated for each new worker. | Expansion F2/F3, lifecycle contracts and resilience work. | BP-10: multi-user isolation, live state, restart, lease expiry, cancellation propagation and ambiguous-outcome recovery; load-test before capacity claims. |

## What is actually planned, versus newly specified here

The existing expansion mandate explicitly requires external connector lifecycle and governed writes (EXT-041..045), monitoring (EXT-036..040), media workflows (EXT-046..059), mission supervision (F2), and recovery (F3). These are already architectural/backlog scope; do not duplicate their mechanisms.

A bot-owned email inbox, telephone provisioning, remote desktop provisioning/takeover and a customer local-desktop companion are more specific than those general requirements. This comparison proposes BP-02/05/06/08 to make their scope concrete. Do not claim that generic “voice”, “devices” or “connectors” text proves those complete flows were already built or precisely specified.

Older `docs/audit/AI_CORE_REMAINING.md` describes several agents and orchestration as unbuilt, conflicting with current code and later plans. Reconcile such statements against HEAD. This document does not close backlog items based on source presence alone.

## Recommended delivery order

1. **BP-01 + BP-10:** prove a single existing internal read-only research mission with ownership, progress, evidence and recoverable results. Establish the measurement baseline.
2. **BP-03:** implement one useful external connector and its approval/revocation/outcome flow. Keep authority separate from availability.
3. **BP-04 + BP-07:** one selected messaging channel, shared verified identity, persistent task context and one supported routine/watch.
4. **BP-02:** cloud computer operations, observable sessions and human takeover after the reviewed provider and prototype contracts are settled.
5. **BP-05/06/08:** email, telephony and local-desktop companion as separately scoped integrations, with provider/credential/cost decisions when needed.
6. **BP-09:** continue the already committed animation handoff in parallel only where ownership and shared interfaces are clear; the recommendation above does not cancel or erase that authorised work.

Before any work package is marked complete, require a real normal-path demonstration plus unauthorised/wrong-user denial, unavailable provider, timeout/cancel, duplicate delivery/retry and restart tests applicable to that flow. A video panel is not a generator; an email sender is not an agent mailbox; STT/TTS is not telephony; a scheduled function is not arbitrary user automation; a named role is not a running worker.

## Arena handover contract

Continue on the owner's existing working branch from current HEAD; preserve newer changes and completed repairs. Read repo instructions and relevant skills. Reuse the existing canonical systems. Add per-package acceptance cases and map them to production callers, tests, actual provider evidence and remaining gaps.

This comparison authorises no live trading, production deployment, paid-provider activation, account provisioning or external messages. Prepare concrete reviewable proposals where those decisions are required. Do not ask for the same implementation authorization again; stop only at a genuine missing decision/credential/authority boundary.

Report implementation, reachability, dependency availability, authorisation and runtime proof separately. Push code with accurate tests/docs and exact verification limits. Do not publish a Bops-parity percentage or a user-capacity claim from this matrix.

## Primary source references

### Bops, pinned source

- [README and documented product scope](https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/README.md)
- [Computer task runner](https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/lib/server/computer-task.ts)
- [Connected apps and account permissions](https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/lib/server/composio.ts)
- [Owner email verification](https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/lib/server/owner-email.ts)
- [Screen reading and intervention detection](https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/lib/server/screen-watch.ts)

Bops's README describes FSL-1.1-ALv2 terms and a restriction on competing offerings before each version's future licence conversion. This comparison uses Bops as a behavior reference and copies no Bops implementation code. Any proposed reuse requires review of the actual applicable licence and bundled components.

### HOPEFX, pinned source

- [Department registry](../../ai/departments/__init__.py)
- [Read-only orchestration runtime](../../ai/agent/runtime.py)
- [Chat tool boundary](../../ai/assistant/agentic.py)
- [Conversation memory writers](../../ai/memory/conversation.py)
- [ToolBus](../../ai/tools/bus.py)
- [Adapter catalogue](../../ai/capabilities/catalog.py)
- [Triggered task dispatcher](../../ai/jobs/triggered.py)
- [Observation-only watchers](../../ai/awareness/watchers.py)
- [Startup wiring](../../core/startup_factories.py)
- [Telegram controller](../../notifications/telegram_bot.py)
- [Discord signal webhook](../../notifications/discord_bot.py)
- [Existing expansion mandate](../../audit-2026-10/HOPEFX_INSTITUTIONAL_AI_HUB_EXPANSION_2026-10-13.md)
- [Animation continuation](MANIMGX_AGENT_HANDOFF.md)

Repository-relative references resolve against this document's containing revision. The source baseline above fixes the inspection point; subsequent changes must be rechecked.
