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
import re
from pathlib import Path
from typing import Any


class InvalidReport(ValueError):
    """The audit did not establish the evidence its policy requires."""


def _natural(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise InvalidReport(f"{name} is not a measured nonnegative integer")
    return value


def _installed_versions(lock_path: Path | None) -> dict[str, str]:
    """Installed version per package, read from npm's own lock file.

    `npm audit` does not report the version it found, so a report on its own
    cannot distinguish "upgrade to X" from "downgrade to X". The lock file can,
    and CI runs `npm audit` in the same directory as `package-lock.json`.

    An unreadable lock file yields an empty map, which makes `_remediation`
    fall back to the report-only rules. That is deliberately the conservative
    direction for *claiming a fix exists*: without the installed version the
    gate cannot prove a fix is a downgrade, so it does not claim one.
    """
    if lock_path is None or not lock_path.is_file():
        return {}
    try:
        data = json.loads(lock_path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    packages = data.get("packages")
    if not isinstance(packages, dict):
        return {}
    installed: dict[str, str] = {}
    for key, entry in packages.items():
        if not isinstance(entry, dict) or not isinstance(key, str):
            continue
        if not key.startswith("node_modules/"):
            continue
        name = key.rsplit("node_modules/", 1)[-1]
        version = entry.get("version")
        # A hoisted package can appear at several depths; the top-level
        # `node_modules/<name>` entry is the one a resolver actually loads.
        if isinstance(version, str) and (name not in installed or key.count("node_modules/") == 1):
            installed[name] = version
    return installed


def _version_tuple(value: Any) -> tuple[int, ...] | None:
    """Leading numeric dotted version of `value`, or None when it is not one."""
    if not isinstance(value, str):
        return None
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)", value)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _depends_on_unpatchable(
    entry: dict[str, Any], entries: dict[str, Any], seen: frozenset[str] = frozenset()
) -> bool:
    """True when this package is vulnerable only THROUGH one that cannot be patched.

    `npm audit` marks `tinyglobby`, `fdir`, `readdirp`, `anymatch` and a dozen
    others high because `picomatch` is, and `fixAvailable: true` because their
    own version ranges are not the constraint — nothing they can do clears an
    advisory that has no patched release. Believing that flag makes the gate
    demand a fix that does not exist; `tests/unit/
    test_dependency_audit_report_gate.py` records the false block this produced
    on `fdir`.

    The report already states the dependency graph: every entry's `via` lists
    either an advisory object (its own) or the name of a package it inherits
    from. A package whose every inherited source leads to an unpatchable
    advisory is unpatchable too.
    """
    if entry.get("range") == "*":
        return True
    if any(isinstance(via, dict) for via in entry.get("via", []) if isinstance(via, dict)):
        return False  # it carries at least one advisory of its own
    parents = [via for via in entry.get("via", []) if isinstance(via, str)]
    if not parents:
        return False
    name = str(entry.get("name"))
    if name in seen:
        return False  # cycle guard; do not claim what the graph does not show
    for parent in parents:
        candidate = entries.get(parent)
        if not isinstance(candidate, dict):
            return False  # a parent we cannot read is not proof
        if not _depends_on_unpatchable(candidate, entries, seen | {name}):
            return False
    return True


def _remediation_is_forward(
    entry: dict[str, Any], entries: dict[str, Any], installed: dict[str, str]
) -> bool:
    """True only when a published fix exists AND moving to it is an upgrade."""
    if not entry.get("fixAvailable"):
        return False
    return not (_no_published_fix(entry, installed) or _depends_on_unpatchable(entry, entries))


def _no_published_fix(entry: dict[str, Any], installed: dict[str, str]) -> bool:
    """True when npm's `fixAvailable` is not a forward fix, so it is not a fix.

    `npm audit` sets `fixAvailable` whenever its resolver finds a tree that
    clears the advisory, including one that clears it by moving a package
    BACKWARDS. Read as "a published fix exists, so this build is blocked", that
    makes the gate unsatisfiable for advisories with no patched release.
    Measured on `frontend`/`dashboard` at 2026-11-14, all three shapes occur:

      * `picomatch`, vulnerable range `*` — GHSA-fc5q-39xc-vjpf has an EMPTY
        `first_patched_version`; no release clears it. npm still offers a fix.
      * `vite` 8.3.5, range `>=6.3.0-beta.0` — npm's fix is `vite 6.2.7`, two
        majors BELOW what is installed.
      * `vitest` 4.1.12 — npm's fix is `vitest 3.1.4`, a major below.

    Three checks, each provable from the inputs:

      1. an unbounded vulnerable range means no release clears it;
      2. a target outside the vulnerable range only by going under its `>=`
         floor is a downgrade;
      3. a target below the version the lock reports installed is a downgrade.

    A fix naming a DIFFERENT package (a parent, e.g. `tailwindcss` for
    `chokidar`) is left alone: direction is not meaningful across packages, and
    narrowing a claim we cannot prove is this function's whole job — it never
    widens one.
    """
    fix = entry.get("fixAvailable")
    if not isinstance(fix, dict):
        return False
    vulnerable = entry.get("range")
    if not isinstance(vulnerable, str):
        return False
    if vulnerable.strip() == "*":
        return True
    target = _version_tuple(fix.get("version"))
    if target is None:
        return False
    floor = re.match(r"^>=\s*v?(\d+(?:\.\d+)*)", vulnerable.strip())
    if floor and target < tuple(int(part) for part in floor.group(1).split(".")):
        return True
    if fix.get("name") == entry.get("name"):
        current = _version_tuple(installed.get(str(entry.get("name"))))
        if current is not None and target < current:
            return True
    return False


def assess(
    report: Any, kind: str, audit_exit_code: int, installed: dict[str, str] | None = None
) -> tuple[list[str], list[str]]:
    if audit_exit_code not in (0, 1):
        raise InvalidReport(f"audit command failed with exit {audit_exit_code}")
    if not isinstance(report, dict) or "error" in report:
        raise InvalidReport("audit returned an error or non-object report")
    blocked, remaining = [], []
    installed = installed or {}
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
            # A remediaiton is a published fix only when it moves a package
            # FORWARD. `npm audit` reports `fixAvailable` for a path that
            # resolves the advisory by DOWNGRADING the package too, and this
            # gate counted that as "a fix exists, so this build is blocked" —
            # turning "you cannot fix this without reverting two majors" into
            # "somebody forgot to run npm audit fix". Measured on frontend at
            # 2026-11-14: vite 8.3.5 -> 6.2.7, vitest 4.1.12 -> 3.1.4,
            # workbox-build 7.4.1 -> vite-plugin-pwa 0.20.0. Those are not
            # fixes, and a gate that says they are cannot be satisfied.
            remediable = _remediation_is_forward(entry, entries, installed)
            (blocked if remediable and level in ("high", "critical") else remaining).append(label)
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
    parser.add_argument(
        "--lock",
        type=Path,
        default=None,
        help="package-lock.json next to the audited manifest, so a downgrade "
        "offered as a fix can be told apart from an upgrade",
    )
    args = parser.parse_args()
    try:
        blocked, remaining = assess(
            json.loads(args.report.read_text()),
            args.kind,
            args.audit_exit_code,
            _installed_versions(args.lock) if args.kind == "npm" else None,
        )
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
