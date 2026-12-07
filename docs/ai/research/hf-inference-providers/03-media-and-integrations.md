# Hugging Face Inference Providers, part 3: media tasks and agent integrations

Retrieval date: 2026-12-03. Every "read-at-source" label means the page text was fetched on that date with
`firecrawl_scrape` (markdown, main content only) and read in full for what that mode returns. Nothing here was
verified by running code: no inference endpoint was called, no token was created, read, printed or searched for,
and no code sample that touches the network was executed. Not legal advice. This document authorises nothing; it
changes no gate, no egress setting and no manifest flag.

Method limits that apply to every section (read this first):

* `onlyMainContent` drops the left sidebar and the **non-default tabs of code samples** (language, client and
  provider pickers). The text-to-image sample is shown only for Python / `huggingface_hub` / `hf-inference`; the
  speech-to-text page shows no code at all, only a provider picker ("fal", "Together AI", "+2"). The full provider
  lists behind those pickers are therefore UNVERIFIED here.
* Several pages were served from Firecrawl's cache (cached 2026-12-02 or 2026-12-03). They are as current as the
  cache, which I cannot tighten further.
* Model names, versions and prices on these pages are examples and change often. Treat all of them as a snapshot.

---

## 1. Task pages (read-at-source)

### 1.1 Text to Image — https://huggingface.co/docs/inference-providers/tasks/text-to-image

Purpose: "Generate an image based on a given text prompt."

Recommended models listed: `black-forest-labs/FLUX.1-Krea-dev`, `Qwen/Qwen-Image`, `ByteDance/Hyper-SD`. The page
points to a Hub filter (`inference=warm&pipeline_tag=text-to-image`) and an `hf models ls --warm --pipeline-tag
text-to-image --sort trending_score` command for the live list.

Sample shown (Python, `huggingface_hub.InferenceClient`, `provider="hf-inference"`, `api_key=os.environ["HF_TOKEN"]`):
`client.text_to_image("Astronaut riding a horse", model="stabilityai/stable-diffusion-3-medium-diffusers")`,
documented as returning a PIL.Image. Provider picker mentions "HF Inference API", "WaveSpeedAI", "+2" more, and
clients `huggingface_hub` / `fal_client`.

Request. Header `authorization`: "Authentication header in the form `'Bearer: hf_****'` when `hf_****` is a
personal user access token with 'Inference Providers' permission." Payload:

| Field | Type | Notes (as written) |
|---|---|---|
| `inputs` (required) | string | "The input text data (sometimes called 'prompt')" |
| `parameters` | object | container for the rest |
| `guidance_scale` | number | higher = closer to prompt; "values too high may cause saturation and other artifacts" |
| `negative_prompt` | string | "One prompt to guide what NOT to include" |
| `num_inference_steps` | integer | more steps "usually lead to a higher quality image at the expense of slower inference" |
| `width`, `height` | integer | output size in pixels |
| `scheduler` | string | "Override the scheduler with a compatible one" |
| `seed` | integer | RNG seed |

Response: `image`, type "unknown", "The generated image returned as raw bytes in the payload."

Not stated on the page: size limits, rate limits, price, safety filtering, content policy, whether a seed makes the
output reproducible across providers.

### 1.2 Text to Video — https://huggingface.co/docs/inference-providers/tasks/text-to-video

