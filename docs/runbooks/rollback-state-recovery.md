# Rollback state and disaster recovery runbook

This runbook covers **release rollback state only**. It uses synthetic/paper fixtures and does not access brokers, secrets, or live trading.

## Safety contract

- `deployments/deploy.sh` takes an exclusive `flock` on `$DEPLOY_STATE_DIR/deploy.lock`; a concurrent deploy or recovery operation refuses before Compose is invoked.
- State is under `$DEPLOY_STATE_DIR` (default `~/.local/state/hopefx`), mode `0700`; release metadata and backup manifests are mode `0600`.
- `known-good` must be an atomic symlink to a state-directory release. The selected release is checked for a 40-character commit, matching Compose SHA-256, non-empty image inventory, and matching immutable image override entries.
- State backups are checksum-verified tarballs. A checksum mismatch, unsafe archive path, malformed state, missing image inventory, or permission drift is a hard failure.
- Release metadata is retained according to `RELEASE_RETENTION` (default `5`). The selected `known-good` release is never pruned.
- A first deployment with no running stack and no rollback history is refused unless an approved isolated bootstrap explicitly sets `ALLOW_INITIAL_DEPLOY=1`. This does not create a rollback target; the next healthy candidate must be recorded before normal updates.

## Evidence commands

Run from the repository root on the deployment host. Do not print `.env` or secret values.

```bash
export DEPLOY_STATE_DIR="${DEPLOY_STATE_DIR:-$HOME/.local/state/hopefx}"
stat -c 'state=%n mode=%a owner=%U:%G' "$DEPLOY_STATE_DIR"
stat -c 'lock=%n mode=%a' "$DEPLOY_STATE_DIR/deploy.lock" 2>/dev/null || true
scripts/rollback_state.sh verify
find "$DEPLOY_STATE_DIR" -maxdepth 2 -type f -printf '%M %p\n' | sort
find "$DEPLOY_STATE_DIR" -maxdepth 1 -type d -name 'release-*' -printf '%f\n' | sort -r
```

Accept only evidence showing state mode `700`, release directory mode `700`, release files mode `600`, a verified `known-good` symlink, and a non-empty image inventory. A failed `verify` means **no rollback claim is valid**.

## Backup before a replacement

The deploy script automatically performs this step while holding the deployment lock before replacing `known-good`. For an operator-initiated backup:

```bash
scripts/rollback_state.sh backup
sha256sum -c "$DEPLOY_STATE_DIR"/backups/*.tar.gz.sha256
```

Record the emitted `backup=... sha256=...` line in the change evidence. Do not copy state archives into the repository or include `.env` in an archive.

## Restore a verified release state

1. Stop new deployment attempts and preserve the emitted lock/error evidence.
2. Select an archive whose adjacent `.sha256` manifest is present. Do not use an archive with an unknown source.
3. Restore and verify atomically:

```bash
scripts/rollback_state.sh restore "$DEPLOY_STATE_DIR/backups/known-good-<UTC>.tar.gz"
scripts/rollback_state.sh verify
```

4. Confirm the selected commit and Compose digest without exposing secrets:

```bash
grep -E '^(commit|compose_sha256|captured_as|captured_at)=' "$DEPLOY_STATE_DIR/known-good/metadata"
sha256sum "$DEPLOY_STATE_DIR/known-good/compose.yml"
cat "$DEPLOY_STATE_DIR/known-good/image-digests.tsv"
```

5. Run rollback using the saved Compose and immutable override. `deploy.sh` uses `up -d --no-build`; never rebuild a rollback from a mutable tag. Health failure remains a failed recovery and must not be reported as healthy.

## First-deploy refusal and concurrent lock test

The following paper-only checks prove the negative paths without starting Compose or contacting a broker:

```bash
python -m pytest -q tests/unit/test_rollback_state_hardening.py
bash -n deployments/deploy.sh scripts/rollback_state.sh
```

The test suite injects a checksum mutation, a state-directory traversal symlink, and an occupied lock. It also asserts the explicit first-deploy refusal and retention controls in the deploy contract.

## Retention and recovery evidence

After a normal healthy candidate is durably recorded:

```bash
RELEASE_RETENTION=5 scripts/rollback_state.sh prune 5
find "$DEPLOY_STATE_DIR" -maxdepth 1 -type d -name 'release-*' -printf '%f\n' | sort -r
scripts/rollback_state.sh verify
```

Keep the output of `verify`, the backup checksum line, the selected metadata, health-check result, and the exact command/exit code in the change record. Never claim a successful restore solely because extraction completed; the final `verify` and health check are required.

## Residual limitations

This local state tool does not prove that the referenced Docker image bytes remain on the host or in a registry, nor does it back up database volumes. Pair it with the database restore runbook and an image retention policy. A missing image, failed health check, disk-full error, or unreadable state is a refusal, not permission to fall back to a mutable rebuild.
