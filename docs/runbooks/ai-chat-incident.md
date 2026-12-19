# Runbook: the AI assistant does something wrong

**Owner:** hacklove340. **Written:** 2026-12-19, from the gap found in
`docs/ai/research/2026-11-26/CAPABILITY_GAP_ANALYSIS.md` item A-04 (no AI
incident runbook). Every switch named here already exists in the code; this page
adds none. Re-check each name with `grep` before relying on it.

The assistant cannot place, size or approve an order: its tools are read-only
(`ai/assistant/caller.py` sends GET only; `ai/agent/loop.py` keeps READ_ONLY
tools). So an AI incident here is about **what it said or what it read**, not
about a trade. If a trade looks wrong, that is the trading kill switch's runbook,
not this one.

## 1. Decide which incident it is

| What you see | Kind | Go to |
|---|---|---|
| A confident wrong answer, invented figure, or a "buy/sell" call | Wrong answer | §2 |
| Another user's data, a secret, or internal text in an answer | Leaked context | §3 |
| Many tool calls, slow turns, cost climbing | Runaway tools or cost | §4 |
| Text in a page, mail or file steered the answer | Prompt injection | §3 then §5 |

## 2. Wrong answer

1. Find the call. Every gateway call is recorded with `prompt_sha256` (and
   `system_sha256` when a system prompt was sent) by `ai/gateway/audit.py`; the
   in-memory recent list is behind `GET /api/ai-core/calls`. Chat answers also
   record the knowledge hash and `prompt_contract` (`ai/assistant/service.py`).
2. Mark it with the chat feedback route (`POST /api/chat/feedback`, `api/chat.py`) so it
   lands in the labelled-feedback set.
3. If it named a trade as a recommendation, that breaks the standing rule that
   the chat model never decides trades. Add the exact question to the assistant
   eval set (`ml/finetune/assistant_eval_set.json`) as a refusal case so the next
   adapter is tested on it. Do not retrain from this page.

## 3. Leaked context or injection

1. Stop tool use at once: set `CHAT_TOOLS_ENABLED=false` and restart the API.
   The turn becomes plain chat with no tool results (`ai/assistant/service.py`
   `chat_tools_enabled`).
2. If the multi-agent handoff is on, turn it off: `CHAT_ORCHESTRATOR_ENABLED=false`
   (its default is already false, `ai/assistant/handoff.py`).
3. Stop recording turns as experience while you look: set
   `AI_EXPERIENCE_RECORDING_ENABLED=false`.
4. If data may have gone to a hosted provider, set `AI_ZERO_RETENTION=1` so only
   legs declared in `AI_ZERO_RETENTION_PROVIDERS` (or local models) can answer
   (`ai/gateway/retention.py`). To stop hosted calls entirely, unset the provider
   keys (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY` / `GOOGLE_API_KEY`, `OPENAI_API_KEY`)
   and restart; the local model still answers if it is configured.
5. Keep the evidence: the audit record's digests, the conversation id, and the
   source the injected text came from. Untrusted text is fenced by
   `ai/guardrails/untrusted.py`; note which source got past it.

## 4. Runaway tools or cost

1. `GET /api/ai-core/budget` shows the spend so far. Costs there are estimates
   from the `PRICING` table in `ai/gateway/adapters.py`, not the provider's bill.
2. `CHAT_TOOLS_ENABLED=false` stops the tool loop. The agent loop's own caps
   (steps, tool calls, wall clock) leave `completed` false when they trip
   (`ai/agent/loop.py`); a turn that hit a cap is not a finished answer.

## 5. After it is contained

- Write what happened in `docs/audit/` with the call digests, not the prompt
  text (the prompt may contain the leaked data).
- Turn switches back on one at a time, tools last.
- If a new attack pattern got through, add it to the deterministic screens'
  test cases before turning tools back on.

## What this page does not cover

- Wiring a guard model (Qwen3Guard) into chat: an owner decision
  (`ai/guardrails/guard_model_gate.py`), not an incident step.
- Anything on the trading path: the AI layer has no write path to it.
