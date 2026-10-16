# HOPEFX adaptive model router and warm inference pools
Research and implementation design — 16 October 2026

## Recommendation

Extend HOPEFX's existing gateway into a quality-constrained, latency-aware router. Discover approved local/hosted models, keep a selected useful subset ready, and route each request to a healthy eligible model using measured task quality, queue/load and expected response time. Do not run every model for every prompt or keep every model in GPU memory.

This is a design, not an implementation or a diagnosis of the deployed server. No server hardware, real Ollama service or multi-user benchmark was available. Existing HOPEFX source was inspected at 4ef048bb3b290b5705f3d368202dffced553735a.

Research method: Exa searches requested 15 results across three workstreams: Ollama residency/concurrency; inference serving optimisations; and quality/performance routing. Follow-up extraction covered primary documentation and original project sources. Search slots are not 15 independently validated findings. One SGLang scheduler URL failed; the project overview was retrieved instead. No vendor benchmark was reproduced.

## What “milliseconds” can mean

Separate router overhead, admission/queue wait, network, cold loading, prompt processing, first generated token, output generation and first audible speech. A warm model avoids reload time; it still needs to process the request and generate an answer.

A proposed engineering target is p95 routing overhead below 20 ms within the same deployment, excluding remote probes/model work, to be measured rather than claimed. No universal first-token or full-answer guarantee is justified before benchmarking the actual hardware, models, context lengths and traffic. Exact safe cache hits and deterministic app operations can avoid a generation call; complex fresh reasoning generally cannot.

