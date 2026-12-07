# ML experiment and artifact lineage

This workstream provides **small, durable JSON records** for offline and paper-only
experiments. It does not change a trainer, add a GPU dependency, call a broker, or
make a model eligible for live trading.

## Record contract

Records live in `ml/experiments/<experiment_id>.json`. They bind:

- the run to a full git commit and dirty-tree signal;
- Python/platform, command, seed, selected environment values, and a canonical
  configuration digest;
- every dataset, model, and output artifact to a SHA-256, byte count, path, and
  whether the path was tracked by git at record creation;
- the model registry version and expected registry state; and
- an append-only state history with a reason for each transition.

A row for a file that is legitimately rewritten later (a model registry) may be
**pinned** to an immutable git object. Add `git_revision` (a full 40-hex commit id)
and optionally `git_blob` (the 40-hex blob id) to the row. Validation then hashes
the bytes of `path` AT that commit (`git cat-file`, argument lists, no shell) and
compares them with the recorded `sha256`; the working copy is not read. The
`sha256` is never removed, only given a location. A commit or path that is absent
from the clone (for example a shallow checkout) is a **failure**, never a pass, and
a revision that is not exactly 40 lowercase hex characters (a branch name, `HEAD`,
an abbreviation, an option) is refused. Rows without `git_revision` behave as before:
a mutable file with a stale hash fails. The workflow checks out with `fetch-depth: 0`
so pinned commits are present. `pin_note` is free text for the reason.

The record writer uses an atomic replace, flush, `fsync`, and directory `fsync`.
An existing record cannot be overwritten with different bytes. Validation hashes
all referenced files again, so a copied, edited, or stale artifact is refused.

The committed `xgb-horizon5-v3-quarantined.json` record is **historical local
evidence only**. Its registry state remains `quarantined`; it is not an approval,
profitability result, deployment authorization, or live-trading claim.

## State machine

```text
created -> running -> validated -> approved -> active -> retired
                   \-> failed       \-> quarantined
```

Terminal states are `failed`, `quarantined`, and `retired`. Unknown states,
skipped review, transitions without a reason, and transitions out of terminal
states fail closed. `ensure_promotion_lineage()` additionally requires:

1. a valid record in `approved` state;
2. a clean source tree at the recorded commit;
3. an exact registry-version match; and
4. an exact model SHA-256 match.

`promote_with_lineage()` performs these checks and then delegates to the existing
`ModelRegistry.promote()` gates unchanged. Direct registry promotion remains the
existing low-level API for rollback and compatibility; production promotion
wiring must call the lineage wrapper so an untracked candidate cannot be approved
by this workstream. No current model is promoted by this change.

## CPU-only checks

```bash
python scripts/experiment_lineage.py check
python -m pytest --noconftest -q tests/unit/test_experiment_lineage.py
python -m compileall -q ml/experiment_lineage.py scripts/experiment_lineage.py
```

Create a record from a local fixture:

```bash
python scripts/experiment_lineage.py create \
  --id run-001 \
  --dataset data/XAUUSD_50Y.csv \
  --model ml/saved_models/advanced_oos.pkl \
  --model-version xgb_horizon5_v3 \
  --seed 7 \
  --command 'python ml/train_advanced.py --smoke'
```

Transition only after the corresponding offline evidence exists:

```bash
python scripts/experiment_lineage.py transition --id run-001 \
  --state validated --reason 'synthetic checks passed'
python scripts/experiment_lineage.py transition --id run-001 \
  --state approved --reason 'human review reference: ticket-123'
```

The GitHub Actions workflow `.github/workflows/ml-lineage.yml` uses only Python,
pytest, and the standard library. It validates the committed record and injects
negative cases for tampering, conflicting rewrites, dirty trees, skipped review,
and mismatched registry/model identity.

## Integration points and limits

- `ml/model_registry.py` remains the source of serving identity, digest checks,
  model quality gates, freshness, P&L reconciliation, and trade-evidence checks.
- The lineage module is deliberately an offline evidence layer. It does not
  replace those gates and does not access a broker, secret, registry service,
  cluster, or production data.
- JSON persistence is single-process/local filesystem durability. It is not a
  distributed lock, database journal, hosted experiment tracker, or proof of
  crash recovery across every filesystem failure window.
- A clean commit and matching bytes establish reproducibility metadata, not
  scientific validity. The existing model remains quarantined and contaminated
  evidence remains labeled as such.
