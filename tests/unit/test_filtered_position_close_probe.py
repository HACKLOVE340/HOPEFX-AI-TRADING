"""The F-143 register probe must refuse scope/guard regressions, not only report FIXED."""

from __future__ import annotations

import pytest
from scripts import correction_register as register

TABLE = "frontend/src/components/panels/PositionsTable.tsx"
MODEL = "frontend/src/lib/positions.ts"


def test_the_current_scope_contract_is_measured() -> None:
    status, detail = register._p_filtered_position_close_scope()
    assert status == register.FIXED, detail


@pytest.mark.parametrize(
    "old,new",
    [
        ("await tradingApi.closePosition(pos.id)", "await tradingApi.closeAllPositions()"),
        ("positionBatchUnchanged(reviewed, current.positions)", "true"),
        ("positionBatchUnchanged([pos], beforeSend.positions)", "true"),
        ("setClosingAll(false);", "setPositions([]); setClosingAll(false);"),
    ],
)
def test_each_scope_regression_is_detected_on_a_copy(monkeypatch, old, new) -> None:
    read = register._code
    original = read(TABLE)
    mutated = original.replace(old, new)
    assert mutated != original, "the injected defect must actually apply"
    monkeypatch.setattr(register, "_code", lambda path: mutated if path == TABLE else read(path))
    status, detail = register._p_filtered_position_close_scope()
    assert status == register.OPEN, detail


@pytest.mark.parametrize("absent", [TABLE, MODEL])
def test_an_absent_source_is_unverified_not_fixed(monkeypatch, absent) -> None:
    read = register._code
    monkeypatch.setattr(register, "_code", lambda path: "" if path == absent else read(path))
    assert register._p_filtered_position_close_scope()[0] == register.UNVERIFIED
