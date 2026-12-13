# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The 2026-12-13 re-freeze of the model-tier eval suites v1 and v2 (data only).

Why it exists: every eval item cites a repo line, and the line number is part of
the item's content hash. Commit ``f5523a31b`` (K2: dict orders are read by key or
refused) moved code in ``risk/manager.py`` again, after the 2026-12-08 re-freeze,
so 14 of the citations ``model_eval_set_2026_12_08.py`` had moved pointed at the
wrong line once more and ``test_every_citation_points_at_the_text_it_claims``
failed (``ar07: risk/manager.py:772``, ``h2tu10: risk/manager.py:2159``).

Nothing older is edited: ``model_eval_set.py`` (v1, ``08146c0f…``),
``model_eval_set_v2.py`` (v2, ``20e7d273…``) and ``model_eval_set_2026_12_08.py``
(``3c706027…`` / ``af8d4cbc…``) keep their recorded hashes, and the Qwen3-4B
baseline in ``docs/audit/evidence/tier-baseline-qwen3-4b-q4km-2026-12-03.json``
was measured against v1's hash, which must stay reproducible.

Like the 2026-12-08 module this is an overlay on the ORIGINAL frozen files, not
on the 2026-12-08 overlay: the same items, in the same order (splits are
positional), with ONLY ``source.line`` changed for the citations listed in
``LINE_MOVES`` (keyed by the original line). Prompts, graders, anchors,
references and splits are identical, so a score on any of the versions is a
score on the same questions. A unit test pins that the overlay changes exactly
the ids in ``CORRECTED_IDS`` and nothing else about them.

To move a citation again: add a NEW dated module beside this one; do not edit
this one after its hashes are recorded.
"""

from __future__ import annotations

from dataclasses import replace

from ai.evals import model_eval_set as v1
from ai.evals import model_eval_set_v2 as v2
from ai.evals.model_eval import EvalItem, EvalSuite

SUITE_NAME = v1.SUITE_NAME
REFREEZE_DATE = "2026-12-13"
V1_SUITE_VERSION = f"1-{REFREEZE_DATE}"
V2_SUITE_VERSION = f"2-{REFREEZE_DATE}"

#: (path, ORIGINAL line in the frozen v1/v2 files) -> new line. Each anchor text was
#: located, unique in the file, at the new line.
LINE_MOVES: dict[tuple[str, int], int] = {
    ("risk/manager.py", 479): 496,  # (self.peak_equity - self.account_equity)  (unchanged since 2026-12-08)
    ("risk/manager.py", 749): 835,  # _DD_AMBER_FRAC = 0.60  (2026-12-08: 772)
    ("risk/manager.py", 2051): 2230,  # |target - entry| / |entry - stop|  (2026-12-08: 2159)
    ("risk/manager.py", 2412): 2591,  # f* = (p*b - (1-p)) / b  (2026-12-08: 2520)
    ("risk/manager.py", 2826): 3005,  # dd_series = (peak - arr)  (2026-12-08: 2934)
}

#: Every item whose citation the overlay moves relative to the original frozen
#: files; nothing else changes. The same 18 ids as the 2026-12-08 re-freeze.
CORRECTED_IDS = frozenset(
    {
        "ar07",
        "ta01",
        "ta02",
        "ta04",
        "ta05",
        "ta07",
        "ta09",
        "ta10",
        "ta14",
        "h2tu10",
        "h2ta01",
        "h2ta02",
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
    """v1's 75 items, citations moved per ``LINE_MOVES``."""
    return EvalSuite(SUITE_NAME, V1_SUITE_VERSION, tuple(_moved(it) for it in v1.build_suite().items))


def build_v2_suite() -> EvalSuite:
    """This v1 plus v2's 50 held-out items, citations moved per ``LINE_MOVES``."""
    new = tuple(_moved(it) for it in v2.new_held_out_items())
    return EvalSuite(SUITE_NAME, V2_SUITE_VERSION, build_v1_suite().items + new)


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
