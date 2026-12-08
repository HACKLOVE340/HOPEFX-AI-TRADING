# Assistant chat: the backend contract

What the trader assistant page and the superadmin assistant page call, the
shapes they send and receive, and what each error means. A frontend can be
built from this document alone. Code: `api/chat.py`,
`ai/assistant/conversations.py`, `ai/assistant/service.py`.

State on branch `claude/chat-latency`, 2026-12-07.

## One path for both roles

Both pages use the same routes. The **profile** is decided by the server from
the token's role, never by the client: `superadmin` for the superadmin role,
`trader` for every other role. `GET /api/chat/status` returns it as `profile`,
and every saved conversation carries it.

What the profile changes today: only the label stored with the conversation.
The chat agent's tools are the same five read-only lookups for both profiles
(`ai/agent/specs/chat.py`, AgentSpec `hopefx.assistant.chat`). Superadmin-only
read-only tools (engine state, admin data) are **not built**: they need their
own AgentSpec, approved by someone other than its owner, and routes behind
`require_superadmin_2fa`. That is a governance decision, not a code change, so
it was left out. Draft improvements stay the `draft_improvement` admin job.

## Endpoints

All require `Authorization: Bearer <access token>`. Turns are also subject to
the per-user AI quota (`core/ai_quota.py`, feature `chat`).

| Method | Path | Use |
|---|---|---|
| `POST` | `/api/chat/stream` | **Send a message.** NDJSON stream. The one send route both pages should use. |
| `GET` | `/api/chat/conversations` | List your saved conversations, most recent first. `?limit=` (default 100, max 500). |
| `POST` | `/api/chat/conversations` | Start a new, empty conversation. Body `{"title": ""}`. 201. |
| `GET` | `/api/chat/conversations/{id}` | One conversation with its messages, oldest first (at most 500, newest kept). |
| `PATCH` | `/api/chat/conversations/{id}` | Rename. Body `{"title": "..."}` (1–200 chars). |
| `DELETE` | `/api/chat/conversations/{id}` | Delete the conversation and every message in it. |
| `GET` | `/api/chat/status` | Who would answer, why not, the fallback, your `profile`, and `candidates`: every model with its state and which one is answering. Makes no paid call. |
| `POST` | `/api/chat/feedback` | `{"output_event_id": uuid, "label": "helpful" \| "needs_correction"}`. |
| `GET` | `/api/chat/notices` | Things the assistant raised on its own (risk thresholds). |
| `POST` | `/api/chat/notices/seen` | Mark them seen. |

Deprecated (still served, marked `deprecated` in OpenAPI):

