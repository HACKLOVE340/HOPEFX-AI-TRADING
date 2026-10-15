#!/usr/bin/env python3
"""Fail closed on incomplete npm/pip-audit evidence; retain the published-fix policy.

An audit command/service error is not an empty vulnerability list. This gate
validates the report before applying the existing CI policy: block fixable
high/critical npm entries, or fixable Python advisories. Unfixed entries are
reported, never represented as zero. Local npm dependencies need separate source
and exploit controls; the frontend CI step runs those explicitly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


class InvalidReport(ValueError):
    """The audit did not establish the evidence its policy requires."""


def _natural(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise InvalidReport(f"{name} is not a measured nonnegative integer")
    return value


def assess(report: Any, kind: str, audit_exit_code: int) -> tuple[list[str], list[str]]:
    if audit_exit_code not in (0, 1):
        raise InvalidReport(f"audit command failed with exit {audit_exit_code}")
    if not isinstance(report, dict) or "error" in report:
        raise InvalidReport("audit returned an error or non-object report")
    blocked, remaining = [], []
    if kind == "npm":
        metadata = report.get("metadata")
        entries = report.get("vulnerabilities")
        if not isinstance(metadata, dict) or not isinstance(entries, dict):
            raise InvalidReport("npm metadata/vulnerabilities missing")
        dependencies = metadata.get("dependencies", {})
        if not isinstance(dependencies, dict) or _natural(dependencies.get("total"), "audited dependencies") == 0:
            raise InvalidReport("no dependency tree was measured")
        counts = metadata.get("vulnerabilities")
        severities = ("info", "low", "moderate", "high", "critical")
        if not isinstance(counts, dict):
            raise InvalidReport("npm severity counts missing")
        for level in (*severities, "total"):
            _natural(counts.get(level), level)
        if counts["total"] != sum(counts[level] for level in severities) or counts["total"] != len(entries):
            raise InvalidReport("npm counts disagree with the affected-package entries")
        actual = dict.fromkeys(severities, 0)
        for name, entry in entries.items():
            if not isinstance(entry, dict) or entry.get("severity") not in severities:
                raise InvalidReport(f"unreadable severity for {name}")
            fix = entry.get("fixAvailable")
            if (
                not isinstance(fix, (bool, dict))
                or isinstance(fix, dict)
                and not (fix.get("name") and fix.get("version"))
            ):
                raise InvalidReport(f"fix availability unmeasured for {name}")
            level = entry["severity"]
            actual[level] += 1
            label = f"{level} {name}"
            (blocked if fix and level in ("high", "critical") else remaining).append(label)
        if any(actual[level] != counts[level] for level in severities):
            raise InvalidReport("npm severity histogram disagrees with entries")
    elif kind == "pypi":
        entries = report.get("dependencies")
        if not isinstance(entries, list) or not entries:
            raise InvalidReport("no Python dependencies were measured")
        grouped: dict[str, bool] = {}
        for entry in entries:
            if (
                not isinstance(entry, dict)
                or entry.get("skip_reason")
                or not entry.get("name")
                or not entry.get("version")
                or not isinstance(entry.get("vulns"), list)
            ):
                raise InvalidReport("Python dependency was skipped or unreadable")
            for vuln in entry["vulns"]:
                if not isinstance(vuln, dict) or not vuln.get("id") or not isinstance(vuln.get("fix_versions"), list):
                    raise InvalidReport("Python advisory/fix availability unreadable")
                label = f"{entry['name']}@{entry['version']}: {vuln['id']}"
                grouped[label] = grouped.get(label, False) or bool(vuln["fix_versions"])
        for label, fixable in grouped.items():
            (blocked if fixable else remaining).append(label)
    else:
        raise InvalidReport(f"unknown audit kind: {kind}")
    return blocked, remaining


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--kind", choices=("npm", "pypi"), required=True)
    parser.add_argument("--audit-exit-code", type=int, required=True)
    args = parser.parse_args()
    try:
        blocked, remaining = assess(json.loads(args.report.read_text()), args.kind, args.audit_exit_code)
    except (InvalidReport, OSError, json.JSONDecodeError) as exc:
        print(f"UNMEASURED — dependency audit refused: {exc}")
        return 2
    for label in remaining:
        print(f"REMAINS under the existing published-fix policy: {label}")
    for label in blocked:
        print(f"BLOCKED — published fix available: {label}")
    print(
        f"{args.kind} audit policy: {len(blocked)} blocking; {len(remaining)} remaining entries. Local npm file dependencies are not certified by this report."
    )
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
