# Reference material in this repository — what it is, and what it obliges

**Written 2026-11-04**, after a full pass over the reference tree, at the request
of the owner: read the references before continuing work rather than after.

This note is not a summary of what those documents say. It records **which
reference governs which decision**, and — the part that mattered when it was
written — the four obligations they impose that the last two commits did not
meet.

---

## 1. What is actually in the tree

| Where | Size | What it is |
|---|---|---|
| `.claude/skills/` | 71 skills, 87 `SKILL.md` (incl. vendored ModelOpt), **107 reference files** | Adaptable procedure: how to audit, verify, debug, and write in this codebase |
| `.claude/skills/hopefx-*` | 4 skills | HOPEFX-specific: invariants, dead controls, money precision, FIX bridge |
| `docs/ai/specs/` | 11 files, ~10 200 lines | Group 1–4 specifications. `GROUP2_..._governance.md` §0 holds the **four rules**; `GROUP4_CONSTITUTION.md` holds the constitution |
| `docs/ai/research/` | 9 files | Pinned external references with commit SHAs and licences; gap map; quant-validation literature |
| `docs/ai/` | 54 files | Owner directives, owner decisions, master outstanding, contracts (`CAUSAL_ENSEMBLE_CONTRACT.md`), catalogue |
| `docs/audit/plans/` | 10 plans | The remediation plans the audit dossiers cite, including `2026-10-10-ai-risk-and-runner-remediation.md` |
| `docs/audit/CORRECTION_REGISTER.md` | 104 findings, probe-driven | **"The single list of what is left to fix."** Regenerated from code by `scripts/correction_register.py` |
| `docs/GATE_EVIDENCE.toml` | 171 rows (129 runtime guards, 41 discoverable) | Rule 1 evidence: for each control, the test that injects its defect |
| `docs/REGISTRY.toml` | 684 documents | Group 3 doc registry with tiers and owners |
| `AGENTS.md`, `CLAUDE.md` | 648 + 700 lines | The repo's operating rules and the skill routing table |
| `docs/ai/OWNER_DIRECTIVES.md` | 13 standing instructions | The owner's own rules, including *"if a decision is needed, recommend an option and take the default until the owner picks"* |

## 2. The rules these documents actually enforce

