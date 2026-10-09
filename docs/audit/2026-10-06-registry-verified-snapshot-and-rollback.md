# Verified model snapshots and qualified emergency rollback — 2026-10-06

## Findings

The shadow loader resolved an artifact from one manifest read, called `verify()` (which read the manifest again), then passed the path to joblib. Concurrent changes could therefore cause either a different manifest identity to be verified or a different file payload to be deserialized.

Emergency rollback checked only file existence. It could activate an unqualified staging candidate or changed bytes without the authoritative promotion gates.

## Repair

`load_model()` now reads one manifest identity and one artifact payload, verifies that payload's SHA-256 against that identity, and deserializes the exact verified buffer. It does not activate the model.

Rollback requires a prior promotion marker and an active/retired state, and refuses checksum changes before mutating the manifest or pointer. Staging is never a rollback target, even if it carries a historical marker. Existing quality gates remain mandatory for new candidates; emergency restore retains the existing exemption from re-running current quality/reconciliation gates on an unchanged previously promoted target.

Existing rollback regression fixtures now promote the prior target before restoring it and do not redundantly re-register immutable version names.

## Executed evidence

Against the exact current registry blob `3fb28345834a7007185fdb6b95809209e3c25003`, the new snapshot/rollback suite reported `5 failed, 1 passed` before the repair and `6 passed in 1.51s` afterward.

Expanded registry identity/rollback verification reported `25 passed, 1 deselected in 3.42s`. The deselected shipped-bundle case requires `current.pkl`, which is absent from the local text-source snapshot; its earlier execution failed for that missing symlink. It is not passed and remains bundle/runtime-unverified. No artifact or production pointer was changed by these tests; fixtures use temporary registries.

The expanded command was `python -m pytest tests/unit/test_registry_verified_snapshot.py tests/unit/test_registry_rollback_current_verification.py tests/unit/test_model_registry_artifact_identity.py tests/unit/test_model_registry_registration_identity.py -q -o addopts='' -k 'not test_verify_model_passes_on_the_shipped_registry_unchanged'`. The current-verification file was a local copy of the repository's rollback test file with the documented fixture corrections. Syntax compilation exited 0. Full CI/deployment verification remains open.
