#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run every training job the owner's rules allow, in a scratch clone, with the rules enforced.

Used by ``notebooks/colab_train_all.ipynb`` (Google Colab) and runnable anywhere::

    python scripts/colab_train_all.py --out /content/drive/MyDrive/hopefx-training/<run> \\
        --author "<name>" [--expect-commit <40-hex sha>] [--jobs benchmark_default,...] [--dry-run]

Standard library only, so it works before any dependency is installed.

What it enforces, in code (each check refuses or marks the job VIOLATION, never warns only):

1. Sealed test window (OWNER_DIRECTIVES 63.6, 66, 73). Before any job runs, every
   price file a job reads is cut to rows dated before ``FROZEN_TEST_START``, read
   from ``ml/benchmark/data.py`` (2024-07-10). The rows are not on disk, so no job
   can read them, whatever its own code does. Each file is re-read to prove it.
2. Committed data only (directive 65: Dukascopy has no hosted use; 63.7: nothing
   else leaves our boundary). A file under ``data/`` that git does not track
   refuses the whole run, and so does any Dukascopy price export path.
3. No network (no broker, no order, no download). Every job starts with
   ``scripts/colab_sitecustomize`` first on PYTHONPATH and ``HOPEFX_NO_NETWORK=1``,
   which refuses every non-loopback connection; the proxy variables also point at
   a closed port, and the environment is rebuilt from an allowlist with paper
   mode forced, so no broker credential reaches a job.
4. Nothing registered or promoted (directive 63.5, ADR 0075). Every file under
   ``ml/saved_models`` and ``ml/rl_models``, the component-skill ledgers, the model
   manifest and the git working tree are fingerprinted before and after each job.
   A change marks the job VIOLATION, tracked files are restored with git and new
   files are moved to ``<out>/quarantine`` (nothing is deleted). Outputs go only
   to ``--out``. The clone's push URL is disabled.
5. Costs and Gate M (ADR 0075-0078). No job here reports trading P&L; the summary
   records the measured cost (``ml/saved_models/paper_evidence.json``) and the
   6 bps stress (``ml/trade_costs.py``) a promotion candidate would face, and an
   output that carries a Sharpe or P&L figure is flagged for review.

A failing job does not stop the run; the summary lists every job, including the
ones the rules leave out and why.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess  # nosec B404 - fixed argv lists, no shell
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
SITECUSTOMIZE_DIR = ROOT / "scripts" / "colab_sitecustomize"

#: Price files the selected jobs read, all committed. Each is cut at the sealed date.
SEALED_INPUTS: tuple[str, ...] = (
    "data/approved_sources/raw/BTCUSD_H1_raw.csv",
    "data/approved_sources/raw/ETHUSD_H1_raw.csv",
    "data/approved_sources/raw/BTCUSD_D1_raw.csv",
    "data/approved_sources/raw/ETHUSD_D1_raw.csv",
    "data/approved_sources/ohlcv/BTCUSD_D1.csv.gz",
    "data/approved_sources/ohlcv/ETHUSD_D1.csv.gz",
    "data/frozen/XAUUSD_40Y_frozen.csv",
    "data/XAUUSD_40Y.csv",
    "data/XAUUSD_5Y.csv",
    "data/XAUUSD_2Y.csv",
)

#: Dukascopy symbols (data/approved_sources/manifest.json). Their exports are gitignored
#: and have no hosted use (directive 65); finding one refuses the run.
DUKASCOPY_SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")

#: Paths fingerprinted before and after every job (nothing here may change).
PROTECTED: tuple[str, ...] = (
    "ml/saved_models",
    "ml/rl_models",
    "ml/model_manifest",
    "ml/component_skill_ledger.json",
)
PROTECTED_GLOBS: tuple[str, ...] = ("ml/component_skill_ledger.*.json",)

