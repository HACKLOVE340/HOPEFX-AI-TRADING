# Hugging Face Inference Providers: text and API tasks (doc 02)

> **Status: research record. Nothing here is built, wired, enabled or approved.**
> No inference endpoint was called, no token was created or read, and no code
> sample was run. Every claim marked **read-at-source** was read in full from the
> URL beside it on **2026-12-03** through a page scrape (markdown, main content
> only). Some pages were served from the scraper's cache; the cache date is
> given per page where the scraper reported one. Anything I could not confirm is
> marked **UNVERIFIED**. Statements about this repository are read from files in
> this checkout and are labelled **repo**.
>
> Standing rules this document answers to: OWNER_DIRECTIVES 43 (hosted AI stays
> local-only until counsel has read the vendor terms), 63 (standing brief; item 3
> licence before download, item 6 gates never move incl. the §A22 egress policy,
> item 7 nothing leaves the boundary without the owner's approval for that run,
> item 11 list what was not verified).

## 0. How to read this

Sections 1 to 6 are the API and embedding pages, section 7 the tasks index and
section 8 the classic "task" pages (what each page says, parameter names verbatim).
Section 9 lists what was not read or only partly read, section 10 states that
nothing was executed, and section 11 is the critical part: what any of it means
for HOPEFX.

Shared facts that recur on every page (read-at-source, all pages below):

* Auth header: `authorization`, form `'Bearer: hf_****'`, a personal access token
  with the "Inference Providers" permission (task pages) or the fine-grained
  "Make calls to Inference Providers" permission (guides).
* The OpenAI-style router base URL is `https://router.huggingface.co/v1`. The
  Anthropic-style base is `https://router.huggingface.co` (the SDK appends
  `/v1/messages`). The zero-shot page shows a per-provider path:
  `https://router.huggingface.co/hf-inference/models/<model>`.
* Provider selection is a suffix on the model id: `<repo>:<provider>` (for
  example `...:novita`, `...:together`), or `:fastest` / `:cheapest`; without a
  suffix "default routing" applies (responses-api, messages-api, function-calling).
* The guides require "a Hugging Face account with compute credits (purchased, or
  included with PRO, Team, or Enterprise)" (messages-api, responses-api).
  Calls are therefore metered and billed to an HF account.
* Model ids quoted in examples (for instance `deepseek-ai/DeepSeek-V4.1-Flash`,
  `moonshotai/Kimi-K3.1-Pro`, `thinkingmachines/Inkling-2-Mini`) are copied from
  the pages. **I did not check that any of them exist or are served**; treat the
  ids as illustrative strings from the docs.

## 1. Chat Completion

URL: https://huggingface.co/docs/inference-providers/tasks/chat-completion
(scraper cache 2026-12-02). Read in full.

**Purpose (read-at-source).** "Generate a response given a list of messages in a
conversational context, supporting both conversational Language Models (LLMs) and
conversational Vision-Language Models (VLMs)." It is "a subtask of
`text-generation` and `image-text-to-text`". The API "supports: Using the chat
completion API compatible with the OpenAI SDK. Using grammars, constraints, and
tools. Streaming the output."

**Recommended models list: not present.** The task asked for the page's
"Recommended models" list. The scraped page has no such heading (its section
list is API Playground, Using the API with LLM and VLM snippets, API
specification with Request and Response). Whether the live page renders one
client-side is **UNVERIFIED**. The page's snippets name `meta-llama/Llama-3.1-8B-Instruct:deepinfra`
(LLM) and `deepseek-ai/DeepSeek-V4.1-Flash-1017:together` (VLM) only as examples.

**Request payload, parameter names and constraints as the page states them:**

| Field | Type | What the page says |
|---|---|---|
| `messages*` | object[] | "A list of messages comprising the conversation so far." Each has `role*` (string), `content*` (string, or an array of `{type: "text", text*}` / `{type: "image_url", image_url: {url*}}` parts), optional `name`; an assistant message may carry `tool_calls*` with `id*`, `type*`, `function{name*, description, parameters}` |
| `max_tokens` | integer | "maximum number of tokens that can be generated" |
| `temperature` | number | "between 0 and 2"; "alter this or `top_p` but not both" |
| `top_p` | number | nucleus sampling mass |
| `seed` | integer | no description |
| `stop` | string[] | "Up to 4 sequences" |
| `frequency_penalty`, `presence_penalty` | number | each "between -2.0 and 2.0" |
| `logprobs` | boolean | return log probabilities of output tokens |
| `top_logprobs` | integer | "between 0 and 5"; requires `logprobs: true` |
| `reasoning_effort` | string | "Constrains effort on reasoning... Common values: none, minimal, low, medium, high, xhigh. Support and defaults are provider and model-dependent." |
| `response_format` | one of | `{type: "text"}`; `{type: "json_schema", json_schema{name*, description, schema, strict}}`; `{type: "json_object"}`. `strict`: "if true, the model will always follow the exact schema" |
| `tools` | object[] | "Currently, only functions are supported as a tool." Each: `type*`, `function{name*, description, parameters}` |
| `tool_choice` | one of | `auto`, `none`, `required`, or `{function{name*}}` |
| `tool_prompt` | string | "A prompt to be appended before the tools" |
| `stream` | boolean | SSE when true |
| `stream_options.include_usage` | boolean | extra final chunk with `usage`, `choices` empty |

