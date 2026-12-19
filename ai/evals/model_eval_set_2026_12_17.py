# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Citation-only successor to the immutable 2026-12-14 evaluation manifests.

The questions, grading and splits remain unchanged; scores and evidence stay
associated with the exact manifest hash used to produce them. Historical runners
remain pinned to their original manifests. The anchors below were uniquely
located in the current tree, rather than changing any historical freeze.
"""

from dataclasses import replace

from ai.evals import model_eval_set_2026_12_14 as previous
from ai.evals.model_eval import EvalSuite

LINE_MOVES = {
    ("risk/manager.py", 498): 499,
    ("risk/manager.py", 845): 846,
    ("risk/manager.py", 2309): 2314,
    ("risk/manager.py", 2670): 2675,
    ("risk/manager.py", 3084): 3089,
}
CORRECTED_IDS = previous.CORRECTED_IDS


def _build(suite, version):
    items = tuple(
        replace(it, source=replace(it.source, line=LINE_MOVES[(it.source.path, it.source.line)]))
        if (it.source.path, it.source.line) in LINE_MOVES
        else it
        for it in suite.items
    )
    return EvalSuite(suite.name, version, items)


def build_v1_suite():
    return _build(previous.build_v1_suite(), "1-2026-12-17")


def build_v2_suite():
    return _build(previous.build_v2_suite(), "2-2026-12-17")


V1_FROZEN_SUITE_SHA256 = "4f33feb24170418e9388c4bf50c7eda1d2bbef9381e95a1427e255a889894b24"  # pragma: allowlist secret
V2_FROZEN_SUITE_SHA256 = "cfb3b6d93117afc63d88a21754561fbc525a7cd7ab5770e361ac1c3989f73bf1"  # pragma: allowlist secret
