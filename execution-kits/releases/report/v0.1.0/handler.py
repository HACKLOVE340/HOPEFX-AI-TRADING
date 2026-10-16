# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The reviewed ``report`` handler — a bounded, reproducible measurement over one approved snapshot.

This file is a HANDLER RELEASE, not application code. It is loaded by the bounded
runner (``execution-kits/runner/``) and never imported by the control plane. It
opens exactly one file: the dataset the manifest pinned. It imports the standard
library and nothing else, so the release has no dependency lock to drift and no
import that could reach the network.

## What it refuses to do

The contract for this kit says "bounded, reproducible report about the platform or
a named dataset, from approved local inputs only". Two consequences decide the
whole shape of this file:

* **Every number is measured here or reported as unavailable.** There is no
  section that restates a claim from somewhere else as if it had been checked. A
  field this handler cannot compute from its inputs is emitted under
  ``unavailable`` with the reason it is unavailable — the same rule the platform
  applies to a model whose AUC bound was never recorded.
* **A row it cannot parse is counted, not skipped.** A silently dropped bar
  changes every statistic downstream, so the count of rejected rows is a
  first-class output rather than a log line.

## Sections, and why ``profile`` selects them

The contract declares a ``section`` input (platform/data/model/risk) with default
``platform``, but ``subject``-style selector fields are not on the runner wire —
``ai/job_runner_client.py`` carries exactly ``profile``, ``strategy_ref``, ``years``
and ``runs``. Rather than invent a parameter the wire cannot carry, this handler
honours the declared default and lets ``profile`` widen the scope, which is what
the contract says ``profile`` is for: "how much work the handler may do; an enum,
not a number, so a caller cannot ask for an unbounded run".

    smoke     → platform
    standard  → platform, data
    extended  → platform, data, model, risk

