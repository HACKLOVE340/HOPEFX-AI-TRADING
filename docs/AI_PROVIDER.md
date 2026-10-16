# Choosing which AI model answers

> **Rewritten 2026-10-02.** This page used to say the provider was chosen with
> `LLM_BACKEND` and that only Claude and OpenAI were supported. That stopped
> being true when every model call moved behind `ai/gateway`, and it was the
> reason a local-only deployment saw "No LLM backend configured" on every AI
> page: the chat and strategy routes still asked those two variables. They now
> ask the gateway's own chain (`ai/assistant/routing.py`).

HOPEFX's AI features — the AI Assistant page, the support widget, the AI
Strategy generator, the generation console on AI Core, support-ticket answers
and the security-analysis agent — all reach a model through **one gateway**,
`ai/gateway/`. It owns the routing, the fallback between models, the spend
ceiling, the input/output guardrails and the audit record.

## Which model answers: the chain

Each kind of work has an ordered **chain** of models:

| Role | Used by | Default chain |
|------|---------|---------------|
| `reasoning` | chat, strategy generation | Anthropic → OpenAI → Google |
| `fast` | support answers, evals | Anthropic → Anthropic (smaller) → Google |
| `vision` | images attached to a chat | Google → Anthropic |
| `embedding` | vectors | OpenAI → Google |

If a model cannot answer — timeout, rate limit, outage, bad key, a local model
that is not pulled — the **next** model in the chain is tried. A refusal, a
guardrail rejection or a spend-limit denial is an answer and is not retried on
another vendor. A model whose vendor has no key is skipped.

A **superadmin changes the chain on AI Core** (`/ai-core`): the order per role,
the local model, local-first or local-only. That one setting is what every AI
page uses. **Hosted vendors are used only after the platform configuration has
been saved with "local only" off** — until then the gateway fails closed to the
local model (MASTER_OUTSTANDING §A22).

To see what will answer right now: `GET /api/chat/status` (or the line under the
AI Assistant title). It names the chat model, the image model, and — if nothing
can answer — why.

## Keys (hosted vendors)

Set any of these in the server's `.env`; each makes that vendor's legs usable:

| Variable | Vendor |
|----------|--------|
| `ANTHROPIC_API_KEY` | Anthropic (Claude) |
| `OPENAI_API_KEY` | OpenAI |
| `GOOGLE_API_KEY` (or `GEMINI_API_KEY`) | Google (Gemini) — leads the vision chain |
| see `ai/gateway/vendors.py` | OpenAI-compatible vendors (Moonshot, Qwen, DeepSeek, Mistral, Groq, xAI, OpenRouter, Together) |

`LLM_BACKEND`, `ANTHROPIC_MODEL` and `OPENAI_MODEL` still exist and are still read
by `_detect_llm_backend` as a fallback label, but they no longer decide whether
the AI is available or which model answers.

## A local model with Ollama (no key, nothing leaves the machine)

```env
LOCAL_MODEL_AUTOSTART=true          # start Ollama with the app and pull the models
LOCAL_MODEL_NAMES=llama3,llava      # first text model = chat; a vision model for images
# or, for a server on another host:
OLLAMA_BASE_URL=http://ollama.internal:11434
OLLAMA_LOCAL_ONLY_HOSTS=ollama.internal   # required for local-only mode on a non-loopback host
```

`scripts/install_ollama.sh` (or `.ps1`) installs Ollama. When no hosted vendor has
a key, a running local model **leads** every chain automatically. A local model
that is not pulled answers HTTP 404, which now falls through to the next leg
instead of stopping the chain.

**Images locally.** Only some local models can see. The gateway asks the server
(`/api/show` capabilities), then `OLLAMA_VISION_MODELS`, then the known families
(llava, llama3.2-vision, moondream, minicpm-v, qwen2.5vl, gemma3, …). A text-only
model is never handed an image. The `vision` role's local model is
`OLLAMA_VISION_MODEL`, else the first vision model in `LOCAL_MODEL_NAMES`, else
`llava`. If no model in the vision chain can see, the assistant says the image
was not read.

A local 8B model on a CPU is slow: one chat turn may take up to `CHAT_TIMEOUT_S`
(default 90 s).

## What the model is told about the platform

