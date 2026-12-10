# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The 2026-12-08 re-freeze of the model-tier eval suites v1 and v2 (data only).

Why it exists: every eval item cites a repo line, and the line number is part of
the item's content hash. Commit ``855cb1bae`` (volatility-targeted sizing) moved
code in ``risk/manager.py``, so 18 citations into that file pointed at the wrong
line and ``test_every_citation_points_at_the_text_it_claims`` failed on main.

The frozen files ``model_eval_set.py`` (v1, ``08146c0f…``) and
``model_eval_set_v2.py`` (v2, ``20e7d273…``) are NOT edited: a frozen file is
never changed in place, and the Qwen3-4B baseline recorded in
``docs/audit/evidence/tier-baseline-qwen3-4b-q4km-2026-12-03.json`` was measured
against v1's hash, which must stay reproducible.

This module builds the new dated versions as an overlay: the same items, in the
same order (splits are positional), with ONLY ``source.line`` changed for the
citations listed in ``LINE_MOVES``. Prompts, graders, anchors, references and
splits are identical, so a score on the old version and a score on this one are
scores on the same questions. A unit test pins that the overlay changes exactly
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
REFREEZE_DATE = "2026-12-08"
V1_SUITE_VERSION = f"1-{REFREEZE_DATE}"
V2_SUITE_VERSION = f"2-{REFREEZE_DATE}"

#: (path, old line) -> new line. Each anchor text was located, unique, at the new line.
LINE_MOVES: dict[tuple[str, int], int] = {
    ("risk/manager.py", 479): 496,  # (self.peak_equity - self.account_equity)
    ("risk/manager.py", 749): 772,  # _DD_AMBER_FRAC = 0.60
    ("risk/manager.py", 2051): 2159,  # |target - entry| / |entry - stop|
    ("risk/manager.py", 2412): 2520,  # f* = (p*b - (1-p)) / b
    ("risk/manager.py", 2826): 2934,  # dd_series = (peak - arr)
}

#: Every item whose citation the overlay moves; nothing else changes.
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
V1_FROZEN_SUITE_SHA256 = "3c7060273a4f29ab903d5b52601886e51c7911f936cb3a02268753c410a98963"  # pragma: allowlist secret (a sha256 manifest hash, not a secret)
V2_FROZEN_SUITE_SHA256 = "af8d4cbcccd50310fd597d267420ac470d109bfd04e596f1f3ed0e020dbec2c1"  # pragma: allowlist secret (a sha256 manifest hash, not a secret)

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
