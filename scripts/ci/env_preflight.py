#!/usr/bin/env python3
"""Distinguish "this machine is missing packages" from "this repository is broken".

WHY THIS EXISTS
===============
Three times in one session, `python3 scripts/correction_register.py --check`
reported findings as UNVERIFIED that the committed document called FIXED. Every
time the cause was the same and none of it was in the repository: the sandbox had
been re-cloned without `fastapi`, `pandas`, `xgboost` or `pyjwt`, so probes that
import the ML runtime or the API could not run, and reported

    cannot import the audit: ModuleNotFoundError: No module named 'pandas'

A register summary of `OPEN 6 · UNVERIFIED 9` against a committed
`OPEN 4 · UNVERIFIED 2` reads as nine new defects. It is one missing wheel. The
next agent would start by investigating bugs that do not exist.

So: run this first. It answers one question — is this machine able to measure
this repository at all — and it answers it by importing the same modules the
probes import, not by reading a requirements file.

    python3 scripts/ci/env_preflight.py            # report and exit non-zero if incomplete
    python3 scripts/ci/env_preflight.py --quiet     # exit code only, for CI
    python3 scripts/ci/env_preflight.py --install   # print the fix, do not run it

Exit codes:
    0  every measured import is available; register numbers are meaningful
    1  something is missing; register numbers will under-report as UNVERIFIED
    2  cannot even run (broken interpreter); nothing can be trusted

Deliberately does NOT install anything. Installing is a decision about which
environment you are in, and this project's rule is that a tool reports, a person
decides. `--install` prints the command so the choice stays visible.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Requirement:
    """One import the repository's own probes depend on."""

    module: str
    package: str  # what to pip-install; usually the same
    why: str  # which probe or gate needs it, so absence is traceable
    optional: bool = False


#: Order matters only for readability: the core stack first, then the ones that
#: only a few probes need. Kept deliberately small — a preflight that checks
#: everything is a requirements file, and a requirements file is what people skip.
REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement("pytest", "pytest", "every test; the register's `Verify` lines"),
    Requirement("fastapi", "fastapi", "api probes, the route/auth gates"),
    Requirement("pandas", "pandas", "dataset audit and freeze probes"),
    Requirement("numpy", "numpy", "feature and metric probes"),
    Requirement("yaml", "pyyaml", "the k8s manifest probes, gate_dependency_audit"),
    Requirement("jwt", "pyjwt", "the ML runtime import chain (auth.router)"),
    Requirement("sqlalchemy", "sqlalchemy", "finance/ledger probes"),
    Requirement("sklearn", "scikit-learn", "model probes and Gate M"),
    Requirement(
        "xgboost",
        "xgboost",
        "gate_m_ml_edge — it FAILS rather than skips when absent, "
        "which is correct, but the failure is not a repository defect",
    ),
    Requirement("email_validator", "pydantic[email]", "auth.router imports it", optional=False),
    # Found by running the register after installing everything above and finding
    # two findings still UNVERIFIED: bcrypt was absent, so `auth.router` refused to
    # import, so every model probe that reaches the ML runtime degraded. The
    # preflight is only as good as the last failure it was taught, which is why
    # `test_no_probe_reports_fixed_when_it_scanned_nothing` exists upstream.
    Requirement("bcrypt", "bcrypt", "auth.router; its absence cascades into every ML probe"),
    Requirement("aiohttp", "aiohttp", "the dataset audit and freeze probes"),
    Requirement("alembic", "alembic", "the migration probe; must run as a module"),
    Requirement("lightgbm", "lightgbm", "requirements.txt pins it; model probes"),
    Requirement("statsmodels", "statsmodels", "statistical evidence and regime probes"),
    Requirement("matplotlib", "matplotlib", "research scripts import it at module level"),
    Requirement(
        "torch",
        "torch",
        "the LSTM signal layer, the RL/PPO agent and the EWC online learner. Absent, "
        "those import as stubs and report 'predictions may be degraded' — which is not "
        "a repository defect and must not be read as one",
        optional=False,
    ),
    Requirement("redis", "redis", "cache and orchestrator probes", optional=True),
    Requirement(
        "fakeredis",
        "fakeredis",
        "the test suite's Redis double; its absence ERRORs whole test files at "
        "collection, which reads as a failing suite rather than a missing package",
    ),
    Requirement("pytest_mock", "pytest-mock", "the mocker fixture used across unit tests"),
    Requirement("freezegun", "freezegun", "clock-dependent freshness and model-age tests"),
    Requirement("responses", "responses", "HTTP-level route tests"),
    Requirement("httpx", "httpx", "API route tests", optional=True),
    Requirement("structlog", "structlog", "structured logging import chain", optional=True),
)

DEFECT_NOTE = """
If the register's measured status is WORSE than the committed document, compare
the two summaries before reading any finding:

    python3 scripts/correction_register.py --check

      measured   <- what this machine can see
      document   <- what the last complete machine recorded

A gap concentrated in UNVERIFIED is this environment (run with --install for the
list). A gap in OPEN is a real discrepancy and worth investigating. Do not
investigate UNVERIFIED-delta as bugs; it is almost always a missing wheel.

There is a third case, measured here: a finding that drifts FIXED -> OWNER with no
code change at all, because the calendar moved. `MODEL-166-DAYS-OLD` was 131 days
when the document recorded it and 166 days three weeks later, so it reopened on its
own probe. That is the register working correctly — a freshness limit is supposed
to fire without anyone committing. Neither a missing wheel nor a defect: regenerate
with `--write` and say what moved.
"""


def _probe(module: str) -> str | None:
    """Return None when importable, else a short reason."""
    try:
        importlib.import_module(module)
        return None
    except ImportError as exc:
        return f"ImportError: {exc}"
    except Exception as exc:  # an import can fail for reasons that are not ImportError
        # A package present but broken is still an environment problem, and this
        # distinction matters: it is not the repository's fault either way.
        return f"{type(exc).__name__}: {exc}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--quiet", action="store_true", help="only the exit code")
    parser.add_argument(
        "--install",
        action="store_true",
        help="print the pip command that would fix what is missing; installs nothing",
    )
    args = parser.parse_args(argv)

    missing_required: list[tuple[Requirement, str]] = []
    missing_optional: list[tuple[Requirement, str]] = []
    present = 0

    for req in REQUIREMENTS:
        reason = _probe(req.module)
        if reason is None:
            present += 1
            continue
        (missing_optional if req.optional else missing_required).append((req, reason))

    if not args.quiet:
        print(f"env preflight: {present}/{len(REQUIREMENTS)} importable")
        if missing_required:
            print("\nMISSING (required — register numbers will under-report):")
            for req, reason in missing_required:
                print(f"  {req.module:16s} {req.why}")
                print(f"  {'':16s} {reason}")
        if missing_optional:
            print("\nMISSING (optional — some probes will degrade, not break):")
            for req, _reason in missing_optional:
                print(f"  {req.module:16s} {req.why}")

    fixable = [req.package for req, _ in missing_required + missing_optional]
    if fixable and not args.quiet:
        cmd = "pip install --break-system-packages " + " ".join(f'"{p}"' for p in fixable)
        if args.install:
            print(f"\nTo fix:\n  {cmd}")
        else:
            print("\nRun with --install to print the fix command.")

    if missing_required:
        if not args.quiet:
            print(DEFECT_NOTE)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
