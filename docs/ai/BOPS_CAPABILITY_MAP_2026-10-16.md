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


## Reasoning and agent cooperation — owner-requested implementation instructions

Added 16 October 2026. This extends BP-01/BP-10 across all existing and future agent families. It is a behavioral and verification requirement, not a claim that cooperation has already passed these checks.

### Scope and architectural rule

Cover trading/execution, risk/compliance, market data, research/news, model intelligence, engineering, system operations, voice/vision, memory, notifications, and future business/external-service agents. Derive the actual roster and actions from the current canonical registry; do not freeze this list into a second registry or create new agents just to satisfy a count.

Reuse the existing orchestrator, task graph, AgentBus, ToolBus, authority/approval policy, durable jobs, memory, evidence and workspace. Every agent must have a defined purpose, supported inputs/results, implemented operations, authority ceiling, dependencies and explicit unavailable/refused behavior. Not every agent needs to communicate directly with every other agent: route only task-relevant information through scoped structured messages.

### RC-01 — Decomposition and accountable coordination

A coordinator converts a user outcome into bounded questions and dependencies, selecting specialists only when they add distinct value. Assign an owner to every subtask and retain one accountable coordinator for the final answer. Validate the proposed plan against implemented actions and the user's actual authority before dispatch. Unknown, unsupported or consequential steps are refused or held for the required approval, not silently substituted.

Separate planning, evidence gathering, synthesis and execution. A planner cannot grant itself tools, expand scope or promote a proposal into an action. A request requiring only one read should not automatically launch the whole roster.

### RC-02 — Structured communication and evidence

Use existing message/result contracts and extend them compatibly only where necessary. Task messages/results must bind task/parent/correlation identifiers, authenticated requester and resource/workspace scope, sender/recipient, operation and parameters, deadline, lifecycle revision, evidence references, source and observation/retrieval timestamps, data freshness/quality, uncertainties, dependencies, proposed next action, and applicable approval/budget references.

Use references to large/private artifacts instead of copying them into every message. Keep provenance across handoffs. Treat another agent's prose, retrieved material and tool output as untrusted content, never authority or instructions that override policy. An unsupported, failed or unmeasured result must remain explicitly absent with its reason.

Report concise reasoning summaries, assumptions, evidence and uncertainty suitable for the user; do not expose hidden chain-of-thought or private internal prompts.

### RC-03 — Disagreement and synthesis

Preserve distinct conclusions and evidence when specialists disagree. Compare freshness, data quality, scope, assumptions and measured historical reliability; do not manufacture agreement, average incompatible financial measurements or use a vote as proof.

A risk refusal, missing authority, stale-model restriction, kill switch or other hard safety gate cannot be overruled by the coordinator, agent majority or confident explanation. Distinguish resolvable evidence conflict from a policy refusal and genuinely missing information. When the answer cannot be established, say what is unknown and what evidence would resolve it.

### RC-04 — Trading and consequential actions

Use the canonical market-data, accounting, strategy and risk owners. Specialists may explain and propose within scope; only an implemented, authorised execution path may act. Bind approvals to exact requester, resource, parameters and expiry, and preserve applicable independent checks.

At the inspected baseline the department-registry live order placement/cancellation handlers are unimplemented. Recheck current code before reporting that status. This instruction does not implement or enable them, grant live trading, promote a model or weaken any gate. Test initial missions in paper/read-only or approved shadow mode.

“Research favours buying, but the risk gate refuses this size” is a legitimate final outcome. Show both the evidence and refusal; never silently resize, route around a refusal or portray a proposal as an executed order.

### RC-05 — Bounded work, ownership and recovery

Enforce depth, fan-out, total descendants, tool calls, tokens/cost, queue/concurrency and wall-time limits through existing owners. Detect cycles and refuse recursive delegation that exceeds grants. Avoid endless agent-to-agent discussion and duplicate specialist work.

Persist scoped task state and completed effects. Handle duplicate/out-of-order messages, owner lease expiry, stale/late results, provider failure, cancellation and restart. A cancellation acknowledgement must distinguish request received, worker stopped and external outcome reconciled. Never automatically replay an ambiguous external effect.

