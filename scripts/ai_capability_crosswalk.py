# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The original 16-domain, 320-capability framework, crosswalked to the 60 domains.

    python scripts/ai_capability_crosswalk.py            # report
    python scripts/ai_capability_crosswalk.py --check    # fail on a broken claim

Owner spec Part 6 step 3: the original sixteen domains and their 320 numbered
capabilities must remain intact. ``docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml``
keeps every one and names the 60-domain ids it maps to; this script checks it.

Same discipline as ``scripts/ai_domain_capabilities.py``: evidence is a repository
path that must exist, a resolving row means code was located (not that it runs),
and a row that claims nothing exists may not point at anything. The status
vocabulary is imported from that script, so the two registers cannot drift.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:  # run as a script, not as a module
    sys.path.insert(0, str(REPO))

from scripts import ai_domain_capabilities as domains

CROSSWALK = REPO / "docs" / "ai" / "specs" / "AI_320_CAPABILITY_CROSSWALK.toml"

STATUSES = domains.STATUSES
VERIFIED = domains.VERIFIED
NEEDS_EVIDENCE = domains.NEEDS_EVIDENCE
FORBIDS_EVIDENCE = domains.FORBIDS_EVIDENCE
NEEDS_GAP = domains.NEEDS_GAP

EXPECTED_ROWS = 320
EXPECTED_DOMAINS = 16
PER_DOMAIN = 20
ORIGINAL_DOMAINS = tuple(f"3.{n}" for n in range(1, EXPECTED_DOMAINS + 1))
_ID = re.compile(r"^(3\.(?:[1-9]|1[0-6]))\.(\d{2})$")


class CrosswalkBroken(RuntimeError):
    """The check could not be performed, so a clean result would mean nothing."""


@dataclass(frozen=True)
class Row:
    id: str
    original_domain: str
    title: str
    maps_to: tuple[str, ...]
    status: str
    evidence: tuple[str, ...]
    gap: str
    runtime_evidence: tuple[str, ...]


@dataclass
class Report:
    rows: int
    counts: dict[str, int]
    per_domain: dict[str, int] = field(default_factory=dict)
    resolved: int = 0
    blocking: list[str] = field(default_factory=list)


def load(path: Path | None = None) -> tuple[list[Row], dict]:
    target = Path(path) if path is not None else CROSSWALK
    if not target.exists():
        raise CrosswalkBroken(f"crosswalk not found: {target}")
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:  # includes a capability id declared twice
        raise CrosswalkBroken(f"crosswalk is not valid TOML (a duplicated id is an error): {exc}") from exc
    meta = data.pop("meta", {})
    rows = [
        Row(
            id=key,
            original_domain=str(row.get("original_domain", "")),
            title=str(row.get("title", "")),
            maps_to=tuple(row.get("maps_to", []) or ()),
            status=str(row.get("status", "")),
            evidence=tuple(row.get("evidence", []) or ()),
            gap=str(row.get("gap", "")).strip(),
            runtime_evidence=tuple(row.get("runtime_evidence", []) or ()),
        )
        for key, row in data.items()
        if isinstance(row, dict)
    ]
    if not rows:
        raise CrosswalkBroken(f"crosswalk has no rows: {target}")
    declared = meta.get("entries")
    if declared is not None and int(declared) != len(rows):
        raise CrosswalkBroken(f"crosswalk declares {declared} rows but carries {len(rows)}")
    return rows, meta


def check(path: Path | None = None, repo: Path | None = None, register: Path | None = None) -> Report:
    root = Path(repo) if repo is not None else REPO
    rows, _meta = load(path)
    known = {e.id for e in domains.load(register)[0]}
    report = Report(rows=len(rows), counts=dict.fromkeys(STATUSES, 0))

    if len(rows) != EXPECTED_ROWS:
        report.blocking.append(f"crosswalk carries {len(rows)} rows; the original framework defines {EXPECTED_ROWS}")

    for r in rows:
        match = _ID.match(r.id)
        if not match:
            report.blocking.append(f"{r.id}: id is not of the form 3.<1-16>.<nn>")
        elif match.group(1) != r.original_domain:
            report.blocking.append(f"{r.id}: original_domain {r.original_domain!r} does not match the id")
        report.per_domain[r.original_domain] = report.per_domain.get(r.original_domain, 0) + 1

    if set(report.per_domain) != set(ORIGINAL_DOMAINS):
        missing = sorted(set(ORIGINAL_DOMAINS) - set(report.per_domain))
        extra = sorted(set(report.per_domain) - set(ORIGINAL_DOMAINS))
        report.blocking.append(f"original domains must be exactly 3.1 to 3.16 (missing {missing}, unknown {extra})")
    for dom, n in sorted(report.per_domain.items()):
        if dom in ORIGINAL_DOMAINS and n != PER_DOMAIN:
            report.blocking.append(f"domain {dom} carries {n} capabilities; the framework defines {PER_DOMAIN}")

    titles: dict[str, list[str]] = {}
    for r in rows:
        titles.setdefault(r.original_domain, []).append(r.title)
    for dom, seen in sorted(titles.items()):
        for dup in sorted({t for t in seen if seen.count(t) > 1}):
            report.blocking.append(f"domain {dom}: duplicate capability title {dup!r}")

    for r in rows:
        if not r.title:
            report.blocking.append(f"{r.id}: empty title")
        if not r.maps_to:
            report.blocking.append(
                f"{r.id}: maps_to is empty — every capability lives in at least one of the 60 domains"
            )
        for target in r.maps_to:
            if target not in known:
                report.blocking.append(f"{r.id}: maps_to {target!r} is not a domain in the 60-domain register")

        if r.status not in STATUSES:
            report.blocking.append(f"{r.id}: unknown status {r.status!r}")
            continue
        report.counts[r.status] += 1

        for locator in r.evidence:
            if (root / locator).exists():
                report.resolved += 1
            else:
                report.blocking.append(f"{r.id}: evidence path {locator!r} does not exist")

        if r.status in NEEDS_EVIDENCE and not r.evidence:
            report.blocking.append(f"{r.id}: {r.status} with no evidence — name what exists")
        if r.status in FORBIDS_EVIDENCE and r.evidence:
            report.blocking.append(f"{r.id}: {r.status} names evidence — a pointer to nothing reads as progress")
        if r.status in NEEDS_GAP and not r.gap:
            report.blocking.append(f"{r.id}: {r.status} without a gap — say what is missing or why")
        # Spec §18: a symbol or document alone is not proof of a working capability.
        if r.status == VERIFIED and not r.runtime_evidence:
            report.blocking.append(f"{r.id}: VERIFIED_EXISTING needs runtime_evidence (test run or operational record)")
        report.blocking.extend(domains.runtime_evidence_problems(r.id, r.status, r.runtime_evidence, root))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit non-zero on any broken claim")
    args = parser.parse_args(argv)
    try:
        report = check()
    except (CrosswalkBroken, domains.RegisterBroken) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    summary = " · ".join(f"{k} {v}" for k, v in report.counts.items() if v)
    print(
        f"{report.rows} capabilities · {len(report.per_domain)} original domains · {summary} · "
        f"{report.resolved} evidence paths resolve"
    )
    for line in report.blocking:
        print(f"  BLOCKING  {line}")
    return 1 if (args.check and report.blocking) else 0


if __name__ == "__main__":
    raise SystemExit(main())
