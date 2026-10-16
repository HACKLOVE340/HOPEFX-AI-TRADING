# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The released handlers actually do what their contracts say.

These tests load the handler modules from ``execution-kits/releases/*/*/handler.py``
and call ``run(ctx)`` against a small synthetic snapshot. That is the same entry
point the bounded runner uses, so what is exercised here is the code that would run
in production rather than a description of it.

Two things they are deliberately strict about:

* **A number in an artifact must be traceable to an input.** The report handler's
  coherence counters are checked against a file constructed to contain a known
  number of violations, and the backtest's cost figure is recomputed from the
  position changes it reports. A handler that produced plausible output from
  nothing would pass a schema test and fail these.
* **Refusals are asserted, not just successes.** Half of each contract is the list
  of things it will not do; a test suite that only exercises the happy path tests
  the smaller half.

The fake context below is intentionally minimal: it is exactly the surface the
handler is allowed to touch, so a handler that reached for anything else would fail
with an AttributeError here rather than quietly working in production.
"""

from __future__ import annotations

import csv
import importlib.util
import math
import random
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
RELEASES = REPO / "execution-kits" / "releases"


# ── loading a release the way the runner does ─────────────────────────────────


def load_handler(kit: str, version: str = "v0.1.0"):
    path = RELEASES / kit / version / "handler.py"
    assert path.is_file(), f"{path.relative_to(REPO)} is missing; the release has no bytes"
    spec = importlib.util.spec_from_file_location(f"test_release_{kit}_{version}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeDataset:
    def __init__(self, path: Path, ref: str = "approved_local_snapshot_test", rows: int | None = None) -> None:
        self.path = str(path)
        self.ref = ref
        self.file = path.name
        self.rows = rows
        self.sha256 = "0" * 64


class FakeContext:
    """The whole surface a handler gets. Nothing else is reachable from here."""

    def __init__(self, parameters: dict, dataset: Path, manifest: dict | None = None) -> None:
        self.parameters = parameters
        self.dataset = FakeDataset(dataset)
        self.manifest = manifest or {}
        self.events: list[dict] = []

    def emit(self, stage: str, message: str = "", **fields) -> None:
        self.events.append({"stage": stage, "message": message, **fields})

    def log(self, message: str) -> None:
        self.emit("log", message)


# ── synthetic snapshots with known contents ──────────────────────────────────


def write_snapshot(path: Path, *, bars: int = 400, seed: int = 7, violations: int = 0) -> Path:
    """A trending series with a controllable number of OHLC coherence violations.

    ``violations`` writes bars where ``high < max(open, close)`` — the exact defect
    ``scripts/clamp_ohlc.py`` repairs — so the handler's coherence counter can be
    checked against a number the test chose rather than against itself.
    """
    rng = random.Random(seed)
    price = 1800.0
    rows = []
    day = 0
    for i in range(bars):
        day += 1
        if day % 7 in (5, 6):  # skip weekends so the calendar looks like a market
            day += 2 - (day % 7)
        move = 0.0025 * math.sin(i / 21.0) + rng.gauss(0, 0.004) + 0.0004
        open_ = price
        close = price * (1 + move)
        high = max(open_, close) * (1 + abs(rng.gauss(0, 0.0015)))
        low = min(open_, close) * (1 - abs(rng.gauss(0, 0.0015)))
        if i < violations:
            high = min(open_, close) * 0.99  # a violation: high below the body
        date = f"20{10 + i // 250:02d}-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}"
        rows.append(
            {"Date": date, "open": f"{open_:.4f}", "high": f"{high:.4f}", "low": f"{low:.4f}", "close": f"{close:.4f}"}
        )
        price = close
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["Date", "open", "high", "low", "close"])
        writer.writeheader()
        writer.writerows(rows)
    return path


# ── the report handler ────────────────────────────────────────────────────────


def test_the_report_release_declares_the_identity_it_was_pinned_as() -> None:
    module = load_handler("report")
    assert module.HANDLER_API == 1
    assert module.KIT == "report"
    assert module.KIT_VERSION == "v0.1.0"
    described = module.describe()
    assert described["effect_class"] == "read_only"
    assert described["network"] == "never"
    assert "platform" in described["sections_by_profile"]["smoke"]


def test_report_handler_measures_the_approved_snapshot(tmp_path: Path) -> None:
    """The numbers in the artifact come from the file, and the violations are counted."""
    module = load_handler("report")
    snapshot = write_snapshot(tmp_path / "snap.csv", bars=300, violations=3)
    ctx = FakeContext({"profile": "standard"}, snapshot)
    result = module.run(ctx)

    assert result["status"] == "succeeded"
    artifact = result["artifacts"][0]
    import json

    document = json.loads(artifact["content"])
    data = document["sections"]["data"]

    assert data["rows_used"] == 300
    assert data["rows_rejected"] == 0
    assert data["coherence"]["high_below_body"] == 3, "the test wrote 3 violating bars and the handler must find 3"
    assert data["coherence"]["coherent"] is False
    assert data["first_bar"] < data["last_bar"]
    assert data["bars_per_year"]
    assert isinstance(data["returns"]["stdev"], float)
    assert result["warnings"] and "coherence violation" in result["warnings"][0]

    platform = document["sections"]["platform"]
    assert platform["dataset_sha256_measured"]
    assert platform["note"].startswith("Copied from the verified manifest")


def test_report_handler_marks_the_sections_it_cannot_measure_unavailable(tmp_path: Path) -> None:
    """`extended` asks for model and risk; the handler must refuse to invent them."""
    module = load_handler("report")
    ctx = FakeContext({"profile": "extended"}, write_snapshot(tmp_path / "snap.csv", bars=280))
    result = module.run(ctx)

    import json

    document = json.loads(result["artifacts"][0]["content"])
    names = {item["section"] for item in document["sections_unavailable"]}
    assert names == {"model", "risk"}
    for item in document["sections_unavailable"]:
        assert "no model identity" in item["reason"].lower() or "no risk limit" in item["reason"].lower()
    assert document["sections_covered"] == ["data", "platform"], (
        "a section that was not measured must not appear as covered"
    )


def test_report_handler_rejects_a_profile_it_does_not_implement(tmp_path: Path) -> None:
    module = load_handler("report")
    result = module.run(FakeContext({"profile": "unbounded"}, write_snapshot(tmp_path / "snap.csv", bars=270)))
    assert result["status"] == "refused"
    assert "unbounded" in result["summary"]


def test_report_handler_does_not_claim_a_coherent_file_is_coherent_by_accident(tmp_path: Path) -> None:
    """The control case: a clean file must come back coherent, with no warning."""
    module = load_handler("report")
    result = module.run(
        FakeContext({"profile": "standard"}, write_snapshot(tmp_path / "clean.csv", bars=280, violations=0))
    )
    import json

    document = json.loads(result["artifacts"][0]["content"])
    assert document["sections"]["data"]["coherence"]["coherent"] is True
    assert result["warnings"] == []


# ── the backtest handler ──────────────────────────────────────────────────────


def test_the_backtest_release_pins_exactly_one_strategy() -> None:
    module = load_handler("backtest")
    described = module.describe()
    assert described["implemented_strategies"] == [described["default_strategy"]]
    assert described["places_orders"] is False
    assert described["network"] == "never"


def test_backtest_places_no_order_and_says_so_in_its_artifact(tmp_path: Path) -> None:
    module = load_handler("backtest")
    result = module.run(
        FakeContext({"profile": "standard", "years": "8"}, write_snapshot(tmp_path / "snap.csv", bars=600))
    )

    assert result["status"] == "succeeded"
    import json

    report = json.loads(result["artifacts"][0]["content"])
    assert report["costs"]["bps_per_side"] == module.COST_BPS_PER_SIDE
    assert "no order reaches any broker" in report["strategy"]["rule"] or report["strategy"]["direction"] == "long only"
    assert report["strategy"]["no_lookahead"]

    measurements = {item["measurement"] for item in report["unavailable"]}
    assert "tradeable edge" in measurements
    assert "out-of-sample performance" in measurements, "a single in-window simulation is not out-of-sample evidence"
    assert result["unavailable"]


def test_backtest_reports_its_baselines_on_the_same_window(tmp_path: Path) -> None:
    """A strategy return with no same-window baseline beside it is not evidence."""
    module = load_handler("backtest")
    snapshot = write_snapshot(tmp_path / "snap.csv", bars=600)
    result = module.run(FakeContext({"profile": "standard", "years": "8"}, snapshot))

    import json

    report = json.loads(result["artifacts"][0]["content"])
    baselines = report["results"]["baselines"]
    assert set(baselines) == {"always_long", "always_flat", "alternating_exposure"}
    assert report["results"]["strategy"]["bar_returns"] == baselines["always_long"]["bar_returns"]

    window = report["window"]
    assert window["bars_used"] > 0
    assert window["first_bar"] <= window["last_bar"]
    assert report["results"]["edge_vs_always_long"] is not None


def test_backtest_charges_its_stated_cost(tmp_path: Path) -> None:
    """Recompute the cost drag from the position changes the handler itself reports.

    This is the check that makes the cost model a measurement rather than a label:
    if the simulation stopped charging, the reported drag would stop matching the
    number of changes multiplied by the stated per-side cost.
    """
    module = load_handler("backtest")
    result = module.run(
        FakeContext({"profile": "extended", "years": "8"}, write_snapshot(tmp_path / "snap.csv", bars=600))
    )

    import json

    report = json.loads(result["artifacts"][0]["content"])
    strategy = report["results"]["strategy"]
    expected_drag = strategy["position_changes"] * module.COST_BPS_PER_SIDE / 10_000.0
    assert strategy["cost_drag_on_return"] == pytest.approx(expected_drag, abs=1e-9)
    assert strategy["position_changes"] > 0, "a rule that never changes position cannot show a cost model works"


def test_backtest_is_free_of_lookahead(tmp_path: Path) -> None:
    """Positions must not change when the future is removed.

    Computed on the full series and again on a truncated one, the overlapping
    positions must be identical. A handler that peeked would produce a different
    position series the moment the bars it peeked at were taken away — and that is
    the defect that makes most published equity curves impossible.
    """
    module = load_handler("backtest")
    import json

    full = write_snapshot(tmp_path / "full.csv", bars=700)
    short = write_snapshot(tmp_path / "short.csv", bars=560)

    long_result = module.run(FakeContext({"profile": "extended", "years": "8"}, full))
    short_result = module.run(FakeContext({"profile": "extended", "years": "8"}, short))
    assert long_result["status"] == "succeeded"
    assert short_result["status"] == "succeeded"

    long_positions = json.loads(long_result["artifacts"][1]["content"])["positions"]
    short_positions = json.loads(short_result["artifacts"][1]["content"])["positions"]
    assert len(short_positions) < len(long_positions)
    assert long_positions[: len(short_positions)] == short_positions, (
        "the first positions differ once later bars are removed, so a decision used information from its own future"
    )


def test_backtest_refuses_a_strategy_it_does_not_implement(tmp_path: Path) -> None:
    module = load_handler("backtest")
    result = module.run(
        FakeContext(
            {"profile": "smoke", "years": "8", "strategy_ref": "my_own_alpha"},
            write_snapshot(tmp_path / "s.csv", bars=400),
        )
    )
    assert result["status"] == "refused"
    assert "my_own_alpha" in result["summary"]
    assert result["refusals"][0]["reason"] == "strategy_not_implemented"
    assert not result.get("artifacts"), "a refused job must not produce an artifact to be mistaken for a result"


def test_backtest_refuses_a_window_too_short_to_test_anything(tmp_path: Path) -> None:
    """The refusal that stops a 0-trade run being read as 'the strategy found nothing'."""
    module = load_handler("backtest")
    result = module.run(
        FakeContext({"profile": "smoke", "years": "8"}, write_snapshot(tmp_path / "tiny.csv", bars=120))
    )
    assert result["status"] == "refused"
    assert result["refusals"][0]["reason"] == "insufficient_history"

    # The control: the identical handler on a window that IS long enough succeeds,
    # so the refusal above is about the window and not about a broken handler.
    ok = module.run(FakeContext({"profile": "smoke", "years": "8"}, write_snapshot(tmp_path / "long.csv", bars=400)))
    assert ok["status"] == "succeeded"


def test_backtest_records_a_truncated_window_instead_of_a_longer_test(tmp_path: Path) -> None:
    """A 50-year request against 2 years of data must not be reported as 50 years."""
    module = load_handler("backtest")
    result = module.run(
        FakeContext({"profile": "smoke", "years": "50"}, write_snapshot(tmp_path / "snap.csv", bars=400))
    )
    import json

    report = json.loads(result["artifacts"][0]["content"])
    assert report["window"]["requested_years"] == 50
    assert report["window"]["truncated"] is True
    assert report["window"]["actual_years"] < 50
    assert report["window"]["truncation_note"]
    assert any("truncated" in w for w in result["warnings"])