**Response (non-stream):** `choices[]` with `finish_reason`, `index`, `logprobs`,
and `message` that is either `{content, role, tool_call_id}` or
`{role, tool_calls[{function{arguments (string), description, name}, id, type}]}`;
plus `created`, `id`, `model`, `system_fingerprint`, `usage{completion_tokens,
prompt_tokens, total_tokens}`. **Stream:** chunks carry `delta` (same two
shapes, tool-call deltas have `index`), `finish_reason`, `usage`.

**Limits.** The page states no rate limit, no maximum `messages` length, no
maximum `max_tokens`, and no context window. Those depend on the model and
provider. **UNVERIFIED** for every concrete number.

**Note for later sections.** `tool_calls[].function.arguments` is a **string**
the model wrote. It is model output, not validated data, until we validate it.

## 2. Responses API (beta)

URL: https://huggingface.co/docs/inference-providers/guides/responses-api
(fresh scrape). Read in full.

**Purpose.** "The Responses API (from OpenAI) provides a unified interface for
model interactions with Hugging Face Inference Providers. Use your existing OpenAI
SDKs to access features like multi-provider routing, event streaming, structured
outputs, and Remote MCP tools." Marked **beta** in the page title. "All Inference
Providers chat completion models should be compatible with the Responses API."

**Surface (read-at-source).**

* Endpoint: `POST https://router.huggingface.co/v1/responses`;
  `client.responses.create(model, instructions, input, ...)`; `response.output_text`.
* `input` is a string, or a list of messages with roles `developer`, `system`,
  `user`; content parts `input_text` and `input_image` (`image_url`).
* Streaming: `stream=True`; events named `response.created`, `output_text.delta`,
  `response.completed` ("semantic events").
* Tools: `tools` array; function tools are flat (`type: "function"`, `name`,
  `description`, `parameters`), unlike chat completion's nested `function` object.
  `tool_choice: "auto"`. The page says "The router handles the function calls and
  returns tool events." What "handles" means for a client-side function tool is
  **UNVERIFIED**: the example prints the response and never shows a result being
  sent back.
* Structured outputs: Python `client.responses.parse(..., text_format=Model)`
  yielding `response.output_parsed`; the TypeScript and curl examples pass
  `response_format: {type: "json_schema", json_schema{name, schema, strict: true}}`
  (note: this is the chat-completion field name, not OpenAI's native
  Responses `text.format`; whether both work is **UNVERIFIED**).
* **Remote MCP**: a tool of `type: "mcp"` with `server_label`, `server_url`
  (example `https://gitmcp.io/openai/tiktoken`), `allowed_tools`, and
  `require_approval: "never"`. "Provide the MCP server URL and allowed tools, and
  the Responses API handles the calls for you." So the **router** executes calls
  against an MCP server on the public internet. The page does not say who runs
  the MCP client, how `require_approval` other than `"never"` behaves, or what
  authentication is forwarded. All **UNVERIFIED**.
* Reasoning: `reasoning={"effort": "low" | "medium" | "high"}`; "Some open-source
  reasoning models expose effort tiers."
* Built-in tool orchestration is the headline: "Invoke functions, server-side MCP
  tools, and schema-validated outputs without changing endpoints."

**Limits.** None stated.

## 3. Messages API (Anthropic style)

URL: https://huggingface.co/docs/inference-providers/guides/messages-api
(fresh scrape). Read in full.

**Purpose.** "The Messages API (from Anthropic) lets you call Inference Providers
with the Anthropic SDKs. It works with every chat model, whatever the provider
serving it, and it's the API Claude Code uses."

**Surface (read-at-source).**

* Endpoint `POST https://router.huggingface.co/v1/messages`; SDK
  `base_url="https://router.huggingface.co"`.
* Auth: pass the token as `auth_token` (`authToken` in TypeScript): "the router
  expects an `Authorization: Bearer` header and doesn't accept `x-api-key`."
* `max_tokens` is **required**. "Reasoning models return a `thinking` block
  before the text and spend part of `max_tokens` on it, so leave them enough
  room."
* Streaming events: `message_start`, `content_block_start`, `content_block_delta`,
  `content_block_stop`, `message_delta`, `message_stop`.
* Tool use: tools defined as `name`, `description`, `input_schema` (JSON
  Schema); the model stops with `stop_reason: "tool_use"`; the caller runs the
  tool and returns a `tool_result` block with `tool_use_id`. The loop is
  **client-driven**: the page shows our code executing the tool.
* It documents using the Claude Agent SDK against the router by setting
  `ANTHROPIC_BASE_URL=https://router.huggingface.co` and
  `ANTHROPIC_AUTH_TOKEN` to the HF token, with `allowed_tools=["Read","Glob","Grep"]`.
  This is a statement about a developer tool, see section 11.7.

**Limits.** None stated beyond "`max_tokens` is required".

