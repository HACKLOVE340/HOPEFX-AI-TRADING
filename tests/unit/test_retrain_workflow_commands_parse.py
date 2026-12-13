# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The full-retrain steps must pass arguments their scripts accept.

Measured 2026-12-13: since PR #395 (2026-11-06) the weekly and quarterly full
retrains called ``fetch_approved_market_exports.py --symbols ...`` and
``retrain_model_bundle.py --stacking``, and neither script defined that option.
argparse exits 2 on an unknown option, so every scheduled full retrain would
have died in its first data step. Billing blocks hid it: no scheduled run has
started a job since 2026-11-08. The existing workflow tests checked that the
words were in the YAML, never that the scripts accept them.

These tests read each step's command from the YAML and hand it to the script's
own parser, so a renamed or removed option fails here instead of on Sunday.
"""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOWS = _ROOT / ".github" / "workflows"
_JOBS = [
    ("retrain.yml", "full-retrain"),
    ("quarterly_retrain.yml", "full-retrain"),
]


def _step_run(workflow: str, job: str, step_name: str) -> str:
    doc = yaml.safe_load((_WORKFLOWS / workflow).read_text(encoding="utf-8"))
    for step in doc["jobs"][job]["steps"]:
        if step.get("name") == step_name:
            return step["run"]
    raise AssertionError(f"{workflow}:{job} has no step {step_name!r}")


def _argv(run: str, script: str) -> list[str]:
    tokens = shlex.split(run.replace("\\\n", " "))
    index = next(i for i, token in enumerate(tokens) if token.endswith(script))
    # Shell variables are expanded on the runner; any path stands in for them.
    return ["/tmp/retrain-full" if token.startswith("$") else token for token in tokens[index + 1 :]]


@pytest.mark.parametrize("workflow,job", _JOBS)
def test_refresh_step_arguments_are_accepted_by_the_fetch_script(workflow, job):
    from scripts import fetch_approved_market_exports as fetch

    argv = _argv(_step_run(workflow, job, "Refresh approved daily market history"), "fetch_approved_market_exports.py")
    args = fetch.build_parser().parse_args(argv)

    assert fetch.parse_symbols(args.symbols) == fetch.ALL_SYMBOLS
    # Without --refresh, a raw file already on disk is reused and keeps its old
    # last bar, which the freshness gate then refuses.
    assert args.refresh is True
    assert args.skip_download is False


@pytest.mark.parametrize("workflow,job", _JOBS)
def test_train_step_arguments_are_accepted_by_the_bundle_trainer(workflow, job):
    from scripts import retrain_model_bundle as bundle

    argv = _argv(
        _step_run(workflow, job, "Train isolated six-year candidates for all approved instruments"),
        "retrain_model_bundle.py",
    )
    args = bundle.build_parser().parse_args(argv)

    assert args.no_stacking is False
    assert args.years == 6
    assert args.oos_years == 2


def test_bundle_trainer_still_accepts_no_stacking_and_refuses_both():
    from scripts import retrain_model_bundle as bundle

    parser = bundle.build_parser()
    assert parser.parse_args(["--output-dir", "x"]).no_stacking is False
    assert parser.parse_args(["--output-dir", "x", "--no-stacking"]).no_stacking is True
    with pytest.raises(SystemExit):
        parser.parse_args(["--output-dir", "x", "--stacking", "--no-stacking"])


def test_fetch_script_refuses_unknown_or_repeated_symbols():
    from scripts import fetch_approved_market_exports as fetch

    assert fetch.parse_symbols("XAUUSD, BTC/USD") == ("XAUUSD", "BTC/USD")
    for bad in ("", "XAUUSD,XAUUSD", "XAUUSD,SPX500"):
        with pytest.raises(ValueError):
            fetch.parse_symbols(bad)


def test_fetch_script_refuses_refresh_with_skip_download():
    from scripts import fetch_approved_market_exports as fetch

    with pytest.raises(SystemExit):
        fetch.main(["--refresh", "--skip-download"])


def _fake_coinbase(calls):
    def fetch_coinbase(product, start, end, out_csv, granularity):
        import csv
        from datetime import datetime, timedelta, timezone

        calls.append((product, granularity))
        step = int(granularity)
        first = datetime(2026, 11, 1, tzinfo=timezone.utc)
        rows = []
        bar = first
        while bar.date() <= end:
            ts = int(bar.timestamp())
            rows.append([ts, 99.0, 101.0, 100.0, 100.5, 10.0])
            bar += timedelta(seconds=step)
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        with out_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "low", "high", "open", "close", "volume"])
            writer.writerows(rows)

    return fetch_coinbase


@pytest.mark.parametrize("refresh", [False, True])
def test_refresh_downloads_again_instead_of_reusing_an_old_raw_file(tmp_path, monkeypatch, refresh):
    from scripts import fetch_approved_market_exports as fetch

    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(fetch, "fetch_coinbase", _fake_coinbase(calls))
    out = tmp_path / "data" / "approved_sources"
    raw = out / "raw"
    raw.mkdir(parents=True)
    # A raw file left over from an earlier run, ending a month before --end.
    for tf in ("D1", "H1"):
        (raw / f"BTCUSD_{tf}_raw.csv").write_text(
            "timestamp,low,high,open,close,volume\n1761955200,99,101,100,100.5,10\n", encoding="utf-8"
        )

    argv = ["--out", str(out), "--symbols", "BTC/USD", "--end", "2026-12-12"]
    assert fetch.main(argv + (["--refresh"] if refresh else [])) == 0

    import json

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    d1 = next(e for e in manifest["exports"] if e["timeframe"] == "D1" and e["source_kind"] == "source")
    assert {e["canonical_symbol"] for e in manifest["exports"]} == {"BTC/USD"}
    if refresh:
        assert calls == [("BTC-USD", "86400"), ("BTC-USD", "3600")]
        assert d1["validation"]["last_timestamp_utc"].startswith("2026-12-12")
    else:
        assert calls == []
        assert d1["validation"]["last_timestamp_utc"].startswith("2025-11-01")
