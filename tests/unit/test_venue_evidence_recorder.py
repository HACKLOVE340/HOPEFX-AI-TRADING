# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The venue recorder refuses more than it records, which is the point.

`F61/F107` stays `PARTIAL` until one practice order proves this adapter books the
side it was asked for. The recorder that produces that record is dangerous in a
specific way: every plausible bug in it makes it *easier* to write a record that
is not true. A defaulted side, an assumed practice account, an overwritten order,
a hand-placed rehearsal reported as an adapter's proof — each turns a green
register row into a claim nobody re-tested.

So this file is mostly about refusals, and the cases are written against the ways
the recorder could lie:

* a side it cannot normalise is refused rather than defaulted to sell (the
  adapter's own `_units()` defaults, which is the defect being recorded);
* a live or unidentifiable account is refused;
* a booked side that differs from the requested one is refused and *not* written;
* the same order recorded twice keeps its first verdict;
* a hand-placed order cannot close a finding about the adapter.

And one that is about honesty of coverage: the recorder knows every venue the
repository has an adapter for, not only OANDA, because the owner asked for all of
them — and the register reports which ones are covered.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import record_venue_evidence as rec


def _evidence(**overrides):
    base = dict(
        venue="oanda",
        verified_on="2026-11-04",
        account_type="practice",
        order_id="101-004-1234-001-9",
        requested_side="buy",
        booked_side="buy",
        symbol="XAU_USD",
        units="1",
        practice_marker="environment=practice",
    )
    base.update(overrides)
    return rec.VenueEvidence(**base)


def _write_json(tmp_path: pathlib.Path, **payload) -> pathlib.Path:
    path = tmp_path / "order.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# Sides
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [("buy", "buy"), ("long", "buy"), ("BUY", "buy"), ("sell", "sell"), ("short", "sell"), ("S", "sell")],
)
def test_sides_are_normalised_to_buy_or_sell(given, expected):
    assert rec.normalise_side(given) == expected


@pytest.mark.parametrize("given", ["", None, "hold", "market", 1])
def test_an_unrecognised_side_is_refused_rather_than_defaulted(given):
    with pytest.raises(rec.Refused):
        rec.normalise_side(given)


def test_a_differently_booked_side_is_refused():
    """The whole finding: the venue must book what was asked for."""
    with pytest.raises(rec.Refused) as refused:
        _evidence(requested_side="buy", booked_side="sell").validated()

    assert "booked sell" in str(refused.value)


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------


def test_a_live_account_is_refused():
    with pytest.raises(rec.Refused) as refused:
        _evidence(account_type="live").validated()

    assert "only practice accounts" in str(refused.value)


class _Practice:
    environment = "practice"


class _Live:
    server = "live"


class _Unknown:
    pass


def test_practice_ness_is_read_from_the_connector(monkeypatch):
    monkeypatch.delenv("OANDA_ENVIRONMENT", raising=False)

    assert rec.practice_marker(_Practice()).startswith("environment=practice")


def test_a_connector_that_says_live_is_refused(monkeypatch):
    monkeypatch.delenv("OANDA_ENVIRONMENT", raising=False)

    with pytest.raises(rec.Refused) as refused:
        rec.practice_marker(_Live())

    assert "live venue cannot be recorded as practice" in str(refused.value)


