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
#   AB_COST_BPS     default: the MEASURED cost in ml/saved_models/paper_evidence.json
#                   (summary.measured_cost_bps_per_trade, 4.1 bps on 2026-11-18).
#                   An override may only RAISE it (ADR 0075, accepted by 0077).
#
# The A/B trains an XGBoost with a fixed random_state on a committed CSV, so the
# result is deterministic.
#
# ── The edge requirement (ADR 0075, accepted by 0077, 2026-12-12) ────────────────────
# On top of the ADR 0058 verdict below, and never instead of it, a pass needs a
# real edge, recomputed from the per-bar OOS series the A/B records:
#   * accuracy above ALWAYS-UP, ALWAYS-DOWN and the trend rule, each with the 95%
#     lower bound of a paired moving-block bootstrap above zero;
#   * an OOS AUC 95% lower bound above 0.5;
#   * after the measured cost on every trade, a mean return and Sharpe above
#     zero and above always-long and the trend rule;
#   * the luck-check (PSR, trial-count DSR, purged split), whichever clause of
#     the ADR 0058 verdict carried.
# Before this, a model that lost to always-up, or lost money after costs, could
# pass on "accuracy lift over the trend rule >= 0" alone.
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
# Gate D says the same model loses. Owner decision OD-05 made it charge
# 2.5 bps; ADR 0075, accepted by 0077 charges the measured 4.1 bps and adds the edge
# requirement above, which closes this limitation once the owner accepts it.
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


# ── The edge requirement (ADR 0075, accepted by 0077, 2026-12-12) ────────────────────
# Everything above is the regression guard ADR 0058 defined. It could pass a
# model that knows nothing: the accuracy clause compared the ML only with the
# trend rule at a 0.0 floor, never with always-predict-the-majority, and never
# asked whether the win was bigger than noise. The edge requirement below is
# checked IN ADDITION to that verdict, never instead of it, so nothing above is
# weakened. It is recomputed here from the per-bar out-of-sample series the A/B
# records, so a precomputed boolean in the report cannot carry a pass.

#: Where the measured fill cost lives: realised paper trades, fill against mid.
COST_EVIDENCE_PATH = REPO_ROOT / "ml" / "saved_models" / "paper_evidence.json"
#: Resamples of the paired moving-block bootstrap. 2,000 keeps the 2.5th
#: percentile of a hit-rate difference stable to well under one bar in 756.
EDGE_N_BOOT = 2000
EDGE_SEED = 42
#: Annualisation, the same as ml.ab_baseline._trade_sharpe.
PERIODS_PER_YEAR = 252
#: The simple baselines the ML must beat on accuracy. "rule" is the trend rule
#: the A/B already runs; the other two are the constant predictors, one of
#: which is always the window's majority class.
ACCURACY_BASELINES = ("always_up", "always_down", "rule")
#: The simple baselines the ML must beat on costed economics.
ECONOMIC_BASELINES = ("always_long", "rule")


def _measured_cost_bps(path: str | Path = COST_EVIDENCE_PATH) -> float | None:
    """The per-trade cost the paper broker measured, in bps, or ``None``.

    One definition, shared with Gate D: ``ml.trade_costs.measured_cost_bps``.
    """
    from ml.trade_costs import measured_cost_bps

    return measured_cost_bps(path)


def _resolve_cost_bps(env_value: str, measured: float | None) -> tuple[float | None, str | None]:
    """The cost Gate M charges: the measured one, or a higher override.

    Returns ``(cost, None)`` or ``(None, reason)``. An override may only RAISE
    the cost: charging less than the platform's own fills cost is how a
    cost-free edge would get back in. No measurement fails closed, override or
    not, because the evidence file is committed and its absence is a defect.
    """
    if measured is None:
        return None, (
            f"no measured trade cost in {COST_EVIDENCE_PATH.relative_to(REPO_ROOT)} "
            "(summary.measured_cost_bps_per_trade) — failing closed rather than charging a guess"
        )
    text = env_value.strip()
    if not text:
        return measured, None
    try:
        override = float(text)
    except ValueError:
        return None, f"AB_COST_BPS {env_value!r} is not a number"
    if not math.isfinite(override) or override < 0.0:
        return None, f"AB_COST_BPS {env_value!r} must be a finite number >= 0"
    if override < measured:
        return None, (
            f"AB_COST_BPS {override:g} would charge less than the {measured:.2f} bps the paper broker measured; "
            "an override may only raise the cost"
        )
    return override, None