Purpose: "Generate an video based on a given text prompt." (typo is the page's own).

Recommended models: `tencent/HunyuanVideo` ("a strong model for consistent video generation") and
`Lightricks/LTX-Video-0.9.8-13B-distilled` ("Very fast model"). Sample: Python, `provider="fal-ai"`,
`client.text_to_video("A young man walking on the street", model="Wan-AI/Wan2.2-TI2V-5B")`. Provider picker: "fal",
"WaveSpeedAI".

Request payload: `inputs` (required string), `parameters` object with `num_frames` (number, "how many video frames
are generated"), `guidance_scale` (number), `negative_prompt` (**string[]**, note: an array here, a string in
text-to-image), `num_inference_steps` (integer), `seed` (integer). Same `authorization` header form as above.
Response: `video`, "returned as raw bytes in the payload."

Not stated: duration, resolution, fps, frame-count limits, price per second, queueing or latency. There is no
`width`/`height` parameter on this page.

### 1.3 Automatic Speech Recognition — https://huggingface.co/docs/inference-providers/tasks/automatic-speech-recognition

Purpose: "Automatic Speech Recognition (ASR), also known as Speech to Text (STT), is the task of transcribing a
given audio to text." Example applications named: "Transcribing a podcast", "Building a voice assistant",
"Generating subtitles for a video".

Recommended model: `openai/whisper-large-v3` ("A powerful ASR model by OpenAI"). Provider picker mentions "fal",
"Together AI", "+2".

Request. Same `authorization` header. Payload: `inputs` (required) "The input audio data as a base64-encoded string.
If no `parameters` are provided, you can also provide the audio data as a raw bytes payload." `parameters`:
`return_timestamps` (boolean), and a `generation_parameters` object carrying `temperature`, `top_k`, `top_p`,
`typical_p`, `epsilon_cutoff`, `eta_cutoff`, `max_length`, `max_new_tokens`, `min_length`, `min_new_tokens`,
`do_sample`, `early_stopping` (never / true / false), `num_beams`, `num_beam_groups`, `penalty_alpha`, `use_cache`.

Response: `text` (string, "The recognized text") and, when timestamps are on, `chunks[]` each with `text` and
`timestamp` (number[], start and end).

Not stated: maximum audio length or file size, supported languages, language-hint parameter, streaming, diarisation,
price. Because the page omits any language parameter, whether a given provider honours a language hint is UNVERIFIED.
Audio is sent to the provider, so spoken content (which could include account details) leaves the boundary; the page
says nothing about retention.

---

## 2. Integrations pages (read-at-source)

### 2.1 Integrations Overview — https://huggingface.co/docs/inference-providers/integrations/index

Claims, quoted: "Bring your own HF token and run state-of-the-art open models across dozens of providers"; "Zero
markup pricing: Get the same rates as going direct to providers"; "Single API token: One HF token for all providers
and models". The table lists "some" tools: Pi, OpenCode, Codex, Claude Code, Hermes Agent, CrewAI, NeMo Data
Designer, GitHub Copilot Chat, fast-agent, Haystack, Inspect, LangChain, LiteLLM, LlamaIndex, MacWhisper, PydanticAI,
Roo Code, smolagents, Vision Agents. Closing section "Don't See Your Tool?": a tool without explicit support "is
often still compatible via its OpenAI-compatible API. Check your tool's documentation to see if it can be pointed at
a custom endpoint."

### 2.2 Claude Code — https://huggingface.co/docs/inference-providers/integrations/claude-code

* Mechanism: "Claude Code supports custom API endpoints via environment variables. By setting `ANTHROPIC_BASE_URL`
  to the Hugging Face router and providing your HF token, all Claude Code requests are routed through Inference
  Providers." The router "accepts Claude Code's Anthropic-format requests ... for every chat model so any open model
  can back Claude Code."
* Prerequisite: HF token with the "Make calls to Inference Providers" permission.
* Option 1 (recommended on the page): `hf extensions install hf-claude`, then `hf claude` (interactive model and
  provider picker, then launches Claude Code with the environment preconfigured). Source: github.com/huggingface/hf-claude
  (not read; UNVERIFIED what else the extension sets or does).
* Option 2, manual environment: `ANTHROPIC_BASE_URL="https://router.huggingface.co"`,
  `ANTHROPIC_AUTH_TOKEN="${HF_TOKEN}"`, `ANTHROPIC_API_KEY="${HF_TOKEN}"`, and `ANTHROPIC_DEFAULT_FABLE_MODEL`,
  `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`, `ANTHROPIC_DEFAULT_HAIKU_MODEL`,
  `CLAUDE_CODE_SUBAGENT_MODEL`, each shown as `zai-org/GLM-5.3`. The slots are "from the most powerful to the
  quickest"; different open models can fill different slots.
* Routing suffixes: a provider suffix pins a provider (`zai-org/GLM-5.3:novita`, "deterministic routing"); omitting it
  uses default routing, which "balances price, speed and reliability, and automatically fails over if a provider
  becomes unavailable"; `:cheapest` and `:fastest` are the policies.
* Billing: `hf claude --bill-to <org>` or `HF_BILL_TO`; manual route uses `ANTHROPIC_CUSTOM_HEADERS="X-HF-Bill-To:
  <org>"`. "The org must be a Team or Enterprise org that you're a member of."

### 2.3 Codex — https://huggingface.co/docs/inference-providers/integrations/codex

Codex "lets you define custom model providers in its configuration file." Setup quoted: in `~/.codex/config.toml`,
`[model_providers.huggingface]` with `base_url = "https://router.huggingface.co/v1"`, `env_key = "HF_TOKEN"`,
`wire_api = "responses"`; a profile file `~/.codex/huggingface.config.toml` with `model_provider = "huggingface"` and
`model = "deepseek-ai/DeepSeek-V4.1-Flash"`; run `codex --profile huggingface`, or `codex exec --profile huggingface
"..."` non-interactively, or `-m` to override the model. "For Codex versions before 0.134.0, you have to define
profiles in a `[profiles.<name>]` table inside `config.toml`." "Codex custom providers require `wire_api =
"responses"`." Billing to an org: `http_headers = { "X-HF-Bill-To" = "your-org-name" }`; "You must have Write
privileges in the org."

### 2.4 OpenCode — https://huggingface.co/docs/inference-providers/integrations/opencode

"OpenCode natively supports Hugging Face Inference Providers, giving you access to open models from 17+ providers."
Setup: `opencode auth login`, pick Hugging Face, paste token, choose a model with `/models`. Org billing: an
`X-HF-Bill-To` header under `provider.huggingface.options.headers` in `~/.config/opencode/opencode.json`. The page
also links a GitHub Actions guide (section 3.4 below).

### 2.5 Pi — https://huggingface.co/docs/inference-providers/integrations/pi

"Pi ... is a minimalist, extensible terminal-based coding assistant." Install line on the page:
`curl -fsSL https://pi.dev/install.sh | sh` (a pipe-to-shell installer; I did not run or inspect it). Token via
`HF_TOKEN` or stored in plaintext JSON at `~/.pi/agent/auth.json`; default provider/model set in
`~/.pi/agent/settings.json` (example `moonshotai/Kimi-K2.5`). Org billing via `X-HF-Bill-To` in
`~/.pi/agent/models.json`.

### 2.6 Hermes Agent — https://huggingface.co/docs/inference-providers/integrations/hermes-agent

"Hermes Agent is an open-source AI agent CLI by Nous Research for coding, research, and development tasks in the
terminal." Token goes in `~/.hermes/.env` as `HF_TOKEN=hf_...`; select with `hermes model` or
`hermes chat --provider hf`. "100s of open models from 17+ providers." Fuller options are delegated to Hermes' own
docs (not read). The page documents no org-billing header.

### 2.7 VS Code with GitHub Copilot Chat — https://huggingface.co/docs/inference-providers/integrations/vscode

Install the HF Copilot Chat extension (VS Code Marketplace `HuggingFace.huggingface-vscode-chat`), use the model
picker, "Manage Models...", select "Hugging Face" provider, enter an HF token, pick models. "VS Code 1.104.0+ is
required." Claims "Transparent pricing: what the provider charges is what you pay" and "$2 in monthly credits" for
PRO, Team or Enterprise. The model names on this page (Kimi K2, DeepSeek V3.1, GLM 4.5) are older than the ones on
the Claude Code page, so this page is likely stale on models; the mechanism text is still what it is.

### 2.8 Add Your Integration — https://huggingface.co/docs/inference-providers/integrations/adding-integration

This page is about getting a *tool listed in HF's docs*, not about serving an API. Requirements to be listed: "Work
with Inference Providers", "Be actively maintained with recent commits or releases", "Have clear documentation".
Process: fork `huggingface/hub-docs`, edit `docs/inference-providers/integrations/index.md`, open a PR, optionally add
`your-tool-name.md` from a template (Overview, Prerequisites, Configuration, Resources).

---

## 3. Sidebar and linked pages read to complete the picture

The sidebar is not in the scraped main content. I reconstructed the groups from the page-to-page "previous/next"
links, so the list below is inferred, not a literal sidebar capture (UNVERIFIED completeness): Tasks (from
Embeddings, Text to Image, Text to Video, Speech to Text, Audio Classification ... through Zero Shot Classification),
Integrations (index, claude-code, codex, opencode, pi, hermes-agent, vscode, datadesigner, macwhisper, visionagents,
adding-integration), Guides (first-api-call ... responses-api, messages-api, function-calling, image-editor,
github-actions-code-review, coding-environment), then pricing, routing, hub-integration, providers. I did not read
the other task pages, first-api-call, function-calling, image-editor, coding-environment, pricing, hub-integration or
providers (see section 4). I did read the pages my assigned pages depend on:

### 3.1 Messages API (guide) — https://huggingface.co/docs/inference-providers/guides/messages-api

"The Messages API (from Anthropic) lets you call Inference Providers with the Anthropic SDKs. It works with every
chat model, whatever the provider serving it, and it's the API Claude Code uses." Details: needs HF compute credits
and a fine-grained token. The Anthropic SDK is pointed at `https://router.huggingface.co`; "Pass your token as
`auth_token` ... the router expects an `Authorization: Bearer` header and doesn't accept `x-api-key`" (the Claude Code
page nevertheless sets `ANTHROPIC_API_KEY`; how the client resolves the two is UNVERIFIED). Curl endpoint:
`https://router.huggingface.co/v1/messages`. `max_tokens` is required; reasoning models spend part of it on a
`thinking` block. Streaming uses the standard Messages events; tool use is JSON-Schema `tools` with `tool_use` /
`tool_result` blocks. It also documents using the **Claude Agent SDK** against the router by setting `env`
`ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN` (the TypeScript sample notes `env` replaces the whole environment).

