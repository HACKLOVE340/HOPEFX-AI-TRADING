# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Opening balances seeded from a paper broker are reversed, never deleted.

Operator procedure: scripts/reverse_simulated_wallet_seeds.py (dry run by
default). Exercised here on a synthetic database only.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, WalletTransaction
from payments.wallet import WalletManager

pytestmark = pytest.mark.unit


@pytest.fixture()
def sf(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'w.db'}")
    Base.metadata.create_all(engine, tables=[WalletTransaction.__table__])
    return sessionmaker(bind=engine)


def _seed(sf, user, amount, attribution):
    manager = WalletManager(session_factory=sf)
    ok, msg, _ = manager.credit_wallet(
        user,
        Decimal(amount),
        transaction_type="opening_balance",
        method="reconciliation",
        reference=f"reconciliation:broker:{attribution}",
    )
    assert ok, msg


def _rows(sf):
    with sf() as s:
        return [
            (r.user_id, r.transaction_type, r.reference)
            for r in s.query(WalletTransaction).order_by(WalletTransaction.id)
        ]


def _run(sf, *args, capsys):
    from scripts.reverse_simulated_wallet_seeds import main

    code = main(list(args), session_factory=sf, wallet_manager=WalletManager(session_factory=sf))
    return code, json.loads(capsys.readouterr().out)


def test_a_dry_run_lists_paper_seeds_only_and_writes_nothing(sf, capsys):
    _seed(sf, "u1", "100000.00", "PaperTradingBroker")
    _seed(sf, "u2", "40.00", "OANDABroker")
    before = _rows(sf)
    code, report = _run(sf, capsys=capsys)
    assert code == 0 and report["mode"] == "dry_run"
    assert [c["user_id"] for c in report["candidates"]] == ["u1"]
    assert _rows(sf) == before


def test_apply_needs_the_confirmation_phrase(sf, capsys):
    from scripts.reverse_simulated_wallet_seeds import main

    assert main(["--apply"], session_factory=sf) == 2


def test_apply_writes_one_citing_reversal_deletes_nothing_and_is_idempotent(sf, capsys):
    _seed(sf, "u1", "100000.00", "PaperTradingBroker")
    code, report = _run(sf, "--apply", "--confirm", "REVERSE-SIMULATED-SEEDS", capsys=capsys)
    assert code == 0 and len(report["reversed"]) == 1
    rows = _rows(sf)
    assert rows[0][1] == "opening_balance", "the original row is kept"
    assert rows[1][1] == "reversal" and rows[1][2].startswith("reversal:")
    with sf() as s:
        assert Decimal(str(s.query(WalletTransaction).order_by(WalletTransaction.id.desc()).first().balance_after)) == 0
    # Second run: nothing more is written.
    code, report = _run(sf, "--apply", "--confirm", "REVERSE-SIMULATED-SEEDS", capsys=capsys)
    assert report["reversed"] == [] and report["skipped"][0]["reason"] == "already reversed"
    assert len(_rows(sf)) == 2


def test_a_seed_partly_spent_is_refused_for_a_human(sf, capsys):
    _seed(sf, "u1", "100.00", "PaperTradingBroker")
    assert WalletManager(session_factory=sf).debit_wallet("u1", Decimal("30.00"), transaction_type="fee")[0]
    code, report = _run(sf, "--apply", "--confirm", "REVERSE-SIMULATED-SEEDS", capsys=capsys)
    assert code == 1 and len(report["refused"]) == 1 and report["reversed"] == []
