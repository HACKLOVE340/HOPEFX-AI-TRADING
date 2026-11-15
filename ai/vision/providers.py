# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Vision providers. One is model-free and local; one routes through the AI gateway or refuses."""

from __future__ import annotations

import base64
import io
from typing import Any

from ai.vision.contract import (
    CapabilityUnavailable,
    Classification,
    Detection,
    ImageInput,
    ModelDescription,
    OCRResult,
)
from ai.vision.stats import check_chart_image


class LocalStatsProvider:
    """No model. Its only classification is a sanity verdict on a chart screenshot; it never detects or reads text."""

    name = "local_stats"

    def capabilities(self) -> frozenset[str]:
        return frozenset({"chart_image_check"})

    def detect(self, image: ImageInput) -> list[Detection]:
        raise CapabilityUnavailable("detect", "object detection needs a trained model; none is installed")

    def read_text(self, image: ImageInput) -> list[OCRResult]:
        raise CapabilityUnavailable("read_text", "OCR needs an OCR engine or vision model; none is installed")

    def describe(self, image: ImageInput, prompt: str) -> ModelDescription:
        raise CapabilityUnavailable("describe", "no model behind the local statistics provider")

    def classify(self, image: ImageInput) -> list[Classification]:
        """'usable_chart_image' or 'unusable_chart_image'. Confidence 1.0 means a rule fired, not a model score."""
        check = check_chart_image(image)
        label = "usable_chart_image" if check.ok else "unusable_chart_image"
        return [Classification(label, 1.0, self.name, image.sha256)]


class GatewayVisionProvider:
    """Describes images through ``ai.gateway`` role ``vision`` when a sighted route exists; otherwise refuses.

    Output is free text marked ``model_generated``. It never converts that text into boxes or
    labels: structured detection from prose would be fabrication.
    """

    name = "gateway_vision"

    def __init__(self, client: Any | None = None, *, operator: str = "vision") -> None:
        self._client = client
        self._operator = operator

    def unavailable_reason(self) -> str | None:
        if self._client is None:
            return "no gateway client configured"
        try:
            reachable = set(self._client.available_providers())
        except Exception as exc:
            return f"gateway availability unreadable ({exc})"
        if not reachable:
            return "no reachable gateway provider"
        providers = getattr(self._client, "_providers", None)
        if providers is not None and not any(
            getattr(p, "supports_images", False) for k, p in providers.items() if k in reachable
        ):
            return "no reachable gateway provider accepts images"
        return None

    def capabilities(self) -> frozenset[str]:
        return frozenset({"describe"}) if self.unavailable_reason() is None else frozenset()

    def detect(self, image: ImageInput) -> list[Detection]:
        raise CapabilityUnavailable("detect", "free-text model output is not converted into detections")

    def classify(self, image: ImageInput) -> list[Classification]:
        raise CapabilityUnavailable("classify", "free-text model output is not converted into classifications")

    def read_text(self, image: ImageInput) -> list[OCRResult]:
        raise CapabilityUnavailable("read_text", "no OCR confidence is available from a general vision model")

    def describe(self, image: ImageInput, prompt: str) -> ModelDescription:
        reason = self.unavailable_reason()
        if reason is not None:
            raise CapabilityUnavailable("describe", reason)
        if self._client is None:
            raise CapabilityUnavailable("describe", "no gateway client configured")
        try:
            from PIL import Image
        except ImportError as exc:
            raise CapabilityUnavailable("describe", "Pillow is required to encode the image") from exc
        from ai.gateway.client import ImageRef, ModelRequest

        buf = io.BytesIO()
        Image.fromarray(image.pixels).save(buf, format="PNG")
        ref = ImageRef("image/png", base64.b64encode(buf.getvalue()).decode("ascii"))
        request = ModelRequest(role="vision", prompt=prompt, images=(ref,))
        resp = self._client.call_sync(request, operator=self._operator)
        return ModelDescription(resp.text, resp.provider, resp.model, image.sha256)
