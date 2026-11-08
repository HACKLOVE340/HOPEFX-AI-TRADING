# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Experience-to-skill learning. Owner spec §4.11.

Turns VERIFIED experience events (read-only, from
``ai.learning.experience_store``) into CANDIDATE procedural skills. A candidate
is evaluated on held-out tasks by a pluggable evaluator, must be approved by
someone other than its proposer, and never inherits the permissions of the
agent that executed the experience: its permissions are declared explicitly and
must be a subset of what the approver grants. Rejected and failed candidates
are kept, with reasons. Nothing here executes a skill or reaches trading.
"""

from ai.skills_learning.skills import (
    APPROVED,
    CANDIDATE,
    EVALUATED,
    REJECTED,
    RETIRED,
    EvaluationReport,
    ExperienceReader,
    Skill,
    SkillLearningRefused,
    SkillRegistry,
    is_verified,
)

__all__ = [
    "APPROVED",
    "CANDIDATE",
    "EVALUATED",
    "REJECTED",
    "RETIRED",
    "EvaluationReport",
    "ExperienceReader",
    "Skill",
    "SkillLearningRefused",
    "SkillRegistry",
    "is_verified",
]
