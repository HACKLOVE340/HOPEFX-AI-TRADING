# TOTP secrets: moving from `CONFIG_ENCRYPTION_KEY` to the vault

**Status (2026-10-26):** code is merged on the working branch. The migration has **not** been run against any database. It is an operator step.

## What changed

Two-factor secrets had been encrypted with a Fernet key derived from `CONFIG_ENCRYPTION_KEY`. Two modules each carried their own copy of that cipher: `auth/service.py` and `api/db_store.py`.

They now share one codec, `core/totp_secret_codec.py`.

| Format | Prefix | Key | Written | Read |
|---|---|---|---|---|
| legacy | none (Fernet token) | `SHA-256(CONFIG_ENCRYPTION_KEY)` | only when no persistent root key exists | yes |
| v2 | `v2:` | `HOPEFX_MASTER_KEY` via `KeyManager` | when the root key is persistent | yes |

Rules that hold in code:

* Plaintext is never written and never accepted.
* A missing key raises `RuntimeError` (enrolment is refused).
* Under the development temporary key, writes stay legacy. A `v2:` token written under a key that is lost on restart would be unreadable afterwards.

The `users.totp_secret` column is an `EncryptedString` (`DB_ENCRYPTION_KEY`) wrapped around the TOTP token. The migration changes only the inner TOTP token. The outer layer is left alone and is covered by `scripts/rotate_db_encryption_key.py`.

## Running the migration

Prerequisites: `HOPEFX_MASTER_KEY` set to a persistent key, and `CONFIG_ENCRYPTION_KEY` still set (the legacy values must be decryptable).

```bash
# 1. Dry run. Nothing is written. Prints counts per store and status.
python scripts/migrate_totp_secrets_to_vault.py

# 2. Apply. Takes a backup first, then writes all candidates in one transaction.
python scripts/migrate_totp_secrets_to_vault.py --apply --backup
```

What the script refuses to do:

* apply without `--backup`
* run without a persistent `HOPEFX_MASTER_KEY`
* apply while any value is unreadable (exit 3). Fix or remove the row first.
* write a value whose new token does not decrypt back to the original.

Output contains counts and row references only. No secret is printed.

## Known limits

* A `users` row whose outer `DB_ENCRYPTION_KEY` layer is broken reads as empty through the ORM. Run `scripts/rotate_db_encryption_key.py` without `--apply` (dry run is its default) to see those rows.
* After a successful apply, the post-check re-plans. Any remaining legacy value makes the script exit 1.
* Rolling back to code that predates this change cannot read `v2:` tokens. Restore the backup from step 2 if you must roll back.

## Verification

* `tests/unit/test_totp_secret_migration.py` (15 tests): codec format choice, dual-format reads, plan classification, refusal paths, and an ORM write against SQLite.
* `docs/GATE_EVIDENCE.toml` row `totp_secret_codec_refuses_plaintext_and_temp_key_writes`: three injections on a copied tree, each caught by the tests.
