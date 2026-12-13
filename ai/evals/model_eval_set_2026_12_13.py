# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The 2026-12-13 re-freeze of the model-tier eval suites v1 and v2 (data only).

Why it exists: commit ``f5523a31b`` (PR #434, dict orders read by key) moved
code in ``risk/manager.py`` after the 2026-12-08 re-freeze was recorded, so 14
citations into that file pointed at the wrong line again and both
``test_every_citation_points_at_the_text_it_claims`` tests failed on main.

Like the 2026-12-08 module, this is an overlay and edits no frozen file: the
same items in the same order, with ONLY ``source.line`` changed. It is built on
the 2026-12-08 suites, so the chain of hashes stays reproducible. Each new line
was found by its anchor with ``ai.evals.citations.locate`` (the anchor occurs
exactly once in the file); the unit test re-locates every anchor, so the numbers
below are checked, not trusted.

To move a citation again: run ``python -m ai.evals.citations`` and add a NEW
dated module beside this one; do not edit this one after its hashes are recorded.
"""

from __future__ import annotations

from dataclasses import replace

from ai.evals import model_eval_set_2026_12_08 as previous
from ai.evals.model_eval import EvalItem, EvalSuite

SUITE_NAME = previous.SUITE_NAME
REFREEZE_DATE = "2026-12-13"
V1_SUITE_VERSION = f"1-{REFREEZE_DATE}"
V2_SUITE_VERSION = f"2-{REFREEZE_DATE}"

#: (path, 2026-12-08 line) -> line located by the anchor on 2026-12-13.
LINE_MOVES: dict[tuple[str, int], int] = {
    ("risk/manager.py", 772): 835,  # _DD_AMBER_FRAC = 0.60
    ("risk/manager.py", 2159): 2230,  # |entry - stop|
    ("risk/manager.py", 2520): 2591,  # f* = (p*b - (1-p)) / b
    ("risk/manager.py", 2934): 3005,  # dd_series = (peak - arr)
}

#: Every item whose citation this overlay moves; nothing else changes.
CORRECTED_IDS = frozenset(
    {
        "ar07",
        "ta02",
        "ta04",
        "ta07",
        "ta09",
        "ta10",
        "ta14",
        "h2tu10",
        "h2ta03",
        "h2ta04",
        "h2ta05",
        "h2ta06",
        "h2ta07",
        "h2ta08",
    }
)


def _moved(it: EvalItem) -> EvalItem:
    new_line = LINE_MOVES.get((it.source.path, it.source.line))
    if new_line is None:
        return it
    return replace(it, source=replace(it.source, line=new_line))


def build_v1_suite() -> EvalSuite:
    """The 2026-12-08 v1, citations moved per ``LINE_MOVES``."""
    return EvalSuite(SUITE_NAME, V1_SUITE_VERSION, tuple(_moved(it) for it in previous.build_v1_suite().items))


def build_v2_suite() -> EvalSuite:
    """The 2026-12-08 v2, citations moved per ``LINE_MOVES``."""
    return EvalSuite(SUITE_NAME, V2_SUITE_VERSION, tuple(_moved(it) for it in previous.build_v2_suite().items))


#: sha256 of the re-frozen manifests. Recorded once; a later move gets a new module.
V1_FROZEN_SUITE_SHA256 = "7cb07c7afc9fa7c2c0b6170e9a2fd52d4c87628e106dfe907d9bfd67ac57e68d"  # pragma: allowlist secret (a sha256 manifest hash, not a secret)
V2_FROZEN_SUITE_SHA256 = "61c176b3fd58813628277fc0a50f7695e810d8e23eee1890717273dcb396b15d"  # pragma: allowlist secret (a sha256 manifest hash, not a secret)

__all__ = [
    "CORRECTED_IDS",
    "LINE_MOVES",
    "REFREEZE_DATE",
    "SUITE_NAME",
    "V1_FROZEN_SUITE_SHA256",
    "V1_SUITE_VERSION",
    "V2_FROZEN_SUITE_SHA256",
    "V2_SUITE_VERSION",
    "build_v1_suite",
    "build_v2_suite",
]
