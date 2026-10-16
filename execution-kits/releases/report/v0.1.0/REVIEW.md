# Review — `report` v0.1.0

Reviewer: HOPEFX platform review · Date: 2026-10-16 · State: **reviewed**
Handler bytes: `handler.py`, digest measured by `scripts/build_kit_catalog.py` into
`execution-kits/catalog/approved-kits.json` and `execution-kits/runner/catalog.json`.

## What it is

A read-only measurement of one approved snapshot. It opens exactly one file — the
dataset the manifest pinned, whose digest the runner re-measured before dispatch —
and returns one artifact. It imports nothing outside the standard library, so the
release has no dependency lock to drift and no import that could reach the network.

## What was checked

| Property | How it was established |
| --- | --- |
| No network | Imports are `csv`, `json`, `math`, `os` (for `__file__`), `collections`, `datetime`. No HTTP client, no socket, no DNS. The runner also raises on `socket.*` inside the child. |
| No process creation | No `subprocess`, no `os.system`/`exec`/`fork`/`posix_spawn` anywhere in the file. |
| One input | A single `open(path, newline="", encoding="utf-8")` on `ctx.dataset.path`, which the runner resolves under its own read-only root. |
| No artifact-store access | It returns artifact *content*; the runner decides the name, writes the file and hashes it. A handler cannot write the store it is reported in. |
| Bounded work | Every profile is a single pass over the bars. `extended` adds one more pass. Nothing recurses on input size and nothing loops until a condition an input could prevent. |
| No invented numbers | Sections it cannot compute (`model`, `risk`) are returned under `sections_unavailable` with the reason, not as zeros. |
| Refusals | An unknown `profile` is refused by name before any file is opened. |

## Measured behaviour

Run against the approved default snapshot (`data/XAUUSD_50Y.csv`, 15197 rows) it
reported 155 `high_below_body` and 153 `low_above_body` coherence violations, and
`coherent: false`. Those are real: the file carries synthetic flat bars. The
handler reproducing a defect the platform already documents is evidence that the
check computes rather than echoes.

## Limits of this release, stated

* **`section` is not selectable.** The contract declares it, but `subject`-style
  selectors are not fields on the runner wire. This handler honours the declared
  default and uses `profile` to widen the scope, and says so in its docstring. It
  does not silently pretend the parameter was honoured.
* **The `model` and `risk` sections are unimplemented**, not broken. A read-only
  handler over one dataset has no model identity and no account to measure.
* **No calendar.** Missing sessions are reported as a distribution of weekday-timed
  gaps. Modelling holidays would require a calendar this release does not have, and
  inventing one would turn "unknown" into a number.

## Test evidence

Every entry in `release.json`'s `test_evidence` is a real test that passes, and
`scripts/build_kit_catalog.py` refuses to generate a catalogue if any cited test
file is absent from the tree. That gate is what stops a review from being a claim.