vLLM documents distinct first-token, inter-token, prefill/decode and end-to-end metrics. Its prefix cache accelerates repeated input processing, not output-token generation. [Metrics](https://docs.vllm.ai/en/latest/design/metrics/) · [Prefix cache limitations](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/)

For voice, measure utterance endpoint to first token and first audible speech separately. Streaming text followed by a whole-answer TTS download still leaves a voice delay. Sentence/audio streaming and interruption need their own measured implementation; acknowledgments cannot disguise unfinished work.

## What HOPEFX already has

The existing ai/gateway/client.py provides routing, budgets, fallback, cache and audit, and has an overall request deadline rather than a fresh full timeout per fallback. ai/gateway/chain.py defines reasoning/fast/vision/embedding chains and policy-controlled local participation. ai/gateway/adapters.py supports Ollama streaming and capability checks. ai/assistant/service.py exposes a streaming path. These must be extended, not duplicated or described as absent.

The inspected reasoning defaults prioritise heavier providers/models. A fast route exists; its appropriateness must be selected per task. Configuration strings are not proof that named provider models are available to the account.

Ollama generation requests currently carry model, prompt, stream and optional images, without explicit per-request keep_alive or options. This does not mean the server has no defaults. The adapter retains token counts but not the detailed load/prompt/decode timing fields in its result. Measure before changing residency, context, output limits or routing.

Primary source baseline: [gateway](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/tree/4ef048bb3b290b5705f3d368202dffced553735a/ai/gateway) · [assistant service](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/4ef048bb3b290b5705f3d368202dffced553735a/ai/assistant/service.py)

## Architecture

All user-facing generative AI requests should enter the same governed gateway. Underlying market-data, accounting and trading safety remain with their canonical owners. An LLM router must not become the trading execution or signal-risk engine.

1. Authenticate and apply tenant/role, egress, tool, data, quota and budget policy.
2. Classify task requirements with bounded rules initially: conversation, reasoning, coding, research, vision, embeddings, speech and structured/tool output. Do not spend a slow LLM call just to route a greeting.
3. Resolve an approved model/deployment registry with verified capability, version, context/token limits, privacy location, licence/account access and quality-evaluation status.
4. Read a fresh-enough cached health/load/residency snapshot. Background probes must be bounded, jittered and contain no user data; do not synchronously query every provider before every turn.
5. Filter candidates by capability, quality floor, policy, budget, healthy capacity and request deadline.
6. Choose the predicted best eligible deployment, reserve capacity atomically, and stream its governed output. Retain one request/utterance identity through cancellation and delivery.
7. Record actual latency, usage, error/refusal, selected model/version, quality feedback and route reason. Release reservations reliably. Use bounded fallback only for eligible failures.

Separate the control plane (registry, policy, observations, evaluations and warm-pool placement) from the serving data plane (admission, selected model call, streaming and completion). Neither requires a second permission system.

## Routing objective: fastest qualified model

Use quality as an eligibility constraint, not a small score a fast model can outweigh. Quality estimates come from held-out HOPEFX task evaluations, not model self-confidence, parameter count or “uncensored” branding.

For eligible models, estimate:
- voice/interactive: queue + cold-load + network + prompt processing + first-token latency;
- completion jobs: those stages plus expected output tokens divided by measured generation throughput.

Use task/context/output-length buckets, recent observations, sample counts, tail latency, timeouts and failure rate. A tiny fast-response average from easy tasks is not a predictor for a long document. Unknown measurements remain unknown; use a conservative reviewed baseline and controlled canaries. Preserve session affinity where useful for context/cache continuity, with an explicit policy for failover. Add hysteresis/randomisation among near-equal candidates to prevent all workers stampeding the formerly fastest endpoint.

LiteLLM documents latency-aware and least-busy deployment routing, cooldowns and limits. Its default recommendation is not universally latency-based; evaluate strategy under the intended workload. RouteLLM supplies original quality/cost routing methods and evaluation infrastructure; its published benchmark results are not HOPEFX performance and do not guarantee generalisation. [LiteLLM routing](https://docs.litellm.ai/docs/routing) · [RouteLLM](https://github.com/lm-sys/RouteLLM)

## Warm pools and serving choices

Begin with the existing Ollama path and a small approved resident set sized to actual RAM/VRAM and KV-cache demand. Keep the frequently used fast model warm; retain or load specialised models according to observed demand. Warm-up must have concurrency/memory limits and readiness confirmation. Idle models need not continuously generate answers to remain ready.

Ollama supports keep_alive, loaded-model inspection and concurrent requests within memory limits. Increased parallel contexts consume additional memory; insufficient memory can cause queuing/unloading. Use /api/tags for installed inventory, /api/ps for residency and /api/show for capabilities. Installed, resident, healthy and qualified are different states. [FAQ](https://docs.ollama.com/faq) · [Running models](https://docs.ollama.com/api/ps) · [Generation request/timings](https://docs.ollama.com/api/generate)

For sustained GPU multi-user service, benchmark vLLM or SGLang as alternative supported inference backends rather than stacking every serving engine. Evaluate model/hardware compatibility, quantisation, continuous batching, prefix-cache isolation and scheduler behavior. vLLM chunked prefill balances prefill and decode; excessive concurrency, insufficient KV cache and preemption can worsen tails. SGLang documents a serving runtime with RadixAttention/prefix caching; no relative speed superiority is established by this review. [vLLM tuning](https://docs.vllm.ai/en/latest/configuration/optimization/) · [SGLang](https://docs.sglang.ai/)

A hosted model is an endpoint with account/quota limits, not a model whose weights HOPEFX can keep warm. Antigravity is a separate agent service: an eligible job/adapter integration, not an Ollama model or automatic low-latency chat replacement. Do not silently enable accounts, paid warm capacity, downloads or extra external data egress.

## Cache, feedback and racing controls

Start with scoped exact-response caching where content is reusable and fresh, plus supported prefix caching for computation reuse. Key response caches by authenticated scope, relevant history/tool/data state, model/configuration and freshness policy. Never reuse another user's private balance or stale trading decision; do not initially enable semantic caching for actions or personalised/live financial answers.

Prefix caches reuse intermediate computation, not completed answer authority. Review tenant isolation and side-channel exposure before sharing across users. LiteLLM's cache documentation distinguishes exact and semantic caching and explicitly cautions about agentic traffic. [Caching](https://docs.litellm.ai/docs/proxy/caching)

Do not broadcast every prompt to all models and take the first token or answer. That spends extra resources, can increase contention and expose data to unnecessary providers. If selective hedging is later justified, permit it only for approved stateless read-only generation under a shared budget/deadline; validate the winning result and cancel losers as far as the provider supports. Never race tool side effects, orders, payments or approvals.

Collect helpfulness/correction/task-outcome feedback with provenance and privacy controls. A user rating is useful but not objective correctness. Evaluate candidate routing offline, then shadow/canary it; do not immediately let unreviewed feedback alter authority or production routes. An abstention/refusal is not automatically a quality failure.

## Implementation sequence and acceptance

A. Baseline: instrument gateway receipt, policy/routing, queue, provider start, first token, last token, tool time, TTS start, first audio and cancellation completion. Retain Ollama load/prompt/decode fields when present. Redact prompts/secrets. Benchmark cold/warm cases and report p50/p95/p99 with sample counts.

B. Registry and readiness: reconcile current configured models with installed/accessible inventory. Record task-specific evaluation, capability, residency, location, health and bounds. Existing providers/adapters remain canonical; unsupported models fail explicitly.

C. Router: select between a measured fast and stronger approved model, enforcing quality/policy before latency. Add atomic capacity reservations across API workers, queue expiry, backpressure and bounded fallback with the existing overall deadline. Preserve tool/risk/budget refusals without laundering them into another provider.

D. Warm-pool manager: add bounded approved residency policies and readiness checks. Test memory pressure, eviction, failed loading, GPU/CPU fallback and overload. Keep queues for interactive and background workloads from starving either class.

E. Stream end to end: ensure the real UI consumes partials and speech can start on safe stable segments, stop on interruption and never revive stale audio/head state. Do not claim streamed speech merely because token streaming exists.

F. Evaluate and release: compare static-chain versus adaptive routing on the same tasks, hardware and offered load. Include short/long prompts, supported modalities, tools, multilingual input, privacy constraints, stale/unavailable metrics, wrong-user access, provider failure, rate limits, cancel/restart and load spikes. Report correctness and supported completion, not speed alone. Avoid an online judge call on every latency-critical response unless its cost is explicitly accepted.

Start with representative concurrency levels such as 1, 5, 10 and 20 if the hardware can support them; these are test points, not promised capacity. Choose final SLOs and model pool only after the baseline. Preserve production/live-trading restrictions, repository TDD, independent review and gate-evidence requirements. A successful routing unit test is not proof of millisecond end-to-end generation.

## Inputs required before a deployment recommendation

Actual CPU/GPU model, VRAM/RAM, host region and provider endpoints; installed model tags/quantisations; supported context/output lengths; current request traces; simultaneous users and tokens/second workload; privacy/egress and spending limits. These are needed to choose capacity, not to begin code-level instrumentation.

No activation, model download, deployment, new dependency installation or repository edit was performed for this research.



## Owner-approved deployment scope: hybrid local and hosted inference

Both modes must work independently and together:

| Mode | Placement | Required behavior |
|---|---|---|
| Hosted only | HOPEFX on a CPU VPS; approved external model APIs | No local model required; credentials/egress/budget/readiness determine eligibility. |
| Local only | HOPEFX and Ollama on a suitable VPS/GPU host, or a private separate model host | No prompt/image/tool context may reach hosted providers, including fallbacks, routing classifiers, evaluators and embeddings. |
| Hybrid | HOPEFX on VPS; local/private inference plus approved hosted APIs | Choose only among policy-eligible endpoints. Local-first, hosted-first and adaptive preferences must not bypass mandatory privacy constraints. |
| Multiple inference hosts | Application replicas plus approved private GPU workers/API endpoints | Shared admission/budget state, health snapshots and tenant isolation; do not multiply effective limits per API process. |

“Local” means the approved deployment/data boundary, not simply a provider name. A remote GPU service needs explicit location/trust/egress classification. An arbitrary endpoint labelled Ollama is not automatically private. Keep endpoint registration server-owned, validate scheme/host/redirect behavior and prevent model/user-supplied URLs from becoming a network-fetch primitive.

The CPU VPS runs application/API, WebSocket/event delivery and workers; PostgreSQL and Redis can be separate managed/private services. Keep model-serving resources isolated from financial/execution services so model loading cannot exhaust the trading process. A GPU server is optional for hosted-only deployment, but self-hosted capacity must be sized from the actual model weights, quantisation, context/KV cache, concurrency and operating headroom.

No vendor, server size, monthly spend, GPU allocation, user capacity or latency attainment is selected by this document. Do not deploy production or activate billing while implementing the guide.

## Executable implementation contract

### AM-01 — Extend canonical interfaces first

Inspect current HEAD and map every AI entry point: Hub chat, ordinary chat, support, strategy generation, research agents, vision, embeddings and speech. Identify callers that already reach GatewayClient versus direct-provider paths. Reconcile exceptions; do not move modality-specific APIs through a text-only adapter.

Preserve existing ModelRequest/response compatibility. Add optional versioned request requirements without silently changing callers: task class, supported modalities/structured/tool output, context/output budgets, latency/deadline preference and data policy. Authenticated identity, resource scope, budget and authority remain server-owned. Legacy callers retain safe configured behavior until explicitly migrated.

Return chosen provider/model/deployment/version, route reason, metric freshness/sample count, cache/residency state and measured timing where available. Do not expose keys, raw hidden prompts or internal reasoning. Attribution must remain correct through fallback.

### AM-02 — Approved registry, discovery and lifecycle

Keep one canonical registry integrated with existing vendor/configuration and capability owners. Distinguish discovered, approved, installed, loaded/resident, healthy, task-qualified, authorised and active. Discovery must not download/execute/activate anything.

Local inventory: query the registered Ollama host's /api/tags, /api/ps and /api/show using bounded timeouts and approved network configuration. Track tag plus immutable digest when available. Refresh capabilities when endpoint/model/digest/version changes; a cache keyed only by a model name can confuse different servers. Hosted inventory: reconcile provider/account-accessible model identifiers with documented adapters; a configured string or API key is not readiness proof.

Store capability and task-evaluation records for text, vision, tools/structured output, embedding dimensions and speech as applicable. Not every Ollama model supports every operation. Treat community “uncensored” labels as descriptive metadata, not approval, capability or quality certification. Check model provenance/licence and evaluate candidates before routing real traffic.

Use states such as candidate → evaluated → canary → active → draining → retired, with operator-controlled promotion/rollback and audit. Never auto-promote a newly discovered model or provider.

### AM-03 — Timing and feedback schema

Use monotonic durations within a process and correlation IDs across services. Do not subtract unsynchronised host clocks to invent stage latency. Measure:
- request acceptance/policy/routing duration;
- admission and model queue wait;
- cold loading, input/prefill and decode durations where reported;
- request-to-first-token, inter-chunk/token timing and complete-response latency;
- each tool/retrieval hop and fallback attempt;
- speech endpoint/transcription, synthesis preparation and first actual audio;
- cancellation request-to-observed stop and unresolved provider outcome;
- errors, refusals, drops, timeouts, tokens, usage/cost and cache hits.

Record bucket/context size, model/digest/quantisation, hardware class, endpoint region and offered load. Report p50/p95/p99 and sample counts; retain censored/time-out observations rather than averaging only successes. Missing provider timing stays null/unmeasured. Distinguish local compute expense from zero hosted-provider invoice cost.

Collect explicit ratings/corrections and objectively checked task outcomes under privacy/retention policy. Do not log full sensitive prompts by default. Do not equate fast, agreeable, low-refusal or high-rated with correct. Keep quality/route updates reviewed and reversible.

### AM-04 — Quality-constrained latency router

Apply hard filters before scoring: tenant/role, data/egress, task capability, quality threshold, context limits, account access, health, capacity, cost and time remaining. Unknown required eligibility refuses or follows an approved conservative policy; it never becomes implicitly eligible.

Start with deterministic routing rules and measured task profiles. Only later evaluate a learned router. Keep classifiers small/bounded; never require a heavyweight model round trip for every simple request. Choose the objective by task: first audio for conversation, complete-response deadline for a report, correct format/dimensions for a machine consumer.

Balance recent latency with queue depth, warm/cold status, uncertainty, failures and remaining provider quotas. Preserve quality floors regardless of speed. Add session affinity/hysteresis where useful and fair sampling among near-equivalent candidates. A single fastest endpoint must not receive an unbounded surge.

Share capacity reservations atomically across application replicas; expire and reconcile abandoned reservations with owner fencing. Decide explicitly how failure of shared admission/budget state behaves. Anything involving spending or protected data must fail closed if required authority/budget cannot be established.

### AM-05 — Residency and warm-pool controller

Configure an operator-approved resident set that fits measured memory with headroom. For Ollama, use bounded preloading and keep_alive according to its current API/server version; verify residency separately with /api/ps. Do not repeatedly feed every model prompts or fill output queues as a “warm-up”.

Separate control-plane health checks from costly synthetic quality checks. Jitter refreshes and enforce load/download/warm-up concurrency ceilings. Do not duplicate warm-up across replicas; coordinate ownership or use the inference service as the residency owner. A failed probe must not evict healthy work or restart the host in a loop.

Use demand and cooldown/hysteresis to avoid load/unload thrashing. Idle eviction, rolling upgrades and failed loading must leave an honest available/unavailable state. Explicitly test CPU fallback and OOM pressure; do not silently certify a partly CPU-loaded model as meeting a GPU latency target.

### AM-06 — Serving and resource isolation

Begin with existing Ollama unless measured requirements justify another serving backend. Compare Ollama against one appropriate vLLM or SGLang deployment on equivalent supported models/hardware. Check wire/API/model compatibility before treating a server as drop-in compatible.

Tune request concurrency, context/output limits, KV-cache allocation and batching under realistic arrivals. Larger batches can improve throughput and worsen individual response time. Validate any speculative decoding/quantisation change for supported models, memory, output correctness and actual gains; it is an optional optimisation, not the initial design requirement.

Keep background evaluation/retraining/media jobs from starving conversational service or critical platform monitoring. Queue priorities must preserve bounded waiting for lower-priority work. Scaling needs readiness, draining, resource limits and rollback, not just increasing worker count.

### AM-07 — Cache correctness and streaming

Retain existing gateway cache and policy. Exact response cache keys must include authorised scope plus relevant conversation, tool/data version, model/configuration and freshness. Do not share personalised results across users, cache action success as if it were current state, or bypass quotas/audit requirements on a hit. Live price/account/risk answers need current canonical evidence.

Prefix/KV caches and response caches are different mechanisms. Configure isolation before sharing computation across tenants. Semantic-response caching is not part of the initial action/financial path.

Stream text to the actual UI and safe stable speech segments to actual playback. Capture first-byte/first-token/first-audio independently. Prevent duplicate/missing speech at chunk boundaries; stop and invalidate all stale generation/audio/head events on interruption. Keep transcript/captions accessible and identify partial output after failure. The committed voice ownership fix is a starting control, not proof of this full streaming flow.

### AM-08 — Fallback, failure and retry rules

Reuse the existing overall request deadline. Compute remaining time for every attempt, include queue/backoff, and cap attempts. Retry only eligible transport/capacity failures. Never fall back around privacy, authorisation, guardrail, hard budget or trading-risk refusal.

A local-only request stays local even if every local model fails. Return an actionable unavailable result. If no qualified model can meet the request, offer a clearly identified slower/asynchronous option where appropriate; do not silently downgrade quality.

Do not replay a tool/financial/external side effect when replacing a model or retrying after ambiguous completion. Use existing idempotency and reconciliation owners. A partial streamed answer is not a complete result; do not splice contradictory provider outputs without a designed handoff.

### AM-09 — Administrative controls

Superadmin controls should expose approved models/endpoints, task qualifications, configured preferences, residency, load, latency distributions, costs and explicit unknowns. Provide canary/promote/drain/rollback and diagnostic views through existing settings/policy mechanisms. Only trusted roles may register endpoints or alter privacy/budget ceilings. Never render API secrets in the model list.

Controls distinguish configured, available, permitted, selected and serving. Record why a route was chosen and which constraints excluded alternatives. Failed storage or failed measurements must not appear as an empty healthy list or successful configuration change.

### AM-10 — Verification matrix and rollout

| Stage | Deliverable | Evidence required |
|---|---|---|
| 0: baseline | Traces and server/model inventory | Real short/long cold/warm requests with first-token/audio and full latency, hardware/context details and sample counts |
| 1: registry | Versioned approved capability/readiness records | Unsupported model, endpoint switch, changed digest, missing credentials and stale health tested |
| 2: router shadow | Eligibility and predicted selection without changing live serving | Decisions compared with actual outcomes; no duplicated paid model calls unless separately approved |
| 3: bounded canary | Small approved task class uses adaptive selection | Quality non-regression, scoped cache/approval tests, budgets/deadline/cancel behavior, rollback exercised |
| 4: warm pool | Coordinated residency and bounded admission | Memory pressure, load/unload failure, replica restart, overload and starvation tests |
| 5: voice/UI | First real audio, head/caption sync and stop | Browser/device playback/interruption evidence; no cancelled or late response revival |
| 6: capacity | Deployment-specific service objectives | Fixed workload, offered load, concurrency, tail latency, errors, quality and cost; no invented capacity |
| 7: expanded tasks | Additional models/modalities/providers | Per-task qualification and actual contract tests; preserve existing safety/authority |

Suggested starting load-test points are 1/5/10/20 concurrent requests when resources permit, followed by measured capacity exploration. Include mixed prompt lengths, long outputs, cold start, steady state, bursts, disconnected users, provider quota exhaustion, circuit cooldown, missing Redis, expired metrics and worker death.

For each change follow repository TDD, meaningful control-defect injection, independent review, documentation consistency and actual execution evidence. Tests must show local-only traffic cannot egress; unqualified models cannot win by speed; wrong-user cache/artifact access fails; simultaneous replicas cannot overspend/reserve the same capacity; cancellation does not publish a late result; and rollback restores known configuration.

Choose acceptance thresholds for task correctness and latency after baseline and owner service objectives are established. The sub-20-ms router overhead is a proposed experiment target, not a shipped SLO. None of the implementation stages above is marked complete by this document.

## Operator runbook for the agents

### Read-only discovery on the actual inference host

Run these on the host that actually runs Ollama, or replace loopback only with its approved private address. Loopback on the app VPS is not the separate GPU host.

```bash
ollama --version
ollama list
ollama ps
curl --fail --max-time 5 http://127.0.0.1:11434/api/tags
curl --fail --max-time 5 http://127.0.0.1:11434/api/ps
```

Record CPU/RAM and, where supported, GPU inventory (for NVIDIA, `nvidia-smi`). Never interpret a missing command as absence of all GPUs; other vendors/platforms use different tooling. Record actual model tag/digest, quantisation, context and placement. Sanitize hostnames and keep credentials private.

For an installed, approved local model, make one deliberately bounded non-sensitive test request using its actual tag, then compare repeated warm requests. Read model capabilities first and use generation settings supported by that installed server/model; avoid an unbounded default response. Retain final reported loading/prompt/decode timings. Probe/benchmark work consumes compute and must remain bounded; do not download all models as part of discovery.

Use existing authenticated HOPEFX diagnostic/status surfaces as the real caller. Never ask the user to paste API keys into chat or print their environment. Access/configuration and paid API calls require the appropriate approved environment and budget.

### Deployment preparation

- Keep PostgreSQL/Redis and inference endpoints private; expose only the intended authenticated application entry point. Do not publish Ollama's port directly to the internet.
- Use the existing secret store/private environment configuration, TLS/private networking and server-side egress allowlist. For a non-loopback private Ollama host, inspect the current `OLLAMA_LOCAL_ONLY_HOSTS` policy before changing it.
- Prefer provider-neutral interfaces. Hosted keys remain on the server; local privacy restrictions apply across routing, retrieval, embeddings, evaluators, tracing and speech.
- Pin versions and model identity in deployment manifests; add readiness, draining, resource ceilings, monitoring and recovery instructions before rollout.
- Measure before/after on the same workload. Keep per-provider billed use distinct from local infrastructure expense.
- Do not activate live trading, change the signal/risk model or loosen risk gates while optimising generative AI latency.

### Exact continuation instructions

Continue from the latest owner-designated Arena HEAD, not the research baseline. Read AGENTS.md, CLAUDE.md, the constitution, flow-by-flow and relevant testing/security skills. Preserve all completed work and existing live/egress/approval gates.

Start at AM-03 instrumentation and AM-02 inventory; these do not need a final GPU purchase decision. Produce the baseline evidence, then implement AM-04 behind a reviewed configuration switch with unchanged safe legacy behavior. Proceed through the matrix only with actual proof; record blocked environment/provider/device tasks with exact commands/setup needed and an explicit unverified status.

Run affected gateway/chain/adapters/cache/budget/assistant/voice tests plus applicable repository lint, type, security, doc and integration checks. Discover actual test filenames in the current tree rather than inventing a successful command. Include multi-worker and real-provider smoke tests only in the approved environment. Do not claim mock adapter tests prove real inference latency.

Keep paid provider account activation, production deployment and hardware procurement separate from code changes. The owner approved documentation and preparation here, not unrestricted spending or deployment. Report exact branch/commit, changed callers, executed results, measured task quality/speed, remaining limitations and rollback plan.

## Related handoffs

- `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md`: voice lifecycle, animated gold head and cross-page interaction.
- `docs/ai/BOPS_CAPABILITY_MAP_2026-10-16.md`: agent coordination and external work packages.
- `docs/ai/MANIMGX_AGENT_HANDOFF.md`: isolated media renderer, not model serving.
- `docs/AI_PROVIDER.md`: current provider configuration and safe activation rules.

This is a documentation-only design. Existing research statements about no repository edits describe the research stage before this guide's documentation commit; they must not be read as claiming that no documentation was subsequently pushed.
