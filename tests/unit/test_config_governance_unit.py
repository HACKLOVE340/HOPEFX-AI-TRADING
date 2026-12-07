"""Unit tests for config/governance.py (ConfigKey validation, ConfigGovernor)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

import pytest

from config.governance import (
    ConfigChangeRecord,
    ConfigEnv,
    ConfigGovernor,
    ConfigKey,
    config_governor,
)

pytestmark = pytest.mark.unit


def _key(**kw) -> ConfigKey:
    base = {"name": "k", "type": int, "owner": "team"}
    base.update(kw)
    return ConfigKey(**base)


# ---- ConfigKey.validate ---------------------------------------------------


def test_none_is_fine_when_optional_and_refused_when_required() -> None:
    assert _key().validate(None) == (True, "")
    ok, msg = _key(required=True).validate(None)
    assert ok is False and "required" in msg


@pytest.mark.parametrize(
    ("type_", "bad"),
    [(str, 5), (int, "5"), (float, "1.0"), (bool, 1), (json, "text")],
)
def test_wrong_type_is_refused_with_the_type_name(type_, bad) -> None:
    ok, msg = _key(type=type_).validate(bad)
    assert ok is False
    assert "must be" in msg and type(bad).__name__ in msg


@pytest.mark.parametrize(
    ("type_", "good"),
    [(str, "x"), (int, 3), (float, 2), (float, 2.5), (bool, True), (json, {"a": 1}), (json, [1])],
)
def test_right_type_is_accepted(type_, good) -> None:
    assert _key(type=type_).validate(good) == (True, "")


def test_numeric_bounds_are_inclusive_and_enforced() -> None:
    k = _key(constraints={"min": 10, "max": 20})
    assert k.validate(10)[0] and k.validate(20)[0]
    ok, msg = k.validate(9)
    assert not ok and "below minimum 10" in msg
    ok, msg = k.validate(21)
    assert not ok and "above maximum 20" in msg


def test_pattern_constraint_applies_to_strings_only() -> None:
    k = _key(type=str, constraints={"pattern": r"^[a-z]+$"})
    assert k.validate("abc")[0]
    ok, msg = k.validate("ABC")
    assert not ok and "pattern" in msg


def test_choices_constraint() -> None:
    k = _key(type=str, constraints={"choices": ["a", "b"]})
    assert k.validate("a")[0]
    ok, msg = k.validate("c")
    assert not ok and "not in allowed choices" in msg


def test_to_dict_serialises_type_and_environments() -> None:
    d = _key(default=3, description="d", environments=[ConfigEnv.PRODUCTION]).to_dict()
    assert d["type"] == "int"
    assert d["environments"] == ["production"]
    assert d["default"] == 3 and d["owner"] == "team"


def test_change_record_to_dict_is_iso_dated() -> None:
    when = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    d = ConfigChangeRecord("k", 1, 2, "me", changed_at=when, reason="r").to_dict()
    assert d == {
        "key": "k",
        "old_value": 1,
        "new_value": 2,
        "changed_by": "me",
        "changed_at": when.isoformat(),
        "reason": "r",
    }


# ---- ConfigGovernor -------------------------------------------------------


def test_register_seeds_default_but_not_none_default() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=5))
    g.register(_key(name="b"))
    assert g.get("a") == 5
    assert g.get("b") is None


def test_unregistered_key_raises_keyerror_on_get_and_set() -> None:
    g = ConfigGovernor()
    with pytest.raises(KeyError):
        g.get("nope")
    with pytest.raises(KeyError):
        g.set("nope", 1)


def test_get_warns_for_an_undeclared_environment(caplog) -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=1, environments=[ConfigEnv.PRODUCTION]))
    with caplog.at_level(logging.WARNING, logger="config.governance"):
        assert g.get("a", ConfigEnv.DEVELOPMENT) == 1
    assert "not defined for environment development" in caplog.text


def test_get_refuses_a_stored_value_that_no_longer_validates() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=5, constraints={"max": 10}))
    g._values["a"] = 99  # corrupted out of band
    with pytest.raises(ValueError, match="validation failed"):
        g.get("a")


def test_set_validates_records_history_and_changes_value() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=5, constraints={"max": 10}))
    g.set("a", 7, changed_by="alice", reason="tune")
    assert g.get("a") == 7
    hist = g.get_change_history("a")
    assert len(hist) == 1
    assert hist[0]["old_value"] == 5 and hist[0]["new_value"] == 7
    assert hist[0]["changed_by"] == "alice" and hist[0]["reason"] == "tune"


def test_set_rejects_invalid_value_and_leaves_state_untouched() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=5, constraints={"max": 10}))
    with pytest.raises(ValueError, match="validation failed"):
        g.set("a", 11)
    assert g.get("a") == 5
    assert g.get_change_history() == []


def test_history_filters_by_key_and_honours_limit() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=0))
    g.register(_key(name="b", default=0))
    for i in range(1, 6):
        g.set("a", i)
    g.set("b", 9)
    assert len(g.get_change_history()) == 6
    assert len(g.get_change_history("a")) == 5
    last_two = g.get_change_history("a", limit=2)
    assert [r["new_value"] for r in last_two] == [4, 5]
    assert g.get_change_history("zzz") == []


def test_get_all_keys_lists_definitions() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a"))
    assert set(g.get_all_keys()) == {"a"}
    assert g.get_all_keys()["a"]["owner"] == "team"


def test_audit_clean() -> None:
    g = ConfigGovernor()
    g.register(_key(name="a", default=1, required=True))
    report = g.audit()
    assert report == {"total_keys": 1, "valid_keys": 1, "invalid_keys": 0, "issues": [], "status": "clean"}


def test_audit_reports_missing_owner_invalid_and_required_unset() -> None:
    g = ConfigGovernor()
    g.register(_key(name="noowner", owner="unknown", default=1))
    g.register(_key(name="empty", owner="", default=1))
    g.register(_key(name="bad", default=5, constraints={"max": 10}))
    g._values["bad"] = 50
    g.register(_key(name="req", required=True))
    report = g.audit()
    assert report["status"] == "issues_found"
    assert report["total_keys"] == 4
    assert report["invalid_keys"] == 2  # "bad" and the required-but-unset "req"
    text = "\n".join(report["issues"])
    assert "'noowner' has no owner" in text
    assert "'empty' has no owner" in text
    assert "'bad' is invalid" in text
    assert "'req' is invalid" in text


def test_audit_counts_required_none_as_invalid() -> None:
    g = ConfigGovernor()
    g.register(_key(name="req", required=True))
    report = g.audit()
    assert report["valid_keys"] == 0 and report["invalid_keys"] == 1


# ---- the shipped singleton -----------------------------------------------


def test_singleton_registers_the_canonical_keys_and_audits_clean() -> None:
    names = set(config_governor.get_all_keys())
    assert {
        "trading.mode",
        "risk.max_drawdown_pct",
        "risk.max_daily_loss_pct",
        "slo.market_data_freshness_ms",
        "dr.rto_seconds",
        "dr.rpo_seconds",
    } <= names
    assert config_governor.audit()["status"] == "clean"
    assert config_governor.get("trading.mode") == "paper"


def test_singleton_trading_mode_refuses_unknown_mode_without_mutating() -> None:
    g = ConfigGovernor()
    for key in config_governor._keys.values():
        g.register(key)
    with pytest.raises(ValueError):
        g.set("trading.mode", "yolo")
    assert g.get("trading.mode") == "paper"