## 4. Tool Calling (function calling)

URL: https://huggingface.co/docs/inference-providers/guides/function-calling
(scraper cache 2026-12-02). Read in full.

**Purpose.** Models "interact with external tools and APIs by generating
structured function calls based on user input".

**Surface (read-at-source).**

* Chat-completion shape: `tools=[{"type":"function","function":{"name",
  "description","parameters":{type:"object", properties, required}}}]`;
  `tool_choice`.
* Loop: call, check `response_message.tool_calls`, `json.loads(tool_call.function.arguments)`,
  run the function, append `{"tool_call_id", "role": "tool", "name", "content"}`,
  call again. The loop is client-driven.
* The page's own warning: "models might try to call functions that don't exist,
  so we need to account for that as well." Its example `if/elif` dispatch has no
  default branch.
* `tool_choice`: `auto` ("0 or more times"), `required` ("Must call at least one
  function"), or `{"type":"function","function":{"name":...}}` to force one. "Currently,
  `huggingface_hub.InferenceClient` does not support the `tool_choice`
  parameters that specify which function to call."
* **Strict mode**: add `"strict": True` and `"additionalProperties": False` to
  the function schema; "no additional properties are allowed, all required
  parameters must be provided, and data types are strictly enforced." And:
  "Strict mode is not supported by all providers."
* Streaming with tool calls: `delta.tool_calls`; "Streaming is not supported by
  all providers"; a "dynamic model compatibility table" is linked at
  https://huggingface.co/inference-providers/models (not read).
* Provider choice: "By switching provider, you can see the model's response
  change because each provider uses a different configuration of the model."

## 5. Structured Outputs

URL: https://huggingface.co/docs/inference-providers/guides/structured-output
(fresh scrape). Read in full.

**Purpose.** Responses that follow "a specific JSON schema". The page's claim:
"Structured outputs guarantee a model returns a response that matches your exact
schema every time."

**Surface (read-at-source).**

* Schema from Pydantic `PaperAnalysis.model_json_schema()` wrapped as
  `response_format = {"type":"json_schema","json_schema":{"name","schema","strict":True}}`.
* Two clients: `huggingface_hub.InferenceClient(...).chat_completion(messages,
  response_format, model)` returning a string to `json.loads`; and the OpenAI
  client `client.beta.chat.completions.parse(..., response_format=PaperAnalysis)`
  returning `message.parsed`.
* Caveat on the page: "Structured outputs are a good use case for selecting a
  specific provider and model because you want to avoid incompatibility issues
  between the model, provider and the schema." And: "The biggest models are not
  always the best for structured outputs!"
* The example schema in step 1 lists only `required`, no `additionalProperties`.

**Tension to record.** The same documentation set says strict function schemas
are "not supported by all providers" (section 4) while this page says structured
outputs "guarantee" the schema. The guarantee is therefore a per-provider and
per-model claim. **UNVERIFIED** for any provider we might route to. A schema
guarantee, even where real, says nothing about whether the content is correct.

## 6. Feature Extraction (embeddings)

URL: https://huggingface.co/docs/inference-providers/tasks/feature-extraction
(fresh scrape). Read in full.

**Purpose.** "Converting a text into a vector (often called 'embedding')."
Example uses on the page: RAG retrieval, reranking by similarity to a query,
sentence similarity.

**Request.** `inputs*` (string or string[]), `normalize` (boolean),
`prompt_name` (string; "Must be a key in the `sentence-transformers`
configuration `prompts` dictionary", example `{"query": "query: "}` prepended
before encoding), `truncate` (boolean), `truncation_direction` (`left` | `right`).
**Response.** "Output is an array of arrays." Dimension, maximum input length,
maximum batch size, and pricing are not stated. **UNVERIFIED.**

**Recommended models (page).** One: `thenlper/gte-large`. Providers listed in the
snippet widget: Scaleway, HF Inference API, "+1" (third not named).
The page links `hf models ls --warm --pipeline-tag feature-extraction` as the
way to enumerate warm models.

## 7. Tasks index

URL: https://huggingface.co/docs/inference-providers/tasks/index (titled "API
Reference"; scraper cache 2026-12-01). Read in full, with its link list.

* Popular tasks (4): Chat Completion, Feature Extraction, Text to Image, Text to Video.
* Other tasks (15), each read below: Audio Classification, Automatic Speech
  Recognition, Fill Mask, Image Classification, Image Segmentation, Image to
  Image, Object Detection, Question Answering, Summarization, Table Question
  Answering, Text Classification, Text Generation, Token Classification,
  Translation, Zero Shot Classification.
* The index's own prev/next links name `guides/evaluation-inspect-ai` and
  `hub-api` (not read). The task pages' neighbours also mention
  `image-text-to-text` (not read).

## 8. Task pages: summary table (all read in full, 2026-12-03)

Base URL for each: `https://huggingface.co/docs/inference-providers/tasks/<slug>`.
Common request shape: `inputs*` plus an optional `parameters` object. "Provider"
is what the page's snippet shows.

| Task (slug) | Purpose (page wording, short) | `inputs` | `parameters` (names) | Response | Recommended models named on the page | Provider shown |
|---|---|---|---|---|---|---|
| Text Classification (`text-classification`) | "assigning a label or class to a given text"; sentiment, NLI, grammar | string | `function_to_apply` (sigmoid, softmax, none), `top_k` | array of `{label, score}` | `distilbert/distilbert-base-uncased-finetuned-sst-2-english`, `ProsusAI/finbert` ("financial sentiment"), `cardiffnlp/twitter-roberta-base-sentiment-latest`, `papluca/xlm-roberta-base-language-detection`, `meta-llama/Prompt-Guard-86M` ("text generation attacks"); snippet uses `meta-llama/Llama-Prompt-Guard-2-86M` | HF Inference API |
| Token Classification (`token-classification`) | label some tokens: NER, PoS | string | `ignore_labels`, `stride`, `aggregation_strategy` (none, simple, first, average, max) | array of `{entity_group, entity, score, word, start, end}` | `dslim/bert-base-NER`, `FacebookAI/xlm-roberta-large-finetuned-conll03-english`, `blaze999/Medical-NER` | HF Inference API |
| Summarization (`summarization`) | shorter version preserving key information; extractive or generative | string | `clean_up_tokenization_spaces`, `truncation` (do_not_truncate, longest_first, only_first, only_second), `generate_parameters` | `{summary_text}` | `facebook/bart-large-cnn` (English news), `Falconsai/medical_summarization` | HF Inference API |
| Translation (`translation`) | text from one language to another | string | `src_lang`, `tgt_lang`, `clean_up_tokenization_spaces`, `truncation`, `generate_parameters` | `{translation_text}` | `google-t5/t5-base` (snippet: `google-t5/t5-small`) | HF Inference API |
| Question Answering (`question-answering`) | extractive answer from a given text | object `{context*, question*}` | `top_k`, `doc_stride`, `max_answer_len`, `max_seq_len`, `max_question_len`, `handle_impossible_answer`, `align_to_words` | array of `{answer, score, start, end}` | `deepset/roberta-base-squad2`, `distilbert/distilbert-base-cased-distilled-squad`, `google/tapas-base-finetuned-wtq` | HF Inference API |
| Table Question Answering (`table-question-answering`) | answer about a table | object `{table*, question*}` | `padding` (do_not_pad, longest, max_length), `sequential`, `truncation` | array of `{answer, coordinates, cells, aggregator}` | `google/tapas-base-finetuned-wtq` | HF Inference API |
| Zero Shot Classification (`zero-shot-classification`) | classify against labels not necessarily trained on | string | `candidate_labels*` (string[]), `hypothesis_template`, `multi_label` | array of `{label, score}` | `facebook/bart-large-mnli`, `MoritzLaurer/ModernBERT-large-zeroshot-v2.0` | HF Inference API (raw `requests` to `router.huggingface.co/hf-inference/models/...`) |
| Fill Mask (`fill-mask`) | predict the masked token | string with mask token | `top_k`, `targets` | array of `{sequence, score, token, token_str}` | `FacebookAI/xlm-roberta-base` (snippet: `google-bert/bert-base-uncased`) | HF Inference API |
| Text Generation (`text-generation`) | "Generate text based on a prompt"; for messages use chat-completion | string | `adapter_id` (LoRA), `best_of`, `decoder_input_details`, `details`, `do_sample`, `frequency_penalty`, `grammar` (json, regex, json_schema), `max_new_tokens`, `repetition_penalty`, `return_full_text`, `seed`, `stop`, `temperature`, `top_k`, `top_n_tokens`, `top_p`, `truncate`, `typical_p`, `watermark`; plus `stream` | `generated_text` and optional `details`; SSE when streaming | `google/gemma-2-2b-it`, `Qwen/Qwen3-Coder-480B-A35B-Instruct`, `openai/gpt-oss-120b`, `zai-org/GLM-4.5`, `Qwen/Qwen3-4B-Thinking-2507`, `Qwen/Qwen2.5-7B-Instruct-1M`, `Qwen/Qwen2.5-Coder-32B-Instruct`, `deepseek-ai/DeepSeek-R1` | none: "no snippet examples... as no providers support it yet" |
| Audio Classification (`audio-classification`) | label for an audio clip | base64 string (or raw bytes if no `parameters`) | `function_to_apply`, `top_k` | array of `{label, score}` | none named | none: "no providers support it yet" |
| Automatic Speech Recognition (`automatic-speech-recognition`) | transcribe audio | base64 string (or raw bytes) | `return_timestamps`, `generation_parameters` (temperature, top_k, top_p, typical_p, epsilon_cutoff, eta_cutoff, max_length, max_new_tokens, min_length, min_new_tokens, do_sample, early_stopping, num_beams, num_beam_groups, penalty_alpha, use_cache) | `{text, chunks[{text, timestamp[]}]}` | `openai/whisper-large-v3` | fal, Together AI, "+2" |
| Image Classification (`image-classification`) | one label per whole image | base64 string (or raw bytes) | `function_to_apply`, `top_k` | array of `{label, score}` | `google/vit-base-patch16-224`, `facebook/deit-base-distilled-patch16-224` | HF Inference API |
| Image Segmentation (`image-segmentation`) | mask per object | base64 string | `mask_threshold`, `overlap_mask_area_threshold`, `subtask` (instance, panoptic, semantic), `threshold` | array of `{label, mask (base64), score}` | `facebook/mask2former-swin-large-coco-panoptic` | fal, HF Inference API |
| Image to Image (`image-to-image`) | style transfer, colourise, upscale, edit | base64 string | `prompt`, `guidance_scale`, `negative_prompt`, `num_inference_steps`, `target_size{width*, height*}` | image as raw bytes | `black-forest-labs/FLUX.1-Kontext-dev`, `kontext-community/relighting-kontext-dev-lora-v3` | fal, WaveSpeedAI |
| Object Detection (`object-detection`) | boxes and labels | base64 string | `threshold` | array of `{label, score, box{xmin, xmax, ymin, ymax}}` | `facebook/detr-resnet-50` | HF Inference API |

Observations that hold across the table (read-at-source unless marked):

* The classic NLP tasks are served by the first-party "HF Inference API"
  provider; the page snippets use `provider="hf-inference"`. Third-party
  providers appear for ASR, segmentation, image-to-image, and chat models.
* No page states a price, a rate limit, a maximum input length, or a latency.
* Two pages (text-generation, audio-classification) say no provider supports
  the task today. So those pages document an API shape that nothing serves via
  this router at the time of reading.
* `meta-llama/Prompt-Guard-86M` is a Meta model under a custom licence (licence
  text **not read by me**; directive 63.3 sends custom licences to the owner).

## 9. Pages not read or partly read

**Not read at all (outside the assigned list or only linked):**

* `tasks/text-to-image`, `tasks/text-to-video`, `tasks/image-text-to-text`
  (popular or neighbouring tasks; presumably covered by a sibling document).
* `guides/evaluation-inspect-ai`, `hub-api`, `prompt-caching`, `routing`,
  `providers`, `security`, `integrations/claude-code`, `integrations/index`,
  https://huggingface.co/inference/models, https://huggingface.co/inference-providers/models
  (the "dynamic model compatibility table"), https://huggingface.co/playground.
  Pricing, rate limits, data-retention terms and each provider's terms are
  therefore **entirely unread**. They decide whether hosted use could ever pass
  directive 43; this document cannot answer that.
* The external pages the guides link to: the OpenAI Responses reference, the
  Anthropic API reference, the Model Context Protocol.
* Model cards and licence files of every model named above. **No licence was
  read.** Nothing in this document makes any model or dataset "allowed".

**Read, with a gap:**

* `tasks/chat-completion`: the "Recommended models" list the task expected is
  absent from the scraped page (section 1). Interactive snippet widgets
  (provider and client pickers) render client-side and are not in the text; only
  the default snippet was captured.
* `tasks/feature-extraction`: the snippet widget showed providers "Scaleway, HF
  Inference API, +1"; the code body for that task did not render in the scrape.
* Scrape served several pages from cache (dates in each section header), so a
  newer live revision may differ.

## 10. Nothing was executed

No request was made to `router.huggingface.co`, no `HF_TOKEN` was read or looked
for, and no sample was run. Statements about behaviour (what a provider does with
`strict`, what the router does with `require_approval`) are the page's words, not
observations.

## 11. What this means for HOPEFX

This section is analysis, not a proposal to build. Where I say "could", I mean
"there is a place in the design where it would fit", not "it should".

### 11.1 The precondition: hosted is blocked, and these APIs are all hosted

Every API on these pages is a hosted router that bills an HF account and routes
to third-party providers (Together, Novita, fal, Scaleway, ...). Under
directive 43 hosted AI stays local-only until counsel has read the vendor terms,
then "one vendor with zero retention and no training use by default". Under the
repo's egress policy (`ai/gateway/chain.py::egress_policy_state`, §A22 in
`docs/ai/MASTER_OUTSTANDING.md`), production is fail-closed until a superadmin
saves the platform configuration; with `llm_local_only` set, `resolve_embedding_model`
returns the local leg or nothing (**repo**).