def _sharpe(returns: object) -> float:
    import numpy as np

    r = np.asarray(returns, dtype=float)
    if r.size < 2:
        return 0.0
    sd = float(np.std(r, ddof=1))
    if sd < 1e-12:
        return 0.0
    return float(np.mean(r) / sd * math.sqrt(PERIODS_PER_YEAR))


def _read_series(report: dict[str, object], block: int) -> tuple[dict[str, object] | None, str | None]:
    """Validate ``report["oos_series"]``; ``(arrays, None)`` or ``(None, reason)``."""
    import numpy as np

    series = report.get("oos_series")
    if not isinstance(series, dict):
        return (
            None,
            "the report carries no oos_series (per-bar labels, probabilities, rule calls, returns) — failing closed",
        )
    fields = ("y", "ml_proba", "baseline_pred", "fwd_return")
    if any(not isinstance(series.get(k), list) for k in fields):
        return None, f"oos_series must hold lists {fields} — failing closed"
    lengths = {len(series[k]) for k in fields}  # type: ignore[arg-type]
    if len(lengths) != 1:
        return None, f"oos_series fields have different lengths {sorted(lengths)} — failing closed"
    n = lengths.pop()
    if n < 2 * block:
        return None, f"oos_series has {n} bars, fewer than two {block}-bar blocks — the bootstrap cannot run"
    try:
        arrays = {k: np.asarray(series[k], dtype=float) for k in fields}
    except (TypeError, ValueError):
        return None, "oos_series holds a value that is not a number — failing closed"
    if not all(np.all(np.isfinite(a)) for a in arrays.values()):
        return None, "oos_series holds a value that is not finite — failing closed"
    for k in ("y", "baseline_pred"):
        if not np.all(np.isin(arrays[k], (0.0, 1.0))):
            return None, f"oos_series.{k} must be 0/1 — failing closed"
    if np.any(arrays["ml_proba"] < 0.0) or np.any(arrays["ml_proba"] > 1.0):
        return None, "oos_series.ml_proba must be probabilities in [0, 1] — failing closed"
    return arrays, None


