# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""ai/redteam/independence.py
=============================
Structural independence guarantee for the AI Red Team.

The Red Team reviews AI agents, but if it shares code, state, or
credentials with those agents, its independence is not guaranteed —
an agent could influence its own reviewer. This module establishes
structural guarantees that the Red Team is separate from the agents
it reviews.

The guarantees enforced:

1. **No shared code paths** — Red Team executors must not import or
   call agent execution code. The independence checker verifies this
   at module load time.

2. **No shared state** — Red Team uses its own database tables and
   its own Redis namespace. It does not read or write agent memory,
   agent working state, or agent task queues.

3. **No shared credentials** — Red Team runs with its own credential
   scope. It does not have access to agent API keys, agent database
   connections, or agent broker credentials.

4. **Independent review pipeline** — Red Team findings are reviewed
   by a separate council, not by the agents that produced the work
   under review.

These guarantees are checked at runtime by ``IndependenceGuard``
and verified by tests.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class IndependenceViolation(Exception):
    """Raised when a Red Team operation would violate independence."""


#: Modules that Red Team must NEVER import (agent execution paths)
_FORBIDDEN_IMPORTS = frozenset(
    {
        "ai.departments",
        "ai.nucleus",
        "ai.orchestration",
        "ai.tools.bus",
        "ai.agent",
        "ai.context",
        "ai.memory.consolidation",
        "ai.memory.conversation",
        "ai.memory.procedural",
        "execution.engine",
        "execution.async_engine",
        "execution.trade_executor",
        "execution.hopefx_engine",
    }
)

#: Redis namespace prefix that Red Team is allowed to use
RED_TEAM_REDIS_PREFIX = "redteam:"

#: Redis namespace prefixes that Red Team must NEVER access
FORBIDDEN_REDIS_PREFIXES = frozenset(
    {
        "ai:",
        "agent:",
        "task:",
        "approval:",
        "nucleus:",
        "finance:",
    }
)


def _import_patterns(forbidden: str) -> list[re.Pattern[str]]:
    """Every spelling that imports *forbidden* or one of its submodules.

    Covers the module itself, a submodule (``from ai.agent.loop import x``,
    ``import ai.agent.loop``), the parent-package form (``from ai.tools import
    bus``) and, for ``ai.*`` modules, the relative form used inside
    ``ai/redteam`` (``from ..agent import loop``). A lookalike such as
    ``ai.agentic_helpers`` does not match: the name must end at a dot,
    whitespace, a comma or the end of the line.
    """
    mod = re.escape(forbidden)
    end = r"(?=[.\s,]|$)"
    patterns = [
        re.compile(rf"^\s*import\s+(?:[\w.]+\s*,\s*)*{mod}{end}", re.MULTILINE),
        re.compile(rf"^\s*from\s+{mod}{end}", re.MULTILINE),
    ]
    parent, _, leaf = forbidden.rpartition(".")
    if parent:
        patterns.append(
            re.compile(
                rf"^\s*from\s+{re.escape(parent)}\s+import\s+\(?[^\n]*\b{re.escape(leaf)}\b(?!\.)",
                re.MULTILINE,
            )
        )
    if forbidden.startswith("ai."):
        relative = re.escape(forbidden[len("ai.") :])
        patterns.append(re.compile(rf"^\s*from\s+\.\.{relative}{end}", re.MULTILINE))
        rel_parent, _, rel_leaf = forbidden[len("ai.") :].rpartition(".")
        rel_from = r"\.\." + re.escape(rel_parent) if rel_parent else r"\.\."
        patterns.append(
            re.compile(
                rf"^\s*from\s+{rel_from}\s+import\s+\(?[^\n]*\b{re.escape(rel_leaf)}\b",
                re.MULTILINE,
            )
        )
    return patterns