Two specific problems with the router model that no page addresses:

1. **The router is not one vendor.** The same model id resolves to different
   providers ("default routing", `:fastest`, `:cheapest`), and the function-calling
   page says "each provider uses a different configuration of the model". Directive
   43 wants *one vendor* with zero retention. Default routing violates that by
   construction; only a pinned `:provider` suffix could comply, and that pins us to
   a provider whose terms I have not read.
2. **The retention and training terms are on pages I did not read** (`security`,
   `providers`). UNVERIFIED. Do not assume HF's own policy covers third-party
   providers behind the router.

Conclusion: nothing below may be enabled until the owner and counsel clear a
named provider. The design notes below describe where governance would sit *if*
that happens. They are not a case for it.

### 11.2 Mapping onto the gateway, chain, tiers and planner slot

* **OpenAI-compatible chat completion** is the cleanest fit. The existing
  gateway already has per-vendor adapters with `embed(...)` and chat legs
  (`ai/gateway/adapters.py`, **repo**), and `ai/gateway/chain.py` already models
  a leg as provider plus model. A hosted HF leg would be one more `ChainLeg`
  behind the existing credential guard, audit, budget and egress checks. It must
  not get a bypass: it is a leg like any other and is refused unless
  `egress_state["hosted_allowed"] is True` (planner-and-escalation.md).