#: Environment a job may inherit; everything else is dropped.
ENV_ALLOW = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "TZ",
    "MPLBACKEND",
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "CUDA_VISIBLE_DEVICES",
    "VIRTUAL_ENV",
)
CLOSED_PROXY = "http://127.0.0.1:9"
ENV_FORCED = {
    "HOPEFX_NO_NETWORK": "1",
    "APP_ENV": "development",
    "TRADING_MODE": "paper",
    "BROKER_TYPE": "paper",
    "LIVE_TRADING_ENABLED": "false",
    "FEATURE_LIVE_TRADING": "false",
    "ENGINE_AUTOSTART": "false",
    "SIGNAL_ENGINE_AUTO_TRADE": "false",
    "HTTP_PROXY": CLOSED_PROXY,
    "HTTPS_PROXY": CLOSED_PROXY,
    "ALL_PROXY": CLOSED_PROXY,
    "http_proxy": CLOSED_PROXY,
    "https_proxy": CLOSED_PROXY,
    "all_proxy": CLOSED_PROXY,
    "NO_PROXY": "",
    "no_proxy": "",
    "PYTHONHASHSEED": "0",
    "PYTHONDONTWRITEBYTECODE": "1",
}

_PNL_KEY = re.compile(r"(sharpe|pnl|p&l|net_return|profit)", re.IGNORECASE)


@dataclass(frozen=True)
class Job:
    name: str
    argv: tuple[str, ...]  # {python} {out} {author} are filled in
    outputs: tuple[str, ...]  # relative to --out
    what: str
    timeout_s: int = 6 * 3600


@dataclass(frozen=True)
class Excluded:
    name: str
    entry_point: str
    reason: str


JOBS: tuple[Job, ...] = (
    Job(
        "benchmark_default",
        (
            "{python}",
            "scripts/ml_benchmark.py",
            "--author",
            "{author}",
            "--spec",
            "default",
            "--out",
            "{out}/benchmark_default.json",
            "--store",
            "{out}/ledger/runs.jsonl",
        ),
        ("benchmark_default.json",),
        "Out-of-sample benchmark: volatility (1 and 5 days), regime and adverse (5) and the pre-registered "
        "direction trials (1 and 5), HGB/ridge/logistic vs HAR/persistence/majority baselines, purged "
        "walk-forward, Holm-corrected (ml/benchmark/harness.py).",
    ),
    Job(
        "benchmark_prior",
        (
            "{python}",
            "scripts/ml_benchmark.py",
            "--author",
            "{author}",
            "--spec",
            "prior",
            "--out",
            "{out}/benchmark_prior.json",
            "--store",
            "{out}/ledger/runs.jsonl",
        ),
        ("benchmark_prior.json",),
        "The 2026-11-24 pre-registered 63-trial family (volatility 1, regime 5, adverse 5), reproduced.",
    ),
    Job(
        "component_skill_XAUUSD",
        (
            "{python}",
            "scripts/measure_component_skill.py",
            "--symbol",
            "XAUUSD",
            "--out",
            "{out}/component_skill_ledger.XAUUSD.json",
        ),
        ("component_skill_ledger.XAUUSD.json",),
        "Out-of-sample skill of every strategy component over the base rate (ml/component_skill.py).",
    ),
    Job(
        "component_skill_BTCUSD",
        (
            "{python}",
            "scripts/measure_component_skill.py",
            "--symbol",
            "BTCUSD",
            "--out",
            "{out}/component_skill_ledger.BTCUSD.json",
        ),
        ("component_skill_ledger.BTCUSD.json",),
        "The same measurement on BTCUSD (Coinbase daily bars, committed).",
    ),
    Job(
        "component_skill_ETHUSD",
        (
            "{python}",
            "scripts/measure_component_skill.py",
            "--symbol",
            "ETHUSD",
            "--out",
            "{out}/component_skill_ledger.ETHUSD.json",
        ),
        ("component_skill_ledger.ETHUSD.json",),
        "The same measurement on ETHUSD (Coinbase daily bars, committed).",
    ),
)