From `AGENTS.md` (the four rules in `GROUP2 §0`, plus the owner's fifth):

1. **A control that cannot fail is not a control.** Every gate ships with
   evidence that it *can* return a negative, produced by injecting the defect.
2. **An unmeasured value is absent, never zero.** Report `unmeasured` and why.
3. **Fail closed on anything that spends, trades or exposes.**
4. **Evidence that resolves is not evidence that runs.**
5. **Documentation ships with every push** — a closed gap is struck through with
   its evidence in the Group 2/3 gap list *and* `docs/ai/MASTER_OUTSTANDING.md`;
   a new safety control gets a `docs/GATE_EVIDENCE.toml` row.

And the commands that decide whether those rules were kept:

```bash
python scripts/gate_evidence.py --check        # 41 gates · 41 proven · 0 unproven
python scripts/correction_register.py --check  # 104 findings · OPEN 1 · PARTIAL 2 · OWNER 5 · FIXED 96
python scripts/doc_metrics.py --check          # 13 documents · 38 figures · 0 drifted
python scripts/docs_freshness.py --check       # 0 blocking
python scripts/docs_registry.py --check        # clean (684 documents)
python scripts/invariant_coverage.py           # declaration complete; explicitly NOT a verification
python scripts/verify_skill_claims.py          # 54 claims, 0 stale
.venv/bin/python -c "from security.code_analyzer import scan_codebase; print(len(scan_codebase()))"   # 0
```

All of those pass on this branch today.

## 3. What the references say about the work still open

| Open dossier | Governing reference | What it tells us to do |
|---|---|---|
| `eval-provenance` | `docs/ai/REFERENCE_RESEARCH.md` §"shared evidence envelope"; `docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md` | The envelope shape is already specified (source/provider, event time, freshness, model/policy/version, dataset lineage, durable artifact hashes). The contract already fixes a **calibration floor of 0.70** (`calibration_score = 1 − ECE`, computed by `ml/calibration_metrics.py`) and abstention at disagreement > 0.25. The candidate identity to bind is therefore *not* an open policy question |
| `calibration-store` | `postgresql-table-design` skill; `docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md` (`model_version`, `feature_hash` per record) | Rows must carry model identity; the contract names the fields |
| `model-load-gate` | `docs/audit/CORRECTION_REGISTER.md` → `MODEL-166-DAYS-OLD`; `MODEL_IDENTITY.md` | The shipped artifact is **124 days old against a 30-day limit** and `STALE_MODEL_BLOCK` refuses inference. This is an owner action, not a code change |
| `runner-network` | `threat-modelling`, `k8s-security-policies`; plan `2026-10-10-ai-risk-and-runner-remediation.md:33-42` | Explicit internal bridge; no published ports, no host networking, no socket mounts — now pinned by tests, network topology still owner/infra |
| `contaminated-model` | `REFERENCE_REGISTER_91.md`; `ml/saved_models/MODEL_IDENTITY.md` | Quarantine is a data-provenance operation on a committed artifact — the register keeps it as an owner decision |
| `ai-audit` | `hopefx-dead-controls` | A sink that is configured and never acknowledges is the canonical dead control; acknowledgement must gate the action, as `require_superadmin_audit` now does for job starts |
| `inference-contract` | `CAUSAL_ENSEMBLE_CONTRACT.md` "required component record" | The typed contract already exists in prose with exact fields; `PredictionResult` should carry it |
| `authorized-scan` | `threat-modelling`; PR #370 scope | Two halves, both on committed data |

And three items the correction register holds that the audit dossiers do not:

| Register entry | Status | Character |
|---|---|---|
| `DENSITY-CANNOT-REACH` | **OPEN** | Frontend dead control: 1 244 literal sizes the density tiers cannot reach. Closable from code, with the colour codemod as precedent |
| `BALANCE-SOURCE-SPLIT` | PARTIAL | Shown balance and withdrawal-checked balance are different sources |
| `F61/F107` | PARTIAL | `BROKER_TYPE=oanda` cannot place an order; needs a practice venue record |
| `AI-SCOPE`, `F146`, `F95`, `MODEL-166-DAYS-OLD`, `SEC-ROTATE` | OWNER | Scope, drift default, Actions billing, model age, credential rotation — none are code decisions |

## 4. Obligations the last two commits did not meet

Found by reading `AGENTS.md` §"Add a gate, guard, or any other safety control"
and running the gates it names. Nothing here is a code defect; all four are
process debt introduced by this session:

1. **Six new controls have no `docs/GATE_EVIDENCE.toml` row.** The pause gate,
   the audited job start, `_sandbox_marker_is_genuine`, the agent's removed
   parent load, the calibration retention bound, and the eval-provenance
   binding are all runtime guards, which `--generate` cannot discover, so each
   row has to be written by hand. `grep` confirms no row cites any of them.
2. **`docs/ai/MASTER_OUTSTANDING.md` and the Group 2/3 gap lists were not
   updated.** Rule 5 requires a struck-through entry with its evidence.
3. **The correction register was not consulted before work started.** It is
   probe-driven and regenerates itself, so it did not *block* anything — but
   `DENSITY-CANNOT-REACH` is an open dead control that this session never
   looked at, and the audit dossiers and the register overlap (`model-load-gate`
   ↔ `MODEL-166-DAYS-OLD`, `kill-switch` ↔ `F146`'s riders).
4. **`pre-commit` itself cannot run in this sandbox**: the module is not
   installed and `bandit`, `detect-secrets` and `mypy` are absent. The
   *scripts* the hooks call were all run individually and pass (ruff, and the
   eleven local gates listed in §2); `check_secrets.sh` and bandit are the two
   that remain unexecuted, and they would run on any machine with the hook
   installed.

## 5. How the references change the plan

The owner directive *"if a decision is needed, recommend an option and take the
default until the owner picks"* removes the reason four dossiers were left
`partially_fixed` on an "owner decision":

| Left open on | Reference that settles it | Default now to be taken |
|---|---|---|
| Candidate identity for eval reports | `REFERENCE_RESEARCH.md` evidence envelope | Bind `candidate` to the **model version + artifact digest** the registry already owns |
| Minimum sample / calibration floor | `CAUSAL_ENSEMBLE_CONTRACT.md` | `calibration_score >= 0.70` (i.e. `1 − ECE`), reported as unmeasured when ECE is absent |
| Per-row model identity in calibration | `CAUSAL_ENSEMBLE_CONTRACT.md` field list | Add `model_version` + `feature_hash` columns with an Alembic migration |
| Internal network for the data plane | plan `2026-10-10` §33-42 | Declare an `internal: true` network for Postgres/Redis and pin it in the guard test |

The five `OWNER` register entries and the five OWNER dossiers stay owner
decisions: they need a venue, a billing account, a retrain, or a credential
rotation — none of which a repository change can perform.

## 6. Order of work from here

1. **Rule-1 backfill** — six gate rows, each naming the test that already injects
   its defect, plus one test per row that asserts the injection applied where
   that assertion is missing.
2. **Rule-5 backfill** — strike through the closed audit dossiers in
   `MASTER_OUTSTANDING.md` with their evidence, and record the new controls.
3. **Take the four defaults in §5**, with failing-first tests, closing
   `eval-provenance`, `calibration-store`, `inference-contract` and the
   internal-network half of `runner-network`.
4. **`DENSITY-CANNOT-REACH`** — the register's only OPEN item, and the same
   dead-control shape as everything else here.
5. Re-run the full battery in §2 plus `pytest tests/unit`.