### 3.2 Responses API (guide, beta) — https://huggingface.co/docs/inference-providers/guides/responses-api

OpenAI's Responses interface at `https://router.huggingface.co/v1/responses`. Quoted: "All Inference Providers chat
completion models should be compatible with the Responses API." Covers streaming events, tool calling, structured
outputs, reasoning `effort` low/medium/high, multimodal `input_image`. **Remote MCP**: a request may carry
`tools: [{"type":"mcp","server_url":..., "allowed_tools":[...], "require_approval":"never"}]` and "the Responses API
handles the calls for you", i.e. the tool call executes server-side, outside the client. The page example sets
`require_approval` to `"never"`.

### 3.3 Routing and Providers — https://huggingface.co/docs/inference-providers/routing

"Every request goes through the Hugging Face router, which handles authentication and billing. For language models,
OpenRouter picks a provider serving the model and retries on another one if it fails." Default routing weighs
effective price, speed and reliability, "updated in real time". Suffixes: none (default), `:fastest`, `:cheapest`,
or a provider name (pinned; "an error if it doesn't serve the model"). Settings let a user turn providers off at
https://hf.co/settings/inference-providers; "Requests billed to an organization follow the organization's settings
instead of yours." Failover: "A pinned provider (`:novita`) is never replaced."