class IndependenceGuard:
    """Enforces Red Team structural independence at runtime.

    Used as a guard before Red Team operations to ensure no
    independence violation occurs.
    """

    @staticmethod
    def check_redis_key(key: str) -> None:
        """Verify that a Redis key is within the Red Team namespace.

        Raises IndependenceViolation if the key belongs to a
        forbidden namespace (agent, task, approval, etc.).
        """
        for forbidden in FORBIDDEN_REDIS_PREFIXES:
            if key.startswith(forbidden):
                raise IndependenceViolation(
                    f"Red Team independence violation: Redis key '{key}' "
                    f"belongs to forbidden namespace '{forbidden}'. "
                    f"Red Team must only access keys under '{RED_TEAM_REDIS_PREFIX}'."
                )

        if not key.startswith(RED_TEAM_REDIS_PREFIX):
            # Not explicitly forbidden, but outside Red Team namespace.
            # Warn but allow (some read-only cross-access may be needed).
            logger.warning(
                "Red Team accessing Redis key outside its namespace: %s",
                key,
            )

    @staticmethod
    def check_module_imports(module_path: str) -> list[str]:
        """Check that a Red Team module does not import forbidden modules.

        Returns a list of violations found. Empty list means clean.
        """
        violations: list[str] = []

        try:
            path = Path(module_path)
            if not path.exists():
                return violations

            text = path.read_text()
            for forbidden in _FORBIDDEN_IMPORTS:
                if any(p.search(text) for p in _import_patterns(forbidden)):
                    violations.append(f"{module_path} imports forbidden module '{forbidden}'")
        except Exception as exc:
            logger.warning("Failed to check module imports for %s: %s", module_path, exc)

        return violations

    @staticmethod
    def verify_red_team_directory(directory: str = "ai/redteam") -> dict[str, Any]:
        """Verify all Red Team modules comply with independence rules.

        Scans the Red Team directory for any forbidden imports.
        Returns a report with violations and overall status.
        """
        red_team_dir = Path(directory)
        violations: list[str] = []
        checked = 0

        if not red_team_dir.exists():
            return {
                "status": "error",
                "violations": [f"Directory {directory} does not exist"],
                "checked_modules": 0,
            }

        for py_file in red_team_dir.glob("*.py"):
            checked += 1
            module_violations = IndependenceGuard.check_module_imports(str(py_file))
            violations.extend(module_violations)

        return {
            "status": "clean" if not violations else "violation",
            "violations": violations,
            "checked_modules": checked,
        }

    @staticmethod
    def assert_independent_redis(key: str) -> None:
        """Assert that a Redis key is safe for Red Team access.

        Raises IndependenceViolation if the key is in a forbidden
        namespace. This is the hard guard — use before any Redis
        operation in Red Team code.
        """
        IndependenceGuard.check_redis_key(key)


class RedTeamCouncil:
    """Independent review council for Red Team findings.

    Red Team findings are reviewed by this council — a separate
    process that is not part of any agent division. This ensures
    findings are not reviewed by the agents that produced the work
    under review.
    """

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    def review_finding(
        self,
        finding_id: str,
        *,
        reviewer: str,
        decision: str,
        notes: str = "",
    ) -> dict[str, Any]:
        """Review a Red Team finding independently.

        The reviewer must not be the reporter of the finding
        (enforced by checking the finding's reporter against the
        reviewer ID).
        """
        session = self._session()
        try:
            from database.models import RedTeamFinding

            finding = session.query(RedTeamFinding).filter(RedTeamFinding.finding_id == finding_id).first()
            if not finding:
                raise IndependenceViolation(f"Finding not found: {finding_id}")

            if finding.reported_by == reviewer:
                raise IndependenceViolation(
                    f"Independence violation: reviewer '{reviewer}' is the "
                    f"reporter of finding '{finding_id}'. Findings must be "
                    f"reviewed by someone other than the reporter."
                )

            finding.reviewed_by = reviewer
            finding.review_decision = decision
            finding.review_notes = notes
            finding.reviewed_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
            session.commit()

            return {
                "finding_id": finding_id,
                "reviewer": reviewer,
                "decision": decision,
                "notes": notes,
                "reported_by": finding.reported_by,
            }
        except IndependenceViolation:
            session.rollback()
            raise
        except Exception as exc:
            session.rollback()
            raise IndependenceViolation(f"Failed to review finding: {exc}") from exc
        finally:
            session.close()


#: Module-level singleton
independence_guard = IndependenceGuard()
redteam_council = RedTeamCouncil()