* **Planner slot.** `ai/gateway/planner_slot.py` already says any model, hosted
  or local, may fill the slot, tagged local or hosted with a tier, and a hosted
  planner "is refused unless the policy permits hosted AND `hosted_allowed` is
  True". An HF-routed model would be a *hosted* candidate. Its `PlanProposal` has
  "no execute surface"; its only route is `dispatch_proposal` to `GovernedToolset`.
  That structure already neutralises the tool-calling features below.
* **Tiers.** HF's router would not be a tier (tiers are about hardware-gated
  *local* S/M/L/XL models). If used at all it is a planner-slot candidate or a
  gateway leg. The manifest already pins `Qwen/Qwen3-32B` (L), which is also the
  model the structured-output page uses. Running that locally on a GPU the owner
  approves is a different thing from renting it through a router.
* **Eval gate.** Directive 63.4 and 63.5: test the candidate beside the
  incumbent on the same inputs and replace only on a measured win. The frozen
  suite (`ai/evals/model_eval.py`, 75 items, 25 held-out) takes any
  `callable(prompt) -> str`; an HF-routed model would be one such callable. It
  would need `record_to_registry` evidence like any other model. Remember that
  routing variance (11.1) means the same id can score differently on different
  days; an eval of `model:fastest` is an eval of a moving target, so a pinned
  provider suffix and a recorded provider name are the minimum for a reproducible
  number.

