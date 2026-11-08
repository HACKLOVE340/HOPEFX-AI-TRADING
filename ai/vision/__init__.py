# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Computer vision (domain 21): contract, model-free analysis, gateway-backed description. No fabricated detections."""

from ai.vision.contract import (
    BoundingBox,
    CapabilityUnavailable,
    Classification,
    Detection,
    ImageInput,
    ModelDescription,
    OCRResult,
    VisionError,
    VisionProvider,
)
from ai.vision.providers import GatewayVisionProvider, LocalStatsProvider
from ai.vision.stats import (
    ChartImageCheck,
    ImageStatistics,
    check_chart_image,
    find_duplicates,
    hamming_distance,
    image_statistics,
    perceptual_hash,
)

__all__ = [
    "BoundingBox",
    "CapabilityUnavailable",
    "ChartImageCheck",
    "Classification",
    "Detection",
    "GatewayVisionProvider",
    "ImageInput",
    "ImageStatistics",
    "LocalStatsProvider",
    "ModelDescription",
    "OCRResult",
    "VisionError",
    "VisionProvider",
    "check_chart_image",
    "find_duplicates",
    "hamming_distance",
    "image_statistics",
    "perceptual_hash",
]
