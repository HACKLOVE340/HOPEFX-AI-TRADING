# Conversation memory: persist, recall, branch, compact — 2026-11-25

Input to the durable conversation store (`ai/assistant/transcripts.py`) and the
chat memory read-back (`ai/assistant/memory_context.py`), queued programme
section A. A dated research record, not a specification.

**How it was gathered, and what that means for trust.** Direct fetches of
`arxiv.org` and `langchain-ai.github.io` failed in this session (the hosts are
outside the session's allowed network), so every claim below comes from web
search result summaries of the pages linked, not from reading the primary
source in full. Each is therefore marked **UNVERIFIED** in the sense the
2026-11-13 note uses: plausible, sourced, not read end to end. Nothing was
installed or run.

## 1. What production systems do

| System | Claim (UNVERIFIED) | Source |
|---|---|---|
| LangGraph checkpointers | State is saved per `thread_id` as checkpoints at super-step boundaries. Replay re-runs from a `checkpoint_id`. `update_state` on a past checkpoint **does not roll back**: it creates a new checkpoint that branches from that point, and the original history stays intact. | <https://docs.langchain.com/oss/python/langgraph/use-time-travel>, <https://docs.langchain.com/oss/python/langgraph/checkpointers> |
| MemGPT / Letta | In-context "core" memory blocks; **recall memory** holds the full conversation history, searchable by tool; **archival memory** holds processed, indexed knowledge. When the window fills, older messages are compacted into a **recursive summary** (each summary folds in the previous one) and the full history moves to recall storage. One guide suggests evicting about 70%. | <https://docs.letta.com/guides/agents/architectures/memgpt>, <https://www.letta.com/blog/agent-memory> |
| Mem0 | Two-phase add: an LLM extracts candidate facts, a second call reconciles each against existing memories as ADD / UPDATE / DELETE / NOOP. Evaluated on LOCOMO; reports +26% LLM-judge over OpenAI memory and lower latency/tokens (retrieval side only, per a third-party note). | <https://arxiv.org/abs/2504.19413> |
| Anthropic (Claude platform) | Context editing removes stale tool calls/results near the limit; the memory tool is a client-side file store read just in time, not loaded wholesale; server-side compaction distils a window into a summary. Reported +39% with memory tool + context editing over baseline. | <https://www.anthropic.com/news/context-management>, <https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool> |
| OpenAI ChatGPT | Saved memories and "reference chat history" are separate controls; turning memory off does not erase what is saved; Temporary Chat neither uses nor creates memories; deleting a chat does not delete a memory derived from it. | <https://help.openai.com/en/articles/8590148-memory-faq> |
| OpenAI Responses API | Two state mechanisms: chain with `previous_response_id`, or a Conversations object; all prior input tokens in a chain are billed. No forking documented in the results. | <https://developers.openai.com/api/docs/guides/conversation-state> |

## 2. Attacks and defences

| Topic | Claim (UNVERIFIED) | Source |
|---|---|---|
| MINJA (memory injection by query only) | An attacker who can only talk to the agent gets malicious records written to its memory; reported ~98% injection success. Detection-style moderation and sanitisation were reported largely ineffective. | <https://arxiv.org/html/2503.03704v5> |
| AgentPoison | A corpus-level adversary plants embedding-space backdoors with <0.1% poison rate and >80% success (stronger threat model). | (survey) <https://arxiv.org/pdf/2604.16548> |
| Memory poisoning, general | Unlike prompt injection, poisoning needs one successful **write**; prompt-injection defences do not cover it. Trust-scored retrieval with temporal decay is proposed; write-time consistency checks stop direct attacks but not indirect ones. | <https://arxiv.org/html/2601.05504v1>, <https://neurips.cc/virtual/2026/poster/139557> |
| Spotlighting (delimiting, datamarking, encoding) | Marking untrusted input so the model can tell it from instructions cut attack success from >50% to <2% in GPT-family tests with little task cost; a third-party CTF write-up found it does not stop adaptive attackers. | <https://arxiv.org/pdf/2403.14720>, <https://www.microsoft.com/msrc/blog/2025/07/how-microsoft-defends-against-indirect-prompt-injection-attacks> |

## 3. Evaluation

| Benchmark | Claim (UNVERIFIED) | Source |
|---|---|---|
| LongMemEval (ICLR 2025) | 500 questions over extensible chat histories, five abilities: information extraction, multi-session reasoning, temporal reasoning, **knowledge updates**, **abstention**. Commercial assistants drop ~30% accuracy over sustained interactions. Indexing / retrieval / reading split; time-aware query expansion helps. | <https://arxiv.org/abs/2410.10813> |
| LOCOMO | Long-conversation QA used by Mem0. | <https://arxiv.org/abs/2504.19413> |

## 4. What HOPEFX took, and what it did not

Taken:

* **Append-only tree, head pointer** (LangGraph's branching `update_state`):
  turns are never rewritten; rewind moves the head; branch creates a new
  conversation whose head is an existing turn.
* **Compaction as a recorded summary node** with provenance (covered turn ids,
  digest, summariser id), folded into the model view only; recursive like
  MemGPT (a new summary takes the previous one as input). The stored transcript
  is unchanged, so "failures never drop history" holds by construction.
* **Spotlighting by delimiting**: replayed summaries and recalled memories
  pass through `ai.guardrails.untrusted.guard` (fence + data-only warning).
  The research says this lowers, not removes, the risk; the load-bearing
  controls stay the tool gates, which a model's text cannot bypass.
* **Just-in-time, scoped recall** (Anthropic memory tool): only the caller's
  own lasting tiers, only entries that share a content word with the question,
  within a token budget.
* **Clear deletes** (ChatGPT's lesson that deleting a chat must be explicit
  about what remains): `DELETE /api/chat/history` deletes the stored
  conversation; memories derived from it are a separate control (`/api/ai-memory`).

Not taken (open, for the vault work in programme section A):

* Mem0-style LLM reconciliation of memories (ADD/UPDATE/DELETE): it is an
  automated write path, and MINJA shows writes are the attack surface. Writes
  to lasting tiers stay governed (`ai/memory/governance.py`).
* Embedding retrieval and trust scoring; encryption at rest; ToolBus-only
  retrieval; a LongMemEval-style evaluation on platform data. None exists yet.