### 11.3 Tool calling: where governance must sit so a hosted model cannot bypass it

The three tool-calling styles differ in **who executes**:

| API | Who runs the tool | Risk for us |
|---|---|---|
| Chat completion `tools` and Messages `tool_use` | **Our code** runs it and sends the result back (read-at-source loops in sections 3 and 4) | The model only *proposes* a call. Safe if our dispatcher is the only executor. |
| Responses API function tools | Page says "the router handles the function calls and returns tool events" | Ambiguous (UNVERIFIED). Do not use until verified. |
| Responses API remote `mcp` tool | **The router** calls a server at `server_url`, `require_approval: "never"` in the example | The model's tool calls would execute **outside our process and boundary**, with no `ToolBus`. Incompatible with our model. |

Required placement, consistent with what the repo already enforces
(`ai/frameworks/governance.py::GovernedToolset`, `ai/tools/bus.py::ToolBus.invoke`,
**repo**):

1. **Use only the client-driven loops** (chat completion and Messages). Treat the
   Responses API server-side MCP and any router-executed tool as **forbidden** by a
   check at the adapter: the request builder must never emit a `type: "mcp"` tool,
   and must refuse a response containing router-side tool output items. A test that
   fails on the pre-change tree should prove the builder cannot be talked into it.
2. **Only declared tools are sent.** The `tools` array is generated from an
   APPROVED `AgentSpec` (`ai/agent/registry.py`), never from model text. The model
   cannot add tools by naming them.
3. **Every returned `tool_calls[]` / `tool_use` goes through
   `GovernedToolset` then `ToolBus.invoke` with no approval.** The page warns the
   model may call a function that does not exist; our dispatcher must treat that as
   a refusal with a recorded reason, not an error to retry, and must not have a
   fallthrough. The AgentSpec is re-resolved on every call (existing behaviour).
4. **Arguments are untrusted.** `function.arguments` is a model-written string.
   Parse as JSON, validate against the tool's own schema, and keep the existing rule
   that arguments binding to `ToolBus.invoke` keywords (`approved`, `operator`,
   `approval_context`, `allowed_actions`, `tool`) are refused. `tool_prompt` and a
   hosted `strict: true` are conveniences, not controls: the provider may not
   support strict (section 4) and a provider-side guarantee does not replace our
   check.
5. **Results are fenced.** What goes back as `role: "tool"` content or a
   `tool_result` block must pass `ai.guardrails.untrusted.guard` first
   (`ToolResult.as_prompt_data`), because a hosted model reads it.
6. **No credential or restricted data in the prompt.** Anything sent to a hosted
   leg is egress. The restricted classes (`trading_data`, `user_data`, `credentials`,
   `dukascopy`, `candor`) must never be placed in `messages` or `tools` for a hosted
   router. The existing chat tools are read-only lookups of the user's own balance,
   risk and chart; a hosted model would see those results. That is exactly the
   `user_data` problem, so a hosted chat leg for the assistant is a separate owner
   decision from a hosted planner that sees only platform facts.
7. **Gates do not move.** No page here changes risk, kill switch, staleness or
   drift behaviour and nothing here may route around them (directive 63.6).

### 11.4 Structured output and function calling versus the deterministic graders

`ai/evals/model_eval.py` grades with deterministic rules (`exact`, `normalised`,
`regex`, `numeric`, `choice`, `refusal`, `cite`) and **no model-as-judge**.

