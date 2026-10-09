# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Findings tracker — identity, repetition and remediation deadlines.

A finding's **identity** is the hard part, and it is what makes the difference
between a tracker and a log. If two scans of the same host both observe "TLS 1.0
enabled on :443", that is one finding seen twice, not two findings. A tracker
that creates a new row per scan buries the signal: after six months the board
sees 400 findings and cannot tell that the same three were never fixed.

So identity is a fingerprint over the parts that define *what is wrong*
(host, check, title, evidence) and deliberately excludes the parts that change
between scans (timestamps, scan id, ordering).

Repetition then tells you something the first sighting cannot:

* ``occurrences`` grows, so "we have seen this every week for six weeks" is
  answerable from the record;
* a finding marked ``fixed`` that reappears is **reopened** rather than left
  green. A row claiming "fixed" while the defect is back on the host is the
  worst state a tracker can be in, because it is the one a reader stops
  checking.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from .store import deadline_for

UTC = timezone.utc

SEVERITIES = ("info", "low", "medium", "high", "critical")
STATUSES = ("open", "triaged", "in_progress", "fixed", "accepted_risk", "false_positive")

#: Statuses that mean "nobody is expected to act on this any more".
CLOSED_STATUSES = ("fixed", "accepted_risk", "false_positive")


def normalise_severity(value: Any) -> str:
    """Coerce a scanner's severity vocabulary into :data:`SEVERITIES`."""
    text = str(value or "").strip().lower()
    if text in SEVERITIES:
        return text
    aliases = {
        "informational": "info",
        "information": "info",
        "note": "info",
        "warn": "medium",
        "warning": "medium",
        "moderate": "medium",
        "severe": "high",
        "urgent": "critical",
        "0": "info",
        "1": "low",
        "2": "medium",
        "3": "high",
        "4": "critical",
    }
    return aliases.get(text, "medium")


def fingerprint(host: str, check: str, title: str, detail: str) -> str:
    """Stable identity for a finding, independent of when it was observed."""
    normalised = re.sub(r"[^a-z0-9]+", " ", f"{host} {check} {title} {detail}".lower()).strip()
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


def severity_rank(severity: str) -> int:
    return SEVERITIES.index(severity) if severity in SEVERITIES else 0


def new_finding(
    *,
    host: str,
    check: str,
    title: str,
    detail: str,
    severity: str,
    fix: str,
    run_id: str,
    now: datetime,
) -> dict:
    """Build a first-sighting finding record."""
    return {
        "id": str(uuid.uuid4()),
        "fingerprint": fingerprint(host, check, title, detail),
        "host": host,
        "check": check,
        "title": title,
        "detail": detail,
        "severity": normalise_severity(severity),
        "fix": fix,
        "owner": "",
        "status": "open",
        "deadline": deadline_for(normalise_severity(severity), now=now),
        "first_seen": now.isoformat(),
        "last_seen": now.isoformat(),
        "first_run_id": run_id,
        "last_run_id": run_id,
        "occurrences": 1,
        "reopened_count": 0,
    }


def merge_finding(existing: list[dict], finding: dict, *, now: datetime) -> dict:
    """Record *finding*, or fold it into the matching existing row.

    Returns the row that now represents this finding, so callers can report
    whether it is new or a repeat.
    """
    for row in existing:
        if row.get("fingerprint") == finding["fingerprint"]:
            row["occurrences"] = int(row.get("occurrences", 1)) + 1
            row["last_seen"] = now.isoformat()
            row["last_run_id"] = finding["last_run_id"]
            if row.get("detail") != finding.get("detail"):
                # Keep the newest evidence; the fingerprint proved it is the
                # same defect, so the detail change is a refinement, not a new
                # finding.
                row["detail"] = finding["detail"]
            if int(severity_rank(finding["severity"])) > int(severity_rank(row.get("severity", "info"))):
                row["severity"] = finding["severity"]
                row["deadline"] = deadline_for(finding["severity"], now=now)
            if row.get("status") == "fixed":
                # Fixed and then observed again: the fix did not hold, or it was
                # never applied. Reopen rather than leave a green row lying.
                row["status"] = "open"
                row["reopened_count"] = int(row.get("reopened_count", 0)) + 1
                row["reopened_at"] = now.isoformat()
            return row
    existing.append(finding)
    return finding


def is_overdue(finding: dict, *, now: datetime) -> bool:
    """True when an actionable finding is past its deadline."""
    if finding.get("status") in CLOSED_STATUSES:
        return False
    raw = finding.get("deadline")
    if not raw:
        return False
    try:
        return datetime.fromisoformat(str(raw)) < now
    except (TypeError, ValueError):
        # A deadline that cannot be read is not a deadline that has passed —
        # report it as absent rather than manufacturing lateness.
        return False


def summarise(findings: list[dict], *, now: datetime) -> dict:
    """Aggregate counts for a report. Missing values stay absent, never zero."""
    by_severity: dict[str, int] = dict.fromkeys(SEVERITIES, 0)
    by_status: dict[str, int] = {}
    for finding in findings:
        severity = finding.get("severity", "medium")
        by_severity[severity] = by_severity.get(severity, 0) + 1
        status = finding.get("status", "open")
        by_status[status] = by_status.get(status, 0) + 1
    return {
        "total": len(findings),
        "by_severity": by_severity,
        "by_status": by_status,
        "open": by_status.get("open", 0),
        "overdue": sum(1 for f in findings if is_overdue(f, now=now)),
        "repeats": sum(1 for f in findings if int(f.get("occurrences", 1)) > 1),
        "reopened": sum(1 for f in findings if int(f.get("reopened_count", 0)) > 0),
    }
