# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A distillation PLAN: what would be distilled from whom, and who approved it.

Validation only. `to_approved_job` emits a record shaped like
`ai.gateway.gpu_launcher.ApprovedJob` (field-for-field, checked by a test --
`ml` may not import `ai`); it starts nothing, and the launcher still needs
`TIER_LAUNCHER_ENABLED=true`, a registered model and a fitting host.

Logit-level distillation needs the SAME tokenizer (the Qwen3 family shares one,
vocab 151,936, from 4B to 235B); across families only text-level distillation
is possible. Only Apache-2.0 / MIT open-weight teachers are eligible; hosted-API
outputs are refused as teacher sources.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ml.governed_training.contract import DatasetNotTrainable
from ml.training_clearance import can_train

ALLOWED_LICENCES: frozenset[str] = frozenset({"apache-2.0", "mit"})
MODES: tuple[str, ...] = ("logit", "text")
STUDENT_TIERS: tuple[str, ...] = ("S", "M", "L")  # XL is never a student
_REVISION = re.compile(r"[0-9a-f]{7,64}")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_HOSTED_OWNERS = frozenset({"anthropic", "claude", "openai"})
_HOSTED_NAMES = re.compile(r"(^|[-_.])(claude|gpt-?[345])", re.IGNORECASE)


class PlanError(ValueError):
    """The plan is refused; nothing was started."""


@dataclass(frozen=True)
class TokenizerInfo:
    sha256: str  # hash of the tokenizer files (vocab + merges + special tokens)
    vocab_size: int


@dataclass(frozen=True)
class ApprovedJobSpec:
    """Same fields, in the same order, as `ai.gateway.gpu_launcher.ApprovedJob`."""

    job_id: str
    model_id: str
    kind: str
    plan_digest: str
    proposer: str
    approver: str
    budget_cap: float


def check_teacher_source(repo: str, source_kind: str) -> None:
    r"""Refuse hosted-API / non-weights teachers. Shared by the plan and the dataset builder.

    Whole vendors are refused by owner name (so \`openai/gpt-oss-*\`, which is open
    weights, is refused too until the owner decides to carve it out).
    """
    repo = repo or ""
    if source_kind != "open_weights":
        raise PlanError("teacher must be open weights; hosted-API outputs are refused as a teacher source")
    if "://" in repo or repo.startswith("api.") or not _REPO.fullmatch(repo):
        raise PlanError("teacher repo must be an owner/name weights repository, not a URL or hosted API")
    owner, _, name = repo.partition("/")
    if owner.lower() in _HOSTED_OWNERS or _HOSTED_NAMES.search(name):
        raise PlanError("teacher repo belongs to a hosted-API vendor or model; refused as a teacher source")


def normalise_licence(licence: str) -> str:
    return re.sub(r"\s+", "-", (licence or "").strip().lower())


@dataclass(frozen=True)
class DistillPlan:
    plan_id: str
    teacher_repo: str
    teacher_revision: str
    teacher_licence: str
    student_model_id: str
    student_tier: str
    mode: str
    prompt_set_id: str
    data_assets: tuple[tuple[str, Any], ...]  # (dataset id, ai.knowledge Asset)
    budget_cap: float
    proposer: str
    approver: str
    teacher_source_kind: str  # required, no default: say "open_weights" explicitly
    #: `distillation_eligible` from the model manifest when one exists. None = no manifest:
    #: the licence allowlist alone decides. True can never widen the allowlist.
    teacher_distillation_eligible: bool | None = None
    teacher_tokenizer: TokenizerInfo | None = None
    student_tokenizer: TokenizerInfo | None = None

    def validate(self) -> None:
        if not self.plan_id.strip() or not self.prompt_set_id.strip() or not self.student_model_id.strip():
            raise PlanError("plan_id, prompt_set_id and student_model_id are required")
        self._validate_teacher()
        if self.mode not in MODES:
            raise PlanError(f"mode must be one of {MODES}")
        if self.student_tier not in STUDENT_TIERS:
            raise PlanError(f"student tier must be one of {STUDENT_TIERS}")
        if self.mode == "logit":
            self._validate_tokenizers()
        self._validate_data()
        cap = self.budget_cap
        if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not math.isfinite(cap) or cap <= 0:
            raise PlanError("budget cap missing or not a finite positive number")
        approver = (self.approver or "").strip()
        if not approver or approver == (self.proposer or "").strip() or not (self.proposer or "").strip():
            raise PlanError("approver must be a named person other than the proposer")

    def _validate_teacher(self) -> None:
        check_teacher_source(self.teacher_repo, self.teacher_source_kind)
        if not _REVISION.fullmatch(self.teacher_revision or ""):
            raise PlanError("teacher revision must be a pinned hex commit, not a branch or tag")
        if normalise_licence(self.teacher_licence) not in ALLOWED_LICENCES:
            raise PlanError(f"teacher licence {self.teacher_licence!r} is not allowlisted {sorted(ALLOWED_LICENCES)}")
        if self.teacher_distillation_eligible is False:
            raise PlanError("manifest says the teacher is not distillation eligible")

    def _validate_tokenizers(self) -> None:
        t, s = self.teacher_tokenizer, self.student_tokenizer
        if t is None or s is None:
            raise PlanError("logit mode needs teacher and student tokenizer info")
        if not t.sha256 or not s.sha256:
            raise PlanError("tokenizer hash missing")
        if t.vocab_size != s.vocab_size or t.vocab_size <= 0:
            raise PlanError(f"vocab size mismatch ({t.vocab_size} vs {s.vocab_size}): logit distillation refused")
        if t.sha256 != s.sha256:
            raise PlanError("tokenizer hash mismatch: logit distillation refused; use text mode across families")

    def _validate_data(self) -> None:
        if not self.data_assets:
            raise PlanError("at least one dataset asset is required")
        ids = [d for d, _ in self.data_assets]
        if any(not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise PlanError("dataset ids must be non-empty and unique")
        refused = [d for d, a in self.data_assets if not can_train(a)]
        if refused:
            raise DatasetNotTrainable(f"not permitted for training (can_train is False): {', '.join(refused)}")

    def digest(self) -> str:
        body: dict[str, Any] = {
            "plan_id": self.plan_id,
            "teacher": [self.teacher_repo, self.teacher_revision, normalise_licence(self.teacher_licence)],
            "student": [self.student_model_id, self.student_tier],
            "mode": self.mode,
            "prompt_set_id": self.prompt_set_id,
            "data": sorted((d, getattr(a, "sha256", "")) for d, a in self.data_assets),
            "budget_cap": self.budget_cap,
            "tokenizers": [
                [t.sha256, t.vocab_size] if t else None for t in (self.teacher_tokenizer, self.student_tokenizer)
            ],
        }
        return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def to_approved_job(plan: DistillPlan) -> ApprovedJobSpec:
    """Validate, then describe the job. Starts nothing."""
    plan.validate()
    digest = plan.digest()
    return ApprovedJobSpec(
        job_id=f"distill-{plan.plan_id}-{digest[:12]}",
        model_id=plan.student_model_id,
        kind=f"distill-{plan.mode}",
        plan_digest=digest,
        proposer=plan.proposer,
        approver=plan.approver,
        budget_cap=float(plan.budget_cap),
    )


__all__: Sequence[str] = [
    "ALLOWED_LICENCES",
    "ApprovedJobSpec",
    "DistillPlan",
    "PlanError",
    "TokenizerInfo",
    "check_teacher_source",
    "normalise_licence",
    "to_approved_job",
]