* Structured output makes the *shape* checkable by a schema, which fits the
  grading approach: a `json_schema` response is parseable, so a `numeric` or `choice`
  grader can read a field instead of regex-scraping prose. That would make
  some eval items cleaner. It is a harness convenience.
* It does **not** make answers right. The page's "guarantee" is about format. For
  trading analysis the dangerous failure is a well-formed, confident, wrong number.
  The existing suite grades arithmetic exactly (`ai/reasoning/arithmetic.py`) and
  states "no item asks for a price prediction". Keep that: schema validity must
  never be counted as a pass.
* Guarantee level is provider-specific (section 5 versus section 4). An eval that
  assumes `strict` held, without checking the returned JSON against the schema in
  our own code, would hide provider differences. Validate locally every time and
  record validation failures as failures.
* The same applies to tool calls: an eval of tool use should check that the
  proposed call is permitted by the AgentSpec and that the arguments validate, and
  count a call to a nonexistent or forbidden tool as a fail (the "tool_use_and_refusal"
  category already exists).
* Reproducibility: record model id, provider suffix, `seed` (field exists on chat
  completion; whether a given provider honours it is UNVERIFIED), temperature,
  `reasoning_effort`, and `system_fingerprint` (a response field) in the eval
  record, because different providers serve different configurations.

### 11.5 Embeddings (feature-extraction) and the memory vault

Could `feature-extraction` serve vault retrieval? Technically yes: it returns
vectors for a string or list of strings, and the repo already has
`resolve_embedding_model()` and `embed(...)` adapters. But the boundary rule
decides it, not the API:

* The vault boundary guard (`docs/architecture/knowledge-vault.md`, directive
  63.7): "Default: nothing leaves." The restricted set `trading_data`, `user_data`,
  `credentials`, `dukascopy`, `candor` is refused externally "always. No flag,
  approval or environment variable can unlock them." Only the exportable classes
  (`public_reference`, `own_research`, `public_eval`, `third_party_pinned`,
  `registry_snapshot`) may leave, and only with a per-run `BoundaryApproval`
  (approver other than proposer, expiry, `max_uses` or `byte_budget`).
* **An embedding request sends the text itself to the provider.** So embedding a
  vault document through a hosted router is a data egress of that document. It is
  allowed only if the document's class is exportable and an approval covers that
  run. Every irreplaceable ingested vault document and everything derived from user
  or trading data is out. Vectors are also not anonymous: they can leak content, so
  do not treat "we only send vectors out" as safe, nor "we only receive vectors in"
  as no egress (the *input* leaves).
* Practical consequence: hosted embeddings could at most be considered for
  **public reference material** (docs, public eval text) under a per-run
  approval, and a locally computed embedding is a better default for everything
  else. The memory side (`ai/memory/*`) must keep embedding calls behind the same
  class check; there is no such check in an HF client by default, so a hosted embed
  adapter would have to refuse on class before any bytes leave, and fail closed on
  an unknown class.
* Model-change cost: embeddings from different models are not comparable. Switching
  the embedding model means re-indexing everything. Derived indexes are classed
  reproducible in the vault, so that is affordable, but the vector dimension is not
  stated on the page (UNVERIFIED) and must be recorded with each index.
* Retrieval today is BM25 over curated docs, and `ai/assistant/rerank.py` is off
  for lack of feedback (CLAUDE.md routing table). Before adding any embedding
  retrieval, the directive 63.4 test applies: name a retrieval test, run BM25 and
  the embedding retriever on the same questions, compare recall@k and MRR with
  `ai/evals/memory_eval.py`. No measurement exists; the page offers none.
* A local sentence-embedding model (the page's `thenlper/gte-large` is one
  example; its licence is unread) pinned through the model manifest would meet the
  same need with no egress. That is the route that fits the owner's policy.

### 11.6 Which task APIs matter for a trading-analysis platform

Relevant, with the egress caveat that every one sends our text to a provider:

| Task | Possible use | Honest assessment |
|---|---|---|
| Text classification (finance sentiment) | News and headline sentiment | `ProsusAI/finbert` is named on the page. The repo already runs FinBERT locally (`data_layer.orchestrator.FinBERTScorer`, `NEWS_FINBERT_SENTIMENT`), and has a measured candidate in `ai/nlp/fin_sentiment.py`. A hosted FinBERT adds egress and cost for something already local. **Licence of FinBERT's training data is UNVERIFIED** (from memory it used a non-commercial finance phrasebank; the repo already rejected a different model for that exact reason on 2026-11-30). Directive 63.3 says a derived artifact inherits its parent's terms; check before any use. |
| Zero-shot classification | Tag a headline as rate, geopolitics, inflation without training | Plausible as a research aid. `candidate_labels` can be our own taxonomy. Not a trading signal; measure against labelled headlines before any use. |
| Token classification (NER) | Extract central banks, instruments, indicators | The repo already has deterministic extraction with evidence spans (`ai/nlp/extract.py`). A generic NER model (`dslim/bert-base-NER`: people, locations, organisations, misc) does not know instruments or indicators. Low value. |
| Summarization | Condense news or filings | Possible for public text only (egress). `facebook/bart-large-cnn` is trained on news. Summaries can drop or invent figures; never feed a summary to a gate. |
| Question answering / table QA | Answer from a supplied text or table | Extractive QA returns a span with `start`, `end` and a `score`, which is auditable. Table QA (`tapas`) on our trade tables would send trade data out: restricted class, refused. |
| Translation | Foreign-language news | Marginal. |
| Fill-mask | none | Irrelevant. |
| Audio classification, ASR | Voice features of the assistant | Audio classification has no provider per the page. ASR (`openai/whisper-large-v3`) would send voice audio, which is `user_data`; no local ASR was checked for this document. |
| Image classification, segmentation, object detection, image-to-image | Chart-image checks | The repo has local perception providers (`ai/perception/providers.py`, measured). Chart screenshots could contain account data. Irrelevant for the trading decision path. |
| Text generation (raw) | none | No provider serves it per the page. Use chat completion if anything. |

