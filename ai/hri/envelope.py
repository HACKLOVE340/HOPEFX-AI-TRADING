# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (image-geometry and threshold constants are named by their parameters/docstrings)
"""Speed / zone safety envelope checker. Fail-closed: a missing or non-finite value is a violation."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Zone:
    """Axis-aligned box in the device frame (metres)."""

    name: str
    lo: tuple[float, float, float]
    hi: tuple[float, float, float]
    forbidden: bool = False  # True: no motion target may lie inside
    speed_limit: float | None = None  # m/s cap while the target is inside

    def __post_init__(self) -> None:
        if any(not math.isfinite(v) for v in (*self.lo, *self.hi)) or any(
            a > b for a, b in zip(self.lo, self.hi, strict=True)
        ):
            raise ValueError(f"zone {self.name!r} has invalid bounds")

    def contains(self, p: tuple[float, float, float]) -> bool:
        return all(a <= v <= b for a, v, b in zip(self.lo, p, self.hi, strict=True))


@dataclass(frozen=True)
class MotionRequest:
    speed: float | None  # m/s
    target: tuple[float, float, float] | None
    human_distance: float | None = None  # metres to nearest person; None = not sensed


@dataclass(frozen=True)
class EnvelopeResult:
    ok: bool
    violations: tuple[str, ...]


@dataclass(frozen=True)
class SafetyEnvelope:
    max_speed: float
    workspace: Zone  # the target must lie inside this
    zones: tuple[Zone, ...] = field(default_factory=tuple)
    min_human_distance: float = 0.5
    near_human_distance: float = 1.5  # inside this, speed is capped
    near_human_speed: float = 0.25
    require_human_sensing: bool = True

    def __post_init__(self) -> None:
        for v in (self.max_speed, self.min_human_distance, self.near_human_distance, self.near_human_speed):
            if not math.isfinite(v) or v <= 0:
                raise ValueError("envelope limits must be positive and finite")
        if self.near_human_speed > self.max_speed or self.near_human_distance < self.min_human_distance:
            raise ValueError("near-human limits must be stricter than the general limits")

    def check(self, req: MotionRequest) -> EnvelopeResult:
        v: list[str] = []
        speed = req.speed
        if speed is None or not math.isfinite(speed) or speed < 0:
            v.append("speed_missing_or_invalid")
            speed = None
        elif speed > self.max_speed:
            v.append(f"speed_over_max({speed:g}>{self.max_speed:g})")
        target = req.target
        if target is None or len(target) != 3 or not all(math.isfinite(c) for c in target):
            v.append("target_missing_or_invalid")
        else:
            if not self.workspace.contains(target):
                v.append("target_outside_workspace")
            for z in self.zones:
                if z.contains(target):
                    if z.forbidden:
                        v.append(f"target_in_forbidden_zone({z.name})")
                    elif z.speed_limit is not None and speed is not None and speed > z.speed_limit:
                        v.append(f"speed_over_zone_limit({z.name})")
        hd = req.human_distance
        if hd is None or not math.isfinite(hd) or hd < 0:
            if self.require_human_sensing:
                v.append("human_distance_unknown")
        elif hd < self.min_human_distance:
            v.append("human_too_close")
        elif hd < self.near_human_distance and speed is not None and speed > self.near_human_speed:
            v.append("speed_over_near_human_limit")
        return EnvelopeResult(not v, tuple(v))