EXCLUDED: tuple[Excluded, ...] = (
    Excluded(
        "gold direction retrain (horizon 1)",
        "scripts/retrain_model.py",
        "Directive 90 stops gold direction-model work; it also reads H1 bars past 2024-07-10 and can "
        "download from Yahoo.",
    ),
    Excluded(
        "gold direction retrain (horizon 5)",
        "scripts/retrain_horizon5.py",
        "Directive 90 (gold direction work stopped); it writes into ml/saved_models and can call "
        "ModelRegistry.promote.",
    ),
    Excluded(
        "multi-symbol candidate bundle",
        "scripts/retrain_model_bundle.py",
        "Runs retrain_horizon5.py per symbol (directive 90); six of its eight symbols are Dukascopy "
        "data, which has no hosted use (directive 65).",
    ),
    Excluded(
        "multi-timeframe gold retrain",
        "scripts/retrain_mtf_accuracy.py",
        "Directive 90; reads the whole 58-year file, including the sealed window.",
    ),
    Excluded(
        "tick-feature gold retrain",
        "scripts/retrain_with_ticks.py",
        "Downloads Dukascopy ticks (directive 65: no hosted use) and promotes through ModelRegistry.",
    ),
    Excluded(
        "LSTM signal layer",
        "scripts/train_lstm_signal.py",
        "Directive 90 (gold direction); needs data/XAU_USD_H1.csv, which is not committed.",
    ),
    Excluded(
        "adaptive multi-symbol ensemble",
        "scripts/train_multisymbol_adaptive.py",
        "A direction classifier that is not pre-registered (directive 67); default cutoff 2026-10-30 "
        "is inside the sealed window; six of eight symbols are Dukascopy (directive 65).",
    ),
    Excluded(
        "shared-learning bundles",
        "scripts/generate_shared_learning_bundles.py",
        "No upper date cutoff (would read the sealed window) and its inputs are local candle files, "
        "not committed data.",
    ),
    Excluded(
        "learning-loop cycle (direction + RL trainers)",
        "scripts/learning_cycle.py",
        "Needs the signal engine's live decision-capture store, which exists only on the server.",
    ),
    Excluded(
        "edge diagnosis",
        "scripts/edge_diagnosis.py",
        "Trains nothing, and its cost table uses assumed 2/5/10 bps instead of the measured 4.1 bps and "
        "6 bps stress (ADR 0077/0078).",
    ),
    Excluded(
        "gold volatility and feature studies",
        "scripts/research/gold_*_2026_12_06/",
        "Pre-registered trials already run once; re-running adds trials to the count, and they use "
        "OANDA/Dukascopy data (research only, no hosted use).",
    ),
    Excluded(
        "assistant model tiers S/M/L/XL",
        "ai/gateway/tiers.py, ml/finetune/, ml/distill/",
        "Third-party Qwen3 language models pinned by reference, download_approved false and can_train "
        "false (directive 63.3, 63.7); the fine-tune and distillation paths refuse with "
        "TrainerUnavailable by design.",
    ),
)


# --------------------------------------------------------------------------- helpers


def frozen_test_start(repo: Path) -> dt.date:
    """Read the sealed date from its one definition, ml/benchmark/data.py."""
    text = (repo / "ml" / "benchmark" / "data.py").read_text(encoding="utf-8")
    m = re.search(r"^FROZEN_TEST_START\s*=\s*dt\.date\((\d{4}),\s*(\d{1,2}),\s*(\d{1,2})\)", text, re.M)
    if not m:
        raise RuntimeError("FROZEN_TEST_START not found in ml/benchmark/data.py; refusing to run")
    return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _row_date(value: str, column: str) -> dt.date:
    value = value.strip()
    if column == "timestamp":
        number = float(value)
        if abs(number) > 1e11:  # milliseconds
            number /= 1000.0
        return dt.datetime.fromtimestamp(number, tz=dt.timezone.utc).date()
    return dt.date.fromisoformat(value[:10])


_DATE_COLUMNS = ("timestamp", "timestamp_utc", "Date", "date")


@dataclass
class CutReport:
    path: str
    rows_before: int
    rows_kept: int
    last_kept: str | None


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    if path.name.endswith(".gz"):
        raw = gzip.decompress(raw)
    return raw.decode("utf-8")


def _write_text(path: Path, text: str) -> None:
    data = text.encode("utf-8")
    if path.name.endswith(".gz"):
        data = gzip.compress(data, mtime=0)
    path.write_bytes(data)


