# Model registry version identity — 2026-10-06

## Finding

`ModelRegistry.register()` assigned `manifest["versions"][name]` without checking for an existing version. A second registration under an active name could silently replace its artifact digest, OOS metadata, and state with an unpromoted entry. The `current.pkl` pointer and `active_version` would then disagree with the manifest. A staging name could also be replaced and erase its original evidence.

## Repair

Registration now refuses any existing version name before writing the manifest. A retrainer must allocate a fresh candidate identity; it cannot repurpose an active or staging identity to bless new bytes. Promotion, rollback, OOS, P&L, and artifact integrity gates remain authoritative.

## Verification

On the exact source blob at branch commit `de919669cf30bf9bac3f576a25d0707c77b03b39`, two new red-first registration cases failed before the fix and passed after it. The focused command `python -m pytest tests/unit/test_model_registry_registration_identity.py tests/unit/test_model_registry_and_wiring.py::TestModelRegistryRegister -q -o addopts=''` reported `9 passed in 4.22s` after the fix. Broader older-snapshot tests are not valid proof against the concurrently advanced branch and remain unverified there. GitHub Actions jobs at that head have `steps=null` and no logs, so no CI pass is claimed.
