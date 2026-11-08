# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The HOPEFX 60-domain AI capability register, resolved instead of read.

    python scripts/ai_domain_capabilities.py            # report
    python scripts/ai_domain_capabilities.py --check    # fail on a broken claim

Same discipline as ``scripts/spatial_capabilities.py``: statuses live in
``docs/ai/specs/AI_60_DOMAINS.toml``, every claim that something exists names
evidence, and this script checks it. Evidence is a repository path that must
exist. A resolving row means code was located — not that it runs, and not that a
production caller reaches it.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REGISTER = REPO / "docs" / "ai" / "specs" / "AI_60_DOMAINS.toml"

VERIFIED = "VERIFIED_EXISTING"
PARTIAL = "PARTIALLY_IMPLEMENTED"
PLANNED = "PLANNED"
BLOCKED = "BLOCKED"
NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
NOT_APPLICABLE = "NOT_APPLICABLE"
EXPERIMENTAL = "EXPERIMENTAL"
STATUSES = (VERIFIED, PARTIAL, PLANNED, BLOCKED, NOT_IMPLEMENTED, NOT_APPLICABLE, EXPERIMENTAL)

NEEDS_EVIDENCE = (VERIFIED, PARTIAL, EXPERIMENTAL)
FORBIDS_EVIDENCE = (PLANNED, NOT_IMPLEMENTED)
NEEDS_GAP = (PARTIAL, PLANNED, BLOCKED, NOT_IMPLEMENTED, NOT_APPLICABLE)
EXPECTED_DOMAINS = 60
LAYERS = ("A", "B", "C", "D", "E", "F")


class RegisterBroken(RuntimeError):
    """The check could not be performed, so a clean result would mean nothing."""


@dataclass(frozen=True)
class Entry:
    id: str
    layer: str
    title: str
    status: str
    evidence: tuple[str, ...]
    gap: str
    runtime_evidence: tuple[str, ...]


@dataclass
class Report:
    entries: int
    counts: dict[str, int]
    resolved: int = 0
    blocking: list[str] = field(default_factory=list)


def load(path: Path | None = None) -> tuple[list[Entry], dict]:
    target = Path(path) if path is not None else REGISTER
    if not target.exists():
        raise RegisterBroken(f"register not found: {target}")
    data = tomllib.loads(target.read_text(encoding="utf-8"))
    meta = data.pop("meta", {})
    entries = [
        Entry(
            id=key,
            layer=str(row.get("layer", "")),
            title=str(row.get("title", "")),
            status=str(row.get("status", "")),
            evidence=tuple(row.get("evidence", []) or ()),
            gap=str(row.get("gap", "")).strip(),
            runtime_evidence=tuple(row.get("runtime_evidence", []) or ()),
        )
        for key, row in data.items()
        if isinstance(row, dict)
    ]
    if not entries:
        raise RegisterBroken(f"register has no entries: {target}")
    declared = meta.get("entries")
    if declared is not None and int(declared) != len(entries):
        raise RegisterBroken(f"register declares {declared} entries but carries {len(entries)}")
    return entries, meta


def check(path: Path | None = None, repo: Path | None = None) -> Report:
    root = Path(repo) if repo is not None else REPO
    entries, _meta = load(path)
    report = Report(entries=len(entries), counts=dict.fromkeys(STATUSES, 0))

    if len(entries) != EXPECTED_DOMAINS:
        report.blocking.append(f"register carries {len(entries)} domains; the framework defines {EXPECTED_DOMAINS}")

    titles = [e.title for e in entries]
    for dup in sorted({t for t in titles if titles.count(t) > 1}):
        report.blocking.append(f"duplicate domain title {dup!r}")

    for entry in entries:
        if entry.status not in STATUSES:
            report.blocking.append(f"{entry.id}: unknown status {entry.status!r}")
            continue
        report.counts[entry.status] += 1
        if entry.layer not in LAYERS:
            report.blocking.append(f"{entry.id}: unknown layer {entry.layer!r}")

        for locator in entry.evidence:
            if (root / locator).exists():
                report.resolved += 1
            else:
                report.blocking.append(f"{entry.id}: evidence path {locator!r} does not exist")

        if entry.status in NEEDS_EVIDENCE and not entry.evidence:
            report.blocking.append(f"{entry.id}: {entry.status} with no evidence — name what exists")
        if entry.status in FORBIDS_EVIDENCE and entry.evidence:
            report.blocking.append(
                f"{entry.id}: {entry.status} names evidence — a pointer to nothing reads as progress"
            )
        if entry.status in NEEDS_GAP and not entry.gap:
            report.blocking.append(f"{entry.id}: {entry.status} without a gap — say what is missing or why")
        # Spec §18: a symbol or document alone is not proof of a working capability.
        if entry.status == VERIFIED and not entry.runtime_evidence:
            report.blocking.append(
                f"{entry.id}: VERIFIED_EXISTING needs runtime_evidence (test run or operational record)"
            )
        report.blocking.extend(runtime_evidence_problems(entry.id, entry.status, entry.runtime_evidence, root))
    return report


def runtime_evidence_problems(row_id: str, status: str, refs: tuple[str, ...], root: Path) -> list[str]:
    """Every runtime_evidence entry must be a verifiable local-ci reference.

    ``local-ci:<commit>:tests/<file>.py`` — the record is in the hash chain under
    ``docs/audit/evidence/local-ci/``, its commit is an ancestor of HEAD, and that
    test file passed on every interpreter whose pytest job ran. Checked for any
    row that names one, so a broken pointer cannot sit on a non-verified row either.
    """
    if not refs:
        return []
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from scripts import local_ci

    problems = []
    for ref in refs:
        reason = local_ci.check_runtime_evidence(ref, root)
        if reason:
            problems.append(f"{row_id}: {reason}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit non-zero on any broken claim")
    args = parser.parse_args(argv)
    try:
        report = check()
    except RegisterBroken as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    summary = " · ".join(f"{k} {v}" for k, v in report.counts.items() if v)
    print(f"{report.entries} domains · {summary} · {report.resolved} evidence paths resolve")
    for line in report.blocking:
        print(f"  BLOCKING  {line}")
    return 1 if (args.check and report.blocking) else 0


if __name__ == "__main__":
    raise SystemExit(main())
