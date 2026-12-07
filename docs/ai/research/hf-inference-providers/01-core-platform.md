# Hugging Face Inference Providers: core platform (reading notes)

Status: DRAFT research note, docs only. Retrieval date for every page below: **2026-12-03**.
Nothing here was executed: no inference endpoint was called, no token was created or read, no
code sample touching the network was run. Labels follow OWNER_DIRECTIVES 63 item 2:
**read-at-source** = the page was opened and the sentence is quoted or closely paraphrased;
**UNVERIFIED** = not confirmed by a page I opened.

This note maps the findings onto `docs/architecture/model-tiers.md` and
`docs/architecture/planner-and-escalation.md`. It authorises no use of any hosted service.

## 1. Page-by-page notes

### 1.1 Inference Providers (landing page)

Source: https://huggingface.co/docs/inference-providers/index (read-at-source, 2026-12-03).
Scrape caveat: the first two scrapes with `onlyMainContent: true` returned the *Responses API
(beta)* guide body under this URL (the scraper's trimming picked the wrong document); the
untrimmed scrape returned the real landing page. The landing page text below is from the untrimmed read.
The Responses API guide content (https://huggingface.co/docs/inference-providers/guides/responses-api)
was therefore also seen (read-at-source via that mis-scrape) and is summarised in 1.1.4.

#### 1.1.1 Overview, "Quick Setup for Agents", "Why Choose", "Key Features"

* "Inference Providers offers the best open models for text, image, video and audio, ready to call from
  your app or your coding agent, at the provider's price with no markup."
* "Routing is powered by **OpenRouter** ... each request goes to a provider serving the model, and
  switches to another one automatically if it's down or rate limited." (This names a further
  intermediary, OpenRouter, in the request path; see section 3.)
* "One Hugging Face token gives you the whole stack: storage, compute with Jobs, dedicated inference with
  Inference Endpoints and serverless inference with Inference Providers. PRO, Team and Enterprise include
  monthly credits to spend on compute and inference."
* Quick Setup for Agents: setup guides for OpenCode, Pi, Codex, Claude Code, Hermes Agent
  (linked pages not read; see section 2).
* Why Choose: "Instant Access to Cutting-Edge Models", "Zero Vendor Lock-in" ("Cerebras, Groq, Together AI,
  Replicate, and more"), "Production-Ready Performance" (marketing claim, no figures given).
* "Get Started: Inference Providers is pay-as-you-go, with monthly included credits for PRO users and
  Team & Enterprise organizations."
* Key Features list: All-in-One API (text generation, image generation, document embeddings, NER,
  summarization, image classification), Multi-Provider Support (fal, Replicate, Together AI), Scalable &
  Reliable (a claim, no SLA stated on this page), Developer-Friendly, "Drop-in replacement for the OpenAI chat
  completions API", Cost-Effective ("No extra markup on provider rates").
* "What you can build": text generation with tool calling, image and video generation (LoRAs), embeddings
  for search/RAG, "traditional ML tasks" (classification, NER, summarization, speech recognition).

#### 1.1.2 Getting Started and Authentication

* Inference Playground at https://huggingface.co/playground. CLI: `hf models ls --warm` lists every model
  served by at least one provider (`--json` for scripts/agents).
* Authentication: "generating a `fine-grained` token with `Make calls to Inference Providers` permissions"
  (token settings URL carries `ownUserPermissions=inference.serverless.write`).
* Quick-start model used in examples: `deepseek-ai/DeepSeek-V4.1-Flash`; image example
  `black-forest-labs/FLUX.1-dev`. (Example model ids are quoted from the page; I did not check that they exist.)
* Base URL for the OpenAI-compatible endpoint: `https://router.huggingface.co/v1`
  (chat completions at `/v1/chat/completions`).
* Provider/policy selection by model-id suffix, quoted: default routing "balances price, speed and
  reliability across the providers serving the model"; `:fastest` "for the highest throughput", `:cheapest`
  "for the lowest price"; or a named provider, e.g. `deepseek-ai/DeepSeek-V4.1-Flash:novita`.

#### 1.1.3 "Provider Selection": proxy, client-side, OpenAI-compatible

* **API as a proxy service**: "your requests go through Hugging Face's proxy infrastructure". Benefits listed:
  "Unified Authentication & Billing: a single Hugging Face token for all providers"; "Automatic Failover:
  when using automatic provider selection (`provider="auto"`), requests are automatically retried on another
  provider serving the model if one fails"; consistent interface through client libraries. The HTTP request
  "may vary between providers" because "each provider has their own API requirements".
* **Client-side provider selection** (`huggingface_hub` / `@huggingface/inference` clients): `provider: "auto"`
  (default) = default routing; `provider: "<name>"` (e.g. "together", "replicate", "fal-ai") forces one
  provider. The client formats the request to match the chosen provider's API.
* **OpenAI-compatible endpoint (chat only)**: server-side selection; `GET /v1/models` "returns available
  models across all providers, including per-provider pricing, context length, latency, and throughput when
  available". "currently available for chat completion tasks only. For other tasks like text-to-image,
  embeddings, or speech processing, use the Hugging Face inference clients".
* "Choosing the Right Approach": clients for all task types and explicit provider control; the
  OpenAI-compatible endpoint for chat-only and minimal migration; direct HTTP for custom logic.
* Next Steps links: announcement blog post, pricing, hub integration, Hub API, API reference.

#### 1.1.4 Responses API (beta) guide (seen via the mis-scrape; read-at-source)

Source: https://huggingface.co/docs/inference-providers/guides/responses-api (page body; the guide is
OpenAI's Responses API served by the HF router).

* "provides a unified interface for model interactions ... multi-provider routing, event streaming,
  structured outputs, and Remote MCP tools."
* Prerequisite: "A Hugging Face account with remaining Inference Providers credits (purchased, or included
  with PRO, Team, or Enterprise)" and a fine-grained token with "Make calls to Inference Providers".
* "All Inference Providers chat completion models should be compatible with the Responses API"
  ("should": not a guarantee).
* `base_url="https://router.huggingface.co/v1"`; POST `https://router.huggingface.co/v1/responses`.
  Suffixes `:<provider>`, `:fastest`, `:cheapest` work on the model id (example `moonshotai/Kimi-K3.1-Pro:together`).
* Features shown: plain text, multimodal (`input_text` / `input_image` parts), multi-turn with `developer`,
  `system`, `user` roles, event streaming (`response.created`, `output_text.delta`, `response.completed`),
  function tool calling (router "handles the function calls and returns tool events"), structured outputs
  (`response_format` JSON schema / `.parse`), `reasoning={"effort": "low"|"medium"|"high"}` for "some open-source
  reasoning models".
* **Remote MCP**: a `tools` entry of `type: "mcp"` with `server_label`, `server_url`, `allowed_tools`,
  `require_approval` (example sets `"never"`). The example server is a public third-party MCP URL. This means the
  request can instruct HF's infrastructure to call an external server; relevant to egress (section 3).

### 1.2 Pricing and Billing

Source: https://huggingface.co/docs/inference-providers/pricing (read-at-source, 2026-12-03).

* "Access 200+ models from leading AI inference providers with centralized, transparent, pay-as-you-go
  pricing ... no markup from Hugging Face." "Hugging Face charges you the same rates as the provider, with no
  additional fees. We just pass through the provider costs directly."
* Included monthly credits (table on the page): **Free users: none** ("credits purchase required"); **PRO:
  $2.00**; **Team or Enterprise: $2.00 per seat**; PRO/Team/Enterprise credits are "general-purpose compute
  credits" also spendable on Inference Endpoints, upgraded Spaces hardware (incl. ZeroGPU beyond quota) and Jobs;
  "credited every month and applied automatically before any pay-as-you-go usage is billed"; for orgs
  "credits are shared among all members".
* "To benefit from Team or Enterprise included credits, you need to explicitly specify the organization to be
  billed" (see `X-HF-Bill-To` below).
* "All users can use the API beyond their included monthly credits (if any) by purchasing additional credits."
  Spend is tracked on https://huggingface.co/settings/billing; per-model, per-provider breakdown for the past
  month at https://huggingface.co/settings/inference-providers/overview (also for orgs on a paid plan).
* **Enterprise-only usage API**: `GET https://huggingface.co/api/organizations/{name}/billing/usage/inference`
  with `startDate`, `endDate` (within last 12 months), `limit` (days per page, default 7, max 31),
  pagination via `rel="next"` in the `Link` header. Returns a daily series by member, model, provider: request
  count, cost "in cents", input/output/cached input token counts ("token counts are only reported for chat
  completions"). Costs rounded to the nearest cent per row; "Requests appear in the results up to 2 hours after
  they are made."
* **HF-Inference** (`"hf-inference"` provider, formerly "Inference API (serverless)"): "charged ... based on the
  compute time x price of the underlying hardware"; example: 10 s on a $0.00012/s GPU = $0.0012. "As of July 2025,
  hf-inference focuses mostly on CPU inference (e.g. embedding, text-ranking, text-classification, or smaller
  LLMs that have historical importance like BERT or GPT-2)."
* **Billing to an organisation**: header `X-HF-Bill-To: <org-name>` (or a Resource Group ID on Enterprise with
  Resource Groups; the token's user must be a member). Python `InferenceClient(bill_to=...)`, JS
  `billTo`. Team/Enterprise admins "can also set a spending limit and disable a set of Inference Providers from
  the organization's settings". When billed to an org, "the providers enabled or disabled in the organization's
  settings apply instead of the requesting user's personal settings"; "Explicitly requesting a provider that is
  disabled by the organization returns an error."
* Not stated on this page: per-model prices (only the `GET /v1/models` listing and provider pages carry them),
  any rate-limit numbers, any hard-stop budget for individual (non-org) accounts, any currency other than USD,
  invoice or tax handling. All **UNVERIFIED** from this page.

### 1.3 Routing and Providers

Source: https://huggingface.co/docs/inference-providers/routing (read-at-source, 2026-12-03; the scraper
served a cached copy dated 2026-12-02).

* "Every request goes through the Hugging Face router, which handles authentication and billing. For language
  models, **OpenRouter picks a provider serving the model and retries on another one if it fails**."
* **Default routing** (no suffix, chat requests) uses "OpenRouter's default routing" (blog link on the page).
  Per request it compares "the cost of a good answer from each provider": *effective price* (real cache hit
  rate and usual input/output mix, "not just the list price"), *speed* (throughput and time to first token, "so
  a faster provider can win the request even at a higher price"), *reliability* (failures, malformed tool
  calls, "turns requests away because it's out of capacity"). "The measures are updated in real time".
  Consequence: the provider that serves a given request under default routing is not fixed in advance and can
  change request to request.
* **Suffix policies** (table on the page): none = default; `:fastest` = "Highest throughput, in tokens per
  second"; `:cheapest` = "Lowest price"; `:<provider>` (example `:novita`) = "Only Novita, or an error if it
  doesn't serve the model. Each provider's suffix is listed in Providers".
* **Turn providers on and off**: in https://hf.co/settings/inference-providers "you can turn off the providers
  you don't want. The router never sends your requests to them, and pinning one with a suffix returns an
  error. Requests billed to an organization follow the organization's settings instead of yours." This is the
  only data-boundary control on this page: a per-account (or per-org) provider allow-list.
* **Failover**: "If a provider fails, OpenRouter retries the request on another provider serving the model. A
  pinned provider (`:novita`) is never replaced."
* The page says "For language models" for the OpenRouter step. How non-LLM tasks (image, embeddings, speech)
  are routed is **not stated on this page** (UNVERIFIED; the index says non-chat tasks need the HF clients).

### 1.4 Hub Integration and Settings

Source: https://huggingface.co/docs/inference-providers/hub-integration (read-at-source, 2026-12-03;
cached copy dated 2026-12-01).

* "No matter which provider you use, the usage and billing will be centralized in your Hugging Face account."
* Model search: `https://huggingface.co/models?inference_provider=<provider>` (example `fireworks-ai`) or
  `inference_provider=all` lists models served by provider(s).
* Hub features that spend Inference Providers credits: Inference Widgets on model pages (a "Providers" tab to
  compare providers and a "Metrics" tab for "best price, speed and uptime"), Inference Playground
  (https://huggingface.co/playground), and "Data Studio AI" (text-to-SQL on dataset pages). "The included
  monthly credits for PRO and Enterprise should cover moderate usage of these features" (no figure given).
  Note for HOPEFX: simply browsing/using these Hub widgets with a logged-in account can consume credits.
* User Settings (https://huggingface.co/settings/inference-providers): "turn off any provider you don't want to
  use. The router never sends your requests to a provider you turned off, and pinning it with a suffix returns
  an error."
* Organization Settings: same switches, apply to "every request billed to the organization, instead of the
  member's own settings", plus a usage-over-time graph.

### 1.5 Security & Compliance

Source: https://huggingface.co/docs/inference-providers/security (read-at-source, 2026-12-03; fresh scrape).
The whole page is short; quoted in full in substance:

* "Hugging Face does not store any user data for training purposes. We do not store the request body or
  response when routing requests through Hugging Face. **Logs are kept for debugging purposes for up to 30
  days, but no user data or tokens are stored.**"
* "For more information on how your data is handled, please refer to the Data Security Policies of each
  provider." (i.e. HF makes **no** statement about what the downstream provider, or OpenRouter, stores or
  trains on.)
* "Inference Provider routing uses TLS/SSL to encrypt data in transit."
* Hub Security: "The Hugging Face Hub ... is SOC2 Type 2 certified" (link to https://huggingface.co/docs/hub/security,
  not read). "External providers are responsible for their own security measures, so please refer to their
  respective security policies."
* NOT on the page: any retention or training statement for providers or for OpenRouter; any data-residency or
  region control; any zero-data-retention (ZDR) switch; any DPA/BAA statement; any statement on prompt
  content visible to the HF router in plaintext (TLS is in transit only; the router terminates TLS to forward
  to providers, so the router and the chosen provider necessarily see plaintext prompts). The last point is
  my inference from the proxy architecture on the landing page, not a quoted sentence.

### 1.6 Prompt Caching

Source: https://huggingface.co/docs/inference-providers/prompt-caching (read-at-source, 2026-12-03).

* "Many providers cache that repeated prefix, so cached input tokens are faster and usually cheaper."
  "Caching is automatic: there is nothing to turn on." The response reports it:
  `usage.prompt_tokens_details.cached_tokens` (example: 12000 prompt tokens, 11500 cached).
* Sticky routing: "A provider's cache only helps if the next turn goes to the same provider. Send a stable UUID
  per conversation in the `X-HF-Session-Id` header, and the router keeps it on the same provider. Other values
  are ignored." The official Python/JS clients "handle caching for you automatically".
* Tips: put unchanging content (system prompt, tools) first; "Avoid timestamps or random ids at the top of the
  system prompt: they break the cache on every turn."
* Privacy implication (my inference, not a quoted sentence): a provider-side prompt cache means a provider
  retains prompt prefixes for some period. The page gives no cache lifetime, no isolation statement and no way
  to disable caching (UNVERIFIED).

### 1.7 Hub API

Source: https://huggingface.co/docs/inference-providers/hub-api (read-at-source, 2026-12-03; cached copy
dated 2026-12-03). The page's own examples were NOT run; only the descriptions are summarised.

* **List models**: `https://huggingface.co/api/models?inference_provider=<provider>` (comma-separated list for
  several, `all` for any provider), combinable with `pipeline_tag` (`text-to-image`, `image-text-to-text`,
  `text-to-video`). CLI equivalent `hf models ls --warm`, `--inference-provider`, `--pipeline-tag`, `--sort`,
  `--expand inferenceProviderMapping`, `--json`.
* **Model status**: `model_info(<id>, expand="inference")` gives `'warm'` or `None` ("Inference status is either
  'warm' or undefined").
* **OpenAI-compatible model list**: `GET https://router.huggingface.co/v1/models` (and `/v1/models/<id>`),
  chat-completion models only, "together with provider metadata used for routing and comparison". Per-provider
  fields (table on the page): `provider`, `status` (`live` or `error`), `context_length`, `pricing`
  (`input`/`output`, "**USD per million tokens**", when available), `is_free` ("temporary promo"),
  `supports_tools`, `supports_structured_output`, `first_token_latency_ms`, `throughput` (tokens/s) ("from the
  latest validation probe"), `is_model_author`. All "optional because some providers or models may not have the
  latest probe data". The example entry for `deepseek-ai/DeepSeek-V4-Pro` shows five providers with differing
  context lengths (65,536 to 1,048,576) and prices ($1.69 to $2.10 input / $3.38 to $4.40 output per
  million tokens) and two providers (`fireworks-ai`, `featherless-ai`) with no price field. Illustrative only; prices on the live page change.
* **Get model providers**: `expand="inferenceProviderMapping"` returns, per provider, `status` (`staging` or
  `live`), `task` and the provider-specific model id (`providerId`).
* This is the machine-readable answer to "which providers and prices serve model X right now": a read-only
  catalogue call that can be used for an eligibility/price check without sending any prompt.

### 1.8 Providers (index)

Source: https://huggingface.co/docs/inference-providers/providers (read-at-source, 2026-12-03; fresh scrape).
The providers index links to **no per-provider documentation pages**. I also requested
`https://huggingface.co/docs/inference-providers/providers/together` directly: a plain HTTP fetch answered 302
and a Firecrawl scrape of it landed on the same Providers index page (read-at-source), so no per-provider docs page was found. Each provider is a *card* with its suffix, a Hub
organisation link and (for 18 of the 19 language-model providers; Prime Intellect has none) a privacy-policy link. The card carries **no**
task list, model list, region, pricing or retention text. Those facts are in the Hub metadata
(`GET /v1/models`, https://huggingface.co/inference/models) and in the providers' own policies.

* "Inference Providers sends each request to a provider serving the model. You pay that provider's price with no
  markup, and you can turn off the providers listed on this page in your settings."
* **Language models**: "Chat, vision and agent requests go through OpenRouter, which routes each one to a
  provider serving the model, including the ones below." Pin one with the card suffix, e.g. `:together`.
* "Image, video, audio, embeddings and more": "Other tasks go to the following providers through the Hugging Face
  SDKs"; pass the card id as `provider`.

| Provider | Suffix / id | Task group on the page | Privacy policy URL on the card |
|---|---|---|---|
| Baseten | `:baseten` | language models | https://www.baseten.co/privacy-policy |
| Cerebras | `:cerebras` | language models | https://www.cerebras.ai/privacy-policy |
| Cohere | `:cohere` | language models | https://cohere.com/privacy |
| CoreWeave | `:coreweave` | language models | https://docs.coreweave.com/policies/terms-of-service/privacy-policy |
| DeepInfra | `:deepinfra` | language models | https://deepinfra.com/privacy |
| DigitalOcean | `:digitalocean` | language models | https://www.digitalocean.com/legal/privacy-policy |
| Featherless AI | `:featherless` | language models | https://featherless.ai/privacy |
| Fireworks | `:fireworks` | language models | https://fireworks.ai/privacy-policy |
| Liquid AI | `:liquid` | language models | https://www.liquid.ai/privacy-policy |
| Mistral | `:mistral` | language models | https://mistral.ai/terms/#privacy-policy |
| Moonshot AI | `:moonshotai` | language models | https://platform.moonshot.ai/docs/agreement/userprivacy |
| Nebius | `:nebius` | language models | https://docs.nebius.com/legal/studio/privacy/ |
| Novita | `:novita` | language models | https://novita.ai/legal/privacy-policy |
| Parasail | `:parasail` | language models | https://www.parasail.io/legal/privacy-policy |
| Prime Intellect | `:primeintellect` | language models | none on the card |
| Reka | `:reka` | language models | https://reka.ai/legal/privacy-policy |
| Tencent | `:tencent` | language models | https://www.tencentcloud.com/en/document/product/1300/78952 |
| Together AI | `:together` | language models | https://www.together.ai/privacy |
| Zai | `:z-ai` | language models | https://chat.z.ai/legal-agreement/privacy-policy |
| fal | `fal-ai` | image, video and speech | none on the card |
| HF Inference API | `hf-inference` | embeddings, classification and other tasks | none on the card (operated by Hugging Face; see 1.2 on cost) |
| Replicate | `replicate` | image, video and speech | none on the card |
| WaveSpeed | `wavespeed` | image and video | none on the card |

Jurisdiction: **no page I read states where any provider is headquartered or where it processes data.** Entity
names that did appear in the policies I opened: Together Computer, Inc.; DeepInfra, Inc., "a Delaware
corporation" (servers/processing "in the United States", read-at-source); Fireworks.ai, Inc. ("servers for the
Service in the US", read-at-source); Baseten Labs, Inc.; Novascent Private Limited (Kimi / Moonshot AI platform,
secondary summary); JINGSHENG HENGXING TECHNOLOGY PTE. LTD (Z.ai, read-at-source). Headquarters for the others,
and for every provider's actual serving region, are **UNVERIFIED**. Because default routing is price/speed/reliability based with failover
(1.3), an unpinned request to an open-weights model can land on any enabled provider serving it.

**The card list is not exhaustive and its ids are not uniform.** The page says the router goes to providers
"including the ones below"; the Hub API page's examples also name `scaleway` and `nscale`, and the model table
in 1.10 lists `amazon-bedrock`, none of which has a card. Hub ids differ from card suffixes (`fireworks-ai` vs
`:fireworks`, `featherless-ai` vs `:featherless`, `fal-ai`). Whether the provider switches in settings cover
providers without a card is **UNVERIFIED**.

Provider privacy policies (retention, logging, training) are listed in section 1.9 with what could and could
not be read; per-provider prices, models and latency are in 1.10.

### 1.9 Provider privacy policies (what could and could not be read)

The docs site gives no provider-specific data terms; the only linked material is each provider's privacy-policy
page. These are mostly *website/account* policies. Reading status, honestly:

* **Read in full, end to end:** Together AI, DeepInfra, Featherless AI (all read-at-source, 2026-12-03).
* **Retrieved in full but read only through keyword-extracted passages (retention, training, API, customer
  content, transfer)**: Fireworks, Z.ai, Baseten. Treat their quotes below as read-at-source for the passage
  quoted, not as a statement about the whole policy.
* **Summary only (machine-generated by the scraper; secondary; UNVERIFIED):** Cerebras, Cohere, CoreWeave,
  DigitalOcean, Liquid AI, Moonshot AI (Kimi), Novita, Parasail, Reka, Tencent. Their summaries described generic
  website/account personal-data handling with nothing about API prompt retention; they are not evidence either way.
* **No usable policy returned:** Mistral (the link resolved to its legal-centre landing page, which lists a
  "Data Processing Addendum" but not the policy); Nebius (HTTP 404). **No link on the card:** Prime Intellect, fal,
  HF Inference API, Replicate, WaveSpeed.

What the readable ones say:

* **Together AI** (https://www.together.ai/privacy, "Updated December 17, 2025"): "We do not use any data
  collected from you to train our models without your explicit opt-in and consent." Content you submit
  ("texts, images, or prompts") is personal data collected; retention "only for as long as is necessary for the
  purposes set out in this Policy" with no fixed number of days for prompts. **Zero Data Retention (section
  2.6)** is a setting in the *Together account*: answering "No" to "store prompts or allow your data to train
  models" means prompts and outputs "are not stored, retained, or used for model training ... except as needed to
  provide the Services"; "ZDR applies only from the moment you enable it". Otherwise prompts/responses sit in
  "User History in Playgrounds" with a delete option. Data "may be transferred to, and maintained on, computers
  located outside of your state, province, country".
* **DeepInfra** (https://deepinfra.com/privacy, "Last modified: August 15th 2026"): "inputs you provide to our API
  and the outputs it generates may contain your Personal Information. We will not store, sell, or train using
  this data unless we have your explicit consent." Further detail is delegated to
  https://docs.deepinfra.com/account/data-privacy (**not read**). "Personal Information and data you provide when
  using certain models through our API will be shared with the relevant API endpoints, as specified at the time of
  use." "Your data may be transferred, stored, and processed outside of your jurisdiction, specifically in the
  United States." Claims SOC 2 and ISO 27001. Account data removed 30 days after account deletion. Of the five
  read policies this is the plainest statement about API inputs, but it is a *company* policy; a router-made
  request is made under whose account, and what "explicit consent" means for a router, is not stated.
* **Fireworks** (https://fireworks.ai/privacy-policy): "No AI Training on Your Data: We do not use your prompts,
  training data, or API inputs to train or improve our AI models without your explicit opt-in." "Zero Data
  Retention: We do not log or store prompt or generation data for any open models without explicit user opt-in"
  (footnote to https://docs.fireworks.ai/guides/security_compliance/data_handling, **not read**). "we have
  servers for the Service in the US".
* **Featherless AI** (https://featherless.ai/privacy, "Last updated: Monday June 10th, 2024", i.e. 2.5 years
  old at retrieval): "We do not collect or store prompts or completions." "We do not transfer your personal data
  internationally." It does collect usage counts (prompts, tokens in/out) and may store sampler settings.
* **Baseten**: its policy covers website/account data and states that inference requests and outputs are
  "Customer Content" governed instead by "our agreement with that customer, including our data processing
  addendum" (https://www.baseten.co/dpa/, **not read**); "Baseten will retain Customer Content in accordance with
  a customer's instructions"; compute runs "across varying infrastructure regions around the world".
* **Z.ai** (https://chat.z.ai/legal-agreement/privacy-policy): "only applies to individual users and does not
  apply to content that we process on behalf of customers of our business offerings. If you are enterprises or
  developers using the API Services ... please refer to the Data Processing Addendum for API Services" (a DPA
  appended on the same page, contracting party JINGSHENG HENGXING TECHNOLOGY PTE. LTD; DPA body **not read**).
  The consumer policy also says "We may obtain publicly available information via the Internet sources in order
  to train our models".

Reading across: where a policy says anything about API traffic, it is about *that provider's own account
holders* (opt-in, ZDR toggles, a DPA with "the customer"). For a request relayed by HF/OpenRouter the
"customer" is the router operator, not HOPEFX. None of the pages I read says what the router's account settings
or contracts are with any provider. **Whether zero-retention and no-training hold for HF-routed traffic is
UNVERIFIED for every provider.** No page states where any given request is processed.

### 1.10 Provider/model comparison table (inference/models)

Source: https://huggingface.co/inference/models (read-at-source, 2026-12-03; the scraper served a copy cached
2026-12-03T08:09Z, so prices and availability are a snapshot of that moment). Heading: "Metrics for top trending
models"; "Powered by OpenRouter". Columns: Model, Provider, Input($/1M), Output($/1M), Context, Latency(s),
Throughput(t/s), Tools, Structured. The retrieved table has 257 rows, i.e. a trending subset, **not** the whole
catalogue. Providers appearing in the table: amazon-bedrock, baseten, cerebras, cohere, coreweave, deepinfra,
digitalocean, featherless-ai, fireworks-ai, liquid, mistral, nebius, parasail, primeintellect, reka, together
(16; `amazon-bedrock` has no card on the docs Providers page, and Moonshot, Novita, Tencent, Zai do not appear in
this snapshot).

Rows for the models our manifest pins (`docs/architecture/model-tiers.md`):

| Manifest model | In this snapshot? | Detail |
|---|---|---|
| Qwen3-32B (L) | **yes, one provider** | deepinfra: $0.08 in / $0.28 out per 1M tokens, context 40,960, latency 0.42 s, 27 t/s, tools yes, structured yes |
| Qwen3-30B-A3B (L) | **yes, one provider** | deepinfra: $0.12 / $0.50, context 40,960, 0.72 s, 82 t/s, tools yes, structured yes |
| Qwen3-235B-A22B (XL) | **not under that id** | only `Qwen3-235B-A22B-Instruct-2507` (a different checkpoint): deepinfra $0.09 / $0.55, 262,144 context, 28 t/s; parasail $0.14 / $0.80, 131,072, 38 t/s |
| Qwen3-4B (S), Qwen3-8B (M) | not listed | not in this trending snapshot (UNVERIFIED whether served at all) |
| OLMo-2-1124-7B, Phi-4-mini-instruct, Mistral-7B-v0.3 | not listed | zero matches for OLMo, Phi-4, Mistral-7B in the table |

Observations (mine): the Qwen3 L models the tier plan wants are available through exactly one provider each in
this snapshot, so "pin one provider" and "failover" are in direct tension for them (a pinned provider "is never
replaced"); the 40,960-token context is far below the 1M-token figures shown for newer models; the table's
newer ids (Qwen3.5/3.6/3.8, DeepSeek-V4.1-Flash, Kimi-K3) are *not* in the pinned manifest, so using them would
be a new model entry with its own licence reading (directive 63 item 3), not a swap.

## 2. Pages not read or partly read

Read in full (content retrieved and checked, 2026-12-03): landing page (via an untrimmed scrape; its code
samples were not read line by line, only the base URLs, suffixes and prose around them), Pricing and Billing,
Routing and Providers, Hub Integration, Security & Compliance, Prompt Caching, Hub API, Providers index, and the
inference/models comparison table (1.10).

Partly read:

* Responses API (beta) guide: body seen (1.1.4) via a mis-scrape, not requested directly; the sidebar-linked
  Chat Completion, Messages API, Tool Calling and Structured Outputs pages were not read.
* Provider privacy policies: Together, DeepInfra and Featherless read end to end; Fireworks, Z.ai and Baseten
  retrieved in full but read by keyword-extracted passages; ten summary-only (secondary); Mistral and Nebius
  returned no policy; five providers have no policy link (see 1.9). Pages were fetched in parallel batches
  rather than strictly one at a time.

Not read at all (listed so nobody assumes they were covered):

* The 23 "On the Hub" provider organisation pages and the four `models?inference_provider=` listing pages
  (fal-ai, hf-inference, replicate, wavespeed) linked from the Providers page.
* https://huggingface.co/docs/inference-providers/tasks/index and all task pages (chat-completion,
  text-to-image, text-to-video, ASR, feature-extraction); the integrations pages (Claude Code, Codex, OpenCode,
  Pi, Hermes Agent, VS Code); the announcement blog post; https://huggingface.co/docs/hub/security (SOC2
  statement) and https://huggingface.co/docs/hub/en/security-tokens (token scopes); HF Jobs and Storage Buckets
  docs; OpenRouter's own routing blog and data policy (linked from the routing page); any HF Terms of Service
  or data-processing agreement; any rate-limit or quota page; provider-side data pages named by the policies
  (https://docs.deepinfra.com/account/data-privacy, https://docs.fireworks.ai/guides/security_compliance/data_handling,
  https://www.baseten.co/dpa/, the Z.ai DPA body).
* No rate-limit figures, concurrency limits, SLA, or uptime guarantee appeared on any page read. **UNVERIFIED.**
* No endpoint was queried (by instruction), so prices and model ids are as printed on the pages above (1.10 is
  a cached 2026-12-03 snapshot), not live.

## 3. What this means for HOPEFX

### 3.1 What it is, plainly

Inference Providers is a **serverless inference router**: one HF token, a proxy at `router.huggingface.co`,
pay-per-token (or per compute-second for `hf-inference`) with pass-through pricing and monthly credits. For
chat/vision/agent requests, the model choice stays with us but **the serving provider is chosen by OpenRouter**
unless pinned. The docs show **no** support for training, fine-tuning, dataset pipelines, evaluation harnesses,
persistent storage of our data, vector stores or charting through this product. The index page mentions that one
HF token also covers "storage", "compute with Jobs" and "Inference Endpoints", but those are *separate* HF
products whose docs I did not read, and directive 63 item 7 already bars HF Jobs, Spaces, endpoints and uploads
without per-run owner approval. For HOPEFX it is a candidate **inference backend** for the gateway chain and
nothing more.

### 3.2 How routing, provider selection, billing and security actually work (as documented)

* Path of a prompt: our client -> HF router -> OpenRouter (for language models) -> a chosen provider. By my
  inference from the proxy architecture (the pages do not say it in these words) that is **three companies that
  can handle plaintext** for a default-routed chat request, with the last hop chosen per request by
  price/speed/reliability and changing under failover. Pinning (`:<provider>`)
  fixes the last hop and disables failover; it does not, per the pages read, remove OpenRouter from the path
  (the providers page says language-model requests "go through OpenRouter"; whether a pinned request still does is UNVERIFIED).
* The only data-boundary controls documented: a per-account/per-org provider allow-list ("turn off the providers
  you don't want"; the router "never sends your requests to them"; whether it covers providers with no card,
  such as those seen only in the Hub API examples or the model table, is UNVERIFIED), and org-level billing with a
  spending limit for Team/Enterprise. There is no documented control for region, retention, training, or ZDR.
  Attribution after the fact is aggregate only: every paid account sees last-month usage by model and provider in
  settings, Enterprise gets a daily API by member/model/provider; per-request attribution (which provider served
  call N) is not documented on the pages read.
* Billing: provider price passed through; credits $2/month for PRO and $2/seat for Team/Enterprise; free
  accounts need purchased credits; usage visible in settings; Enterprise API for usage. No hard per-key budget
  cap for individual accounts is documented (UNVERIFIED), so a spend ceiling must live in our gateway.
* Security: HF says it stores no request/response bodies and keeps logs up to 30 days without user data or
  tokens; TLS in transit; Hub is SOC2 Type 2; providers are "responsible for their own security measures". HF's
  own statement therefore covers HF only. Prompt caching adds provider-side retention of prompt prefixes with no
  documented lifetime.
* Variant risk: the Hub API example shows a provider mapping a repo id to a *different* provider model id
  (`google/gemma-3-27b-it` served as `google/gemma-3-27b-it-fast` by one provider). The docs give no weight
  hash, revision or quantisation guarantee, so "the same model" is a label, not a pinned artifact. Directive 63
  item 8 (artifacts pinned) and `ai/gateway/tiers.py` (`measured` per model) cannot be satisfied for a hosted
  model unless the *provider and provider model id* are recorded and re-measured on change.

### 3.3 Collision with the owner's rules

* **Directive 43** ("hosted AI stays local-only until counsel has read the vendor terms; then one vendor with zero
  retention and no training use by default") and **§A22** (production gateway fail-closed until a superadmin
  saves the egress policy; ADR 0064 authorises hosted frontier models but "changes nothing by itself"): this
  product is *not* "one vendor". A single call can involve HF, OpenRouter and a provider (one of 19 carded
  companies plus at least a few uncarded ones; jurisdictions not stated on any page read), none of whose
  zero-retention status is documented for routed traffic. The ZDR/opt-in features I could read (Together,
  Fireworks) are provider-account settings that HOPEFX cannot control through a router.
  To come anywhere near directive 43 you would need, at minimum: pin one provider, turn off the other providers in
  settings (and confirm that this also covers providers with no docs card, which is UNVERIFIED), obtain that provider's *API* data terms (not the website privacy policy) and confirm
  ZDR applies to HF's account with them, and read OpenRouter's and HF's terms. None of that is established by
  these pages. Until then the correct state is: **blocked**, and this research does not change it.
* **Directive 63 item 7** (nothing leaves our boundary and nothing is paid for without the owner's approval for
  that run; trading data, user data, credentials, Dukascopy and CANDOR never go out): every call is both an
  egress and a payment, so each run needs an approval record naming model, provider, token cap and data class.
  Prompts must be built only from public or synthetic material (e.g. the pinned public eval datasets in the
  manifest), with a deny-by-default content gate in the gateway. The API token itself is a credential: it must
  never be placed in prompts, logs or the repo and must be saved through the credential flow, not typed into
  the chat or `.env.example`. The Responses API **Remote MCP** option and server-side tool calling let the
  *router* contact third-party URLs on our behalf; the gateway should refuse `type: "mcp"` tool entries, which
  would otherwise be a second execution path outside `ToolBus`.
* **Directive 63 items 3 and 5** (licence before download; replace only on a measured win): hosted use sidesteps
  weight licences (no download) but not model-terms or provider-terms questions, and any hosted model would
  enter as a *candidate beside the incumbent*, off until a same-test measurement says otherwise.

### 3.4 What it could do for the tier plan

Mapped to `docs/architecture/model-tiers.md` and `docs/architecture/planner-and-escalation.md` (read in full):

* **Hosted planner candidate.** The planner slot already allows a candidate tagged `hosted`, refused unless
  policy permits hosted AND `egress_state["hosted_allowed"] is True`. This API is a way to fill that slot with a
  frontier-ish open-weights model with no local GPU. The OpenAI-compatible surface (`/v1/chat/completions`,
  `/v1/responses`, tool calling, JSON-schema structured output, `reasoning.effort`) maps cleanly to
  `PlanProposal` as *data*; proposals still only execute via `dispatch_proposal` -> `GovernedToolset` ->
  `ToolBus.invoke`. Nothing in the docs requires us to let the provider execute tools.
* **L/XL capacity without a GPU box.** The manifest registers Qwen3-32B / 30B-A3B (L) and 235B-A22B (XL) as
  not eligible on this CPU-only host. Hosted serving could make an L/XL-class model *measurable* (via
  `record_eval`) without owning hardware. In the 2026-12-03 cached snapshot of the models page (1.10) Qwen3-32B and
  Qwen3-30B-A3B are each served by one provider (deepinfra), `Qwen3-235B-A22B` appears only as the different
  `-Instruct-2507` checkpoint (deepinfra, parasail), and Qwen3-4B/8B and the other manifest models do not appear
  in that trending subset (availability UNVERIFIED). Single-provider availability means pinning and failover
  cannot both hold for the L models.
* **Escalation cascade (`cascade`/`escalate`).** The `cost` per tier needs a number; `GET /v1/models` returns
  per-provider USD per million tokens, latency and throughput, a ready source for tier cost/latency inputs and
  for the budget check performed *before* sampling. The `consistency` step with `k >= 2` samples multiplies spend
  by k at each tier, so the credit arithmetic matters: at the example prices ($1.69-$2.10 input and $3.38-$4.40
  output per million tokens for one large model) a run is cheap in dollars but the monthly included credit is only
  $2.00 on PRO.
* **Evaluation of the guard-model/planner ideas** on public datasets only (the manifest's eight pinned public
  eval sets) is the lowest-risk first use, because no trading, user or credential data is needed. It still
  needs the per-run owner approval.
* **What it cannot do:** train or fine-tune (nothing on the pages), host our model, store our data, run
  backtests, serve ML for trading signals, guarantee a model revision, or give us the kind of audit trail
  `ai/gateway` expects without us building it (the provider that served a request is visible only in
  response metadata/usage views, whose exact fields were not verified). It does not replace `ml/` artifacts,
  the staleness/drift gates, or the risk path, and none of those should ever depend on it.

### 3.5 Build implications (for the owner to approve before any code)

1. A new gateway leg behind the existing egress state, **off by default**, requires `hosted_allowed`, an
   approved run record (model, provider pin, max tokens, max USD, data class = public/synthetic only) and a
   non-proposer approver. It must fail closed when the egress state is missing or malformed.
2. Pin the provider with the model-id suffix (single-provider models make this unavoidable) and record the provider model id (not only the repo id) in every
   `record_eval` and audit line; treat a change in either as a new unmeasured model.
3. A hard spend ceiling and per-call token cap enforced locally (the docs document no hard cap for personal
   accounts); count `usage.prompt_tokens_details.cached_tokens` to reconcile cost; pre-flight price lookup from
   `GET /v1/models`.
4. Deny-list in the gateway: remote MCP tools, any tool whose arguments bind to `ToolBus.invoke` keywords, any
   prompt containing trading data, user data, credentials, Dukascopy or CANDOR content (scanner + test that
   fails on the pre-fix tree, per CLAUDE.md).
5. Do not send `X-HF-Session-Id` unless a conversation really needs cache stickiness; prompt caching stores
   prefixes at the provider for an undocumented period.
6. Token handling: fine-grained, inference-only permission; stored via the credential mechanism, never in
   `.env.example`; rotation procedure; no token in logs.
7. Tests first: fake transport only (no network in CI), assertions that the leg is unreachable when the egress
   policy is unsaved, when the approval is missing, and when the request carries a forbidden data class.

### 3.6 Open questions for the owner (recommendation attached)

1. Is a three-party chain (HF, OpenRouter, provider) acceptable at all under directive 43's "one vendor"
   wording? Recommendation: **no** until HF, OpenRouter and the pinned provider each give written API terms
   (retention, training, region). If not acceptable, treat HF Inference Providers purely as a research/eval
   convenience for public data, or drop it in favour of a direct single-vendor contract.
2. Which jurisdictions may a prompt reach? No page I read states provider headquarters or processing region
   (only DeepInfra and Fireworks say their servers are in the US; Baseten says "varying infrastructure regions
   around the world"). Recommendation: allow-list by named provider and require a written statement of
   processing region before any approval; do not infer residency from a provider's name.
3. Who is the "one vendor" if hosted use is ever approved: HF, or a provider contracted directly (skipping the
   router)? Recommendation: a direct contract, because only then are the ZDR and no-training toggles ours.
4. Spending: fund via a purchased-credit balance with a small cap, or the PRO $2 credit? PRO's subscription
   price is not on the pages read (UNVERIFIED). Recommendation: a prepaid, small, capped balance, separate from
   any trading-related account.
5. Should first use be limited to the guard-model/planner evaluation on the pinned public eval sets, with every
   run individually approved (directive 63 item 7)? Recommendation: yes.
6. Do we want the planner leg at all, given the planner only emits proposals that the local `GovernedToolset`
   gates? Recommendation: measure a local S/M planner first; hosted is justified only by a measured win on the
   same test (directive 63 items 4-5).

### 3.7 Not verified in this note

Rate limits and quotas; SLAs; whether OpenRouter stays in the path for pinned requests; whether ZDR or
no-training holds for HF-routed traffic at any provider; data residency per provider; the provider-side data pages and DPAs named by the policies; ten providers' policies beyond a
machine summary, plus Mistral and Nebius (no policy returned); whether single-provider pins cover providers with
no docs card; current model availability and
prices; the Pro/Team/Enterprise subscription prices; what response metadata names the serving provider; HF's and
OpenRouter's own terms; the behaviour of any endpoint (no endpoint was called).