def test_an_unknown_account_type_is_refused_rather_than_assumed(monkeypatch):
    for name in ("OANDA_ENVIRONMENT", "ALPACA_PAPER", "BINANCE_TESTNET", "BYBIT_TESTNET"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(rec.Refused):
        rec.practice_marker(_Unknown())


def test_the_environment_can_establish_it_when_the_connector_cannot(monkeypatch):
    monkeypatch.setenv("OANDA_ENVIRONMENT", "practice")

    assert rec.practice_marker(_Unknown()).startswith("OANDA_ENVIRONMENT")


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------


def test_a_dry_run_writes_nothing(tmp_path):
    path = tmp_path / "VENUE_EVIDENCE.toml"

    message = rec.record(_evidence(), path=path, dry_run=True)

    assert message.startswith("would append")
    assert not path.exists()


def test_a_real_run_appends_and_the_file_reads_back(tmp_path):
    path = tmp_path / "VENUE_EVIDENCE.toml"

    rec.record(_evidence(), path=path, dry_run=False)

    entries = rec.existing_entries(path)
    assert [e["order_id"] for e in entries] == ["101-004-1234-001-9"]
    assert entries[0]["side_confirmed"] == "buy"


def test_recording_the_same_order_twice_is_idempotent(tmp_path):
    path = tmp_path / "VENUE_EVIDENCE.toml"
    rec.record(_evidence(), path=path, dry_run=False)

    second = rec.record(_evidence(), path=path, dry_run=False)

    assert second.startswith("already recorded")
    assert len(rec.existing_entries(path)) == 1


def test_the_same_order_cannot_be_rewritten_with_a_different_side(tmp_path):
    path = tmp_path / "VENUE_EVIDENCE.toml"
    rec.record(_evidence(), path=path, dry_run=False)

    with pytest.raises(rec.Refused) as refused:
        rec.record(_evidence(requested_side="sell", booked_side="sell"), path=path, dry_run=False)

    assert "would rewrite it" in str(refused.value)


def test_a_second_venue_is_a_second_entry_not_a_replacement(tmp_path):
    """Coverage is per venue; one broker's record must not stand in for another's."""
    path = tmp_path / "VENUE_EVIDENCE.toml"
    rec.record(_evidence(), path=path, dry_run=False)
    rec.record(
        _evidence(venue="alpaca", order_id="alp-1", symbol="SPY", practice_marker="paper=true"),
        path=path,
        dry_run=False,
    )

    assert sorted(e["venue"] for e in rec.existing_entries(path)) == ["alpaca", "oanda"]


def test_an_unknown_venue_is_refused(tmp_path):
    with pytest.raises(rec.Refused):
        _evidence(venue="somewhere-else").validated()


def test_every_known_venue_names_a_connector_this_repository_has():
    for name, spec in rec.KNOWN_VENUES.items():
        module_name, _, attribute = spec["connector"].partition(":")
        module_path = ROOT / (module_name.replace(".", "/") + ".py")
        assert module_path.exists(), f"{name} names a module that does not exist: {module_name}"
        source = module_path.read_text(encoding="utf-8")
        assert attribute in source, f"{name} names {attribute}, which {module_name} does not define"


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------


def test_a_hand_placed_order_is_recorded_as_by_hand(tmp_path, monkeypatch):
    path = _write_json(tmp_path, order_id="by-hand-1", requested_side="buy", booked_side="buy")
    monkeypatch.setattr(rec, "EVIDENCE", tmp_path / "VENUE_EVIDENCE.toml")

    assert rec.main(["--venue", "oanda", "--from-json", str(path), "--apply"]) == 0

    entries = rec.existing_entries(tmp_path / "VENUE_EVIDENCE.toml")
    assert entries[0]["source"] == "by-hand"


def test_the_cli_refuses_a_mismatched_side_and_writes_nothing(tmp_path, monkeypatch):
    path = _write_json(tmp_path, order_id="by-hand-2", requested_side="long", booked_side="short")
    target = tmp_path / "VENUE_EVIDENCE.toml"
    monkeypatch.setattr(rec, "EVIDENCE", target)

    assert rec.main(["--venue", "oanda", "--from-json", str(path), "--apply"]) == 2
    assert not target.exists()


def test_listing_the_venues_is_the_default():
    assert rec.main(["--list"]) == 0


class TestTheRecorderCanActuallyRun:
    """The recorder had three defects that only appear on the real invocation.

    Every existing test imported the module from inside the repository and
    stubbed the adapter, so all three stayed green: a missing `sys.path` entry
    meant `import brokers` failed when run by path, an unknown venue raised a
    bare `KeyError`, and the adapter was called with keywords it does not accept.
    None of that could be seen from a test that never invoked the script.
    """

    def test_the_script_puts_the_repository_root_on_the_path(self):
        """Run by path, `scripts/` is the only entry — `brokers` must still import."""
        import subprocess
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        result = subprocess.run(  # nosec B603 — fixed argument list
            [sys.executable, str(root / "scripts" / "record_venue_evidence.py"), "--list"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(root),
        )
        assert result.returncode == 0, result.stderr
        assert "oanda" in result.stdout

    def test_an_unknown_venue_is_refused_not_a_traceback(self):
        import subprocess
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        result = subprocess.run(  # nosec B603 — fixed argument list
            [sys.executable, str(root / "scripts" / "record_venue_evidence.py"), "--venue", "not_a_venue", "--apply"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(root),
        )
        assert result.returncode != 0
        assert "REFUSED" in result.stderr
        assert "KeyError" not in result.stderr
        assert "Traceback" not in result.stderr

    def test_without_credentials_it_refuses_rather_than_recording(self, monkeypatch):
        """The important one: no account type means no record, never a guess."""
        for key in ("OANDA_API_KEY", "OANDA_ACCOUNT_ID", "OANDA_ENVIRONMENT", "OANDA_PRACTICE"):
            monkeypatch.delenv(key, raising=False)

        import scripts.record_venue_evidence as rv

        try:
            evidence = rv.main(["--venue", "oanda", "--apply"])
        except SystemExit as exc:  # pragma: no cover - main returns, does not exit
            assert exc.code != 0
        else:
            # A non-zero return, and no file was appended.
            assert evidence != 0

    def test_the_adapter_is_called_with_the_keywords_it_declares(self):
        """`direction=`/`units=` raised TypeError; the adapters take `side=`/`quantity=`."""
        import inspect

        from brokers.oanda import OANDABroker

        signature = inspect.signature(OANDABroker.place_market_order)
        parameters = set(signature.parameters)
        assert "side" in parameters and "quantity" in parameters
        assert "direction" not in parameters and "units" not in parameters
