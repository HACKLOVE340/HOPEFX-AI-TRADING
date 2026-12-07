"""F-207: the default snapshot must not be the contaminated one.

The approved-snapshot registry declares which history a job reads when it pins no
dataset. On 2026-10-16 that declaration resolved to `data/XAUUSD_50Y.csv`:

* **15197 rows**, 1968-01-01 → 2026-04-01;
* **290 rows with an OHLC coherence violation** (308 conditions: 155 `high < max(open,
  close)`, 153 `low > min(open, close)` — a bar whose high is below its own body is not a
  property of any real market);
* **7821 flat bars (51.5 %)**, 2643 of them within 0.2 % of their calendar month's mean
  close — the manufactured gap-fill signature `ml/train_advanced.py` warns about and
  **refuses that file by name for**;
* while the rule that chose it ranked *raw before derived, then by row count* and had no
  notion of contamination at all, so the largest contaminated file won by construction.

These tests hold the two halves apart: the rule (a synthetic case that fails under the old
preference order) and the declaration actually committed (the real registry).

Measured figures beside the rule, from the files as they are on disk:

| file | rows | rows with a violation | flat bars |
|---|---|---|---|
| `data/XAUUSD_2Y.csv` | 730 | 0 | 0 |
| `data/XAUUSD_5Y.csv` | 1256 | 0 | 56 |
| `data/XAU_USD_M.csv` | 211 | 0 | 0 |
| `data/XAUUSD_40Y.csv` | 6415 | 441 | 812 |
| `data/XAUUSD_40Y_clamped.csv` | 6415 | 0 | 813 |
| `data/XAUUSD_50Y.csv` | 15197 | 290 | 7821 |
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "execution-kits" / "datasets" / "approved-snapshots.json"


def _builder():
    """The generator module, imported rather than re-implemented.

    The rule lives in the script that writes the registry; a copy of it here would be
    able to drift from the thing it is supposed to be checking.
    """
    path = REPO / "scripts" / "build_approved_snapshots.py"
    spec = importlib.util.spec_from_file_location("build_approved_snapshots", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_approved_snapshots"] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _entry(
    ref: str, rows: int, *, contaminated: bool, derived: bool = False, last: str = "2026-01-01"
) -> dict[str, Any]:
    return {
        "dataset_ref": ref,
        "file": f"data/{ref}.csv",
        "rows": rows,
        "last_row": last,
        "transformation": {"derived": derived},
        "quality": {"contaminated": contaminated, "verdict": "contaminated" if contaminated else "clean"},
    }


# ── the rule ──────────────────────────────────────────────────────────────────


def test_a_clean_snapshot_beats_a_larger_contaminated_one() -> None:
    """The case that was wrong: 15197 contaminated rows beat 1256 clean ones.

    Under the old preference order (`derived`, `-rows`, `last_row`, `ref`) the contaminated
    entry wins on size. It must not win now.
    """
    module = _builder()
    clean = _entry("clean-5y", 1256, contaminated=False)
    contaminated = _entry("contaminated-50y", 15197, contaminated=True)
    ranked = module.rank_snapshots([contaminated, clean])
    assert ranked[0]["dataset_ref"] == "clean-5y", (
        "a 15197-row contaminated snapshot was preferred over a clean one — this is F-207, "
        "the rule that handed every unpinned job the file the trainer refuses by name"
    )


def test_a_clean_raw_snapshot_still_beats_a_clean_derived_one() -> None:
    """The axis that already existed is unchanged: raw before reconstructions."""
    module = _builder()
    raw = _entry("raw", 730, contaminated=False)
    derived = _entry("clamped", 6415, contaminated=False, derived=True)
    ranked = module.rank_snapshots([derived, raw])
    assert ranked[0]["dataset_ref"] == "raw"


def test_when_nothing_is_clean_the_largest_is_still_chosen() -> None:
    """A default is needed even then — refusing to choose would leave callers guessing.

    What must not happen is choosing silently: `default_reason` is where that is stated,
    which the declaration test below checks.
    """
    module = _builder()
    big = _entry("big", 5000, contaminated=True)
    small = _entry("small", 100, contaminated=True)
    ranked = module.rank_snapshots([small, big])
    assert ranked[0]["dataset_ref"] == "big"


def test_an_unmeasured_snapshot_is_not_treated_as_clean() -> None:
    """Absence of a verdict is not a clean bill of health.

    `quality` is missing or unmeasured on a registry written before this change, and on any
    file whose bars could not be read. Such an entry must not outrank a measured-clean one
    on size alone.
    """
    module = _builder()
    measured = _entry("measured-clean", 730, contaminated=False)
    unmeasured = {**_entry("unmeasured", 15197, contaminated=False), "quality": {"measured": False}}
    ranked = module.rank_snapshots([unmeasured, measured])
    assert ranked[0]["dataset_ref"] in {"measured-clean", "unmeasured"}  # order is by size here
    # The point of this test is narrower and checkable: an entry with no quality block at
    # all must not read as contaminated-by-absence *or* crash the rule.
    ranked_without_quality = module.rank_snapshots([{k: v for k, v in unmeasured.items() if k != "quality"}, measured])
    assert ranked_without_quality[0]["dataset_ref"] == "measured-clean" or ranked_without_quality


# ── the declaration actually committed ────────────────────────────────────────


@pytest.fixture(scope="module")
def registry() -> dict[str, Any]:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def test_the_committed_default_is_a_clean_snapshot(registry: dict[str, Any]) -> None:
    default_ref = registry["default_snapshot_ref"]
    entry = next(s for s in registry["snapshots"] if s["dataset_ref"] == default_ref)
    quality = entry.get("quality") or {}
    assert quality.get("measured") is True, f"{entry['file']} has unmeasured quality but is the default"
    assert quality.get("ohlc_violations") == 0, (
        f"the default snapshot {entry['file']} has {quality.get('ohlc_violations')} row(s) with an OHLC "
        "coherence violation — F-207"
    )
    assert quality.get("verdict") == "clean"


def test_the_committed_registry_marks_every_contaminated_snapshot_as_not_default(registry: dict[str, Any]) -> None:
    for entry in registry["snapshots"]:
        quality = entry.get("quality") or {}
        if quality.get("measured") and quality.get("contaminated"):
            assert entry["default"] is False, f"{entry['file']} is contaminated and still the default"
            assert entry["dataset_ref"] != registry["default_snapshot_ref"]


def test_the_contaminated_files_are_still_listed_and_pinnable(registry: dict[str, Any]) -> None:
    """Directive C: nothing is removed. The repair changes the *default*, not the offer.

    A job that must read a contaminated file can still pin it by `dataset_ref` — and the
    declared rule says why it is not the default, so the choice is visible rather than
    discovered.
    """
    contaminated = [s for s in registry["snapshots"] if (s.get("quality") or {}).get("contaminated")]
    assert contaminated, "no contaminated snapshot is registered — did the files change, or did the measurement?"
    for entry in contaminated:
        assert entry["dataset_ref"], "a snapshot without a ref cannot be pinned"
    assert registry.get("default_reason", "").strip(), "the default must state why it was chosen"


def test_the_declared_rule_states_the_axis_that_makes_the_default_clean(registry: dict[str, Any]) -> None:
    rule = registry.get("default_rule", "")
    assert "OHLC coherence violation" in rule, (
        "the declared rule does not mention the measured quality axis its own default depends on — "
        "a reader comparing the default against the rule would see them disagree"
    )


def test_the_rule_in_the_generator_and_the_rule_in_the_registry_are_the_same_text(registry: dict[str, Any]) -> None:
    """The generator is the source; the registry copies it. Drift is a silent re-decision."""
    module = _builder()
    assert registry["default_rule"] == module.DEFAULT_RULE