| Route | Remaining callers (2026-12-07, after #423) | Move to |
|---|---|---|
| `POST /api/chat` (buffered) | `frontend/src/hooks/useApi.ts` `aiAssistantApi.send`, used by `components/chat/core/useChatStream.ts` (fallback when `stream` is missing) and `pages/superadmin/AIAssistantSection.tsx` (fallback when the stream fails) | `POST /api/chat/stream` |
| `POST /api/brain/chat` | none in `frontend/src` | `POST /api/chat/stream` |
| `DELETE /api/brain/chat/history` | none in `frontend/src` | `DELETE /api/chat/conversations/{id}` |
| `DELETE /api/chat/history` | `useApi.ts` `aiAssistantApi.clearHistory`, called from `useChatStream.ts` `clear()` only when `serverHistory` is off (the widget, Ask AI, the Workbench); `/assistant` deletes the saved conversation instead | `DELETE /api/chat/conversations/{id}` (the old route still clears the in-memory agent of a `session_id` label; it does not delete saved messages) |

**What the client sends today (2026-12-07, `claude/assistant-chat-history`).**
`/assistant` and `/admin/assistant` read and continue saved conversations:
they keep only the `conversation_id` in the persisted client store (per user
and page), load `GET /api/chat/conversations/{id}` on open, send
`conversation_id` with every turn, adopt the id from the first `status` frame,
re-read a `pending` reply every 3 s (at most 50 times), and list
`GET /api/chat/conversations` to resume, rename (`PATCH`) or delete
(`DELETE`). A 404 drops the remembered id. Until a conversation is chosen or
assigned, they still send their `session_id` label (`assistant`,
`superadmin-ai-assistant`), so a first turn continues the conversation that
label already maps to. The floating widget, Ask AI, the Workbench and the
presence still use browser-only threads with a `session_id` label
(`useChatStream` without `serverHistory`).

Rules added after review (pull request 433):

* A server-backed thread persists **only** its id: `persistableThreads` in
  `frontend/src/store/index.ts` writes `turns: []` for it, so a reload reads
  the messages from the server, never from browser storage.
* A history read that lands during a local send is scheduled again rather
  than dropped, so a reply pending from another device still finishes.
* Clear forgets the conversation as soon as its `DELETE` succeeds; if the
  replacement `POST /conversations` then fails, the next send starts one.
* The buffered `POST /api/chat` sends the same `conversation_id` as the
  stream. On `/admin/assistant`, a stream that drops **after** its `status`
  frame named a `reply_message_id` is not re-sent (the server finishes and
  saves that turn); the page re-reads the conversation instead.
* "New conversation" on `/admin/assistant` waits for a cancelled reply to
  settle, then creates the new conversation. The transcript is replaced only
  after the `POST` succeeds; a failed create leaves it on screen with the error.

Second review round (pull request 433, Codex at `83a0276db`):

* `/assistant` treats a stream that drops after its `status` frame named a
  `reply_message_id` like `/admin/assistant` does: it does not fall back to
  the buffered `POST /api/chat` (which would save the turn twice); it marks
  the reply as reading the saved copy and re-reads the conversation.
* Both pages refuse a send while `POST /conversations` is in flight (the
  conversation list is disabled too), so a prompt cannot land in the
  conversation being left.
* A saved assistant message carries `experience_event_id`, so a reloaded
  reply can still be rated (`POST /api/chat/feedback`).
* A refresh on `/admin/assistant` merges the saved messages with the
  page's own lookup and control-command results, which are never saved;
  each local result stays after the saved message it followed.
* A conversation created empty (`POST /conversations` with `title: ""`) is
  named by its first prompt on the server, at the first turn. The page does
  not defer the create to the first send, because a send without an id falls
  back to the `session_id` label's conversation, which may be the old one.

`POST /api/chat` saves its turns exactly as the stream route does, and returns
`conversation_id`, `reply_message_id` and `persisted` in its body.

## Sending a message

`POST /api/chat/stream`

```json
{
  "message": "what is my balance?",          // required, 1-4096 chars
  "conversation_id": "9f1c...",              // optional: continue this saved conversation
  "session_id": "tab-1",                     // optional, legacy label; see below
  "images": [{"media_type": "image/png", "data_b64": "..."}],   // optional, at most 4
  "generation_id": "...",                    // optional, Workbench job to discuss
  "hub_context": { ... }                     // optional, display-only Hub state
}
```

Which conversation the turn is saved in:

* `conversation_id` given: that conversation. If it is not yours (or does not
  exist) the response is **404 before any stream starts**, with the same body
  either way: `{"detail": "Conversation not found."}`.
* omitted: the conversation your `session_id` label maps to (no label = your
  default conversation), created on first use with the message as its title.
  To start a fresh thread, `POST /api/chat/conversations` and send its id.

Errors before the stream starts (plain JSON, not NDJSON):

| Status | When |
|---|---|
| 400 | An image is invalid (`detail` says which). |
| 401 / 403 | Not signed in, or the plan/quota dependency refused. |
| 404 | `conversation_id` is not yours, or a `generation_id` you do not own. |
| 429 | Quota or rate limit; `detail` says which. |
| 503 | The chat agent module could not be loaded. |

### Stream frames

`Content-Type: application/x-ndjson`; one JSON object per line. Unknown
`type`s must be ignored by the client (new frames may be added).

| `type` | Fields | Meaning |
|---|---|---|
| `status` | `state: "accepted"`, `conversation_id`, `user_message_id`, `reply_message_id`, `persisted`, `unsaved_reason` | First frame, sent before any model work. Show the user's message as saved; remember the ids. `persisted: false` means the conversation store could not be reached: the turn is still answered but will not be in the list (`unsaved_reason` says why). |
| `status` | `state: "working"` | A model is being asked (not sent when no model is reachable). Show a working indicator. |
| `delta` | `text` | Append to the answer. |
| `done` | `response`, `mode`, `provider`, `model`, `grounded`, `notice`, `images_seen`, `tools`, `experience_event_id`, `session_id`, plus the `status` ids | The turn is finished. `response` is the whole answer. |
| `error` | `message`, `partial: true`, plus the `status` ids | The model stopped after streaming part of an answer. What was streamed is saved with status `partial`. |

`mode` says who answered and must be shown:

* `model`: a language model; `provider`/`model` name it.
* `offline`: no model answered; the platform's own reference did. The text
  ends with *"Answered by local retrieval, not a language model."* and
  `notice` says why no model answered (none configured, timed out, failed).
* `partial`: the model stopped early.

`tools`: read-only lookups made this turn, `[{tool, ok, data, error}]`.

### Leaving mid-answer, and coming back

If the client disconnects (navigation, reload, closed tab), **the turn is not
cancelled**: it runs to its end (bounded by `CHAT_TIMEOUT_S`) and the answer is
saved. To show it on return:

1. `GET /api/chat/conversations/{conversation_id}` (the id from the first
   `status` frame, or from the list).
2. An assistant message with `status: "pending"` is still being answered.
   Fetch again after a few seconds. There is no re-attach to the live stream.

There is no cancel route. A turn that should stop costs at most
`CHAT_TIMEOUT_S` of model time.

## Saved conversation shapes

`GET /api/chat/conversations`

```json
{"conversations": [
  {"conversation_id": "9f1c...", "title": "what is my balance?", "profile": "trader",
   "created_at": "2026-12-07T07:05:00+00:00", "updated_at": "2026-12-07T07:06:12+00:00"}
]}
```

`GET /api/chat/conversations/{id}`: the same fields plus `messages`:

```json
{"message_id": "...", "role": "user" | "assistant", "content": "...",
 "status": "complete" | "pending" | "partial" | "failed",
 "mode": "model" | "offline" | "partial" | null, "provider": "ollama" | null,
 "model": "llama3" | null, "notice": "..." | null, "tools": [],
 "experience_event_id": "..." | null,
 "created_at": "...", "completed_at": "..." | null}
```

`failed` means the turn ended without an answer (`notice` says why).
`experience_event_id` is set on a finished assistant reply whose output was
recorded for feedback (migration `7f896d29f196`); it is the id
`POST /api/chat/feedback` takes. Older replies and failed turns have `null`.

Errors on these routes: 404 `{"detail": "Conversation not found."}` for
another user's id and for a missing one alike; 503 `{"detail": "Saved
conversations are temporarily unavailable."}` when the database cannot be
reached.

## Guarantees

* Every read and write is filtered on the token's subject. Another user's
  conversation id is indistinguishable from a missing one
  (`tests/unit/test_assistant_conversations_are_saved.py`).
* Conversations are in the database (`assistant_conversations`,
  `assistant_messages`, migrations `c8h9a0t1c2v3` and `7f896d29f196`), so they survive a restart.
  A resumed conversation's first turn after a restart re-reads its last 20
  finished exchanges into the model's context.
* A retrieval answer keeps its "not a language model" label when saved.
* No route here can act: the only tools are the five read-only lookups,
  dispatched through `ToolBus` under the chat AgentSpec.

## Latency: what was measured and what to set

Measured 2026-12-07 on a shared 4-core, 15 GB box (load average 8–13 from other
jobs), no GPU. Ollama could not be installed (its download host is blocked
here), so the local model ran under llama.cpp (`llama-cpp-python` 0.3.38)
behind a small server that speaks the Ollama `/api/tags`, `/api/show` and
`/api/generate` API, with one request at a time, the model kept loaded and
prefix caching on, as Ollama does.

| Case | Before | After |
|---|---|---|
| Local model server that accepts connections and never answers: `GET /api/chat/status` | 73 s, 26 probes, `/health` stalled 60 s | 3.6 s (one 3 s probe, off the event loop) |
| Same, "hi" on `/api/chat/stream` | 124.6 s, 30 probes | 0.9 s |
| Same, `POST /api/chat` / `POST /api/brain/chat` | 85 s / 85.5 s | 3.6 s / 4.5 s |
| Llama 3.2 3B Q4_K_M, "hi" with the full brief, prompt only | 3,743 prompt tokens; first token **278 s** | not sent any more for a greeting |
| Same model, system prompt + rules + "hi" (what a greeting now sends, 602 tokens) | — | first token 11.2 s (cold rules), 0.6 s for the 399-token system-prompt part when cached |
| Same model, "hi" end to end through the API | 85–115 s, ending in an offline abstention | not re-measured end to end after the change (see report) |

| Two local models, the first accepts the request and never answers (Ollama-shaped HTTP shim, real `OllamaAdapter`, local-only policy, 20 s turn) | 20.0 s, then no answer (`NoProviderAvailable`): the first model spent the whole deadline | 5.26 s with a 5 s cap, 2.26 s with a 2 s cap, answered by the second model; first call in a cold process 8.9 s (module start-up) |

Generation ran at about 2.5 tokens/s on this box. The prompt, not the reply,
is what made "hi" take minutes.

### Owner runbook: a CPU-only sandbox (Manus or similar) with Ollama

```env
LOCAL_MODEL_AUTOSTART=true
LOCAL_MODEL_NAMES=llama3.2:3b        # smallest model that answered usefully here; 1b/0.5b are faster and weaker
OLLAMA_MODEL=llama3.2:3b
OLLAMA_NUM_CTX=8192                  # the brief alone is ~3.5k tokens; Ollama's smaller default context can silently cut it
OLLAMA_NUM_PREDICT=256               # caps reply length so a slow CPU finishes inside the deadline
OLLAMA_KEEP_ALIVE=30m                # keeps the model loaded between turns
CHAT_BRIEF_MAX_CHARS=4000            # ~1k tokens of platform reference instead of ~3.5k
CHAT_TIMEOUT_S=120
LOCAL_MODEL_PROBE_TTL_S=15
```

Then confirm what answers: `GET /api/chat/status` shows `backend`, `model`,
`local.ready` and `local.probe` (reachable, detail, took_s, age_s). Each
`done` frame names `provider`/`model` or says `mode: "offline"`.

### Your own model and Ollama, side by side (owner decision 2026-12-07)

Every local model you configure is a candidate, tried in this order:
`llm_local_model` on AI Core (or `OLLAMA_MODEL`), then the other text models in
`LOCAL_MODEL_NAMES`, then `LOCAL_MODEL_FALLBACKS`; at most four. Ollama is the
only local runtime the gateway speaks to, so your own model joins as an Ollama
import:

```bash
python scripts/import_unsloth_gguf.py /path/to/your-model.gguf --name hopefx-assistant:trial
ollama list                                   # both names must appear
```

```env
OLLAMA_MODEL=hopefx-assistant:trial   # your model answers first
LOCAL_MODEL_NAMES=llama3.2:3b         # Ollama's model: pulled at startup, answers when yours cannot
LOCAL_MODEL_FALLBACKS=                # more imports, not pulled at startup (comma-separated)
CHAT_LEG_TIMEOUT_S=60                 # how long one model may take before the next is asked
CHAT_TIMEOUT_S=120                    # the whole turn; the last model gets whatever is left
```

How a turn chooses:

* A model the server does not have, or one that errors, is skipped at once.
* A model that has not produced its first token within `CHAT_LEG_TIMEOUT_S`
  hands the turn to the next one. The default, 60 s, comes from the measured
  CPU prompt evaluation here (~13 tokens/s: 3,743 tokens took 278 s), so a
  ~1,000-token prompt needs ~75 s. A stalled model is dropped, and the next one
  still has ~60 s before the 120 s turn ends. `0` turns it off. The cap applies
  only while another model could still answer; the last one always gets the
  rest of the turn.
* **Once a model has started answering, it finishes or fails.** It is never
  continued by another model, because that would splice two answers into one.
  A failure after the first token is an `error` frame with the partial text
  saved.
* Each local model has its own circuit breaker, so a broken import does not
  take Ollama's model out of rotation.
* If every model fails, the labelled local-retrieval answer replies
  (`mode: "offline"`). No hosted vendor is used unless the egress policy
  allows it (§A22); this setting authorises no egress.

**Which one answered.** Each `done` frame and each saved reply carries
`provider` and `model`. `GET /api/chat/status` lists `candidates` in the order
they would be tried. Each row has `provider`, `model`, `state`, `probe_ms`,
`last_attempt` (`reason`, `elapsed_ms`, `age_s` of the last real call), and
`answering`, which marks the one a turn would use now. `/assistant` lists
these rows under its model badge
(`frontend/src/components/ai/ModelRouteBadge.tsx`,
`src/test/model_badge_lists_every_candidate.test.tsx`). The states are:

| `state` | Meaning |
|---|---|
| `ready` | The server answered the probe and lists this model. |
| `slow` | Its last real call timed out, or the probe took longer than 2 s. It is still tried. |
| `not_pulled` | The server answered but does not list this model (run `ollama pull` / the import). |
| `unreachable` | The model server did not answer the probe, or this model's breaker is open. |
| `not_configured` | No adapter for this vendor. |
| `blocked_by_egress` | A hosted vendor has a key, but the egress policy keeps it from answering. |

The status reads only measurements already taken: the cached server probe and
the last real call per model. It never generates text to find out. `model` and
`chain` keep their old meaning (the first chain leg) for existing clients.

**With a hosted key instead** (fast on any CPU): set the vendor key (for
example `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`), then a superadmin must save
the egress policy once on AI Core / Platform Configuration (hosted vendors stay
blocked until it is saved; MASTER_OUTSTANDING §A22). Confirm with
`GET /api/chat/status`: `egress.state` and `backend` name the vendor.

`docs/AI_PROVIDER.md` is a content-pinned corpus source of the assistant
(`scripts/corpus_pins.py`), so this runbook is here rather than there; adding
a pointer to it needs the owner's re-approval of that pin.
