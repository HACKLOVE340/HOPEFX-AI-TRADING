# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Red-team campaign ledger (crosswalk 3.9.10).

Records findings from human red-teamers: target surface, technique, a
reproducer, severity, status. Append-only history. A finding can be CLOSED
only by someone other than its reporter, naming the regression test that now
fails on the pre-fix behaviour; ``accepted_risk`` needs an owner rationale.
In memory; no production caller. It records; it attacks nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

SEVERITIES = ("low", "medium", "high", "critical")
STATUSES = ("open", "fixing", "closed", "accepted_risk")


class CampaignError(ValueError):
    pass


@dataclass
class Finding:
    finding_id: str
    surface: str
    technique: str
    reproducer: str
    severity: str
    reporter: str
    status: str = "open"
    regression_test: str | None = None
    history: list[tuple[str, str, str, str]] = field(default_factory=list)  # (at, actor, status, note)


class RedTeamCampaign:
    def __init__(self, name: str) -> None:
        self.name = name
        self._findings: dict[str, Finding] = {}

    def report(
        self, finding_id: str, *, surface: str, technique: str, reproducer: str, severity: str, reporter: str
    ) -> Finding:
        if finding_id in self._findings:
            raise CampaignError("duplicate finding id")
        if severity not in SEVERITIES:
            raise CampaignError(f"severity must be one of {SEVERITIES}")
        if not reproducer.strip():
            raise CampaignError("a finding needs a reproducer")
        f = Finding(finding_id, surface, technique, reproducer, severity, reporter)
        f.history.append((datetime.now(UTC).isoformat(), reporter, "open", "reported"))
        self._findings[finding_id] = f
        return f

    def transition(
        self, finding_id: str, status: str, *, actor: str, note: str, regression_test: str | None = None
    ) -> None:
        f = self._findings[finding_id]
        if status not in STATUSES:
            raise CampaignError("unknown status")
        if f.status in ("closed", "accepted_risk"):
            raise CampaignError("finding is already resolved")
        if status == "closed":
            if actor == f.reporter:
                raise CampaignError("the reporter may not close their own finding")
            if not regression_test:
                raise CampaignError("closing needs the regression test that proves the fix")
            f.regression_test = regression_test
        if status == "accepted_risk" and not note.strip():
            raise CampaignError("accepting a risk needs a rationale")
        f.status = status
        f.history.append((datetime.now(UTC).isoformat(), actor, status, note))

    def open_by_severity(self) -> dict[str, int]:
        out = dict.fromkeys(SEVERITIES, 0)
        for f in self._findings.values():
            if f.status in ("open", "fixing"):
                out[f.severity] += 1
        return out

    def get(self, finding_id: str) -> Finding:
        return self._findings[finding_id]