def _date_column(header: list[str]) -> str:
    for name in _DATE_COLUMNS:
        if name in header:
            return name
    raise RuntimeError(f"no date column in {header}")


def cut_at(path: Path, cutoff: dt.date) -> CutReport:
    """Keep only rows dated strictly before *cutoff*; re-read to prove it."""
    text = _read_text(path)
    rows = list(csv.reader(io.StringIO(text)))
    header, body = rows[0], [r for r in rows[1:] if r]
    col = _date_column(header)
    idx = header.index(col)
    kept = [r for r in body if _row_date(r[idx], col) < cutoff]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(kept)
    _write_text(path, out.getvalue())
    last = verify_cut(path, cutoff)
    return CutReport(str(path), len(body), len(kept), last.isoformat() if last else None)


def verify_cut(path: Path, cutoff: dt.date) -> dt.date | None:
    rows = list(csv.reader(io.StringIO(_read_text(path))))
    header, body = rows[0], [r for r in rows[1:] if r]
    col = _date_column(header)
    idx = header.index(col)
    dates = [_row_date(r[idx], col) for r in body]
    late = [d for d in dates if d >= cutoff]
    if late:
        raise RuntimeError(f"{path} still holds {len(late)} rows on or after {cutoff}")
    return max(dates) if dates else None


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout  # nosec B603 B607


def restricted_data(repo: Path) -> list[str]:
    """Data files that may not be used here: untracked files and Dukascopy exports."""
    problems: list[str] = []
    for line in _git(repo, "ls-files", "--others", "--exclude-standard", "--ignored", "data").splitlines():
        if line.strip():
            problems.append(f"{line}: not committed (only committed data may be used here)")
    for line in _git(repo, "ls-files", "--others", "--exclude-standard", "data").splitlines():
        if line.strip():
            problems.append(f"{line}: not committed (only committed data may be used here)")
    for sub in ("data/approved_sources/raw", "data/approved_sources/ohlcv"):
        folder = repo / sub
        if not folder.is_dir():
            continue
        for item in sorted(folder.iterdir()):
            if item.name.endswith(".provenance.json"):
                continue
            if any(item.name.upper().startswith(sym + "_") for sym in DUKASCOPY_SYMBOLS):
                problems.append(f"{sub}/{item.name}: Dukascopy export (directive 65: no hosted use)")
    return sorted(set(problems))


def fingerprint(repo: Path) -> dict[str, str]:
    """sha256 of every protected file (tracked or not) plus the git working-tree status."""
    prints: dict[str, str] = {}
    paths: list[Path] = []
    for rel in PROTECTED:
        p = repo / rel
        if p.is_dir():
            paths.extend(q for q in p.rglob("*") if q.is_file() and "__pycache__" not in q.parts)
        elif p.is_file():
            paths.append(p)
    for pattern in PROTECTED_GLOBS:
        paths.extend(repo.glob(pattern))
    for p in sorted(set(paths)):
        prints[str(p.relative_to(repo))] = hashlib.sha256(p.read_bytes()).hexdigest()
    status = _git(repo, "status", "--porcelain", "--untracked-files=all")
    prints["<git status>"] = hashlib.sha256(status.encode()).hexdigest()
    prints["<git status text>"] = status
    return prints


def changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    keys = (set(before) | set(after)) - {"<git status>", "<git status text>"}
    diff = sorted(k for k in keys if before.get(k) != after.get(k))
    if before.get("<git status>") != after.get("<git status>"):
        old = set(before.get("<git status text>", "").splitlines())
        diff.extend(f"git: {line}" for line in after.get("<git status text>", "").splitlines() if line not in old)
    return diff


def restore(repo: Path, before: dict[str, str], after: dict[str, str], quarantine: Path) -> None:
    """Undo a job's writes to protected paths: git restores tracked files, new files are moved aside."""
    tracked = set(_git(repo, "ls-files").splitlines())
    for entry in changed(before, after):
        rel = entry[len("git: ") :][3:] if entry.startswith("git: ") else entry
        p = repo / rel
        if rel in tracked:
            _git(repo, "checkout", "--", rel)
        elif p.exists():
            target = quarantine / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(target))


