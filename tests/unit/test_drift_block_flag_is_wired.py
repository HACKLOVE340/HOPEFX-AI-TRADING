# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
The drift block the deployment surfaces ask for is the one the engine reads.

`DRIFT_BLOCK` reaches the engine one way only: a module-level

    _DRIFT_BLOCK = os.getenv("DRIFT_BLOCK", "false").lower() == "true"

read from the three call sites that decide whether a prediction is refused
(`ml/inference_engine.py`, the block on detected drift, the block on a stale
model, and the status payload that reports which is in force). All four
deployment surfaces set `DRIFT_BLOCK=true`.

Nothing tested that link. `test_gate_l_safety_injections` proves the *manifest*
refuses a value of `false` — it edits `.env.example` and runs gate L — and
`test_drift_guard_separates_absence_from_drift` proves what the guard *does*
once it is running. Between the two lies the question an operator actually
asks: **if I set the variable, does the engine block?** A rename, a typo in the
variable name, or a second definition of the flag in another module would pass
both of those tests and leave every surface setting something nothing reads.

These tests read the module's source rather than importing it. Importing
`ml.inference_engine` pulls the API, the model registry and pandas, which is a
dependency of the test runner rather than of the property under test, and it
would also freeze the value at whatever the runner's environment happened to
contain. The wiring is textual and the test asserts it as text.

**What this does NOT settle:** whether `false` is the right default. That is
F146, it is the owner's decision (ADR 0019), and the default is asserted here
only so that changing it is a deliberate edit to this file rather than a
silent one. The default is `false` today.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "ml" / "inference_engine.py"


@pytest.fixture(scope="module")
def source() -> str:
    assert ENGINE.exists(), f"{ENGINE} is missing — the guard cannot be read"
    return ENGINE.read_text(encoding="utf-8")


def test_the_flag_is_read_from_the_environment(source: str) -> None:
    """One definition, reading `DRIFT_BLOCK`, absent meaning off."""
    pattern = re.compile(
        r"^_DRIFT_BLOCK\s*=\s*os\.getenv\(\s*[\"']DRIFT_BLOCK[\"']\s*,\s*[\"']false[\"']\s*\)"
        r"\.lower\(\)\s*==\s*[\"']true[\"']",
        re.MULTILINE,
    )
    assert pattern.search(source), (
        "ml/inference_engine.py no longer defines _DRIFT_BLOCK as "
        "'the env var DRIFT_BLOCK, unset meaning false'. Either the read was "
        "renamed, the default changed, or the parse direction flipped — all "
        "three change whether a refusal happens."
    )


def test_the_flag_is_defined_once(source: str) -> None:
    """A second definition would shadow the first at import order."""
    definitions = re.findall(r"^_DRIFT_BLOCK\s*=", source, re.MULTILINE)
    assert len(definitions) == 1, f"_DRIFT_BLOCK is assigned {len(definitions)} times"


def test_every_read_of_the_flag_is_a_guard_or_the_status_payload(source: str) -> None:
    """
    Each use is either `if ... _DRIFT_BLOCK` (a refusal) or the status field
    that reports which mode is in force. A read that does neither is a value
    computed and discarded — the shape this repository keeps finding.
    """
    lines = source.splitlines()
    uses = [
        (i + 1, line.strip())
        for i, line in enumerate(lines)
        if "_DRIFT_BLOCK" in line and not line.strip().startswith("_DRIFT_BLOCK")
    ]
    assert len(uses) >= 3, f"expected the block, the stale path and the status read; found {uses}"

    for lineno, line in uses:
        guarded = "if " in line and "_DRIFT_BLOCK" in line
        reported = "feature_drift_blocking" in line
        assert guarded or reported, (
            f"ml/inference_engine.py:{lineno} reads _DRIFT_BLOCK but neither "
            f"tests it nor reports it: {line!r}"
        )


def test_the_refusal_paths_are_gated_on_the_flag(source: str) -> None:
    """Drift and staleness must both consult the flag, not one of them."""
    assert "self._drift_detected and _DRIFT_BLOCK" in source, (
        "the drift refusal is no longer gated on _DRIFT_BLOCK"
    )
    assert "self._model_stale or (self._drift_detected and _DRIFT_BLOCK)" in source, (
        "the predict refusal path no longer gates drift on _DRIFT_BLOCK"
    )


def test_the_status_payload_reports_the_effective_mode(source: str) -> None:
    """An operator needs to read back which mode is in force."""
    assert '"feature_drift_blocking": _DRIFT_BLOCK' in source, (
        "the status payload no longer reports the effective drift-block mode, "
        "so a surface cannot be checked against what the engine will do"
    )
