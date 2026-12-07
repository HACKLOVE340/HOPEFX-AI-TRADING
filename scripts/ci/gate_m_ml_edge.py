#!/usr/bin/env python3
# HOPEFX-AI-TRADING — Gate M: ML edge regression guard.
#
# Runs ml/ab_baseline.py on a pinned dataset and fails if the ML model stops
# beating the rule baseline on the leakage-safe OOS split. This catches silent
# regressions in the ML edge (bad feature changes, label leakage, model
# degradation) that unit tests cannot see.
#
# Thresholds (env-overridable):
#   AB_MIN_LIFT     default 0.0   — ML directional accuracy must be >= baseline
#                                   (observed lift is ~+0.03 on XAUUSD_40Y, so a
#                                   0.0 floor leaves ~3pp of headroom — not flaky).
#   AB_MIN_ML_ACC   default 0.52  — ML accuracy sanity floor (must beat a coin).
#   AB_CSV          default data/XAUUSD_40Y.csv
#   AB_HORIZON      default 5
#   AB_OOS_YEARS    default 3
#
# The A/B trains an XGBoost with a fixed random_state on a committed CSV, so the
# result is deterministic.
#
# A SKIP IS NOT A PASS.  This gate used to exit 0 when the dataset was missing,
# so a deleted, renamed or mis-pointed CSV turned the ML edge guard off and left
# CI green.  The dataset is *committed to the repository*, so its absence is a
# real problem rather than an environmental quirk, and the same is true of the
# ML dependencies in any environment that runs this gate.
#
# Both now fail closed.  Set AB_ALLOW_SKIP=1 to restore the old behaviour for a
# local run in an environment that deliberately lacks them — never in CI, which
# is the one place a silent skip costs something.
#
# Exits 0 on pass, 1 when the ML edge has regressed below threshold, and 1 when
# the gate could not measure anything (unless AB_ALLOW_SKIP=1).
#
# ── What "beats the baseline" means (ADR 0058, 2026-11-07) ──────────────────
# Until 2026-11-07 the gate read directional accuracy alone, and the 2026-11-05
# history refresh left it permanently red: the ML classifies direction worse
# than the trend rule (-1.2pp) while TRADING better on the same bars (Sharpe
# 3.03 against 2.86, mean return per trade 0.00553 against 0.00523), and the
# walk-forward shows the ML-as-filter beating the rule in five of six folds
# (docs/AB_ML_VS_BASELINE.md). A gate that reads only accuracy cannot see the
# edge it exists to guard — its own document said so.
#
# The owner re-scoped the standard (ADR 0058): the ML beats the baseline when
#
#     accuracy lift >= AB_MIN_LIFT
#     OR (ml sharpe > baseline sharpe  AND  ml mean_return > baseline mean_return)
#
# KNOWN LIMITATION, stated here because the numbers get quoted without it:
# AB_MIN_LIFT defaults to 0.0, and the economics clause covers the losing case,
# which makes the accuracy clause vacuous — every run is carried by one clause or
# the other, and no threshold separates a real accuracy edge from noise. The
# economics are also COSTLESS: no spread is charged, so beating the baseline on
# Sharpe here does not mean the strategy makes money. The 2.5 bps ledger behind
# Gate D says the same model loses. Owner decision OD-05 covers making this
# cost-aware; until then, read a green here as "nothing regressed", never as
# "the model has edge".
#
# — economics carries the verdict only when it wins on BOTH measures, so a
# model cannot pass by cherry-picking one flattering metric. The accuracy floor
# AB_MIN_ML_ACC (must beat a coin) is unchanged and economics never rescues it:
# a coin with good variance is still a coin. The report's economics fields are
# required — their absence fails closed rather than measuring accuracy alone.
#
# ── The pinned window ────────────────────────────────────────────────────────
# Every history refresh moved the OOS window and re-litigated the verdict. CI
# now pins the measurement window with AB_END_DATE (YYYY-MM-DD), forwarded to
# `ml.ab_baseline --end-date`, so appended bars cannot move the goalposts. The
# pinned date is recorded in ADR 0058 alongside its re-freeze policy: re-pin at
# the quarterly retrain lane, never silently, and re-argue the thresholds then.
# Unset (local runs) measures the newest data, which is what an investigation
# wants.
from __future__ import annotations