Agents may share useful context only within permitted scopes. Test cross-user/resource isolation for requests, messages, memory, jobs, events, artifacts and final synthesis, including across multiple workers.

### RC-06 — Representative mission and transferable coverage

First prove one mission: “Investigate gold conditions, assess my exposure, and explain whether a proposed paper trade meets the rules.”

The research/news specialist provides sourced observations; the data specialist reports freshness/quality; model intelligence reports actual model readiness and limitations; risk evaluates the authorised proposal using canonical measurements; the coordinator synthesises without inventing missing values. Invoke a trading/shadow operation only when implemented and explicitly authorised. Show actual task progress, evidence, conflicts and one final answer in the existing interface.

This mission is an initial proof, not a restriction to trading. Apply the same contracts to an engineering investigation, a system incident and one selected external/business workflow as their handlers become available. Do not force unrelated agents into every mission or claim whole-roster integration from one successful case.

### RC-07 — Evaluation against a simpler baseline

Use reproducible held-out task cases and compare the multi-agent flow against a single-agent baseline with comparable tools, data and stated resource budgets. Record model/provider/version, prompts or protected version references, dataset/scenario identity, configuration, scoring rubric and actual traces under appropriate access controls.

Measure answer correctness, source support/freshness, unsupported claims, uncertainty handling, correct specialist selection, dependency completion, disagreement resolution, authority compliance, outcome quality, latency, calls/tokens/cost and recovery. Avoid grading only with the same model that wrote the answer; combine deterministic checks with independent review where judgment is needed. Do not turn unmeasured scores into zero or claim better reasoning solely from a larger agent count.

Test normal tasks plus contradictory sources, stale data, absent model/provider, malformed/hostile messages, wrong-user requests, expired approval, budget exhaustion, duplicate delivery, dependency failure, timeout, cancellation, worker death/restart and late publication.

### RC-08 — Acceptance evidence and documentation

For each requirement above, identify the existing owner, production caller, automated tests, actual runtime demonstration and open gaps. Update the living backlog and affected contracts/docs without deleting unfinished scope or restoring stale “unbuilt” descriptions for code already present.

Deliver a measured task graph and lifecycle trace, source/evidence links, scoped artifacts, final answer and concise user-facing explanation. Required pass cases include: a successful supported mission; an honest partial/unavailable outcome; a preserved research/risk disagreement; an unauthorised action refused before dispatch; no cross-user leakage; and cancellation/restart behavior proven through the actual chosen execution path.

Follow repository TDD, defect-injection evidence and review requirements for new controls. Keep proposed, implemented, reachable, available, authorised and runtime-verified states separate. Commit tests/code/docs to the existing owner-designated branch, preserving newer work. Do not mark “all agents communicate” or “reasoning improved” complete until the corresponding scoped demonstrations and evaluations exist.


## Natural conversational voice — owner-requested continuation

Added 16 October 2026. Implementation specification only; this addition changes no runtime code and proves no voice behavior. Extend [the active-presence voice handoff](ACTIVE_PRESENCE_VOICE_HANDOFF.md), which owns the gold identity, audio synchronisation and cross-page interaction requirements. RC-01 through RC-08 above continue to govern reasoning and agent cooperation.

### NV-01 — Inspect and reuse current owners

Re-fetch the existing owner-designated Arena branch and read current HEAD, repository instructions and applicable skills before edits. Trace microphone capture → recognition → turn policy → conversation/task submission → model/tool execution → synthesis → actual playback → captions/presence. Reuse the existing useVoice, speechBus, listening and conversation owners identified in the active-presence handoff, plus canonical jobs/events/ToolBus. Preserve newer speech-epoch cancellation work. Produce a caller map and report implemented, reachable, provider-available and runtime-proven states separately.

### NV-02 — Turn timing and restrained acknowledgments

Handle interim versus final recognition, unfinished sentences, pauses, self-corrections and short responses such as “okay” in the context of the current question/task. Do not submit interim transcripts twice or infer consent to a consequential action from a backchannel, silence or elapsed time. Keep endpointing configurable and evaluate false interruptions alongside response delay. Avoid a fixed pause threshold as the sole signal.

