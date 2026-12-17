# 0081. Owner Decisions D1–D7 (Recommended Defaults)

- Status: accepted
- Date: 2026-12-15
- Source: Owner-approved recommended defaults from `master_todo_plan.md` Part 2 (reformatted to standard ADR template headings on 2026-12-17 without altering any decision).

## Context

Owner decisions D1–D7 establish the default governance posture for the pinned
owner account, governed non-financial actions, local-first model routing,
Qwen3 LoRA candidate evaluation, the analysis sandbox, production chat corpus
approval, and 3D Presence World assets.

### Unchanged Safety Floor
Live-trading gate remains off until release gates pass; kill switch, risk limits,
staleness/drift checks, Gate M statistical edge bar, and the `2024-07-10` sealed
test split are **not** weakened. No agent may place, modify, or cancel live orders.

## Options considered

- **Adopt the seven fail-closed recommended defaults (chosen).** Keep live
  execution excluded, keep the pinned owner account and corpus approval
  fail-closed until configured per deployment, default to local-first model
  routing, and require benchmark proof before promoting a LoRA adapter.
- **Leave D1–D7 unrecorded or defer per-deployment defaults.** Risks ad-hoc
  divergence across deployments and leaves automated callers without a single
  accepted record.

## Decision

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

## Consequences

- Each deployment must explicitly configure `/etc/hopefx/owner_account` (D1)
  and `CHAT_CORPUS_LICENCE_APPROVER` (D6) rather than relying on implicit
  defaults.
- No live trading or financial mutation capability is expanded by these choices.
- The local-first baseline remains in force unless a superadmin opts into a
  zero-retention hosted escalation tier (D3).

## Evidence

- `security/owner_account.py`, `ai/sandbox/`, `scripts/eval_adapter_head_to_head.py`,
  and `scripts/corpus_pins.py`.
- Recorded on 2026-12-15 from `master_todo_plan.md` Part 2; outcome ledger
  tracked under `docs/decisions/outcomes/0081.md` (pending post-deployment observation).