Every chat turn carries a bounded platform reference (`ai/assistant/knowledge.py`):
rules for honest answers, curated facts (`ai/assistant/platform_facts.md`), the
page list derived from the app's navigation (`ai/assistant/platform_pages.json`,
regenerate with `python scripts/ai_platform_catalogue.py --write`), the live
model routing (names only — never a key or a URL) and excerpts from the
user-facing guides, labelled as possibly out of date.

## Security — read this

- **Never paste an API key into a chat, ticket, screenshot, or commit.** A key is
  full billable access to your account.
- The key lives **only** in `.env` on the server. `.env` is gitignored — it is
  never committed and is not overwritten by deploys, so it's the correct place.
- If a key was ever exposed, **revoke and regenerate it immediately**
  (Anthropic console / OpenAI dashboard / Google AI Studio).
- No status endpoint returns a key: they report vendor names and booleans.
  (`GET /api/brain/status` used to return the raw key as `model`; fixed 2026-10-02.)

## Where it's used in the code

- `ai/gateway/` — chain, client (fallback, budget, guardrails, audit), adapters.
- `ai/assistant/` — routing status, platform reference, the shared chat path.
- `brain/llm_agent.py` — strategy generation and chat history (`backend="gateway"`).
- `api/chat.py`, `api/brain.py` — the endpoints the UI calls.
- The `.env.example` block under `LLM_BACKEND` documents every variable.

## Using a model fine-tuned with Unsloth

Unsloth is an **optional training tool**, separate from the API and trading
engine. HOPEFX does not install it on startup, download weights, start training,
or give an LLM permission to trade. Export the approved model to GGUF from
Unsloth on a machine with enough memory, then copy the GGUF to the machine
running Ollama. Follow the upstream export instructions for that model and its
chat template; a malformed template can produce unusable answers even when the
file loads.

On that machine, after reviewing the model source and export:

```bash
python scripts/import_unsloth_gguf.py /path/to/exported-model.gguf --name hopefx-assistant:trial
ollama list
ollama run hopefx-assistant:trial "Explain the difference between paper and live trading."
```

To import several exports at once, repeat `--model NAME=GGUF`:

```bash
python scripts/import_unsloth_gguf.py \\
  --model hopefx-assistant:trial=/path/to/assistant.gguf \\
  --model hopefx-research:trial=/path/to/research.gguf
```

For ordinary Ollama library models, use `ollama pull <model-id>` and list the
chosen identifiers in `LOCAL_MODEL_NAMES` (comma-separated) only when you
want startup to pull/warm them. Check disk, RAM and the local-model tier first;
listing many models does not make simultaneous inference free. There is no
fixed HOPEFX model-count limit in this import command. The operator chooses
which available model answers each AI role in AI Core. A community model
labelled "uncensored" is treated like any other local model: the gateway's
permissions, guardrails, risk controls and audit remain in force.

Google Antigravity is a coding-agent development platform, not an Ollama
model identifier. It needs a separate tool integration and cannot be imported
with `ollama pull` or this GGUF command.

The import checks the GGUF header and invokes `ollama create` with fixed argv;
no shell is involved. It does not change the active model. To opt in for chat,
set `OLLAMA_MODEL=hopefx-assistant:trial` in the server's private `.env`, keep
`LOCAL_MODEL_AUTOSTART=false` so startup does not pull a different model, and
start/restart Ollama and HOPEFX. The AI Core superadmin setting
`llm_local_model` can override that environment value; select the imported
model there if a non-default value was previously saved. Check
`GET /api/chat/status` and run an actual chat to verify which model answered.
The gateway retains its local-only egress policy, guardrails, budget handling,
and audit. A missing or failed model is reported as unavailable; it does not
block paper trading.

This is **model import and inference integration**. It does not embed the Unsloth
Studio UI or provide an in-app fine-tuning job. Those require a separate
resource-limited worker, dataset governance, access control, and runtime proof
on the target hardware. No training or live-inference result was obtained in
this offline development workspace.


## Planned adaptive routing and warm inference pools

The implementation guide is [`docs/ai/ADAPTIVE_MODEL_ENGINE_IMPLEMENTATION.md`](ai/ADAPTIVE_MODEL_ENGINE_IMPLEMENTATION.md). It covers hosted-only, local-only and hybrid operation, actual server/model discovery, quality-constrained routing, shared admission and warm residency. It is a plan, not an activated feature. Existing settings remain authoritative; do not assume new configuration keys exist until implemented. Antigravity remains separate from an Ollama/GGUF model: current Google documentation describes a managed agent API, which would require its own reviewed adapter/task integration and account/policy controls.
