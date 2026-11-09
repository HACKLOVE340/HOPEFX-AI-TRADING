# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (image-geometry and threshold constants are named by their parameters/docstrings)
"""Model-free image analysis: statistics, chart-screenshot sanity checks, perceptual hash."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ai.vision.contract import ImageInput, VisionError


def to_gray(pixels: np.ndarray) -> np.ndarray:
    """float64 luma in [0, 255]. Alpha is ignored."""
    a = pixels.astype(np.float64)
    if a.ndim == 2:
        return a
    if a.shape[2] == 1:
        return a[:, :, 0]
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


@dataclass(frozen=True)
class ImageStatistics:
    width: int
    height: int
    channels: int
    mean: float
    std: float
    minimum: int
    maximum: int
    entropy_bits: float
    edge_density: float  # mean absolute luma gradient, 0..255
    unique_gray_levels: int
    dark_fraction: float  # luma < 16
    bright_fraction: float  # luma > 239


def image_statistics(image: ImageInput) -> ImageStatistics:
    g = to_gray(image.pixels)
    hist = np.bincount(np.clip(g, 0, 255).astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    p = hist[hist > 0] / hist.sum()
    # ImageInput guarantees at least one pixel; diff is only taken with >1 column/row, so it is never empty.
    # guarded by shape
    gx = np.abs(np.diff(g, axis=1)).mean() if g.shape[1] > 1 else 0.0  # healer: ignore
    # guarded by shape
    gy = np.abs(np.diff(g, axis=0)).mean() if g.shape[0] > 1 else 0.0  # healer: ignore
    return ImageStatistics(
        width=image.width,
        height=image.height,
        channels=image.channels,
        mean=float(g.mean()),
        std=float(g.std()),
        minimum=int(image.pixels.min()),
        maximum=int(image.pixels.max()),
        # p is the non-zero histogram bins, so log2 is finite
        entropy_bits=float(-(p * np.log2(p)).sum()),  # healer: ignore
        edge_density=float((gx + gy) / 2.0),
        # boolean count
        unique_gray_levels=int((hist > 0).sum()),  # healer: ignore
        # image has >= 1 pixel
        dark_fraction=float((g < 16).mean()),  # healer: ignore
        # image has >= 1 pixel
        bright_fraction=float((g > 239).mean()),  # healer: ignore
    )


@dataclass(frozen=True)
class ChartImageCheck:
    ok: bool
    issues: tuple[str, ...]
    stats: ImageStatistics


def check_chart_image(
    image: ImageInput, *, min_side: int = 64, min_std: float = 3.0, min_edge_density: float = 0.25
) -> ChartImageCheck:
    """Flag a screenshot that cannot be a usable chart. Absence of issues is NOT proof it is a chart."""
    s = image_statistics(image)
    issues: list[str] = []
    if min(s.width, s.height) < min_side:
        issues.append("too_small")
    if s.std < min_std or s.unique_gray_levels <= 2:
        issues.append("blank_or_uniform")
    elif s.edge_density < min_edge_density:
        issues.append("no_structure")
    if s.dark_fraction > 0.98:
        issues.append("all_black")
    if s.bright_fraction > 0.98:
        issues.append("all_white")
    # A truncated or half-decoded capture: real content on top, constant fill below.
    g = to_gray(image.pixels)
    if g.shape[0] >= 8 and s.std >= min_std:
        content_rows = np.flatnonzero(g.std(axis=1) > 0.5)
        if content_rows.size and content_rows[-1] < g.shape[0] * 0.6:
            tail = g[content_rows[-1] + 1 :]
            if tail.size and tail.std() < 0.5:
                issues.append("truncated_tail")
    return ChartImageCheck(ok=not issues, issues=tuple(issues), stats=s)


def _block_resize(g: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    """Area-average resize using index bins; no PIL needed."""
    h, w = g.shape
    ys = np.linspace(0, h, out_h + 1).astype(int)
    xs = np.linspace(0, w, out_w + 1).astype(int)
    out = np.empty((out_h, out_w))
    for i in range(out_h):
        for j in range(out_w):
            y1 = max(ys[i + 1], ys[i] + 1)
            x1 = max(xs[j + 1], xs[j] + 1)
            # y1 > ys[i], x1 > xs[j] (max(.., +1)); ys[i] < h
            out[i, j] = g[ys[i] : y1, xs[j] : x1].mean()  # healer: ignore
    return out


def perceptual_hash(image: ImageInput) -> int:
    """64-bit difference hash. Robust to rescale and mild noise; not to crops or rotation."""
    small = _block_resize(to_gray(image.pixels), 8, 9)
    # A dead-band stops flat regions (ties) flipping bits on sensor noise.
    bits = ((small[:, 1:] - small[:, :-1]) > 2.0).ravel()
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def find_duplicates(images: list[ImageInput], *, max_distance: int = 6) -> list[tuple[int, int, int]]:
    """Index pairs (i, j, distance) of visually near-identical images, i < j."""
    if max_distance < 0:
        raise VisionError("max_distance must be >= 0")
    hashes = [perceptual_hash(im) for im in images]
    out = []
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            d = hamming_distance(hashes[i], hashes[j])
            if d <= max_distance:
                out.append((i, j, d))
    return out
