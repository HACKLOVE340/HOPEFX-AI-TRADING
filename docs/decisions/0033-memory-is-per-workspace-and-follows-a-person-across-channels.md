# 0033. Memory is per workspace and follows a person across channels

- Status: accepted
- Date: 2026-11-04

## Context

BOPS row 7 asks the assistant to remember a person per workspace and to follow
them across channels. `ai/memory/tiers.py` keyed every entry by
`(operator, tier)` only, so a person with two workspaces — a live account and a
research one, or two clients as an adviser — had one undifferentiated memory
between them. Nothing recorded which surface an entry arrived on, so a fact told
to the voice line could only be presented as anonymous recollection.

The department layer (`ai/departments/memory_ops.py`) delegated to
`tiers.recall_all(operator=...)` and therefore had the same blindness. The
department store (`ai/memory/store.py`) is deliberately different: it answers
"what has this department seen", keyed by `(department, kind)`, and carries no
operator dimension at all. That store is not the operator's memory and was left
alone; making it operator-keyed would have been a second identity system.

## Options considered

- **A second keying dimension on the dict: `(operator, workspace, tier)`.** Costs:
  every write and every read must carry a workspace, and a legacy caller with no
  workspace silently writes into a bucket named `None` that nothing reads.
- **Fields on the entry, filtered at the read.** Costs: a read that forgets the
  filter returns the operator's whole memory rather than the workspace's — the
  same shape as the P0 in `ai/jobs/runner.py`, but bounded to one person.
- **A workspaces table with membership and permissions.** Costs: a second
  identity system, its own migration, its own authorization surface, and a
  permission model this platform has not decided (the owner has decided reads
  are free and writes ask; it has not decided who may share a workspace).

## Decision

Fields on the entry, filtered at the read, with the write-side default being the
narrow one: `workspace_id` defaults to the operator and `channel` defaults to
`app`. Both are validated non-blank (a blank workspace is a shared one and is
refused), stored on the entry, and echoed by the department tools
(`recall_memory`, `recall_workspace`) so a caller can see the scope it got.

`recall_across_channels(operator=..., workspace_id=...)` returns one workspace's
memory grouped by channel and names the channels, which is the read row 7's
"follows the person across channels" actually requires.

The operator stays the dictionary key. A caller that forgets the workspace gets
that operator's memory and never anybody else's; cross-operator leakage remains
impossible by construction rather than by filtering.

## Consequences

Easy: a fact spoken on one channel is recallable from another with its
attribution intact, and a deployment that later adds real workspaces gives its
callers a scope to pass, with no migration of the keying.

Hard: a read that omits `workspace_id` still sees every workspace the operator
has. That is deliberate — it is the pre-existing contract — but it means a
multi-workspace UI must pass the scope on *every* read, and the defaults cannot
enforce it for them. A workspace permission model is still undecided; this
record gives it a place to attach, not the model itself.

## Evidence

- `tests/unit/test_memory_is_scoped_to_a_workspace.py` — 19 tests: isolation
  between two workspaces of one operator, empty-not-everything for a workspace
  that person does not have, legacy entries attributed to their operator rather
  than to an invented workspace, cross-channel recall naming its channels, and
  the department refusing an unoperatored or blank-workspace read.
- Regression: `test_department_memory.py`, `test_memory_tiers_and_the_right_to_be_forgotten.py`,
  `test_memory_remember_contract.py`, `test_memory_governance_boundaries.py`,
  `test_memory_provenance.py`, `test_chat_memory_lifecycle.py`,
  `test_chat_memory_writers.py` — 135 passed after the change.
- All eight conversation memory writes in `api/chat.py` and `api/brain.py` now
  name `channel="chat"`; the writer in `ai/memory/conversation.py` threads it.
- `scripts/gate_mutation_probe.py` name `memory_workspace_scoping`: remove the
  scope filter in `tiers._in_scope` and the cited tests go red.