``sections_unavailable`` in the artifact names each section that was asked for and
could not be measured, with the reason. ``model`` and ``risk`` are always in that
list today: no model identity and no risk limit is pinned in a job manifest, so a
handler with no access to either cannot report on them, and saying so is the only
honest answer available to it.
"""

from __future__ import annotations

import csv
import json
import math
import os
from collections import Counter
from datetime import date, datetime
from itertools import pairwise

#: The runner checks these before it will load the module. A handler that does not
#: declare the api it was written against cannot be told apart from one written
#: for a different runner.
HANDLER_API = 1
KIT = "report"
KIT_VERSION = "v0.1.0"

#: Which sections each profile covers. See the module docstring.
PROFILE_SECTIONS = {
    "smoke": ("platform",),
    "standard": ("platform", "data"),
    "extended": ("platform", "data", "model", "risk"),
}

#: The rule the trainer applies at ``ml/train_advanced.py`` when it warns that a
#: history contains a "manufactured gap-fill". Restated here as a constant because
#: a threshold copied from a log line and a threshold read from a variable drift
#: apart; the value and the comparison are the same, so the two agree.
FLAT_NEAR_MONTH_MEAN_TOLERANCE = 0.002  # 0.2%

#: Trading days per year used to annualise. 252 is the convention the rest of the
#: platform uses; it is recorded in the artifact so a reader can re-derive.
TRADING_DAYS_PER_YEAR = 252

#: Below two points a sample standard deviation is undefined, not zero. Naming it
#: keeps the two call sites from disagreeing about what "not enough data" means.
MIN_POINTS_FOR_STDEV = 2


def describe() -> dict:
    """The static capability statement. No inputs, no side effects, no measurement."""
    return {
        "kit": KIT,
        "kit_version": KIT_VERSION,
        "handler_api": HANDLER_API,
        "effect_class": "read_only",
        "consumed_parameters": ("profile", "dataset_ref"),
        "sections_by_profile": {k: list(v) for k, v in PROFILE_SECTIONS.items()},
        "opens": "the pinned dataset only, read-only",
        "network": "never",
        "summary": "Measure one approved snapshot and report what was measured, and what could not be.",
    }


# ── small numeric helpers ──────────────────────────────────────────────────────


def _r(value: float, dp: int = 6) -> float | None:
    """Round for the artifact, and refuse to emit a non-finite number.

    ``inf`` and ``nan`` are not JSON, and a metrics block that silently serialises
    them as ``null`` reads as "measured, value missing" rather than "not a number".
    Both are worse than an explicit ``None`` returned from here.
    """
    if value is None:
        return None
    f = float(value)
    if not math.isfinite(f):
        return None
    return round(f, dp)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _stdev(values: list[float]) -> float | None:
    """Sample standard deviation. ``None`` below two points, not zero."""
    n = len(values)
    if n < MIN_POINTS_FOR_STDEV:
        return None
    m = sum(values) / n
    return math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))


def _percentile(sorted_values: list[float], q: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = q * (len(sorted_values) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _quantile(sorted_values: list[float], q: float) -> float | None:
    """A quantile that reports ``None`` for an empty window rather than 0.0."""
    return _percentile(sorted_values, q)


def _max_drawdown(equity: list[float]) -> dict:
    """Peak-to-trough drawdown of a series, with the dates it happened between.

    Returned as a fraction (0.25 = a 25% fall from the running peak). The peak and
    trough *indices* are returned so the caller can resolve them to dates; a
    drawdown number without its window is not checkable.
    """
    if not equity:
        return {"fraction": None, "peak_index": None, "trough_index": None}
    peak = equity[0]
    peak_i = 0
    best_peak_i = 0
    best_trough_i = 0
    worst = 0.0
    for i, value in enumerate(equity):
        if value > peak:
            peak = value
            peak_i = i
        if peak > 0:
            dd = (peak - value) / peak
            if dd > worst:
                worst = dd
                best_peak_i = peak_i
                best_trough_i = i
    return {"fraction": worst, "peak_index": best_peak_i, "trough_index": best_trough_i}


# ── the dataset read ──────────────────────────────────────────────────────────


def _parse_date(raw: str) -> date | None:
    text = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[: len(fmt) + 4] if "%H" in fmt else text, fmt).date()
        except ValueError:
            continue
    return None


def _read_snapshot(path: str) -> dict:
    """Read the pinned CSV once, counting everything that did not fit.

    Column names are matched case-insensitively because the approved snapshots in
    this repository are not consistent with each other (``Date`` in
    ``XAUUSD_40Y.csv``, ``date`` in ``XAUUSD_2Y.csv``); a case-sensitive match would
    make the same handler succeed or refuse depending on which snapshot the control
    plane happened to resolve.
    """
    bars: list[dict] = []
    rejected: list[dict] = []
    header: list[str] = []

    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = [h.strip() for h in (reader.fieldnames or [])]
        lower = {h.lower(): h for h in header}

        def col(row: dict, *names: str) -> str | None:
            for name in names:
                key = lower.get(name)
                if key is not None:
                    value = row.get(key)
                    if value is not None and value != "":
                        return value
            return None

        for line_no, row in enumerate(reader, start=2):
            if not row or all(v in (None, "") for v in row.values()):
                continue
            day = _parse_date(col(row, "date", "timestamp", "time") or "")
            if day is None:
                rejected.append(
                    {"line": line_no, "reason": "unparseable date", "value": col(row, "date", "timestamp", "time")}
                )
                continue
            values: dict[str, float] = {}
            bad: str | None = None
            for name in ("open", "high", "low", "close"):
                raw = col(row, name)
                if raw is None:
                    bad = f"missing {name}"
                    break
                try:
                    values[name] = float(raw)
                except (TypeError, ValueError):
                    bad = f"unparseable {name}"
                    break
            if bad:
                rejected.append({"line": line_no, "reason": bad, "date": day.isoformat()})
                continue
            bars.append(
                {
                    "date": day,
                    "open": values["open"],
                    "high": values["high"],
                    "low": values["low"],
                    "close": values["close"],
                }
            )

    return {"header": header, "bars": bars, "rejected": rejected}


def _calendar_gap_days(dates: list[date]) -> dict:
    """Weekday gaps between consecutive rows: the shape of what is missing.

    Holidays are not modelled — there is no calendar in this release and inventing
    one would turn "we do not know" into a number. What is reported is the
    distribution of weekday-to-weekday steps, so a block of missing weeks is
    visible as a tail rather than as a single absent count.
    """
    gaps: list[int] = []
    for prev, cur in pairwise(dates):
        step = (cur - prev).days
        if step <= 0:
            gaps.append(step)
            continue
        weekdays = sum(1 for i in range(1, step) if (prev.toordinal() + i) % 7 not in (5, 6))
        gaps.append(weekdays)
    return {"count": len(gaps), "max_weekday_gap": max(gaps) if gaps else None}


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


# ── sections ──────────────────────────────────────────────────────────────────


def _platform_section(ctx) -> dict:
    """The pinned facts of this job. Reproducible: they are inputs, not measurements.

    This is the one section that can state values it did not compute, and it is
    honest about that: every field is copied from the manifest the runner verified,
    and the manifest's own digest is recorded next to them so a reader can check
    that the report describes the job it claims to.
    """
    manifest = dict(ctx.manifest or {})
    execution = dict(manifest.get("execution") or {})
    return {
        "job_id": manifest.get("job_id"),
        "job_type": manifest.get("job_type"),
        "requested_by": manifest.get("requested_by"),
        "approval_ref": manifest.get("approval_ref"),
        "created_at": manifest.get("created_at"),
        "environment": manifest.get("environment"),
        "network": manifest.get("network"),
        "execution_kit": execution.get("kit"),
        "execution_kit_version": execution.get("kit_version"),
        "execution_kit_sha256": execution.get("kit_sha256"),
        "handler_digest": execution.get("handler_digest"),
        "security_review": execution.get("security_review"),
        "dataset_ref": execution.get("dataset_ref"),
        "dataset_file": execution.get("dataset_file"),
        "dataset_sha256_pinned": execution.get("dataset_sha256"),
        "dataset_sha256_measured": ctx.dataset.sha256,
        "dataset_digest_agrees": execution.get("dataset_sha256") == ctx.dataset.sha256,
        "parameters": dict(manifest.get("parameters") or {}),
        "resources": dict(manifest.get("resources") or {}),
        "note": (
            "Copied from the verified manifest, not measured by this handler. "
            "dataset_sha256_measured is the one field here this handler computed."
        ),
    }


def _data_section(ctx, parsed: dict, profile: str) -> dict:
    """Measure the snapshot. This is where the handler earns its name."""
    bars = parsed["bars"]
    rejected = parsed["rejected"]
    if not bars:
        return {
            "available": False,
            "reason": "the snapshot contained no parseable OHLC bar; nothing could be measured",
            "rows_rejected": len(rejected),
        }

    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]

    duplicates = [d.isoformat() for d, n in Counter(dates).items() if n > 1]

    # OHLC coherence. `high := max(high, open, close)` and its mirror are the exact
    # rule `scripts/clamp_ohlc.py` applies to produce data/XAUUSD_40Y_clamped.csv,
    # so a non-zero count here is the same defect that file was generated to fix,
    # measured rather than asserted.
    high_below_low = 0
    high_below_body = 0
    low_above_body = 0
    nonpositive = 0
    flat_bars = 0
    for b in bars:
        if b["high"] < b["low"]:
            high_below_low += 1
        if b["high"] < max(b["open"], b["close"]):
            high_below_body += 1
        if b["low"] > min(b["open"], b["close"]):
            low_above_body += 1
        if min(b["open"], b["high"], b["low"], b["close"]) <= 0:
            nonpositive += 1
        if b["open"] == b["high"] == b["low"] == b["close"]:
            flat_bars += 1

    # The manufactured gap-fill pattern: flat bars sitting within 0.2% of their
    # calendar month's mean close. A genuine thin session does not do this
    # repeatedly; a generated filler does.
    monthly: dict[str, list[float]] = {}
    for b in bars:
        monthly.setdefault(_month_key(b["date"]), []).append(b["close"])
    month_mean = {k: sum(v) / len(v) for k, v in monthly.items()}
    flat_near_month_mean = sum(
        1
        for b in bars
        if b["open"] == b["high"] == b["low"] == b["close"]
        and month_mean.get(_month_key(b["date"])) not in (None, 0)
        and abs(b["close"] - month_mean[_month_key(b["date"])]) / abs(month_mean[_month_key(b["date"])])
        <= FLAT_NEAR_MONTH_MEAN_TOLERANCE
    )

    returns: list[float] = []
    for prev, cur in pairwise(closes):
        if prev > 0:
            returns.append(cur / prev - 1.0)

    sorted_returns = sorted(returns)
    daily_vol = _stdev(returns)
    dd = _max_drawdown(closes)
    peak_i, trough_i = dd["peak_index"], dd["trough_index"]

    per_year = Counter(str(d.year) for d in dates)

    section: dict = {
        "available": True,
        "rows_used": len(bars),
        "rows_rejected": len(rejected),
        "rejected_examples": rejected[:5],
        "columns": parsed["header"],
        "first_bar": dates[0].isoformat(),
        "last_bar": dates[-1].isoformat(),
        "span_days": (dates[-1] - dates[0]).days,
        "distinct_dates": len(set(dates)),
        "duplicate_dates": duplicates[:10],
        "duplicate_date_count": len(duplicates),
        "bars_per_year": dict(sorted(per_year.items())),
        "calendar": _calendar_gap_days(dates),
        "coherence": {
            "high_below_low": high_below_low,
            "high_below_body": high_below_body,
            "low_above_body": low_above_body,
            "nonpositive_price": nonpositive,
            "coherent": high_below_low == 0 and high_below_body == 0 and low_above_body == 0 and nonpositive == 0,
            "rule": "high >= max(open, close) and low <= min(open, close) — the same rule scripts/clamp_ohlc.py enforces",
        },
        "flat_bars": {
            "count": flat_bars,
            "share": _r(flat_bars / len(bars)),
            "near_month_mean_count": flat_near_month_mean,
            "near_month_mean_share_of_flat": _r(flat_near_month_mean / flat_bars) if flat_bars else None,
            "tolerance": FLAT_NEAR_MONTH_MEAN_TOLERANCE,
            "note": (
                "A flat bar is not by itself a defect. The near_month_mean count applies the "
                "test ml/train_advanced.py uses to warn about manufactured gap-fill: flat bars "
                "within 0.2% of their calendar month's mean close."
            ),
        },
        "close": {
            "first": _r(closes[0]),
            "last": _r(closes[-1]),
            "min": _r(min(closes)),
            "max": _r(max(closes)),
        },
        "returns": {
            "count": len(returns),
            "mean": _r(_mean(returns) or 0.0) if returns else None,
            "stdev": _r(daily_vol) if daily_vol is not None else None,
            "annualised_vol": _r(daily_vol * math.sqrt(TRADING_DAYS_PER_YEAR)) if daily_vol is not None else None,
            "best": _r(max(returns)) if returns else None,
            "worst": _r(min(returns)) if returns else None,
            "p05": _r(_quantile(sorted_returns, 0.05)) if returns else None,
            "p95": _r(_quantile(sorted_returns, 0.95)) if returns else None,
            "positive_share": _r(sum(1 for r in returns if r > 0) / len(returns)) if returns else None,
            "trading_days_per_year": TRADING_DAYS_PER_YEAR,
        },
        "max_drawdown_of_close": {
            "fraction": _r(dd["fraction"]),
            "peak_date": dates[peak_i].isoformat() if peak_i is not None else None,
            "trough_date": dates[trough_i].isoformat() if trough_i is not None else None,
            "note": "peak-to-trough on the close series; costs and execution are not modelled here",
        },
    }

    if profile == "extended":
        # Only in `extended`, because this is the only part whose cost grows with
        # the window and `smoke`/`standard` must stay cheap on a 15k-row file.
        longest_up = longest_down = 0
        up = down = 0
        for r in returns:
            if r > 0:
                up += 1
                down = 0
            elif r < 0:
                down += 1
                up = 0
            else:
                up = down = 0
            longest_up = max(longest_up, up)
            longest_down = max(longest_down, down)
        section["streaks"] = {"longest_up_days": longest_up, "longest_down_days": longest_down}
        section["per_year_close"] = {
            year: {
                "bars": count,
                "flat_bars": sum(
                    1 for b in bars if str(b["date"].year) == year and b["open"] == b["high"] == b["low"] == b["close"]
                ),
            }
            for year, count in sorted(per_year.items())
        }

    return section


def run(ctx) -> dict:
    """Measure, then report. Returns the runner's result envelope."""
    profile = str((ctx.parameters or {}).get("profile") or "smoke")
    if profile not in PROFILE_SECTIONS:
        return {
            "status": "refused",
            "summary": f"profile {profile!r} is not one of {sorted(PROFILE_SECTIONS)}",
            "refusals": [{"reason": "parameter_not_permitted", "detail": f"unsupported profile {profile!r}"}],
        }

    wanted = PROFILE_SECTIONS[profile]
    ctx.emit("read", f"reading approved snapshot {ctx.dataset.ref} ({ctx.dataset.rows or 'unknown'} rows declared)")
    parsed = _read_snapshot(ctx.dataset.path)
    ctx.emit("read", f"parsed {len(parsed['bars'])} bars, rejected {len(parsed['rejected'])}")

    sections: dict = {}
    unavailable: list[dict] = []

    ctx.emit("measure", "measuring platform section (pinned job identity)")
    sections["platform"] = _platform_section(ctx)

    if "data" in wanted:
        ctx.emit("measure", f"measuring data section over {len(parsed['bars'])} bars")
        sections["data"] = _data_section(ctx, parsed, profile)

    for name in wanted:
        if name in sections:
            continue
        if name == "model":
            unavailable.append(
                {
                    "section": "model",
                    "reason": (
                        "No model identity is pinned in a job manifest, and this handler's only input is the "
                        "approved snapshot, so there is nothing for it to measure a model against. The platform's "
                        "model evidence lives in ml/saved_models/registry.json, which is control-plane state."
                    ),
                }
            )
        elif name == "risk":
            unavailable.append(
                {
                    "section": "risk",
                    "reason": (
                        "No risk limit, account or open position is pinned in a job manifest; a read-only handler "
                        "over one dataset cannot state account risk without inventing it."
                    ),
                }
            )
        else:
            unavailable.append({"section": name, "reason": "no implementation for this section in v0.1.0"})

    ctx.emit("compose", "composing the report artifact")

    headline = None
    data = sections.get("data") or {}
    if data.get("available"):
        headline = (
            f"{data['rows_used']} bars, {data['first_bar']} to {data['last_bar']}, "
            f"{data['coherence']['high_below_low'] + data['coherence']['high_below_body'] + data['coherence']['low_above_body']} "
            f"OHLC coherence violation(s), {data['flat_bars']['count']} flat bar(s)"
            + (f", {data['rows_rejected']} row(s) rejected" if data["rows_rejected"] else "")
        )
    else:
        headline = f"platform section only; data section {'unavailable' if 'data' in wanted else 'not requested'}"

    document = {
        "artifact_kind": "document",
        "schema": "artifact.schema.json",
        "title": f"Approved-snapshot report ({profile})",
        "generated_by": {"kit": KIT, "kit_version": KIT_VERSION, "handler_api": HANDLER_API},
        "headline": headline,
        "profile": profile,
        "sections_requested": list(wanted),
        "sections_covered": sorted(sections),
        "sections_unavailable": unavailable,
        "sections": sections,
        "measurement_disclaimer": (
            "Every value outside the platform section was computed by this handler from the pinned snapshot. "
            "Values it could not compute appear under sections_unavailable rather than as zero or null."
        ),
    }

    metrics = {
        "rows_used": data.get("rows_used"),
        "rows_rejected": data.get("rows_rejected"),
        "ohlc_violations": (
            data["coherence"]["high_below_low"]
            + data["coherence"]["high_below_body"]
            + data["coherence"]["low_above_body"]
            if data.get("available")
            else None
        ),
        "flat_bars": data.get("flat_bars", {}).get("count") if data.get("available") else None,
        "annualised_vol": data.get("returns", {}).get("annualised_vol") if data.get("available") else None,
        "max_drawdown": data.get("max_drawdown_of_close", {}).get("fraction") if data.get("available") else None,
        "sections_covered": len(sections),
    }

    return {
        "status": "succeeded",
        "summary": headline,
        "metrics": {k: v for k, v in metrics.items() if v is not None or k in ("sections_covered",)},
        "warnings": (
            [
                f"{data['coherence']['high_below_low'] + data['coherence']['high_below_body'] + data['coherence']['low_above_body']} "
                "OHLC coherence violation(s) in this snapshot: it is not safe to train on or backtest against without repair"
            ]
            if data.get("available")
            and (
                data["coherence"]["high_below_low"]
                + data["coherence"]["high_below_body"]
                + data["coherence"]["low_above_body"]
            )
            > 0
            else []
        ),
        "unavailable": unavailable,
        "artifacts": [
            {
                "name": "report.json",
                "kind": "document",
                "content": json.dumps(document, indent=2, sort_keys=True, default=str),
                "media_type": "application/json",
            }
        ],
    }


#: Left here so the runner can assert the module did not grow an entry point that
#: bypasses ``run``. A handler is a function over inputs, not a script.
__all__ = ["HANDLER_API", "KIT", "KIT_VERSION", "describe", "run", "FLAT_NEAR_MONTH_MEAN_TOLERANCE"]


if __name__ == "__main__":  # pragma: no cover - defensive
    raise SystemExit(
        "This is a handler release, not a program: the bounded runner loads it and calls run(ctx). "
        f"Standalone invocation is refused so no code path can run a handler outside the runner's bounds. "
        f"({os.path.basename(__file__)})"
    )
