# Model-registry artifact identity hardening — 2026-10-06

## Finding

The registry already had a canonical `_resolve_artifact()` helper, but `active_path()`, `refresh_digest()`, the manifest missing-file audit, and the artifact/sidecar consistency audit still opened `entry["file"]` relative to the process working directory. The same registry could therefore verify correctly from the repository root and appear missing from another launch directory.

More importantly, three retraining/save call paths invoked `refresh_digest(active_version)` after training. The previous implementation persisted a new SHA whenever bytes changed. That converts an integrity mismatch into an approved identity without creating a new candidate or rerunning OOS, base-rate, P&L reconciliation, trade-evidence, and promotion gates. A checksum is an identity binding, not a post-hoc value to update after retraining.

## Repair

- `active_path()`, `refresh_digest()`, manifest missing-file checks, and artifact-sidecar audit all use the same canonical artifact resolver.
- `refresh_digest()` is now compatibility/fail-closed behavior: unchanged bytes are returned, but changed bytes raise and the manifest remains untouched.
- The API retrain task and Celery daily retrain no longer rewrite an active digest. They verify the active registry artifact after training and emit a critical governance message if its bytes changed.
- `enhanced_ml_predictor.save()` no longer mutates the unrelated active registry entry. A saved model must be registered as a new candidate and pass `ModelRegistry.promote()` before it can become active.

This does not weaken rollback or promotion behavior and does not automatically activate newly trained bytes.

## Regression coverage

Source tests cover repository-relative paths while cwd is elsewhere, truthful manifest audit resolution, unchanged-digest compatibility, and refusal to bless changed registered bytes. No execution/pass claim is made until a runner actually executes them.