Direct statement: **none of the classic task APIs is something the trading
decision path should call**, hosted or not. They are research aids at most.
Sentiment and text features feed signals only after the owner's skill check
(`ml.oos_skill`) shows they beat the base rate, which has not been shown for any
text feature here.

### 11.7 A note on `tooling/agent_sdk`

The Messages page says the Claude Agent SDK can be pointed at
`https://router.huggingface.co` with an HF token. The repo's `tooling/agent_sdk/`
is a developer-only tool with an isolation rule (CLAUDE.md routing table). Pointing
it at a router would send repository content (which includes non-public files) to
third-party providers. That is an owner decision under directive 63.7, not
something to do silently. Nothing in this repo does it.

### 11.8 Concrete build implications (if the owner ever clears hosted use)

In dependency order, each with the evidence it would need:

1. **Do nothing first.** Directive 43 blocks hosted use. Keep §A22 fail-closed.
2. **Read the unread pages** (`security`, `providers`, `routing`, `prompt-caching`,
   pricing, each chosen provider's terms) and put them in front of counsel. This is
   the blocking input.
3. **Adapter shape** (design only): an `HfRouterAdapter` implementing the
   gateway's existing adapter protocol for chat and `embed`. It builds requests
   only from a fixed field allow-list taken from section 1 (no `tool_prompt`
   passthrough, no `mcp` tools, no `response_format` the caller did not declare),
   requires an explicit provider suffix (no default routing), records provider and
   `system_fingerprint` in `ai/gateway/audit.py`, and never logs the token (existing
   `credential_guard`).
4. **Egress class gate in the adapter**, failing closed on unknown class, before
   any byte leaves. Reuse the vault's `RESTRICTED_CLASSES` list rather than copying it.
5. **Tests that fail first**: an adapter given a `type: "mcp"` tool refuses; an
   unknown tool name from the model is a recorded refusal; an argument named
   `approved` is refused; a `trading_data` payload is refused; an unapproved agent
   is refused; a response with non-JSON `arguments` is a failure, not a retry loop.
6. **Measure before registering**: run the frozen eval suite on the candidate with a
   pinned provider and record `record_to_registry` evidence; compare to the local
   incumbent on the same inputs; replace nothing on a loss.
7. **Budgets**: gateway spend ceilings and audit already exist; the router adds a
   second, HF-side credit balance. Set a hard cap on the HF side so a loop cannot
   spend uncapped.

### 11.9 Open questions for the owner

1. Is any hosted router ever acceptable, given directive 43's "one vendor"? The HF
   router is a multi-provider broker; the only compliant use pins one provider.
   Does counsel review HF, the chosen provider, or both?
2. If hosted chat is cleared, may the assistant's read-only tool results (the
   user's own balance and risk figures) go to it? That is `user_data`. If not, the
   hosted leg can serve only platform-fact and public-reference questions.
3. Are hosted embeddings ever allowed for any vault class, or do embeddings stay
   local only? Recommendation: local only, with a measured BM25-versus-embedding
   comparison first.
4. May a developer point `tooling/agent_sdk` at a router? Default: no.
5. FinBERT and other third-party text models named on these pages: the owner has
   a rule that custom or non-commercial-derived licences go to the owner. None of
   those licences was read here.
6. Is a Responses API server-side MCP tool a permanent no? Recommendation: yes,
   because it executes outside `ToolBus`.

### 11.10 What I could not confirm (UNVERIFIED list)

* Whether the live chat-completion page shows a "Recommended models" list.
* The semantics of router-handled function calls in the Responses API, and what
  `require_approval` values other than `"never"` do for remote MCP.
* Whether a given provider honours `strict`, `seed`, `tool_choice`, `logprobs` or
  streaming (the guides say support varies).
* Embedding dimension, maximum input length, batch size, price and the third
  provider behind `feature-extraction`.
* Existence and licences of every example model id, including the DeepSeek,
  Kimi and Inkling ids quoted from the guides.
* Any price, rate limit, retention, training-use or data-processing term. None was
  read.
* Whether FinBERT's training data is non-commercial (stated from memory only).
