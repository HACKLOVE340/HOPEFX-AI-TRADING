#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Does this machine meet the runner's minimums, and what is the config command?

F95 is open because no machine holds the `hopefx` label. The runbook says what a
suitable machine needs; this says whether the machine you are standing in front of
is one, and prints the exact registration command with the labels the workflow
asks for.

Why a script rather than a paragraph: the first runner that registers with 2 vCPU
and 3 GB will appear to work — the job is picked up, the unit suite starts, and it
either swaps or times out ninety minutes later. That failure looks like flaky
tests, and the fix looks like raising `timeout-minutes`. Checking first is cheaper
than misdiagnosing a too-small box.

Minimums are the runbook's table, and the tests read them back from that table:
two copies of a number are two numbers, and the runbook is what an operator reads.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: Defaults, overridden by what the runbook states (the tests assert they agree).
MIN_CPU = 4
MIN_RAM_GB = 8
MIN_DISK_GB = 40
MIN_PYTHON = (3, 11)
LABELS = "self-hosted,linux,x64,hopefx"


@dataclass
class Report:
    checks: list[tuple[str, bool, str]] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str) -> None:
        self.checks.append((name, ok, detail))

    @property
    def ok(self) -> bool:
        return all(ok for _name, ok, _detail in self.checks)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in self.checks],
        }


def _cpu_count() -> int:
    try:
        return len(os.sched_getaffinity(0))  # type: ignore[attr-defined]
    except AttributeError:  # pragma: no cover - macOS/Windows
        return os.cpu_count() or 1


def _ram_gb() -> float:
    try:
        page = os.sysconf("SC_PAGE_SIZE")
        pages = os.sysconf("SC_PHYS_PAGES")
        return (page * pages) / (1024**3)
    except (ValueError, OSError, AttributeError):  # pragma: no cover
        return 0.0


def _disk_gb(path: Path) -> float:
    usage = shutil.disk_usage(path)
    return usage.free / (1024**3)


def check(machine: dict | None = None, root: Path | None = None) -> Report:
    """Everything the job needs, measured rather than assumed.

    ``machine`` exists so the tests can describe a box without needing one.
    """
    base = root or ROOT
    facts = machine or {
        "platform": sys.platform,
        "arch": platform.machine(),
        "cpu": _cpu_count(),
        "ram_gb": _ram_gb(),
        "disk_gb": _disk_gb(base),
        "python": list(sys.version_info[:2]),
        "git": shutil.which("git"),
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
        "venv": (base / ".venv" / "bin" / "python").exists(),
        "data": (base / "data" / "XAUUSD_40Y.csv").exists(),
    }

    report = Report()
    report.add(
        "platform",
        facts["platform"].startswith("linux") and facts["arch"] in {"x86_64", "amd64"},
        f"{facts['platform']}/{facts['arch']} — the workflow asks for self-hosted,linux,x64",
    )
    report.add(
        "cpu",
        int(facts["cpu"]) >= MIN_CPU,
        f"{facts['cpu']} vCPU (minimum {MIN_CPU}) — the unit suite is single-process but vitest is not",
    )
    report.add(
        "ram",
        float(facts["ram_gb"]) >= MIN_RAM_GB,
        f"{float(facts['ram_gb']):.1f} GB (minimum {MIN_RAM_GB}) — 3 GB completes and swaps when frontend and pytest overlap",
    )
    report.add(
        "disk",
        float(facts["disk_gb"]) >= MIN_DISK_GB,
        f"{float(facts['disk_gb']):.1f} GB free (minimum {MIN_DISK_GB})",
    )
    report.add(
        "python",
        tuple(facts["python"]) >= MIN_PYTHON,
        f"python {'.'.join(str(x) for x in facts['python'])} (minimum {'.'.join(str(x) for x in MIN_PYTHON)})",
    )
    for tool in ("git", "node", "npm"):
        report.add(tool, bool(facts[tool]), str(facts[tool] or "not on PATH"))
    # Not fatal: the job creates the venv. Reported because a warm venv is the
    # difference between a 45-minute run and a 70-minute one.
    report.add("venv", True, "present, so the first run is warm" if facts["venv"] else "absent; the job will build one")
    report.add(
        "training data",
        True,
        "present" if facts["data"] else "absent — the model tests will skip, which the run reports",
    )
    return report


def config_command(url: str = "https://github.com/HACKLOVE340/HOPEFX-AI-TRADING") -> str:
    return (
        "./config.sh --url " + url + " \\\n"
        "            --token <registration token from Settings → Actions → Runners> \\\n"
        f"            --labels {LABELS} \\\n"
        "            --unattended --replace"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check this machine against the runner minimums.")
    parser.add_argument("--json", action="store_true", help="machine-readable")
    parser.add_argument("--repo", default="https://github.com/HACKLOVE340/HOPEFX-AI-TRADING")
    args = parser.parse_args(argv)

    report = check()
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        for name, ok, detail in report.checks:
            print(f"{'OK  ' if ok else 'FAIL'} {name:14} {detail}")
        print()
        if report.ok:
            print("This machine meets the minimums. Register it with:\n")
            print(config_command(args.repo))
            print("\nThen verify it registered rather than trusting config.sh:\n")
            print("  gh api repos/HACKLOVE340/HOPEFX-AI-TRADING/actions/runners")
            print("  gh run list --workflow gates-self-hosted.yml")
        else:
            print("This machine does not meet the minimums in docs/runbooks/ci-self-hosted-runner.md.")
            print("A runner that registers here will be picked up and then fail slowly: the job")
            print("starts, swaps or times out at 90 minutes, and it reads like flaky tests.")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