def job_env(repo: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    base = dict(os.environ if base is None else base)
    env = {k: base[k] for k in ENV_ALLOW if k in base}
    env.update(ENV_FORCED)
    env["PYTHONPATH"] = os.pathsep.join([str(SITECUSTOMIZE_DIR), str(repo)])
    return env


def pnl_keys(obj: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if _PNL_KEY.search(str(k)):
                found.append(path)
            found.extend(pnl_keys(v, path))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:50]):
            found.extend(pnl_keys(v, f"{prefix}[{i}]"))
    return found


def frozen_read_claimed(obj: Any) -> bool:
    if isinstance(obj, dict):
        if obj.get("frozen_test_read") is True:
            return True
        return any(frozen_read_claimed(v) for v in obj.values())
    if isinstance(obj, list):
        return any(frozen_read_claimed(v) for v in obj)
    return False


def cost_rules(repo: Path) -> dict[str, Any]:
    """The cost a promotion candidate is charged (ml/trade_costs.py), read without importing numpy."""
    measured = None
    try:
        data = json.loads((repo / "ml/saved_models/paper_evidence.json").read_text(encoding="utf-8"))
        measured = float(data["summary"]["measured_cost_bps_per_trade"])
    except (OSError, ValueError, KeyError, TypeError):
        measured = None
    stress = None
    m = re.search(r"^STRESS_COST_BPS\s*=\s*([0-9.]+)", (repo / "ml/trade_costs.py").read_text(encoding="utf-8"), re.M)
    if m:
        stress = float(m.group(1))
    return {
        "measured_cost_bps": measured,
        "stress_cost_bps": stress,
        "source": "ml/saved_models/paper_evidence.json, ml/trade_costs.py (ADR 0075-0078)",
        "applies_to": "Gate M and Gate D (ml/verify_model.py) for any promotion candidate; "
        "no job in this run is a promotion candidate or reports trading P&L",
    }


# --------------------------------------------------------------------------- run


@dataclass
class JobResult:
    name: str
    status: str  # PASS, FAIL, TIMEOUT, VIOLATION, SKIPPED
    seconds: float = 0.0
    returncode: int | None = None
    log: str = ""
    outputs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


Runner = Callable[..., subprocess.CompletedProcess]


def run_job(job: Job, repo: Path, out: Path, author: str, python: str, runner: Runner = subprocess.run) -> JobResult:
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (out / "ledger").mkdir(parents=True, exist_ok=True)
    argv = [a.replace("{python}", python).replace("{out}", str(out)).replace("{author}", author) for a in job.argv]
    log_path = logs / f"{job.name}.log"
    before = fingerprint(repo)
    start = time.monotonic()
    result = JobResult(job.name, "FAIL", log=str(log_path))
    with log_path.open("w", encoding="utf-8") as log:
        log.write("$ " + " ".join(argv) + "\n")
        log.flush()
        try:
            proc = runner(
                argv,
                cwd=repo,
                env=job_env(repo),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=job.timeout_s,
                check=False,
            )
            result.returncode = proc.returncode
            result.status = "PASS" if proc.returncode == 0 else "FAIL"
        except subprocess.TimeoutExpired:
            result.status = "TIMEOUT"
            result.notes.append(f"stopped after {job.timeout_s}s")
    result.seconds = round(time.monotonic() - start, 1)
    after = fingerprint(repo)
    touched = changed(before, after)
    if touched:
        result.status = "VIOLATION"
        result.notes.append(
            "changed protected files (restored; new files moved to quarantine): " + ", ".join(touched[:20])
        )
        restore(repo, before, after, out / "quarantine" / job.name)
    for rel in job.outputs:
        p = out / rel
        if not p.is_file():
            if result.status == "PASS":
                result.status = "FAIL"
                result.notes.append(f"expected output missing: {rel}")
            continue
        result.outputs.append(rel)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if frozen_read_claimed(data):
            result.status = "VIOLATION"
            result.notes.append(f"{rel} says the frozen test split was read")
        keys = pnl_keys(data)
        if keys:
            result.notes.append(f"{rel} carries P&L-like fields, review against the cost rule: {keys[:5]}")
    return result


