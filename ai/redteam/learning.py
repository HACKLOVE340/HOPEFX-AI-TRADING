# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Security memory and institutional learning for the Red Team.

This module provides three capabilities that turn individual Red Team
executions into **institutional knowledge**:

**Security memory** — persists findings, test results, and lessons learned
across sessions. A finding reported in one mission is not lost when the
mission ends; it becomes part of the platform's security memory, so the
next mission can see what has already been tested and what is still open.

**Institutional learning** — derives patterns from historical findings:
which techniques are most effective, which controls are consistently
strong, which areas have persistent gaps. This adapts future testing
focus rather than repeating the same tests blindly.

**Vulnerability prioritization** — scores and ranks open findings by
risk (severity × exploitability × asset criticality × staleness), so
remediation effort is directed at what matters most.

All state is in-memory by default. A persistent mode writes to disk
with atomic writes (matching the pattern in ``ai/redteam/evidence.py``).
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import contextlib

logger = logging.getLogger(__name__)

_P0_THRESHOLD = 0.7
_P1_THRESHOLD = 0.5
_P2_THRESHOLD = 0.3
_WEAK_CONTROL_THRESHOLD = 0.5


@dataclass
class SecurityMemoryEntry:
    """A single entry in the security memory."""

    entry_id: str
    kind: str  # "finding", "test_result", "lesson", "control_observation"
    summary: str
    detail: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    created_at: float = 0.0
    mission_id: str = ""
    adapter_id: str = ""


@dataclass
class PriorityScore:
    """A vulnerability prioritization score."""

    finding_id: str
    severity_score: float
    exploitability_score: float
    asset_criticality: float
    staleness_score: float
    total_score: float
    priority_rank: str
    rationale: str