Consequence: an unpinned request may be served by any enabled provider, and the provider can change between two
requests. The page does not say which providers retain data or train on it; that is a per-provider matter I did not
read (UNVERIFIED).

### 3.4 Automating Code Review with GitHub Actions — https://huggingface.co/docs/inference-providers/guides/github-actions-code-review

Uses the OpenCode GitHub App: comments `/oc` or `/opencode` on issues or PRs make an agent triage, implement a fix on
a new branch and open a PR. Setup stores `HF_TOKEN` as a repository secret. The page's own warning, quoted: "On public
repositories, anyone can trigger the bot by commenting `/oc` or `/opencode`. This could lead to unexpected inference
costs or unwanted PRs." Its example workflow uses `sst/opencode/github@latest` (an unpinned reference) and requests
`id-token: write`. This is the clearest illustration on these pages of an agent running with its own authority.

### 3.5 MacWhisper, Vision Agents, NeMo Data Designer

* MacWhisper — https://huggingface.co/docs/inference-providers/integrations/macwhisper: transcription happens
  locally ("using Whisper models locally on your Mac"); HF providers are used only for the *post-processing* AI
  services (clean-up, summaries, translation) on the transcript. It does not describe cloud speech-to-text.
* Vision Agents — https://huggingface.co/docs/inference-providers/integrations/visionagents: an SDK with an LLM and a
  VLM plugin; the VLM buffers video frames ("fps=1, frame_buffer_seconds=10") and sends them to the model, so video
  content leaves the host. Example model `Qwen/Qwen2-VL-7B-Instruct`.
