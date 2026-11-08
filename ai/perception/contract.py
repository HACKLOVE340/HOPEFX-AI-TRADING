# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Perception task contract: pluggable providers, validated outputs, typed refusal."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from ai.vision.contract import ImageInput


class PerceptionTask(str, Enum):
    VIDEO_UNDERSTANDING = "video_understanding"  # 3.8.05
    GESTURE = "gesture"  # 3.8.11
    FACIAL_EXPRESSION = "facial_expression"  # 3.8.12
    OBJECT_DETECTION = "object_detection"  # 3.8.16
    OCR = "ocr"  # 3.8.18
    TOXICITY = "toxicity"  # 3.10.15


class PerceptionUnavailable(RuntimeError):
    def __init__(self, task: PerceptionTask, reason: str) -> None:
        super().__init__(f"{task.value} unavailable: {reason}")
        self.task = task
        self.reason = reason


class PerceptionContractError(ValueError):
    """Invalid request, missing consent, or a provider output that breaks the contract."""


#: Fields a facial-expression result may never carry: expression, not identity.
IDENTITY_FIELDS = frozenset(
    {"identity", "person_id", "name", "face_id", "embedding", "face_embedding", "age", "gender", "ethnicity"}
)
EXPRESSIONS = ("neutral", "happy", "sad", "angry", "surprised", "fearful", "disgusted")
_MIN_CLIP_FRAMES = 2
TOXICITY_LABELS = ("toxic", "insult", "threat", "harassment", "hate", "sexual", "self_harm")


@dataclass(frozen=True)
class Label:
    label: str
    confidence: float
    box: tuple[float, float, float, float] | None = None  # x1, y1, x2, y2 in pixels
    start_s: float | None = None
    end_s: float | None = None
    text: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PerceptionRequest:
    task: PerceptionTask
    frames: tuple[ImageInput, ...] = ()
    text: str | None = None
    fps: float | None = None
    consent_obtained: bool = False  # required for FACIAL_EXPRESSION
    consent_reference: str = ""

    def validate(self) -> None:
        t = self.task
        if t is PerceptionTask.TOXICITY:
            if not (self.text and self.text.strip()) or self.frames:
                raise PerceptionContractError("toxicity takes text only")
            return
        if self.text is not None:
            raise PerceptionContractError(f"{t.value} takes frames, not text")
        if not self.frames:
            raise PerceptionContractError(f"{t.value} needs at least one frame")
        if t in (PerceptionTask.VIDEO_UNDERSTANDING, PerceptionTask.GESTURE) and (
            len(self.frames) < _MIN_CLIP_FRAMES or not self.fps or not math.isfinite(self.fps) or self.fps <= 0
        ):
            raise PerceptionContractError(f"{t.value} needs >= 2 frames and a positive fps")
        if t is PerceptionTask.FACIAL_EXPRESSION and not (self.consent_obtained and self.consent_reference.strip()):
            raise PerceptionContractError("facial expression requires explicit consent and a consent_reference")


@dataclass(frozen=True)
class PerceptionResult:
    task: PerceptionTask
    labels: tuple[Label, ...]
    provider: str
    model_id: str


class PerceptionProvider(Protocol):
    name: str
    model_id: str

    def supports(self, task: PerceptionTask) -> bool: ...

    def run(self, request: PerceptionRequest) -> Sequence[Label]: ...


def _check_label(req: PerceptionRequest, lab: Label) -> None:
    if not (isinstance(lab.confidence, (int, float)) and 0.0 <= lab.confidence <= 1.0):
        raise PerceptionContractError(f"confidence {lab.confidence!r} not in [0, 1]")
    t = req.task
    if lab.box is not None:
        h, w = req.frames[0].pixels.shape[:2]
        x1, y1, x2, y2 = lab.box
        if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
            raise PerceptionContractError(f"box {lab.box} outside the {w}x{h} frame")
    if t in (PerceptionTask.OBJECT_DETECTION,) and lab.box is None:
        raise PerceptionContractError("a detection needs a box")
    if t is PerceptionTask.OCR and (lab.text is None or lab.box is None):
        raise PerceptionContractError("an OCR result needs text and a box")
    if t in (PerceptionTask.VIDEO_UNDERSTANDING, PerceptionTask.GESTURE):
        dur = len(req.frames) / float(req.fps or 1)
        if lab.start_s is None or lab.end_s is None or not 0 <= lab.start_s <= lab.end_s <= dur + 1e-9:
            raise PerceptionContractError("a temporal label needs start_s <= end_s within the clip")
    if t is PerceptionTask.FACIAL_EXPRESSION:
        if lab.label not in EXPRESSIONS:
            raise PerceptionContractError(f"expression {lab.label!r} not in {EXPRESSIONS}")
        leaked = IDENTITY_FIELDS & set(lab.extra)
        if leaked:
            raise PerceptionContractError(f"identity fields refused: {sorted(leaked)}")
    if t is PerceptionTask.TOXICITY and lab.label not in TOXICITY_LABELS:
        raise PerceptionContractError(f"toxicity label {lab.label!r} not in {TOXICITY_LABELS}")


class PerceptionRegistry:
    """Providers by task. Empty by default: no model ships with this repository."""

    def __init__(self) -> None:
        self._providers: list[PerceptionProvider] = []

    def register(self, provider: PerceptionProvider) -> None:
        self._providers.append(provider)

    def provider_names(self) -> list[str]:
        """Names of registered providers. Empty means nothing can be perceived."""
        return [str(getattr(p, "name", type(p).__name__)) for p in self._providers]

    def run(self, request: PerceptionRequest) -> PerceptionResult:
        request.validate()
        for p in self._providers:
            if p.supports(request.task):
                labels = tuple(p.run(request))
                for lab in labels:
                    _check_label(request, lab)
                return PerceptionResult(request.task, labels, p.name, p.model_id)
        raise PerceptionUnavailable(
            request.task, "no provider with a model for this task is registered; nothing was inferred"
        )


_PROCESS_REGISTRY = PerceptionRegistry()


def process_registry() -> PerceptionRegistry:
    """The one process-wide registry. Empty by default: no model ships here."""
    return _PROCESS_REGISTRY
