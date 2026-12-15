# ADR 0081 — Owner Decisions D1–D7 (Recommended Defaults)

- **Date:** 2026-12-15
- **Status:** Accepted (Owner-approved recommended defaults from `master_todo_plan.md` Part 2)

## Unchanged Safety Floor
Live-trading gate remains off until release gates pass; kill switch, risk limits,
staleness/drift checks, Gate M statistical edge bar, and the `2024-07-10` sealed
test split are **not** weakened. No agent may place, modify, or cancel live orders.

## Decisions
- **D1 (Pinned Owner Account):** `security/owner_account.py` remains fail-closed
  until the deployment sets `/etc/hopefx/owner_account` to the owner's superadmin
  login; fresh TOTP is required for governed self-approval (non-financial only).
- **D2 (Governed Non-Financial Actions):** Non-financial workflows (triage,
  config drafts, research runs, UI navigation) must route through `ToolBus`,
  `AgentSpec`, digest-bound confirmation, and full outcome audit. Financial,
  order, risk, and kill-switch mutations remain strictly excluded.
- **D3 (Local-First + Opt-In Frontier Escalation):** Local-first remains the
  default; a zero-retention, no-training hosted provider may be enabled only as
  an explicit opt-in escalation tier via superadmin egress policy.
- **D4 (Qwen3 LoRA Candidate Eligibility):** Drive `Qwen3-4B` LoRA adapter is
  eligible for S-tier candidate registration only after beating base `Qwen3-4B`
  on `model_eval_set_2026_12_14` + `hcb-2` via `scripts/eval_adapter_head_to_head.py`.
- **D5 (No-Network Analysis Sandbox):** Python analysis sandbox (`ai/sandbox`)
  runs behind `ToolBus` with no network, no terminal/host access, and no secrets;
  all merges remain human-controlled.
- **D6 (Production Chat Corpus Approver):** Deployment sets
  `CHAT_CORPUS_LICENCE_APPROVER` to a named independent approver identity
  (separate from the registrar) so `CorpusGate` admits hash-pinned first-party docs.
- **D7 (3D Presence World Asset):** Only licence-verified CC0 VRM assets may be
  used for the superadmin AI Core Presence World, driven strictly by real measured
  telemetry.