* NeMo Data Designer — https://huggingface.co/docs/inference-providers/integrations/datadesigner: configures
  `https://router.huggingface.co/v1` as an OpenAI-compatible provider; can `push_to_hub` generated data (an upload;
  see directive 63 item 7).

---

## 4. Pages not read or partly read

* Not read at all: the other Tasks pages (Embeddings, Audio Classification, Chat Completion, ... Zero Shot
  Classification); Guides `first-api-call`, `function-calling`, `image-editor`, `coding-environment`; `pricing`,
  `hub-integration`, `providers` (so per-provider retention, training use, latency and prices are all UNVERIFIED).
  Sibling research documents may cover some of these; this document does not rely on them.
* Partly read: the three task pages (code-sample tabs and provider lists missing; provider names beyond those quoted
  UNVERIFIED); the sidebar (reconstructed from prev/next links, not captured).
* External resources linked but not opened: `huggingface/hf-claude`, Codex advanced config, OpenCode docs and
  provider docs, Pi docs, Hermes docs, the Anthropic and OpenAI API references.
* Nothing was executed: every sample is a quotation, none is verified to work, and I did not confirm the router's
  actual behaviour (for example how it treats a Claude Code request that uses features the target open model lacks).

---

## 5. What this means for HOPEFX

Context used (read in the repo this session): CLAUDE.md; `docs/ai/OWNER_DIRECTIVES.md` directive 43 ("hosted AI stays
local-only until counsel has read the vendor terms; then one vendor with zero retention and no training use by
default"), directive 63 (items 6 and 7: gates never move, including the section A22 egress policy; nothing leaves our
boundary and nothing is paid for without the owner's approval for that run); section A22 of
`docs/ai/MASTER_OUTSTANDING.md` (production hosted models stay fail-closed until a superadmin saves the egress
policy; ADR 0064 authorises hosted models in principle but changes nothing by itself);
`docs/architecture/model-tiers.md` and `planner-and-escalation.md` (tiers S, M, L and XL registered but not run;
planner slot refuses a hosted planner unless egress policy permits). I did not find a Hugging Face entry in
`ai/gateway/vendors.py`'s `OPENAI_COMPATIBLE` table (checked with grep), so HF is not a configured gateway vendor.

### 5.1 Speech-to-text, text-to-image, text-to-video: relevance

* **Speech-to-text.** The Rose presence overlay already has a voice path (`frontend/src/hooks/useVoice.ts`, with
  barge-in and microphone-filtering tests) and a documented local Kokoro text-to-speech path
  (`docs/ai/presence/OWNER_PAGE_VOICE.md`, off by default). A hosted ASR call would send the user's recorded audio to a
  third party and then to whichever provider the router picks. That is the same boundary question as directive 43,
  with a worse data class than a prompt: voice can carry account numbers, positions, and identity. The relevant
  comparison is local Whisper (the page's recommended model `openai/whisper-large-v3` is open-weight; its licence
  text I did not read here, directive 63 item 3 applies) against the hosted route. Whether the existing browser
  speech recognition is good enough is not something these pages answer. I did not confirm the exact name "Rose"
  against repository documents (grep over the presence docs found no clear match), so treat the label as the
  requester's.
* **Text-to-image.** The honest point first: a generated image is **not market data**. It must never be used as, or
  mistaken for, a chart, a price visual, a screenshot or a figure that a user could read as a measurement. The
  platform already refuses fabricated live figures on AI pages (see CLAUDE.md on `ai_pages_show_no_fake_live_figures`).
  Real charts are drawn from real bars by code. Legitimate uses are decorative: presence artwork, explainer
  illustrations, social cards, and only under the licence and provenance rules (a generated asset needs a recorded
  model, version, seed and the licence of the model; FLUX.1-Krea-dev, Qwen-Image and Hyper-SD licences were not read
  here, so none is cleared). Any generated image shown in the product should carry a "generated" label.
* **Text-to-video.** Same rule, plus cost and size. Nothing in the trading product needs it. Hunyuan and LTX licences
  were not read. I recommend no build.

None of these is needed to trade, to size risk or to explain a refusal. They are optional presentation features, so
the burden of proof is on the feature, and each one adds an egress path.

### 5.2 Agent integrations: what routing through Hugging Face means

How each would route (all read-at-source above): Claude Code via `ANTHROPIC_BASE_URL` to the router (Anthropic-format
Messages API); Codex via a `model_providers` entry using the Responses API; OpenCode, Pi and Hermes via built-in
Hugging Face providers; VS Code via a Copilot Chat extension. In every case the agent's **entire prompt context** (the
files it reads, tool outputs, command results, and its own instructions including CLAUDE.md content) is sent to the
HF router and on to a provider chosen by default routing, with failover that can change the provider between
requests. The HF token is the credential, and some tools store it in plaintext config (Pi's `auth.json`, Hermes'
`.env`).

