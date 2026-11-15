# 0031. Reads run free; every write, send or payment asks

- Status: accepted
- Date: 2026-11-04

## Context

BOPS rows 4 and 14 are the same rule seen from two sides: *reading runs at once,
anything that writes asks first, and a trusted action still asks before paying*.

This repository had the vocabulary and not the rule.

* `core/ai_tool_permissions.py` required an approval only for a tool registered
  with `approval=True`, or one at `live_trading` / `irreversible` risk. Every
  `paper_trading` tool — a paper order, a de-risk proposal, a code-change
  proposal — ran through `ai/tools/bus.py` with no approval record at all.
* `frontend/src/hub/actionPolicy.ts` classified actions into the server's own
  tiers (`view`, `propose`, `approve`, `execute`) and rendered a confirm step for
  anything that was not a read — but the audit that opened row 14 found it had no
  callers. It has one now (`GovernedActionPanel`), and the tier it does not
  recognise is refused rather than treated as a read.
* `notifications/telegram_bot.py` was the only inbound chat surface and got the
  rule exactly backwards. Its allowlist failed open:

  ```python
  if self.allowed_ids and update.effective_chat.id not in self.allowed_ids:
  ```

  With `TELEGRAM_CHAT_ID` unset — the default — `allowed_ids` is empty, the first
  clause is false, and every chat that could reach the bot was authorised. And
  `/pause`, `/resume` and `/stop` set environment variables and closed positions
  with no tier at all: `/stop` closes every open position, from a chat message,
  with no approval record.

The owner was asked what the presence may do and chose: **reads run free; every
write, send or payment asks.**

## Options considered

- **Require approval per tool, by flag.** The state before. Costs: it is a list
  every registration has to remember, and the audit found registrations that did
  not — a paper tool is a write and was not flagged. A rule that depends on being
  restated at each call site is a convention.
- **Require approval for `live_trading` and `irreversible` only.** Costs: paper
  money is still state the person did not ask to move, and the difference between
  paper and live is a setting, not a promise about what happened.
- **Require approval for every tier above `read_only`, and classify a chat
  command the same way** (chosen). Costs: a paper-order tool now needs an approval
  it did not need yesterday, and a few existing tests had to be rewritten to say
  so. In exchange, the tier is the rule, and a registration cannot forget it.
- **Let chat write freely and audit it afterwards.** Costs: an audit is a record
  of what happened, not a gate on it. `/stop` closing a book is not recoverable by
  reading a log.

## Decision

`ToolPermissionRegistry._requires_approval` returns true for any permission whose
tier is not `READ_ONLY`. The tier is already what the registry classifies by, so
this is one expression rather than a flag to maintain.

`ai/chat/policy.py` classifies every chat command once — `view` for the reads,
`execute` for `pause` / `resume` / `stop` — and returns `run`, `ask` or `refuse`:

* a read runs;
* `resume` and `stop` **ask**: the bot files a review task for that operator and
  replies that nothing has run, because a chat reply is not a durable approval
  bound to an exact invocation;
* `pause` **runs**, and the exception is written down rather than implied: it only
  flips auto-trade off, touches no market, no money and no credentials, and a
  pause that needs an approval is a pause that does not happen at 3am. AGENTS.md's
  "fail closed on anything that spends, trades or exposes" is what it is checked
  against — a pause does none of the three;
* an unknown command, or an unknown tier, is refused rather than guessed at.

The allowlist fails closed at three points: `authorise()` refuses an empty owner
map (`no chat owner is configured; this bot answers nobody`), `start()` refuses to
run the bot with no allowlist, and an allowlisted chat id with no configured
operator is refused rather than attributed to nobody. `CHAT_OWNERS` maps
`platform:sender` to the operator that sender acts for, so one chat account can
only ever act as one operator — and a malformed entry is dropped, not guessed.

## Consequences

Easy: "does this need an approval?" is answerable from the tier, in the frontend
and the backend, and a new tool cannot arrive with the wrong answer by forgetting
a parameter. The chat surface cannot answer anybody it was not configured to
answer, and cannot move money or close positions from a message.

Hard: paper trading now needs an approval record per action, which makes the paper
loop slower to operate and one existing route test had to change its expectation
rather than its behaviour. `pause` is a deliberate asymmetry, and it is the kind
of exception that has to keep being justified — if pause ever grows a side effect
on the market, it joins the `ask` set the same day.

## Evidence

- `tests/unit/test_ai_tool_permissions.py` — `test_only_reading_runs_free`,
  `test_a_paper_tool_runs_with_a_bound_approval`,
  `test_an_unregistered_read_tool_still_needs_a_registration`.
- `tests/unit/test_superadmin_ai_operations_routes.py` —
  `test_a_paper_tool_asks_for_an_approval_but_never_for_live_mode`.
- `tests/unit/test_chat_commands_only_the_owner_writes.py` — 22 cases: the empty
  allowlist, the wrong platform, the malformed entry, every command's gate,
  `/stop` and `/resume` filing a task and running nothing, `/pause` running,
  `start()` refusing with no allowlist, and an allowlisted chat with no operator.
- Gate rows `a_tier_above_read_requires_an_approval` and
  `chat_commands_require_the_owner_and_an_approval`, each with its mutation.