def prepare(repo: Path, out: Path, expect_commit: str | None) -> dict[str, Any]:
    """Every refusal happens here, before any job starts."""
    head = _git(repo, "rev-parse", "HEAD").strip()
    if expect_commit and head != expect_commit:
        raise RuntimeError(f"repository is at {head}, expected {expect_commit}; refusing to run")
    problems = restricted_data(repo)
    if problems:
        raise RuntimeError("refusing to run, data that may not be used here:\n  " + "\n  ".join(problems))
    _git(repo, "remote", "set-url", "--push", "origin", "DISABLED-no-push-from-training-runs")
    cutoff = frozen_test_start(repo)
    cuts = []
    for rel in SEALED_INPUTS:
        p = repo / rel
        if not p.is_file():
            cuts.append({"path": rel, "missing": True})
            continue
        r = cut_at(p, cutoff)
        cuts.append({"path": rel, "rows_before": r.rows_before, "rows_kept": r.rows_kept, "last_kept": r.last_kept})
    out.mkdir(parents=True, exist_ok=True)
    return {"commit": head, "frozen_test_start": cutoff.isoformat(), "sealed_cuts": cuts}


def write_summary(out: Path, meta: dict[str, Any], results: Sequence[JobResult]) -> dict[str, Any]:
    summary = {
        **meta,
        "jobs": [r.__dict__ for r in results],
        "not_run_by_rule": [e.__dict__ for e in EXCLUDED],
        "registered_or_promoted": "nothing (every protected path fingerprinted around every job)",
        "network": "refused for every job (scripts/colab_sitecustomize, HOPEFX_NO_NETWORK=1)",
        "forced_environment": {k: v for k, v in ENV_FORCED.items() if "proxy" not in k.lower()},
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    lines = [
        "# HOPEFX training run",
        "",
        f"Commit `{meta.get('commit')}`; sealed from "
        f"{meta.get('frozen_test_start')} (no row on or after it was on disk).",
        "",
        "| Job | Status | Seconds | Notes |",
        "|---|---|---:|---|",
    ]
    for r in results:
        lines.append(f"| {r.name} | {r.status} | {r.seconds} | {'; '.join(r.notes)} |")
    lines += ["", "## Not run, by rule", ""]
    lines += [f"- **{e.name}** (`{e.entry_point}`): {e.reason}" for e in EXCLUDED]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True, help="output folder (outside the repository)")
    ap.add_argument("--author", required=True, help="who ran it (recorded in the experiment ledger)")
    ap.add_argument("--repo", type=Path, default=ROOT)
    ap.add_argument("--expect-commit", default=None, help="refuse unless HEAD is this 40-hex commit")
    ap.add_argument("--jobs", default="all", help="comma list of job names, or all")
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--dry-run", action="store_true", help="enforce and prepare, run no job")
    args = ap.parse_args(argv)
    repo, out = args.repo.resolve(), args.out.resolve()
    if out == repo or repo in out.parents:
        print("--out must be outside the repository", file=sys.stderr)
        return 2
    wanted = [j for j in JOBS if args.jobs == "all" or j.name in args.jobs.split(",")]
    try:
        meta = prepare(repo, out, args.expect_commit)
    except RuntimeError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    meta["cost_rules"] = cost_rules(repo)
    meta["author"] = args.author
    meta["started_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    results: list[JobResult] = []
    for job in wanted:
        if args.dry_run:
            results.append(JobResult(job.name, "SKIPPED", notes=["dry run"]))
            continue
        print(f"[{job.name}] {job.what}", flush=True)
        res = run_job(job, repo, out, args.author, args.python)
        print(f"[{job.name}] {res.status} in {res.seconds}s {'; '.join(res.notes)}", flush=True)
        results.append(res)
    write_summary(out, meta, results)
    print(f"summary: {out / 'summary.md'}")
    return 0 if all(r.status in ("PASS", "SKIPPED") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