Governance implications, stated critically:

1. **These tools run outside our ToolBus.** The repo's governed path is `ai/agent/registry.py` plus
   `GovernedToolset` plus `ToolBus.invoke`, with approver differing from proposer, scoped `AgentSpec` tools and fenced
   results. A coding agent in a terminal or editor has its own tool set, its own permission prompts (or auto-approve
   modes), file and shell access, and none of it passes through `ToolBus`. Our controls do not reach it. Where they
   do reach: the repository itself (pre-commit hooks, ruff, bandit, detect-secrets, CI and local CI, branch
   protection, the test-first and documentation-ships-with-every-push rules in CLAUDE.md) and anything enforced at
   merge. Where they do not: what the agent reads, what it sends to the provider, what it runs locally before a
   human sees it, and whether it respects "never weaken a gate". That last one is a model-behaviour property, and an
   open model standing in for a Claude model is a different, unmeasured agent under the same instructions.
2. **A different model means different safety behaviour.** Claude Code's prompts, tool schemas and permission prompts
   are tuned to Claude. Pointing every slot (including `CLAUDE_CODE_SUBAGENT_MODEL`) at an open model changes the
   agent's reliability at tool calling and at following repo rules. The pages make no claim about that. UNVERIFIED and
   unmeasured; directive 63 items 4 and 5 (test the candidate beside the incumbent, replace only on a measured win)
   would apply before anyone relies on it for repo work. Nothing is deleted or replaced; this would be an additional
   configuration at most.
3. **Egress and the owner's standing rules.** Directive 43 keeps hosted AI local-only until counsel has read vendor
   terms, then one vendor with zero retention and no training use by default. HF's router is a multi-provider
   aggregator whose default routing may pick any enabled provider and may fail over; that is the opposite of "one
   vendor". Pinning a provider (`:provider`) or turning others off in settings narrows it, but the retention and
   training terms of each provider are not on the pages I read. Directive 63 item 7: "Nothing leaves our boundary and
   nothing is paid for ... without the owner's approval for that run." Running one of these agents against this repo
   sends repository content out and spends money on every request, so each run needs that approval; a standing
   environment variable that routes all sessions silently would defeat it. Section A22's egress policy is enforced in
   the platform gateway; it does not see a developer's terminal, so a developer-side route bypasses it by
   construction. Trading data, user data, credentials, Dukascopy and CANDOR must never be in what an agent reads when
   it is pointed at a hosted router.
4. **Secrets in context.** An agent session reads `.env`-adjacent files, shell output and diffs. A repo-level agent
   routed through a third party can place secrets in third-party logs. The repo's own `tooling/agent_sdk/` already
   states the personal-developer-tool boundary (key supplied by the owner in the shell, asks before every write and
   shell command, not part of the runtime). The Claude Agent SDK sample on the Messages API page would let that tool
   point at the HF router with two environment variables; that is a one-line change to a tool the owner controls, so
   any such change should be an explicit owner decision, not a default.