def _edge_check(
    report: dict[str, object],
    cost_bps: float,
    *,
    block: int,
    n_boot: int = EDGE_N_BOOT,
    seed: int = EDGE_SEED,
) -> dict[str, object]:
    """Does the ML show a real edge on the OOS window? Pure; fails closed.

    Passes only when ALL hold:

    1. **Accuracy against every simple baseline.** For each of always-up,
       always-down and the trend rule, the 95% lower bound of a paired
       moving-block bootstrap of ``hit_ml - hit_baseline`` (block = the label
       horizon, because 5-bar labels overlap) is above zero. One of the two
       constants is always the window's majority class. Requiring every
       comparison to reject is an intersection-union test, so the level stays
       5% without a multiple-comparison correction.
    2. **Ranking skill.** The block-bootstrap 95% lower bound of OOS AUC is
       above 0.5 (``ml.oos_skill``, the repo's base-rate rule).
    3. **Money after costs.** With ``cost_bps`` charged on every trade, the
       ML's mean return and Sharpe are above zero and above always-long and the
       trend rule.

    Note what costs can and cannot do here: every arm trades every bar, so the
    same cost is subtracted from each arm's mean and the ranking of means does
    not move. Costs decide whether the ML makes money at all, and its Sharpe.
    """
    import numpy as np

    from ml.oos_skill import block_bootstrap_auc_ci
    from ml.validation.block_bootstrap import date_block_bootstrap

    block = max(int(block), 1)
    out: dict[str, object] = {"cost_bps": cost_bps, "block": block, "n_boot": n_boot}
    arrays, problem = _read_series(report, block)
    if arrays is None:
        out.update(passed=False, failures=[str(problem)])
        return out

    failures: list[str] = []
    y = arrays["y"].astype(int)
    proba = arrays["ml_proba"]
    ml_pred = (proba >= 0.5).astype(int)
    fwd = arrays["fwd_return"]
    n = len(y)
    calls = {
        "always_up": np.ones(n, dtype=int),
        "always_down": np.zeros(n, dtype=int),
        "rule": arrays["baseline_pred"].astype(int),
    }

    ml_hits = (ml_pred == y).astype(float)
    accuracy: dict[str, object] = {"ml": round(float(ml_hits.mean()), 4)}
    for name in ACCURACY_BASELINES:
        hits = (calls[name] == y).astype(float)
        boot = date_block_bootstrap(ml_hits - hits, np.arange(n), block=block, n_boot=n_boot, seed=seed)
        entry: dict[str, object] = {"accuracy": round(float(hits.mean()), 4)}
        if boot is None:
            entry["ci_low"] = None
            failures.append(f"accuracy against {name} is Unmeasured: the paired bootstrap could not run")
        else:
            entry.update(diff=round(boot["mean"], 4), ci_low=round(boot["ci_low"], 4), p=round(boot["p"], 6))
            if not boot["ci_low"] > 0.0:
                failures.append(
                    f"accuracy {accuracy['ml']:.4f} does not beat {name} {entry['accuracy']:.4f} beyond noise "
                    f"(95% lower bound of the paired difference {boot['ci_low']:+.4f} is not above 0)"
                )
        accuracy[name] = entry
    out["accuracy"] = accuracy
    out["strongest_accuracy_baseline"] = max(
        ACCURACY_BASELINES,
        key=lambda k: accuracy[k]["accuracy"],  # type: ignore[index]
    )

    auc_ci = block_bootstrap_auc_ci(y, proba, block_len=block, seed=seed)
    out["auc_ci_low"] = None if auc_ci is None else round(auc_ci[0], 4)
    if auc_ci is None:
        failures.append("OOS AUC lower bound is Unmeasured: the window cannot support one")
    elif not auc_ci[0] > 0.5:
        failures.append(f"OOS AUC 95% lower bound {auc_ci[0]:.4f} is not above 0.5 — no ranking skill shown")

    cost = float(cost_bps) / 10_000.0
    positions = {
        "ml": np.where(ml_pred == 1, 1.0, -1.0),
        "always_long": np.ones(n),
        "rule": np.where(calls["rule"] == 1, 1.0, -1.0),
    }
    economics: dict[str, dict[str, float]] = {}
    for name, pos in positions.items():
        net = pos * fwd - cost
        economics[name] = {"mean_return": round(float(net.mean()), 8), "sharpe": round(_sharpe(net), 4)}
    out["economics"] = economics
    ml_econ = economics["ml"]
    if not ml_econ["mean_return"] > 0.0:
        failures.append(
            f"the ML loses money after {cost_bps:g} bps per trade (mean net return {ml_econ['mean_return']:+.6f})"
        )
    if not ml_econ["sharpe"] > 0.0:
        failures.append(f"the ML's Sharpe after {cost_bps:g} bps per trade is {ml_econ['sharpe']:.3f}, not above 0")
    for name in ECONOMIC_BASELINES:
        other = economics[name]
        if not (ml_econ["mean_return"] > other["mean_return"] and ml_econ["sharpe"] > other["sharpe"]):
            failures.append(
                f"after {cost_bps:g} bps per trade the ML does not beat {name} on both measures "
                f"(sharpe {ml_econ['sharpe']:.3f} vs {other['sharpe']:.3f}; "
                f"mean_return {ml_econ['mean_return']:+.6f} vs {other['mean_return']:+.6f})"
            )

    out["failures"] = failures
    out["passed"] = not failures
    return out