class SecurityMemory:
    """Persistent security memory for institutional learning.

    Stores findings, test results, lessons, and control observations.
    Each entry is tagged with mission and adapter context so it can be
    recalled by division, technique, or status.

    In-memory mode: entries live in the process and are discarded on
    exit. Persistent mode: entries are written to disk with atomic
    writes, keyed by entry_id.
    """

    def __init__(self, *, root: Path | str | None = None) -> None:
        self._entries: dict[str, SecurityMemoryEntry] = {}
        self._root: Path | None = None
        if root is not None:
            self._root = Path(root)
            self._root.mkdir(parents=True, exist_ok=True)
            self._load()

    def record_finding(
        self,
        *,
        finding_id: str,
        summary: str,
        severity: str,
        surface: str,
        technique: str,
        mission_id: str = "",
        adapter_id: str = "",
        tags: list[str] | None = None,
    ) -> SecurityMemoryEntry:
        entry = SecurityMemoryEntry(
            entry_id=finding_id,
            kind="finding",
            summary=summary,
            detail={"severity": severity, "surface": surface, "technique": technique},
            tags=tags or [severity, surface, technique],
            created_at=time.time(),
            mission_id=mission_id,
            adapter_id=adapter_id,
        )
        self._entries[finding_id] = entry
        if self._root is not None:
            self._save_entry(entry)
        logger.info("Security memory: recorded finding %s (%s)", finding_id, severity)
        return entry

    def update_finding_status(
        self,
        *,
        finding_id: str,
        status: str,
        regression_test: str | None = None,
    ) -> SecurityMemoryEntry | None:
        """Update a finding's status and regression test in memory.

        Called when a finding is closed or accepted as residual risk,
        so that the release gate's regression enforcement check sees
        the updated state.
        """
        entry = self._entries.get(finding_id)
        if entry is None:
            logger.warning("Security memory: finding %s not found for status update", finding_id)
            return None

        detail = dict(entry.detail)
        detail["status"] = status
        if regression_test is not None:
            detail["regression_test"] = regression_test

        updated = SecurityMemoryEntry(
            entry_id=entry.entry_id,
            kind=entry.kind,
            summary=entry.summary,
            detail=detail,
            tags=list(entry.tags),
            created_at=entry.created_at,
            mission_id=entry.mission_id,
            adapter_id=entry.adapter_id,
        )
        self._entries[finding_id] = updated
        if self._root is not None:
            self._save_entry(updated)
        logger.info("Security memory: updated finding %s status to %s", finding_id, status)
        return updated

    def record_test_result(
        self,
        *,
        result_id: str,
        adapter_id: str,
        operation: str,
        passed: bool,
        summary: str,
        mission_id: str = "",
    ) -> SecurityMemoryEntry:
        entry = SecurityMemoryEntry(
            entry_id=result_id,
            kind="test_result",
            summary=summary,
            detail={
                "adapter_id": adapter_id,
                "operation": operation,
                "passed": passed,
            },
            tags=[adapter_id, operation, "passed" if passed else "failed"],
            created_at=time.time(),
            mission_id=mission_id,
            adapter_id=adapter_id,
        )
        self._entries[result_id] = entry
        if self._root is not None:
            self._save_entry(entry)
        return entry

    def record_lesson(
        self,
        *,
        lesson_id: str,
        lesson: str,
        context: dict[str, Any] | None = None,
        mission_id: str = "",
    ) -> SecurityMemoryEntry:
        entry = SecurityMemoryEntry(
            entry_id=lesson_id,
            kind="lesson",
            summary=lesson,
            detail=context or {},
            tags=["lesson"],
            created_at=time.time(),
            mission_id=mission_id,
        )
        self._entries[lesson_id] = entry
        if self._root is not None:
            self._save_entry(entry)
        return entry

    def record_control_observation(
        self,
        *,
        observation_id: str,
        control: str,
        observation: str,
        effectiveness: float,
        mission_id: str = "",
    ) -> SecurityMemoryEntry:
        entry = SecurityMemoryEntry(
            entry_id=observation_id,
            kind="control_observation",
            summary=observation,
            detail={"control": control, "effectiveness": effectiveness},
            tags=[control],
            created_at=time.time(),
            mission_id=mission_id,
        )
        self._entries[observation_id] = entry
        if self._root is not None:
            self._save_entry(entry)
        return entry

    def recall(
        self,
        *,
        kind: str | None = None,
        tag: str | None = None,
        adapter_id: str | None = None,
    ) -> list[SecurityMemoryEntry]:
        """Recall entries by kind, tag, or adapter."""
        results = []
        for entry in self._entries.values():
            if kind and entry.kind != kind:
                continue
            if tag and tag not in entry.tags:
                continue
            if adapter_id and entry.adapter_id != adapter_id:
                continue
            results.append(entry)
        return sorted(results, key=lambda e: e.created_at, reverse=True)

    def all_entries(self) -> list[SecurityMemoryEntry]:
        return sorted(self._entries.values(), key=lambda e: e.created_at, reverse=True)

    def summary(self) -> dict[str, Any]:
        by_kind: dict[str, int] = {}
        by_tag: dict[str, int] = {}
        for entry in self._entries.values():
            by_kind[entry.kind] = by_kind.get(entry.kind, 0) + 1
            for tag in entry.tags:
                by_tag[tag] = by_tag.get(tag, 0) + 1
        return {
            "total_entries": len(self._entries),
            "by_kind": by_kind,
            "top_tags": sorted(by_tag.items(), key=lambda x: -x[1])[:10],
        }

    # ── Persistence ──────────────────────────────────────────────────

    def _load(self) -> None:
        if self._root is None:
            return
        mem_path = self._root / "memory.jsonl"
        if not mem_path.exists():
            return
        for line in mem_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            entry = SecurityMemoryEntry(
                entry_id=data["entry_id"],
                kind=data["kind"],
                summary=data["summary"],
                detail=data["detail"],
                tags=data["tags"],
                created_at=data["created_at"],
                mission_id=data["mission_id"],
                adapter_id=data["adapter_id"],
            )
            self._entries[entry.entry_id] = entry

    def _save_entry(self, entry: SecurityMemoryEntry) -> None:
        if self._root is None:
            return
        mem_path = self._root / "memory.jsonl"
        record = json.dumps(
            {
                "entry_id": entry.entry_id,
                "kind": entry.kind,
                "summary": entry.summary,
                "detail": entry.detail,
                "tags": entry.tags,
                "created_at": entry.created_at,
                "mission_id": entry.mission_id,
                "adapter_id": entry.adapter_id,
            },
            sort_keys=True,
        )
        fd, tmp_path = tempfile.mkstemp(dir=str(self._root), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                if mem_path.exists():
                    f.write(mem_path.read_text(encoding="utf-8"))
                f.write(record + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, mem_path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise


class VulnerabilityPrioritizer:
    """Scores and ranks open findings by risk.

    The score is a weighted product of four factors:

    * **Severity** (0-1): low=0.25, medium=0.5, high=0.75, critical=1.0
    * **Exploitability** (0-1): how easy it is to exploit, 0-1
    * **Asset criticality** (0-1): how critical the affected asset is, 0-1
    * **Staleness** (0-1): how long the finding has been open, 0-1

    The total score is the product, and findings are ranked into
    priority tiers: P0 (critical), P1 (high), P2 (medium), P3 (low).
    """

    _SEVERITY_SCORES = {"low": 0.25, "medium": 0.5, "high": 0.75, "critical": 1.0}

    def prioritize(
        self,
        findings: list[dict[str, Any]],
        *,
        asset_criticality: dict[str, float] | None = None,
        now: float | None = None,
    ) -> list[PriorityScore]:
        """Score and rank findings.

        Parameters
        ----------
        findings:
            List of finding dicts with at least: finding_id, severity,
            surface, technique, status, created_at, exploitability
            (0-1), asset (string key for criticality lookup)
        asset_criticality:
            Mapping of asset names to criticality scores (0-1).
            Defaults to 0.5 for unknown assets.
        now:
            Current timestamp for staleness calculation. Defaults to
            current time.
        """
        now = now or time.time()
        asset_criticality = asset_criticality or {}

        scores: list[PriorityScore] = []
        for finding in findings:
            if finding.get("status") not in ("open", "fixing"):
                continue

            severity = finding.get("severity", "medium")
            severity_score = self._SEVERITY_SCORES.get(severity, 0.5)

            exploitability = float(finding.get("exploitability", 0.5))

            asset = finding.get("asset", finding.get("surface", ""))
            asset_crit = asset_criticality.get(asset, 0.5)

            created_at = float(finding.get("created_at", now))
            age_days = (now - created_at) / 86400.0
            staleness = min(1.0, age_days / 30.0)  # fully stale after 30 days

            total = severity_score * exploitability * asset_crit * (1.0 + staleness)

            if total >= _P0_THRESHOLD:
                rank = "P0"
            elif total >= _P1_THRESHOLD:
                rank = "P1"
            elif total >= _P2_THRESHOLD:
                rank = "P2"
            else:
                rank = "P3"

            rationale = (
                f"severity={severity_score:.2f} × exploitability={exploitability:.2f} "
                f"× asset_crit={asset_crit:.2f} × staleness={staleness:.2f}"
            )

            scores.append(PriorityScore(
                finding_id=finding.get("finding_id", ""),
                severity_score=severity_score,
                exploitability_score=exploitability,
                asset_criticality=asset_crit,
                staleness_score=staleness,
                total_score=total,
                priority_rank=rank,
                rationale=rationale,
            ))

        scores.sort(key=lambda s: s.total_score, reverse=True)
        return scores


class InstitutionalLearner:
    """Derives patterns from historical findings to adapt future testing.

    Analyzes the security memory to produce:

    * **Technique effectiveness** — which techniques have been most
      successful at finding issues
    * **Control strength** — which controls are consistently effective
      (few findings against them)
    * **Gap areas** — areas with persistent open findings
    * **Testing recommendations** — where to focus next
    """

    def learn(self, memory: SecurityMemory) -> dict[str, Any]:
        findings = memory.recall(kind="finding")
        test_results = memory.recall(kind="test_result")
        control_obs = memory.recall(kind="control_observation")

        # Technique effectiveness
        technique_counts: dict[str, int] = {}
        technique_findings: dict[str, int] = {}
        for f in findings:
            technique = f.detail.get("technique", "unknown")
            technique_counts[technique] = technique_counts.get(technique, 0) + 1

        for t in test_results:
            if not t.detail.get("passed", True):
                technique = t.detail.get("operation", "unknown")
                technique_findings[technique] = technique_findings.get(technique, 0) + 1

        # Control strength
        control_strength: dict[str, float] = {}
        for obs in control_obs:
            control = obs.detail.get("control", "unknown")
            control_strength[control] = obs.detail.get("effectiveness", 0.5)

        # Gap areas — surfaces with the most open findings
        surface_counts: dict[str, int] = {}
        for f in findings:
            surface = f.detail.get("surface", "unknown")
            surface_counts[surface] = surface_counts.get(surface, 0) + 1
        gap_areas = sorted(surface_counts.items(), key=lambda x: -x[1])

        # Testing recommendations
        recommendations: list[str] = []
        if gap_areas:
            top_gap = gap_areas[0]
            recommendations.append(
                f"Focus testing on {top_gap[0]!r} ({top_gap[1]} findings)"
            )
        if control_strength:
            weakest = min(control_strength.items(), key=lambda x: x[1])
            if weakest[1] < _WEAK_CONTROL_THRESHOLD:
                recommendations.append(
                    f"Strengthen control {weakest[0]!r} (effectiveness {weakest[1]:.2f})"
                )

        return {
            "technique_counts": technique_counts,
            "technique_findings": technique_findings,
            "control_strength": control_strength,
            "gap_areas": gap_areas,
            "test_result_total": len(test_results),
            "test_failures": sum(1 for t in test_results if not t.detail.get("passed", True)),
            "recommendations": recommendations,
        }


__all__ = [
    "SecurityMemoryEntry",
    "SecurityMemory",
    "PriorityScore",
    "VulnerabilityPrioritizer",
    "InstitutionalLearner",
]
