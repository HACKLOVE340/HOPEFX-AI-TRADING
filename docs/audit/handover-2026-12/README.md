# Handover working notes, 2026-12 (usage-limit takeover)

Raw notes rescued from an agent scratchpad that does not survive the session. They are **dated working
notes, not curated documents**: figures may be stale and the scripts and registers are the source of
truth. The authoritative handover is [`docs/ai/HANDOVER_2026-12-04.md`](../../ai/HANDOVER_2026-12-04.md).

| File | What it is |
|---|---|
| `programme_state_part1.md`, `programme_state_part2.md` | Running log of the programme: commit SHAs, hosted run results, owner decisions as relayed. |
| `triage_state.md` | Log of the CI-failure triage (classification of the first hosted failures). |
| `minute_data_shortlist.md`, `data_path_and_vendors.md` | Licensed minute/tick data research. Not legal advice; Kibot and Tiingo readings are cached pages and UNVERIFIED. Raw vendor page copies are not kept. |
| `ci-run-47288838320-failing_files.txt`, `ci-run-47319785208-failing_ids.txt` | Failing test files / ids of the two hosted runs that finished (pre-existing suite rot; many since fixed, unverified). |
| `lint-safe-fixes.NOT-APPLIED.patch` | 78 files, +113/-192: lint-safe fixes. **NOT applied.** |

## Why the lint patch is not applied

* The repository's pre-commit hooks **reformat 58 files** of the patch differently from the patch itself
  (the hook ruff autofix differs from the patch for 9 files), so the patch cannot land verbatim.
* **Residual lint** remains in the touched files (the hook config reports 117 non-safe errors in the 30
  files of the final state: PLR2004 x41, S110 x13, F841 x9, B017 x7, ...).
* The **per-module coverage gate** fails on touched modules (for example `ai/authority/ladder.py`,
  `ai/instances/scaler.py`, `ai/observability/frontend_verify.py`, `ml/models/lstm.py`).
* The owner chose the **per-file ratchet** instead (`scripts/ruff_ratchet.py`, `docs/RUFF_DEBT.json`,
  commit `3e0be2946`). Test results with a format-only change on all 68 files were identical to baseline.

To inspect: `git apply --stat <patch>`. To try one: `git apply --check <patch>` on a clean tree at the
base commit named in the patch, never on a moving head. Landing either needs the owner's decision.

Restricted data classes (Dukascopy history, Coinbase exports) must never be added to this directory.

## The "C1" format-only stash is not in the repository

A second, larger attempt (format-only on 68 to 78 files, +3246/-2023) existed only as the repository's single
git stash. It was **not committed**: the plaintext-credential hook flags code that merely names
`secret_key=self._secret_key`, and hiding the file from the hook (compressing it) would be a bypass. It is
mechanical, so it is reproducible: apply `ruff format` to the same files; the closing agent measured test
results identical to baseline for it. See `programme_state_part1.md` ("C1 BLOCKED").