5. **Remote MCP and unattended agents.** The Responses API's `mcp` tool executes server-side with `require_approval:
   "never"` in the example, i.e. outside our approval model entirely. The GitHub Actions guide gives any commenter on a
   public repo the ability to trigger an agent with a repository token, and the workflow pins `@latest`. For a
   money-moving repository neither pattern should be adopted; at most a private repo with a collaborator-only trigger,
   a pinned action SHA, a separate low-privilege token and no write access to protected branches.
6. **Billing and attribution.** `X-HF-Bill-To` lets usage bill to an organization; it requires org membership or write
   rights. That is spend authority, which directive 63 item 7 reserves to the owner per run.

Bottom line: using these integrations on this repository is a developer-workflow choice with real exposure and no
platform enforcement, not a platform feature. I recommend the owner not adopt any of them for this repository until
(a) directive 43's counsel review exists, (b) a provider is pinned with retention terms read, and (c) a measured
comparison against the current agent exists. If the owner wants it anyway: private clone, a throwaway token with only
the "Make calls to Inference Providers" permission, no secrets or trading data on the host, approval per run, and
review of every diff, as `tooling/agent_sdk/README.md` already says.

### 5.3 Does `adding-integration` help us expose our tiered models behind a compatible API?

Directly, no: that page is the process for a third-party tool to be listed in HF's docs; it contains nothing about
serving a model. Indirectly, the other pages show the shape of the two compatible wire formats that agent tools expect:
OpenAI Chat Completions / Responses (`/v1/responses`, requires `wire_api = "responses"` for Codex) and Anthropic
Messages (`/v1/messages`, Bearer token, `max_tokens` required, tool_use/tool_result blocks). If the owner ever wanted
our S/M/L/XL tiers (`ai/gateway/tiers.py`, `tier_router.py`) behind an OpenAI- or Anthropic-compatible endpoint for
local developer tools, that would be a new *serving* surface and a new egress-inverse risk (an inbound API on the
platform). It would have to sit behind the existing gateway: tier eligibility from `choose_tier`, egress policy,
audit, spend ceilings, auth, and the planner-slot rule that a proposal has no execute surface. It would add a new
public attack surface to a money-moving service, so I would not build it on the main app; the better-bounded option is
a separate local-only process on a developer machine fronting a local model, with no route to brokers, the database
or credentials (consistent with the containment direction in directive 64). That is a design suggestion, not a
finding from these pages.

### 5.4 Concrete build implications and open questions

Build implications (none authorised by this document):

* None required. No platform module needs to change for any page read here.
* If speech input is wanted beyond the browser: evaluate a **local** Whisper-class model first (directive 63 item 3
  licence read, item 4 test beside the incumbent on the same audio, item 5 replace only on a measured win). A hosted
  ASR route would have to go through the gateway and the A22 egress policy, never directly from the browser.
* If generated images are ever shown: label them "generated", store provenance (model, revision, seed, licence), keep
  them out of any chart or figure component, and add a test that a chart never renders from an image-model output.
* If a Hugging Face provider is ever added to the gateway it belongs in `ai/gateway/vendors.py` behind the egress
  policy and spend ceilings, with provider pinning rather than default routing, because default routing and failover
  make the serving party unpredictable. Not proposed now.

Open questions for the owner (recommendation first):

1. Do any of these agent integrations get used on this repository? Recommendation: no, until directive 43's review and
   a measured comparison exist. If yes, per-run approval and a throwaway token.
2. Is spoken audio permitted to leave the boundary at all? Recommendation: no; local ASR only.
3. Is generated imagery wanted in the product, and under which licence class? Recommendation: decorative only,
   labelled, from models whose LICENSE file has been read.
4. Should `tooling/agent_sdk/` ever be pointed at a non-Anthropic router? Recommendation: no change; it is the owner's
   personal tool and a router change is the owner's call, made knowingly.
5. Should we read the per-provider retention and training terms behind HF's router (the `providers` and `pricing`
   pages and each provider's terms) so directive 43's counsel step has something to review? Recommendation: yes, as a
   reading task only, nothing called.

### 5.5 What I could not confirm (UNVERIFIED)

* Full provider lists for the three task pages; limits (audio length, image size, video duration) and prices for any
  task; whether results are reproducible by seed across providers.
* Per-provider data retention and training-on-inputs terms; HF's own retention of router traffic.
* How the router behaves with Claude Code's real request shapes (tool use, extended thinking, caching headers), and
  how `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` interact when both are set.
* What `hf-claude` and the VS Code extension do beyond the quoted text; the contents of the Pi installer script.
* Licences of every model named on the task pages (FLUX.1-Krea-dev, Qwen-Image, Hyper-SD, HunyuanVideo, LTX-Video,
  Wan2.2, whisper-large-v3); none of their LICENSE files were read, so none is cleared under directive 63 item 3.
* The repository's own name for the presence ("Rose") and whether its overlay uses any hosted speech route today.
* Whether any claim on these pages (model names, versions, "17+ providers", "zero markup") is current beyond the
  retrieval date.
