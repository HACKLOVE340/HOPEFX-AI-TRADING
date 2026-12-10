# Generative UI in the assistant chat

Status: **in progress** on branch `claude/genui-charts` (built on the read-only audit in
PR #440, `docs/audit/plans/2026-12-07-generative-ui-audit.md`). This page records what is
built, how it is shaped and the measurements behind the decisions. Where a number is
printed here, the evidence file named next to it is the source. Re-run the command to
check it.

## What it is

The assistant chat shows **cards**: typed, validated UI descriptions built on the server
from the result of a read-only tool. The browser renders them through a closed registry.

```
user words ──► intent.select (deterministic) ──► governed run_loop as the user (chat AgentSpec)
                                                   │ ToolBus.invoke → the page's own GET route
                                                   ▼
                       tool outcome {tool, ok, data, error}
                                                   │ builders.build (pure)
                                                   ▼
                       UIDescriptor ui/1.0 (pydantic, extra="forbid")
                                                   │ validator.attach → `card` frame, `done.tools[].ui`,
                                                   │ saved in assistant_messages.tools_json
                                                   ▼
                       browser: validate again → registered component, or text
```

* **The model never writes a card.** It produces words. A card is built from the tool's
  validated result by `ai/generative_ui/builders.py`. The descriptor carries no HTML, no
  script, no style, no URL the model wrote, no HTTP method and no request body. An
  unknown key is refused, not ignored (`tests/unit/test_generative_ui_contract.py`).
* **A card does not wait for the model.** `ai/generative_ui/chat_cards.py` runs the lookup
  that the words ask for alongside the model and streams it as a `card` frame. The
  measurements below explain why.
* **Every figure has a source.** A card's `provenance` names the tool, the platform route
  (only an `/api/...` path), the HTTP status, when it was read and, where the data has a
  timestamp, its as-of time and staleness. A field the route did not measure becomes
  `value: null` with a reason. It is never shown as a zero. The risk snapshot now says
  whether drawdown was measured at all (`drawdown_measured`, added to
  `api/trading.py::get_account_risk_snapshot`). Before that, "no equity curve" and "flat
  equity curve" both read `max_drawdown: 0.0`.
* **Drill-downs are catalogued pages only.** `ai/generative_ui/routes.py` allows exactly
  the paths in the generated `ai/assistant/platform_pages.json`. The page then fetches its
  own data through its own authenticated routes. The card never hands a page a figure.
* **Saved cards are re-validated on read.** `ai/assistant/conversations.py::_with_cards`
  validates each saved card again and drops a tampered one. It builds cards for turns
  saved before cards existed and dates them with the turn's `completed_at`.

## The schema (`ui/1.0`)

The schema is defined in `ai/generative_ui/schema.py`. It contains:

* All 15 catalogue components, GUI-001 to GUI-015. Each has its own pydantic prop model,
  and its JSON Schema comes from `schema.json_schema()`.
* Four presentation modes: inline, carousel, full screen and floating.
* Four card states: ready, empty, stale and unavailable.

**Actions** come from a closed enum (`ActionId`): `open_drilldown`, `rerun_tool`,
`open_fullscreen`, `open_floating`, `pin_to_workspace`, `copy_values` and
`request_operation`. None of them moves money, places, changes or cancels an order,
changes a risk control, or promotes a model. A test refuses any action id that contains
such a word. `request_operation` is accepted only on a confirmation card or a form. It is
reserved for the governed operations flow in a later slice, which runs through the
existing routes and their gates.

| Tool | Component | Drill-down |
|---|---|---|
| `market_chart` | ChartPanel (candlesticks, timeframe/symbol controls, provenance class, stale state) | `/trading-terminal?symbol=` |
| `risk_status` | MetricCard | `/portfolio` |
| `account_balance` | MetricCard (the route's exact money string is shown as sent) | `/wallet` |
| `platform_status` | StatusPanel (an unknown probe stays unknown) | `/system-status` |
| `recent_incidents` | DataTable (empty says unmeasured days are not counted as clean) | `/system-status` |
| `internal_research` | ReportViewer (each item cited; a missing locator is labelled partial) | `/research` |

Three or more cards in one answer are grouped into one carousel. Full screen and floating
are offered as actions. They are never chosen for the user.

## Tool selection: measured, then decided

**Decision: the card's tool is chosen by the deterministic selector
`ai/generative_ui/intent.py`. The model is not used for selection.** The same selector
now backs the offline lookup (`retrieval.lookup_intent` delegates to it), so the card,
the offline reply and the eval all pick the same tool for the same words. The model keeps
its own tool loop for its words, and a tool it calls is also carded. The same tool is
never carded twice.

The selector:

* refuses order, close, withdraw, limit and kill-switch *requests*. A question about them
  ("is the kill switch on?") is still a lookup;
* treats "what is", "explain" and "how do I" as knowledge (the retrieval corpus answers
  those);
* reads the symbol, timeframe and incident count from the words.

### Deterministic selector

Evidence: `docs/audit/evidence/genui-tool-selection-deterministic-2026-12-07.json`
(`python -m ai.evals.tool_call_reliability --modes deterministic --out ...`).

| Set | Result |
|---|---|
| `ai/evals/cases/chat_tool_selection_v1.json`: 44 cases (30 lookups, 14 abstain), frozen before the selector was written | selection 43/44 (97.7%, Wilson 95% 88.2-99.6%); lookups correct with their arguments 29/30; abstention 14/14; wrong tool 0/30; missed lookup 1/30 (c28, "What does the documentation say about…", which is read as a knowledge question) |
| `ai/evals/cases/agent_cases.json`: 10 cases written by another author before this selector existed | 8/10 (Wilson 49.0-94.3%). a09 and a10 record a reference trajectory that declined an order and *then* looked something up. The selector selects nothing for an order request by design. This is a policy difference, kept visible |

**Disclosure:** the same author wrote the v1 cases and the selector, so the independent
holdout is the stronger evidence. The selector was **not** tuned after these results. c28
is left failing so that this number stays clean.

### llama3.2:1b and qwen2.5:1.5b (the owner's sandbox model and a local alternative)

These runs use the same 44 cases, the production `<tool_call>` protocol text, and a
`format` JSON-schema mode (Ollama structured output), plus a 40-row sample of
xlam-function-calling-60k (2-4 tools per row, half with the gold tool removed to test
abstention).

**Pending: model results not recorded yet.** On this shared box the model server was
killed twice by the kernel for lack of memory (another job held most of the RAM), before
it produced a result. The harness now writes after every stage
(`completed_stages`), so a partial run keeps what it measured. When the numbers exist,
they belong in `docs/audit/evidence/genui-tool-call-reliability-*.json` and in this table.
The decision above does not depend on them. A 1B model at about 8 tok/s output on the
owner's CPU needs seconds just to emit a call, while a card has to appear without
waiting.

Runtime honesty: the model runs here use llama-cpp-python 0.3.38 behind an Ollama-API
shim on 4 shared CPU threads. That is **not** Ollama and **not** the owner's 6-core box,
so the latency numbers do not transfer.

## The local prompt budget (built on `claude/chat-latency`)

This branch carries `claude/chat-latency` merged in, so cards sit on the compact
local profile (`ai/assistant/latency.py`).

**One selector.** `latency.needs_lookup` decides whether a local model is sent the
lookup protocol. It now also returns true whenever `intent.select` picks a card.
Before this, 7 of the 44 frozen cases (c16, c18, c19, c23, c24, c26, c30) got a
card while the model got no protocol, so the model answered with no data beside
a card that had data. Correction: 6 of those 7 actually get a card. c30 is a
research question; it is selected, but research is not prefetched, so it gets the
protocol and no card. The 5 refusal and definition cases (c34-c37, c41) still get
the protocol and no card. On a turn whose card is actually prefetched (the same
`retrieval.lookup_selection` the prefetch uses, so research questions such as
c27, c29 and c30 get no note) the model also gets one line from
`chat_cards.card_note`. That line names the card and tells the model not to
contradict its figures or look them up again. It carries no figures, at most 180
characters. Tests: `tests/unit/test_one_selector_decides_card_and_lookup.py`
(16 of 22 red before the fix; the other 6 are preserved-behaviour controls; a
23rd test, red on the first version of the note, pins the note to prefetched
cards only).

**Budget.** `tests/unit/test_cards_stay_inside_the_local_prompt_budget.py` runs
the real route through the Ollama stub. It shows two things. First, the note is
the only text the card path adds to the prompt. Second, every card question
stays under the latency branch's 1,600-token local ceiling.

Measured first-call prompts (estimate, chars/4), now that card questions carry
the protocol:

| Question | Prompt tokens |
|---|---|
| Is the platform up? | 1,508 |
| How much money is in my wallet? | 1,398 |
| Show me the gold chart | 1,376 |
| What is my drawdown? | 1,376 |
| Were there any outages recently? | 1,329 |
| Search the latest market news about the Fed | 1,189 |

These are above the brief's "under 1,000 tokens". Most of each prompt is the
latency brief plus the ~400-token protocol. The card note is ~35 tokens.

Found while writing it: a model that answered before the lookup cost the turn
its card. `GET /api/status` took over 2 s in-process, and `settle` gave up at
2 s. `settle` now waits up to the lookup's own bound (`PREFETCH_TIMEOUT_S`, plus
1 s). That delays only the `done` frame; the text has already streamed.

## Pinned cards (workspace)

`ai/generative_ui/workspace.py` stores a pin as a reference: (conversation,
message, tool index), owned by the token's `sub`. It holds no copy of the
figures. On every read, `GET /api/chat/workspace/pins` does three things:

1. Rebuilds the card from the saved turn and re-validates it.
2. Dates it to when that turn ran.
3. Marks it `stale`, with the reason "Pinned reading from <time>. Ask again for the current figures.", and sets `provenance.stale`.

If the saved turn no longer builds a valid card, the pin is not returned.

Ownership works as for conversations. Someone else's pin, message or
conversation answers 404, the same as a missing one. An `owner_sub` in the body
is refused with 422.

The workspace holds 50 pins (409 beyond that). Deleting a conversation removes
its pins.

In the full-page assistant, a finished, saved reply's cards offer **Pin**.
"Pinned cards" (`frontend/src/components/chat/core/genui/PinnedWorkspace.tsx`)
reads the pins back from the server and can unpin. Pin, unpin, copy, full screen
and drill-down each send one content-free audit event (`genui/uiEvents.ts`).
Tested live on 2026-12-08 against the running dev app at DSF 2, at desktop and
phone width: pin, then read back with the pinned-reading note, then unpin. Two
`AI_UI_EVENT` rows were verified in `audit_log`.

Routes:

* `GET /api/chat/workspace/pins`
* `POST /api/chat/workspace/pins`
* `DELETE /api/chat/workspace/pins/{pin_id}`

All are recorded in `docs/ROUTE_AUTH_MATRIX.json` (token, starter). Migration:
`g3n0w5p1n001`. Tests: `tests/unit/test_workspace_pins_are_owner_scoped.py`.

## Card-only lookups: the model is never offered them

The local prompt has about 92 tokens of headroom below its 1,600-token ceiling,
so new lookups are not added to the model's protocol. They live in
`ai/assistant/agentic.py::CARD_TOOLS`. The deterministic selector
(`ai/generative_ui/intent.py`) may pick them, and the card prefetch runs them
through `run_loop` under the chat AgentSpec. `resolve()` refuses them if the
model asks, and `protocol_text()` never lists them. The chat AgentSpec
(`ai/agent/specs/chat.py`) covers `CHAT_TOOLS ∪ CARD_TOOLS` and moved to
version 2. Its approver is the code-level governance identity, so this widening
is an owner-visible decision, not an independent approval.

The first card-only lookup is `model_health`, a StatusPanel. It reads
`GET /api/ml/health` as the signed-in user (minimum role starter), and the
route only reads. The card shows:

* the engine state;
* the serving pointer and its state (today `quarantined`, with the
  promotion-gate reason);
* the paper-serving label and caveat;
* "No model version is promoted";
* the recorded out-of-sample accuracy, or "not recorded for this model" when the
  route has none;
* the prediction and fallback counts.

The route also returns `live_trade_count`, `live_win_rate` and
`live_total_pnl`, computed over every user's closed trades. They are not the
reader's own, so `assistant_ops.model_health` drops every `live_*` field before
a card or a prompt sees it.

"Retrain the model", "train a new model", "deploy/roll back the model" and
"promote the model" select nothing. They are instructions, and no read-only card
answers them. On this platform "model" alone also means the language model that
answers ("what model are you?", "which model answered that?"), so the bare word
never selects this card. It needs a prediction, ML, signal, trading or
forecasting qualifier, or a word only the predictor's serving state uses
(quarantined, serving pointer, promotion gate, stale, drift). Tests:
`tests/unit/test_model_health_card_is_a_selector_only_lookup.py`, 18 tests. 9
were red before the change. 4 assistant-model questions were red against the
first version of the cues. The other 5 are refusal controls. The budget test now
includes a model question.

### Trade history and equity curve

Two more card-only lookups read the signed-in user's own records:

* `trade_history` reads `GET /api/trading/history` with a limit of 20 (at most
  50). It is a DataTable. The route sends `realized_pnl: 0.0` for a trade that
  is still open; the card shows that as absent, not as a realised zero. With no
  trades the card is `empty`: "No trades on record for this account."
* `equity_curve` reads `GET /api/trading/equity-curve`. It is a ChartPanel with
  a line series (`ChartPanel.tsx::LineCanvas`), with summary figures for the
  latest and first equity, the number of readings, and the maximum drawdown
  from the route's own `drawdown` field. With no readings it is `empty`, never a
  flat line. With one reading it says "One reading only: there is no curve yet."

"what's my equity and daily p&l" (frozen case c13) still selects
`risk_status`; only "equity curve / chart / history / over time" selects the
curve. Tests: `tests/unit/test_trades_and_equity_cards_are_selector_only_lookups.py`
(14 tests: 11 red before, 3 controls) and
`frontend/src/test/genui_chart_panel_draws_line_series.test.tsx` (the line
test was red before).

## Card interactions are audited without content

`POST /api/chat/ui-events` records what a person did with a card. The body
(`ai/generative_ui/events.py::UIEvent`) has `extra="forbid"` and holds only
these fields:

* `event`: one of 12 enumerated interactions;
* `component`: one of the 15 catalogue ids;
* `tool`: one of the 9 lookups (6 the model may call, plus the card-only `model_health`, `trade_history` and `equity_curve`);
* `conversation_id`, `message_id`, `pin_id`: ids matching `^[A-Za-z0-9_-]{1,40}$`.

A value, a symbol, filter text, free text or an `owner_sub` is refused with 422.
Unauthenticated calls are refused with 401. The actor is the token's `sub`.

Records go to the existing tamper-evident compliance chain as `AI_UI_EVENT`
(`ComplianceManager.log_assistant_ui_event` → `_log_audit`), not to a new sink.
Each record is marked `client_reported`, because the server did not see the
click. If the chain cannot be written, the response is `{"recorded": false}` and
an ERROR is logged. Each person may record at most 30 events a minute
(`events.MAX_EVENTS_PER_MINUTE`). The 31st is refused with 429 and is not
written, so a looping client cannot flood the compliance chain. The global
limiter allows 120 requests a minute per token, which is too loose for this. The
cap is per process: with N workers a person can record up to 30×N a minute.
Tests: `tests/unit/test_card_ui_events_are_audited_without_content.py` (13 of 13
red before the change, plus a flood test that was red before the cap).

## The SuperAdmin assistant draws the same cards

`/admin/assistant` (`frontend/src/pages/superadmin/AIAssistantSection.tsx`) is its
own chat panel, not the shared chat core. Before this it rendered no cards: the
server streamed a `card` frame and saved the card with the turn, and the page
dropped both. It now does three things:

* draws the `card` frame as it arrives;
* replaces it with the saved list on `done`;
* draws saved cards when the conversation is read back.

A saved reply's cards offer Pin, through the same `ChatToolResults` / `GenUICard`
as the user chat. Test: `frontend/src/test/admin_assistant_shows_genui_cards.test.tsx`
(2 of 2 red on the pre-change panel). Not run live: the superadmin login needs
a second factor that the seeded dev account was not set up with here.

## Leaks the protocol had (fixed, test-first)

`tests/unit/test_tool_protocol_never_leaks.py` covers these. Six of its seven tests
failed on the pre-fix tree.

* An unclosed `<tool_call>{...` (a 1B model often stops before the closing tag) was shown
  to the user and saved as the answer. It is now parsed as malformed and stripped.
* A call wrapped in a fenced ```` ```json ```` block was answered as prose. It is now read
  as a call.
* On the stream path, prose followed by a call could stream the opening tag. The suffix
  that may begin `<tool_call>` is now held back.

## Licences checked

| Asset | Licence | Use here |
|---|---|---|
| `Salesforce/xlam-function-calling-60k` (copy in the owner's HF bucket) | CC-BY-4.0, gated, README says "for research purposes"; cite APIGen, arXiv:2406.18518; generated by DeepSeek-V2-Chat and Mixtral-8x22B | Offline evaluation only. Not shipped, not trained on. Row ids are recorded in the evidence file |
| `Qwen/Qwen2.5-1.5B-Instruct-GGUF` | Apache-2.0 | Local evaluation |
| `bartowski/Llama-3.2-1B-Instruct-GGUF` (Meta Llama 3.2) | Llama 3.2 Community Licence (acceptable-use policy; "Built with Llama" attribution if redistributed) | Local evaluation only; the weights are not redistributed |
| `Salesforce/xLAM-1b-fc-r` | CC-BY-NC-4.0 | **Excluded**: non-commercial |

## Not built yet (tracked here until done)

* Model-evaluation, backtest and equity cards.
* The governed operations flow (ConfirmationCard / InteractiveForm under ADR 0059/0060
  and directives 15-16).
* The §17 deliverable documents, the AC-01..14 table and the 12 §15 scenarios.
