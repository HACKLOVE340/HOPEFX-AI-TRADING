from __future__ import annotations

import hashlib
from datetime import date

import pytest

pytestmark = pytest.mark.unit


def _write(path, adapter_digest, **overrides):
    row = {
        "verified_on": "2026-10-01",
        "account_type": "practice",
        "order_id": "12345",
        "requested_side": "buy",
        "side_confirmed": "buy",
        "fill_confirmed": True,
        "brackets_confirmed": True,
        "reconciled": True,
        "adapter_sha256": adapter_digest,
    }
    row.update(overrides)
    lines = ["[oanda]"]
    for key, value in row.items():
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        else:
            rendered = '"' + str(value) + '"'
        lines.append(f"{key} = {rendered}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_practice_evidence_is_bound_to_exact_adapter_bytes(tmp_path):
    from core.venue_evidence import check_oanda_practice_evidence

    adapter = tmp_path / "oanda.py"
    adapter.write_text("adapter-v1\n", encoding="utf-8")
    digest = hashlib.sha256(adapter.read_bytes()).hexdigest()
    evidence = tmp_path / "venue.toml"
    _write(evidence, digest)

    ok, reason = check_oanda_practice_evidence(
        evidence_path=evidence,
        adapter_path=adapter,
        today=date(2026, 10, 6),
    )
    assert ok is True
    assert "verified" in reason.lower()

    adapter.write_text("adapter-v2\n", encoding="utf-8")
    ok, reason = check_oanda_practice_evidence(
        evidence_path=evidence,
        adapter_path=adapter,
        today=date(2026, 10, 6),
    )
    assert ok is False
    assert "changed after" in reason


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("side_confirmed", "sell"),
        ("fill_confirmed", False),
        ("brackets_confirmed", False),
        ("reconciled", False),
    ],
)
def test_incomplete_or_wrong_practice_outcome_never_authorizes_live(tmp_path, field, value):
    from core.venue_evidence import check_oanda_practice_evidence

    adapter = tmp_path / "oanda.py"
    adapter.write_text("adapter\n", encoding="utf-8")
    digest = hashlib.sha256(adapter.read_bytes()).hexdigest()
    evidence = tmp_path / "venue.toml"
    _write(evidence, digest, **{field: value})

    ok, _reason = check_oanda_practice_evidence(
        evidence_path=evidence,
        adapter_path=adapter,
        today=date(2026, 10, 6),
    )
    assert ok is False


def test_live_mode_config_refuses_oanda_venue_alias_disagreement(monkeypatch):
    from core.live_trading_gate import validate_trading_mode_config

    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("TRADING_MODE", "live")
    monkeypatch.setenv("OANDA_PRACTICE", "true")
    monkeypatch.setenv("OANDA_ENVIRONMENT", "live")

    ok, issues = validate_trading_mode_config()
    assert ok is False
    assert any("different venues" in issue for issue in issues)


def test_live_mode_requires_both_master_flag_and_trading_mode(monkeypatch):
    from core.live_trading_gate import validate_trading_mode_config

    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OANDA_PRACTICE", "false")
    monkeypatch.setenv("OANDA_ENVIRONMENT", "live")
    monkeypatch.setenv("TRADING_MODE", "paper")

    ok, issues = validate_trading_mode_config()
    assert ok is False
    assert any("TRADING_MODE" in issue for issue in issues)
