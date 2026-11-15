# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Multi-object tracking (3.8.17): IoU association + constant-velocity Kalman filter.

Input is per-frame boxes (x1, y1, x2, y2) from any detector or a caller.
Each track keeps a Kalman state over (cx, cy, w, h, vx, vy). Detections are
matched to predicted boxes greedily by IoU above ``iou_threshold``; unmatched
detections start tracks, tracks unmatched for ``max_missed`` frames end.
Track ids never get reused. No detector ships here (see 3.8.16).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

Box = tuple[float, float, float, float]


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _to_z(b: Box) -> np.ndarray:
    return np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0], b[3] - b[1]], float)


def _to_box(x: np.ndarray) -> Box:
    cx, cy, w, h = x[:4]
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


_F = np.eye(6)
_F[0, 4] = _F[1, 5] = 1.0
_H = np.eye(4, 6)


@dataclass
class Track:
    track_id: int
    x: np.ndarray
    P: np.ndarray
    missed: int = 0
    hits: int = 1
    history: list[tuple[int, Box]] = field(default_factory=list)

    @property
    def box(self) -> Box:
        return _to_box(self.x)


class IouKalmanTracker:
    def __init__(self, *, iou_threshold: float = 0.3, max_missed: int = 3, q: float = 1.0, r: float = 1.0) -> None:
        if not 0 < iou_threshold < 1:
            raise ValueError("iou_threshold must be in (0, 1)")
        self.iou_threshold = iou_threshold
        self.max_missed = max_missed
        self.Q = np.eye(6) * q
        self.R = np.eye(4) * r
        self.tracks: list[Track] = []
        self.finished: list[Track] = []
        self._next_id = 1
        self._frame = -1

    def step(self, detections: Sequence[Box]) -> list[tuple[int, Box]]:
        self._frame += 1
        for t in self.tracks:  # predict
            t.x = _F @ t.x
            t.P = _F @ t.P @ _F.T + self.Q
        pairs = sorted(
            ((iou(t.box, d), ti, di) for ti, t in enumerate(self.tracks) for di, d in enumerate(detections)),
            reverse=True,
        )
        used_t, used_d = set(), set()
        for score, ti, di in pairs:
            if score < self.iou_threshold or ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            t = self.tracks[ti]
            y = _to_z(detections[di]) - _H @ t.x
            S = _H @ t.P @ _H.T + self.R
            K = t.P @ _H.T @ np.linalg.inv(S)
            t.x = t.x + K @ y
            t.P = (np.eye(6) - K @ _H) @ t.P
            t.missed = 0
            t.hits += 1
        for ti, t in enumerate(self.tracks):
            if ti not in used_t:
                t.missed += 1
        for di, d in enumerate(detections):
            if di not in used_d:
                x = np.concatenate([_to_z(d), [0.0, 0.0]])
                self.tracks.append(Track(self._next_id, x, np.eye(6) * 10.0))
                self._next_id += 1
        alive: list[Track] = []
        for t in self.tracks:
            (self.finished if t.missed > self.max_missed else alive).append(t)
        self.tracks = alive
        out = [(t.track_id, t.box) for t in self.tracks if t.missed == 0]
        for t in self.tracks:
            if t.missed == 0:
                t.history.append((self._frame, t.box))
        return out