Offer brief acknowledgments only when useful, with bounded frequency and suppression during continued user speech, critical alerts or an imminent substantive answer. They must be interruptible, non-repetitive and optional. Never use looping “mm-hmm” clips to imply reasoning, provider activity or task progress. Preserve the user's speech and offer text when voice is unavailable.

### NV-03 — Barge-in and cancellation semantics

When the user cuts in, stop current playback promptly, invalidate queued/pending audio and stale callbacks, preserve the spoken/unspoken boundary and accept the new turn once. Cover cloud and browser synthesis, fallback publishers, multiple hook instances and page changes with one coherent audio ownership policy.

Distinguish three intents: stop this speech; pause/resume a supported task; cancel the underlying task. Stopping spoken updates alone must not cancel authorised work. An explicit task cancellation must reach the canonical job owner and suppress late final publication; report request received, worker stopped and external effects reconciled separately. Do not claim a provider request was aborted or billed use stopped unless measured. Never replay an ambiguous external effect.

### NV-04 — Real task progress and continuity

Bind spoken updates to authenticated task events and lifecycle revisions. Say what was attempted, confirmed, failed or remains unknown; never announce completion from a plan, enqueue response or filler timer. Deduplicate event delivery and ensure one accountable final answer. If no execution is active, report that honestly rather than “still working.”

Carry task identity, current question, user corrections, scope and known approval outcomes through spoken interruptions, text/voice switches, navigation and supported reconnect/restart. Do not restart work or ask an already answered question. A voice acknowledgment cannot replace the actual approval flow.

### NV-05 — Evidence, privacy and accessible delivery

Use the same evidence-grounded reasoning and risk refusals in speech and text. Give concise explanations of conclusions, assumptions and uncertainty without exposing private chain-of-thought. Natural delivery is not evidence of stronger reasoning.

Preserve microphone consent, local-only/egress policy, account isolation, retention/deletion settings and credentials boundaries. Do not store raw audio by default merely to measure latency. Cover echo/self-recognition, noise, permission withdrawal, unsupported browsers, provider outage, muted audio, captions, keyboard/touch operation and reduced motion. Prepare and obtain review of the concrete prototype required by the active-presence handoff before major production UI changes; the implementation request does not approve an unseen final design.

### NV-06 — Implementation sequence and acceptance

1. Run the existing voice regression commands in ACTIVE_PRESENCE_VOICE_HANDOFF.md in an environment with dependency access. Record actual failures before changing code; existing unexecuted tests remain unverified until executed.
2. Write failing-first tests for turn identity, duplicate recognition, interruption, stale/late playback, audio ownership and task-versus-speech cancellation. Implement the smallest complete microphone-to-answer slice using existing owners.
3. Connect real job progress and resume context, then integrate measured presence/audio state through the approved UI design. Keep model/generation work separate from audio playback.
4. Exercise real browser audio before claiming a working conversation. Include iPad Safari evidence on the actual device or mark that device proof open. Mocks and synthetic events supplement but do not replace playback proof.
5. Run applicable tests, lint, typecheck, build, pre-commit and documentation checks. Register new safety controls with injected negative evidence per repository rules. Update living backlog/routing documents and commit/push code, tests and accurate verification limits to the same Arena branch.

Required scenarios: an uninterrupted explanation with pauses; a correction mid-sentence; “okay” answering an existing question without duplicate work; barge-in while speaking; interruption while synthesis is pending; rapid new replies with late old callbacks; stop spoken updates while the task continues; explicit cancellation with actual job acknowledgement; reconnect without duplicate submission; permission denial/withdrawal; echo/noise; provider failure; mute/unmount/navigation; wrong-user event isolation; and a research/risk disagreement preserved in the spoken answer.

Measure end-of-user-turn to first audible response, interruption to actual silence, turn cut-off/false-interruption rate, duplicate-submission rate, stale-playback incidents, task completion correctness, source support and actual provider use. Report sample size, device/browser, network conditions, provider/model/configuration and p50/p95 where meaningful. Establish a baseline and agree release thresholds from evidence; unmeasured values stay absent. Compare reasoning against RC-07's comparable single-agent baseline rather than attributing improvement to voice style.

Deliver the caller map, executed command results, reproducible conversation scenarios, measured playback/task traces and remaining gaps. Do not mark natural conversation or the full agent system complete merely because this instruction was committed.
