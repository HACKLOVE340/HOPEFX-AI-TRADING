# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The broker-figure export writes only figures it actually read.

`BALANCE-SOURCE-SPLIT`'s remainder is an operator step: run reconciliation against
production figures, then flip `WITHDRAWAL_DEBITS_LEDGER`. The figures live inside
the running process — the broker is a per-account object — so the reviewer needs a
way to get them out. `--export-figures` is that way, and the whole safety argument
is what it does with an account it cannot read: **nothing**. A missing figure is
reported and left out of the file, because `0.00` from a broker that timed out is a
confiscation dressed as a balance.

These tests drive the function with an injected registry, because the case that
matters — no figure — is not one a live broker produces on request.
"""

from __future__ import annotations

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "wallet_reconciliation.py"


def _load():
    spec = importlib.util.spec_from_file_location("wallet_reconciliation_script", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Broker:
    def __init__(self, balance):
        self.balance = balance

    def get_account_info(self):
        if isinstance(self.balance, Exception):
            raise self.balance
        return type("Info", (), {"balance": self.balance})()


def _export(users, brokers, tmp_path: Path):
    module = _load()
    return module.collect_broker_figures(users, peek=brokers.get, info=lambda _u, b: b.get_account_info())


def test_a_read_balance_becomes_a_figure(tmp_path):
    figures, skipped = _export(["u1"], {"u1": _Broker(1234.56)}, tmp_path)
    assert figures["u1"]["amount"] == "1234.56"
    # The source names the broker that answered: the owner's answer was "any
    # connected broker", so a figure is attributed to the class, not to a venue
    # decided in advance.
    assert figures["u1"]["source"] == "broker:_Broker"
    assert skipped == []


def test_an_account_with_no_broker_is_reported_not_resolved(tmp_path):
    """`resolve()` connects a broker. An export that creates accounts is not an export."""
    figures, skipped = _export(["u1"], {}, tmp_path)
    assert figures == {}
    assert "no broker is materialised" in skipped[0]["reason"]


def test_a_broker_that_raises_is_not_a_zero_balance(tmp_path):
    figures, skipped = _export(["u1"], {"u1": _Broker(RuntimeError("timeout"))}, tmp_path)
    assert figures == {}
    assert "timeout" in skipped[0]["reason"]


def test_a_broker_with_no_balance_is_skipped(tmp_path):
    figures, skipped = _export(["u1"], {"u1": _Broker(None)}, tmp_path)
    assert figures == {}
    assert "no balance" in skipped[0]["reason"]


def test_a_non_finite_balance_is_not_money(tmp_path):
    figures, skipped = _export(["u1"], {"u1": _Broker(Decimal("NaN"))}, tmp_path)
    assert figures == {}
    assert "finite" in skipped[0]["reason"]


def test_an_unreadable_balance_is_skipped(tmp_path):
    figures, skipped = _export(["u1"], {"u1": _Broker("not a number")}, tmp_path)
    assert figures == {}
    assert "unreadable" in skipped[0]["reason"]


def test_the_written_file_omits_what_could_not_be_read(tmp_path):
    module = _load()
    brokers = {"u1": _Broker(10), "u3": _Broker(30)}
    module.collect_broker_figures.__globals__  # noqa: B018 - the module is under test

    figures, skipped = _export(["u1", "u2", "u3"], brokers, tmp_path)
    destination = tmp_path / "figures.json"
    destination.write_text(json.dumps(figures))

    written = json.loads(destination.read_text())
    assert written == {"u1": written["u1"], "u3": written["u3"]}
    assert "u2" not in written, "an account with no figure must not appear as a number"
    assert [row["user_id"] for row in skipped] == ["u2"]


def test_the_export_is_the_file_the_write_mode_consumes(tmp_path, monkeypatch):
    """Round trip: what the export writes, `_legacy_figures` reads as a broker figure."""
    module = _load()
    brokers = {"u1": _Broker(1234.56)}
    figures, _skipped = _export(["u1"], brokers, tmp_path)
    path = tmp_path / "figures.json"
    path.write_text(json.dumps(figures))

    candidates = module._legacy_figures(["u1"], str(path))
    assert candidates[0].amount == Decimal("1234.56")
    assert candidates[0].source == "broker:_Broker"


def test_export_refuses_when_it_read_nothing(tmp_path, monkeypatch, capsys):
    """A file with no figures is not a success: the operator would seed nothing."""
    module = _load()
    destination = tmp_path / "figures.json"
    monkeypatch.setattr(module, "collect_broker_figures", lambda _users: ({}, [{"user_id": "u1", "reason": "none"}]))
    assert module.export_broker_figures(["u1"], str(destination)) == 1
    assert json.loads(destination.read_text()) == {}
    assert "must not become 0.00" in capsys.readouterr().err


def test_export_writes_the_figures_it_did_read(tmp_path, monkeypatch, capsys):
    module = _load()
    destination = tmp_path / "nested" / "figures.json"
    monkeypatch.setattr(
        module,
        "collect_broker_figures",
        lambda _users: ({"u1": {"amount": "5.00", "source": "broker", "detail": ""}}, []),
    )
    assert module.export_broker_figures(["u1"], str(destination)) == 0
    assert json.loads(destination.read_text())["u1"]["amount"] == "5.00"
    assert "wrote 1 broker figure" in capsys.readouterr().out


@pytest.mark.parametrize("balance", [0, 0.0, Decimal("0")])
def test_a_genuine_zero_is_a_figure(balance):
    """Zero from a broker that answered is a measurement, unlike zero from silence."""
    figures, skipped = _export(["u1"], {"u1": _Broker(balance)}, Path("/tmp"))
    assert Decimal(figures["u1"]["amount"]) == Decimal("0")
    assert skipped == []