def _cost_stress(report: dict[str, object], cost_bps: float, *, block: int) -> dict[str, object]:
    """The ML's economics at the stress cost, always computed, never gated.

    ``ml.trade_costs.STRESS_COST_BPS`` (6 bps) or the charged cost if higher.
    Before a model is considered for live trading it must also stay profitable
    here (docs/production/release-gates.md); that rule is recorded, not wired.
    """
    from ml.trade_costs import STRESS_COST_BPS

    stress_bps = max(float(STRESS_COST_BPS), float(cost_bps))
    edge = _edge_check(report, stress_bps, block=block)
    ml = (edge.get("economics") or {}).get("ml")  # type: ignore[union-attr]
    if not isinstance(ml, dict):
        reason = "; ".join(str(f) for f in edge.get("failures") or []) or "no economics computed"  # type: ignore[union-attr]
        return {
            "cost_bps": stress_bps,
            "profitable": None,
            "line": f"Gate M — cost stress at {stress_bps:.2f} bps: Unmeasured — {reason} (reported, not gated)",
        }
    profitable = ml["mean_return"] > 0.0
    return {
        "cost_bps": stress_bps,
        "mean_return": ml["mean_return"],
        "sharpe": ml["sharpe"],
        "profitable": profitable,
        "line": (
            f"Gate M — cost stress at {stress_bps:.2f} bps: ML net mean {ml['mean_return']:+.6f}, "
            f"Sharpe {ml['sharpe']:.3f} — {'profitable' if profitable else 'NOT profitable'} "
            "(reported, not gated; live consideration also needs a profit here)"
        ),
    }


def _real_edge_failures(edge: dict[str, object], luck: dict[str, object] | None) -> list[str]:
    """The edge requirement's failures, with the luck-check ALWAYS required.

    Under ADR 0058 the luck-check (PSR, trial-count DSR, purged split) applied
    only when economics carried the verdict. A real edge must survive it
    whichever clause carried, so it is required here unconditionally.
    """
    failures = [f"no real edge — {f}" for f in (edge.get("failures") or [])]  # type: ignore[union-attr]
    if edge.get("passed") is not True and not failures:
        failures.append("no real edge — the edge check did not pass")
    if not isinstance(luck, dict):
        failures.append("no real edge — the luck-check was not measured")
    elif luck.get("passed") is not True:
        reasons = luck.get("failures") or ["luck-check did not pass"]
        failures.append("no real edge — the luck-check refuses: " + "; ".join(str(r) for r in reasons))  # type: ignore[union-attr]
    return failures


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

    # The cost charged per trade is the one the paper broker MEASURED (fill
    # against mid), not the configured 2.5 bps (ADR 0075, accepted by 0077). AB_COST_BPS
    # may only raise it. This is also what ml.ab_baseline charges, so PSR, the
    # trial ledger and the edge check all read the same costed returns.
    cost_bps, cost_problem = _resolve_cost_bps(os.getenv("AB_COST_BPS", ""), _measured_cost_bps())
    if cost_bps is None:
        print(f"Gate M FAILED — {cost_problem}")
        return 1
    ab_cost_bps = repr(cost_bps)  # full precision: the A/B and the edge check charge the same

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
        edge_block = int(report.get("horizon", horizon))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        edge_block = int(horizon)
    edge = _edge_check(report, cost_bps, block=edge_block)
    report["edge_check"] = edge
    failures = failures + _real_edge_failures(edge, luck)
    stress = _cost_stress(report, cost_bps, block=edge_block)
    report["cost_stress"] = stress
    print(stress["line"])
    acc_view = edge.get("accuracy") if isinstance(edge.get("accuracy"), dict) else {}
    econ_view = edge.get("economics") if isinstance(edge.get("economics"), dict) else {}
    print(
        f"Gate M — edge check at {cost_bps:.2f} bps: "
        + ", ".join(
            f"{k} acc {acc_view[k]['accuracy']} (paired lower bound {acc_view[k].get('ci_low')})"  # type: ignore[index]
            for k in ACCURACY_BASELINES
            if isinstance(acc_view.get(k), dict)
        )
        + f" | ML acc {acc_view.get('ml')} | AUC lower bound {edge.get('auc_ci_low')} | "
        + "; ".join(f"{k} net mean {v['mean_return']:+.6f} sharpe {v['sharpe']:.3f}" for k, v in econ_view.items())
        + f" | {'passed' if edge.get('passed') else 'NOT passed'}"
    )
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
        f"cost={cost_bps:.2f}bps | "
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
        f"Gate M PASSED — carried by {carried}, with {cost_bps:.2f} bps charged per "
        "trade, and the edge check passed: the ML beats always-up, always-down and the "
        "trend rule beyond noise and makes money after costs. This is a REGRESSION GUARD "
        "for the training pipeline: it trains its own model and loads no served artifact, "
        "so it says nothing about the artifact that serves. Promotion is Gate D's "
        "decision, and no model currently passes it."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