import importlib
import json
import math
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))  # the luck-check reads ml.validation
REPORT_PATH = REPO_ROOT / "ml" / "saved_models" / "ab_baseline_report.json"


def _skip(msg: str) -> int:
    """Report an unmeasured run.

    Rule 2: an unmeasured value is absent, never zero. Exiting 0 here made
    "the ML edge is intact" and "nobody checked" indistinguishable to every
    reader of the CI summary.
    """
    if os.getenv("AB_ALLOW_SKIP", "").strip().lower() in ("1", "true", "yes"):
        print(f"Gate M SKIPPED — {msg} (AB_ALLOW_SKIP is set)")
        return 0
    print(f"Gate M FAILED — could not measure the ML edge: {msg}")
    print("The dataset is committed to this repository, so its absence is a defect.")
    print("Set AB_ALLOW_SKIP=1 only for a local run that deliberately lacks it.")
    return 1


def _evaluate(report: dict[str, object], min_lift: float, min_ml_acc: float) -> tuple[list[str], str]:
    """The re-scoped verdict, pure so the injections test it without an A/B run.

    Returns ``(failures, carried_by)`` where ``carried_by`` names which clause
    decided the pass ("accuracy" or "economics") — printed so a green run names
    the reason it is green instead of leaving the reader to guess.
    """
    failures: list[str] = []
    try:
        lift = float(report["ml_accuracy_lift"])  # type: ignore[arg-type]
        ml_acc = float(report["ml"]["accuracy"])  # type: ignore[index]
        base_acc = float(report["baseline"]["accuracy"])  # type: ignore[index]
        ml_sharpe = float(report["ml"]["sharpe"])  # type: ignore[index]
        base_sharpe = float(report["baseline"]["sharpe"])  # type: ignore[index]
        ml_mr = float(report["ml"]["mean_return"])  # type: ignore[index]
        base_mr = float(report["baseline"]["mean_return"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError) as exc:
        return [f"report is missing a required metric — failing closed rather than measuring half a model: {exc}"], ""

    metrics = (lift, ml_acc, base_acc, ml_sharpe, base_sharpe, ml_mr, base_mr)
    if any(not math.isfinite(value) for value in metrics):
        return ["report metrics must be finite numbers"], ""
    if any(value < 0.0 or value > 1.0 for value in (ml_acc, base_acc)):
        return ["accuracy metrics must be between 0 and 1"], ""

    # A model whose output does not depend on its input cannot earn a verdict,
    # in either direction. Found 2026-11-14: the ML arm was emitting "up" for 97%
    # of OOS bars, so its costed Sharpe of 2.889 was the base rate traded long and
    # its -1.2pp accuracy loss was arithmetic, not a finding. Every check above
    # read correctly-computed numbers from a degenerate object. This is the one
    # check that can tell the difference, so it runs first and fails closed.
    health = report.get("prediction_health") or {}
    if health.get("healthy") is not True:
        reason = health.get("summary") or (
            "prediction health was not measured; a missing measurement must not read as a pass"
        )
        return [f"the ML's predictions are unusable — {reason}"], ""

    carried = ""
    if ml_acc < min_ml_acc:
        # The coin floor is absolute: economics never rescues a coin.
        failures.append(f"ML accuracy {ml_acc:.3f} < floor {min_ml_acc:.3f}")
    elif lift >= min_lift:
        carried = "accuracy"
    elif ml_sharpe > base_sharpe and ml_mr > base_mr:
        # Owner decision 2026-11-30 ("Profit + luck-check"): a Sharpe win is
        # also what the best of many skill-less tries looks like. An economics
        # pass must clear PSR, a DSR whose N is the recorded trial count, and
        # the purged split; a missing or unmeasured luck-check refuses.
        luck = report.get("luck_check")
        if not isinstance(luck, dict):
            failures.append(
                f"ML lift {lift:+.3f} < required {min_lift:+.3f}, and economics would carry the verdict "
                "but no luck-check was measured — failing closed"
            )
        elif luck.get("passed") is not True:
            reasons = luck.get("failures") or ["luck-check did not pass"]
            failures.append(
                f"ML lift {lift:+.3f} < required {min_lift:+.3f}, and the economics carry is refused by the luck-check: "
                + "; ".join(str(r) for r in reasons)
            )
        else:
            carried = "economics"
    else:
        misses = []
        if ml_sharpe <= base_sharpe:
            misses.append(f"sharpe {ml_sharpe:.3f} <= baseline {base_sharpe:.3f}")
        if ml_mr <= base_mr:
            misses.append(f"mean_return {ml_mr:.5f} <= baseline {base_mr:.5f}")
        failures.append(
            f"ML lift {lift:+.3f} < required {min_lift:+.3f} and the economics do not carry it ({'; '.join(misses)})"
        )
    return failures, carried


#: What the DSR's trials are: distinct configurations in the committed ledger.
TRIAL_ENTRYPOINT = "ml.ab_baseline"


def _frozen_test_start() -> date:
    from ml.benchmark.data import FROZEN_TEST_START

    return FROZEN_TEST_START


def _dev_window_problem(report: dict[str, object]) -> str | None:
    """Gate M scores on development data only (owner, 2026-11-30)."""
    split = _frozen_test_start()
    if report.get("dev_only") is not True:
        return "the A/B did not run development-only — failing closed"
    try:
        last = date.fromisoformat(str(report["last_bar_read"]))
    except (KeyError, ValueError):
        return "the report does not record the last bar it read — failing closed"
    if last >= split:
        return f"the A/B read a bar dated {last}, on or after the frozen test split {split}"
    return None


def _luck_check(
    report: dict[str, object], store_path: str | Path, *, min_psr: float, min_dsr: float
) -> dict[str, object]:
    """PSR, trial-count DSR and the purged split for the ML arm. Pure but for the
    store read. Every Unmeasured is a failure, never a pass."""
    from ml.validation.selection_bias import Unmeasured, probabilistic_sharpe
    from ml.validation.trial_ledger import ledger_dsr

    failures: list[str] = []
    out: dict[str, object] = {"psr": None, "dsr": None, "n_trials": None}

    ml = report.get("ml") if isinstance(report.get("ml"), dict) else {}
    rets = ml.get("trade_returns") if isinstance(ml, dict) else None
    if not isinstance(rets, list):
        failures.append("probabilistic Sharpe is Unmeasured: the report carries no ML trade returns")
    else:
        # Horizon-h returns overlap, so the sample size is autocorrelation-adjusted.
        psr = probabilistic_sharpe([float(r) for r in rets], benchmark=0.0, autocorrelation_adjusted=True)
        if isinstance(psr, Unmeasured):
            failures.append(f"probabilistic Sharpe is Unmeasured: {psr.reason}")
        else:
            out["psr"] = round(psr.value, 6)
            out["psr_n_effective"] = round(psr.n_effective, 1)
            if psr.value < min_psr:
                failures.append(f"probabilistic Sharpe {psr.value:.4f} < required {min_psr:.4f}")

    try:
        dsr = ledger_dsr(store_path)
    except Exception as exc:  # a broken ledger is not a measurement
        dsr = Unmeasured(f"trial ledger unreadable: {type(exc).__name__}: {exc}")
    if isinstance(dsr, Unmeasured):
        failures.append(f"deflated Sharpe is Unmeasured: {dsr.reason}")
    else:
        out["dsr"] = round(dsr.dsr, 6)
        out["n_trials"] = dsr.n_trials
        if dsr.dsr < min_dsr:
            failures.append(
                f"deflated Sharpe {dsr.dsr:.4f} < required {min_dsr:.4f} over N={dsr.n_trials} recorded trials"
            )

    leak = report.get("leakage")
    if not isinstance(leak, dict):
        failures.append("the purged split was not recorded — failing closed")
    else:
        try:
            ok = leak.get("purged") is True and int(leak["purge_bars"]) >= int(leak["horizon"])  # type: ignore[arg-type]
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            failures.append(f"the split is not purged by at least the label horizon: {leak}")

    out["failures"] = failures
    out["passed"] = not failures
    return out


def main() -> int:
    # Default to the FROZEN artifact, not the raw source. `data/XAUUSD_40Y.csv`
    # has 463 bars (7.01%) with impossible OHLC geometry and 31 weekend bars;
    # every Gate M verdict before 2026-11-14 was computed on it. An impossible
    # bar corrupts every ATR, range and breakout feature derived from it, so
    # those numbers measured a contaminated input. `ml/ab_baseline.py` now
    # refuses such a file outright, so this default is the difference between a
    # gate that runs and a gate that refuses — both honest, but only one of them
    # is a measurement. Override with AB_CSV to reproduce an older figure.
    csv = os.getenv("AB_CSV", "data/frozen/XAUUSD_40Y_frozen.csv")
    horizon = os.getenv("AB_HORIZON", "5")
    oos_years = os.getenv("AB_OOS_YEARS", "3")
    end_date = os.getenv("AB_END_DATE", "").strip()
    try:
        min_lift = float(os.getenv("AB_MIN_LIFT", "0.0"))
        min_ml_acc = float(os.getenv("AB_MIN_ML_ACC", "0.52"))
        min_psr = float(os.getenv("AB_MIN_PSR", "0.95"))
        min_dsr = float(os.getenv("AB_MIN_DSR", "0.95"))
    except ValueError as exc:
        print(f"Gate M FAILED — invalid threshold configuration: {exc}")
        return 1
    if not math.isfinite(min_lift) or not math.isfinite(min_ml_acc):
        print("Gate M FAILED — thresholds must be finite numbers")
        return 1
    if not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in (min_psr, min_dsr)):
        print("Gate M FAILED — AB_MIN_PSR and AB_MIN_DSR must be between 0 and 1")
        return 1
    if not 0.0 <= min_ml_acc <= 1.0:
        print("Gate M FAILED — AB_MIN_ML_ACC must be between 0 and 1")
        return 1
    if end_date:
        try:
            date.fromisoformat(end_date)
        except ValueError:
            print(f"Gate M FAILED — AB_END_DATE {end_date!r} is not YYYY-MM-DD")
            return 1

    csv_path = REPO_ROOT / csv
    if not csv_path.exists():
        return _skip(f"dataset not found: {csv}")

    try:
        import xgboost  # noqa: F401

        importlib.import_module("sklearn")
    except ImportError as exc:
        return _skip(f"ML deps unavailable ({exc})")

    ab_cost_bps = os.getenv("AB_COST_BPS", "2.5")
    try:
        if not math.isfinite(float(ab_cost_bps)) or float(ab_cost_bps) < 0:
            print(f"Gate M FAILED — AB_COST_BPS {ab_cost_bps!r} must be a finite number >= 0")
            return 1
    except ValueError:
        print(f"Gate M FAILED — AB_COST_BPS {ab_cost_bps!r} is not a number")
        return 1

    from ml.validation.trial_ledger import DEFAULT_LEDGER

    trial_store = os.getenv("AB_TRIAL_LEDGER", "").strip() or str(REPO_ROOT / DEFAULT_LEDGER)
    if end_date and date.fromisoformat(end_date) >= _frozen_test_start():
        print(
            f"Gate M FAILED — AB_END_DATE {end_date} is on or after the frozen test split "
            f"{_frozen_test_start()}; Gate M scores on development data only"
        )
        return 1
    pin_note = f" (window pinned at {end_date}, ADR 0058)" if end_date else ""
    print(f"Gate M — running A/B: csv={csv} horizon={horizon} oos_years={oos_years}{pin_note}")
    cmd = [
        sys.executable,
        "-m",
        "ml.ab_baseline",
        "--csv",
        str(csv_path),
        "--horizon",
        horizon,
        "--oos-years",
        oos_years,
        "--cost-bps",
        ab_cost_bps,
        "--trial-ledger",
        trial_store,
        "--dev-only",
    ]
    if end_date:
        cmd += ["--end-date", end_date]
    result = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    if result.returncode != 0:
        print(f"Gate M FAILED — ml.ab_baseline exited {result.returncode}")
        return 1

    if not REPORT_PATH.exists():
        print(f"Gate M FAILED — report not produced at {REPORT_PATH}")
        return 1

    try:
        report: dict[str, object] = json.loads(REPORT_PATH.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Gate M FAILED — invalid report: {exc}")
        return 1

    dev_problem = _dev_window_problem(report)
    if dev_problem:
        print(f"Gate M FAILED — {dev_problem}")
        return 1
    luck = _luck_check(report, trial_store, min_psr=min_psr, min_dsr=min_dsr)
    report["luck_check"] = luck
    print(
        f"Gate M — luck-check: PSR={luck['psr']} (min {min_psr}) DSR={luck['dsr']} (min {min_dsr}) "
        f"N={luck['n_trials']} distinct trials in {trial_store} | "
        f"{'passed' if luck['passed'] else 'NOT passed'}"
    )
    failures, carried = _evaluate(report, min_lift, min_ml_acc)
    try:
        lift = float(report["ml_accuracy_lift"])  # type: ignore[arg-type]
        ml_acc = float(report["ml"]["accuracy"])  # type: ignore[index]
        base_acc = float(report["baseline"]["accuracy"])  # type: ignore[index]
        ml_sharpe = float(report["ml"]["sharpe"])  # type: ignore[index]
        base_sharpe = float(report["baseline"]["sharpe"])  # type: ignore[index]
        ml_mr = float(report["ml"]["mean_return"])  # type: ignore[index]
        base_mr = float(report["baseline"]["mean_return"])  # type: ignore[index]
        window_end = str(report.get("window_end", "?"))
    except (KeyError, TypeError, ValueError):
        window_end = "?"

    print(
        f"Gate M — baseline_acc={base_acc:.3f} ml_acc={ml_acc:.3f} lift={lift:+.3f} | "
        f"cost={ab_cost_bps}bps | "
        f"sharpe {ml_sharpe:.3f} vs {base_sharpe:.3f} | mean_ret {ml_mr:.5f} vs {base_mr:.5f} | "
        f"window_end={window_end} (min_lift={min_lift:+.3f}, min_ml_acc={min_ml_acc:.3f})"
    )

    if failures:
        print("Gate M FAILED — ML edge regression:")
        for f in failures:
            print(f"  • {f}")
        print("See docs/AB_ML_VS_BASELINE.md and ADR 0058. Investigate features/labels/model before merging.")
        return 1

    # Name what was actually established. The old wording said "the ML beats the
    # rule baseline", which was false on the very run it was printed from: the ML
    # loses accuracy by -1.2pp and wins only on COSTLESS economics. A pass
    # message that overstates its own evidence is how 3.03 ends up quoted as the
    # model's Sharpe. See docs/audit/MODEL_METRICS_RECONCILIATION.md.
    print(
        f"Gate M PASSED — carried by {carried}, with {ab_cost_bps} bps charged per "
        "trade. This is a REGRESSION GUARD, not evidence of edge: it trains its own "
        "model and loads no served artifact, so it says nothing about the artifact "
        "that serves. Promotion is Gate D's decision, and no model currently passes it."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
