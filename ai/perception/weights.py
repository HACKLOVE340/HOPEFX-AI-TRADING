# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Pinned, hash-verified model weights and datasets for perception providers.

Weights are never committed. Each entry pins a download URL, its sha256, its size
and its licence. ``locate`` returns a cached file only if its sha256 matches the pin;
``fetch`` downloads into the cache and refuses (deleting the partial file) on any
mismatch. Nothing here unpickles anything: the formats pinned are ONNX and CSV.

Cache directory: ``HOPEFX_MODEL_CACHE`` if set, else ``<repo>/.cache/hopefx-models``
(gitignored), so the lookup does not depend on which user or ``$HOME`` runs the process.

Every entry, and every model bundled inside a pip wheel (``BUNDLED``), records its
source URL, sha256 and licence as checked on the official page (2026-11-09). An entry
with ``needs_review`` set has a licence that does not clearly cover this use.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)


class WeightsUnavailable(RuntimeError):
    """A pinned artifact is absent from the cache or failed verification."""


@dataclass(frozen=True)
class PinnedArtifact:
    name: str
    url: str
    sha256: str
    size: int
    licence: str
    note: str = ""
    licence_source: str = ""
    needs_review: str = ""


PINS: dict[str, PinnedArtifact] = {
    p.name: p
    for p in (
        PinnedArtifact(
            name="yolox_nano.onnx",
            url="https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
            sha256="c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d",  # pragma: allowlist secret
            size=3659407,
            licence="Apache-2.0 (Megvii-BaseDetection/YOLOX)",
            note="COCO-80 detector, 416x416 input, ONNX opset 11",
            licence_source="https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE",
        ),
        PinnedArtifact(
            name="davidson_labeled_data.csv",
            url=(
                "https://raw.githubusercontent.com/t-davidson/hate-speech-and-offensive-language/"
                "master/data/labeled_data.csv"
            ),
            sha256="fcb8bc7c68120ae4af04a5b9acd58585513ede11e1548ebf36a5c2040b6f6281",  # pragma: allowlist secret
            size=2546446,
            licence="MIT (t-davidson/hate-speech-and-offensive-language); tweets are third-party text",
            note="24,783 crowd-labelled tweets: hate_speech / offensive_language / neither",
            licence_source="https://github.com/t-davidson/hate-speech-and-offensive-language",
            needs_review=(
                "MIT covers the repository; the tweet text is third-party content under X/Twitter terms, "
                "and the authors ask for citation. Confirm use for training a platform classifier."
            ),
        ),
        PinnedArtifact(
            name="silero_vad.onnx",
            url=(
                "https://raw.githubusercontent.com/snakers4/silero-vad/"
                "446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4/src/silero_vad/data/silero_vad.onnx"
            ),
            sha256="f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",  # pragma: allowlist secret
            size=2204103,
            licence="MIT (snakers4/silero-vad, LICENSE read at source 2026-11-30)",
            note="Silero VAD v5, 16 kHz, 512-sample chunks + 64 context; candidate beside the energy detector",
            licence_source="https://github.com/snakers4/silero-vad/blob/446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4/LICENSE",
        ),
        PinnedArtifact(
            name="smart-turn-v3.2-cpu.onnx",
            url=(
                "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/"
                "f766f81d3cfdf7737ac64aad813d91bbfd56bf93/smart-turn-v3.2-cpu.onnx"
            ),
            sha256="2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f",  # pragma: allowlist secret
            size=8679182,
            licence="BSD-2-Clause (pipecat-ai/smart-turn-v3 card; github.com/pipecat-ai/smart-turn LICENSE, Daily)",
            note="smart-turn v3.2 int8 CPU: end-of-turn P(complete) from the last 8 s, Whisper log-mel 80x800",
            licence_source="https://github.com/pipecat-ai/smart-turn/blob/main/LICENSE",
        ),
    )
}


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE = REPO_ROOT / ".cache" / "hopefx-models"


@dataclass(frozen=True)
class BundledModel:
    """A model shipped inside a pip wheel: recorded for provenance, not downloaded by us."""

    package: str
    path: str
    sha256: str
    source: str
    licence: str
    licence_source: str
    needs_review: str = ""


_RAPID = ("rapidocr-onnxruntime==1.4.4", "https://github.com/RapidAI/RapidOCR")
_RAPID_LIC = "Apache-2.0 (RapidOCR code; converted PaddleOCR PP-OCR weights, Apache-2.0, Baidu)"
_MP = ("mediapipe==0.10.21", "https://github.com/google-ai-edge/mediapipe")
# fmt: off
_RAPID_FILES = (
    ("ch_PP-OCRv4_det_infer.onnx",
     "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9"),  # pragma: allowlist secret
    ("ch_PP-OCRv4_rec_infer.onnx",
     "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b"),  # pragma: allowlist secret
    ("ch_ppocr_mobile_v2.0_cls_infer.onnx",
     "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c"),  # pragma: allowlist secret
)
_MP_FILES = (
    ("palm_detection/palm_detection_full.tflite",
     "1b14e9422c6ad006cde6581a46c8b90dd573c07ab7f3934b5589e7cea3f89a54"),  # pragma: allowlist secret
    ("hand_landmark/hand_landmark_full.tflite",
     "11c272b891e1a99ab034208e23937a8008388cf11ed2a9d776ed3d01d0ba00e3"),  # pragma: allowlist secret
    ("face_landmark/face_landmark.tflite",
     "1055cb9d4a9ca8b8c688902a3a5194311138ba256bcc94e336d8373a5f30c814"),  # pragma: allowlist secret
    ("face_detection/face_detection_short_range.tflite",
     "bbff11cebd1eb27a1e004cae0b0e63ec8c551cbf34a4451148b4908b8db3eca8"),  # pragma: allowlist secret
)
# fmt: on
BUNDLED: tuple[BundledModel, ...] = (
    *(
        BundledModel(
            _RAPID[0],
            f"rapidocr_onnxruntime/models/{f}",
            h,
            _RAPID[1],
            _RAPID_LIC,
            "https://github.com/PaddlePaddle/PaddleOCR",
        )
        for f, h in _RAPID_FILES
    ),
    *(
        BundledModel(_MP[0], f"mediapipe/modules/{f}", h, _MP[1], "Apache-2.0 (google-ai-edge/mediapipe)", _MP[1])
        for f, h in _MP_FILES
    ),
)


def cache_dir() -> Path:
    """``HOPEFX_MODEL_CACHE`` when set (override), else the repo-relative gitignored cache."""
    override = os.getenv("HOPEFX_MODEL_CACHE", "").strip()
    return Path(override) if override else DEFAULT_CACHE


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def locate(name: str, directory: Path | None = None) -> Path:
    """The verified cached path, or ``WeightsUnavailable``. Never downloads."""
    pin = PINS.get(name)
    if pin is None:
        raise WeightsUnavailable(f"{name} is not a pinned artifact")
    path = (directory or cache_dir()) / name
    if not path.is_file():
        raise WeightsUnavailable(f"{name} not in cache {path.parent}; run scripts/fetch_perception_weights.py")
    digest = _sha256(path)
    if digest != pin.sha256:
        raise WeightsUnavailable(f"{name} sha256 {digest} != pinned {pin.sha256}; refusing to load")
    return path


Opener = Callable[[str, float, int], bytes]
"""``opener(url, timeout, max_bytes) -> bytes``. Supplied by the caller: this package never opens a socket
(``tests/unit/test_research_numpy_methods.py`` bans network imports here); ``scripts/fetch_perception_weights.py``
provides the real one."""


def fetch(name: str, directory: Path | None = None, *, opener: Opener | None = None, timeout: float = 120.0) -> Path:
    """Return a verified pinned artifact, downloading it through ``opener`` if absent."""
    pin = PINS.get(name)
    if pin is None:
        raise WeightsUnavailable(f"{name} is not a pinned artifact")
    target_dir = directory or cache_dir()
    try:
        return locate(name, target_dir)
    except WeightsUnavailable as exc:
        # Absent, or present but failing its pin: either way fall through to a download, which is
        # re-verified against the same sha256 before it is accepted. Say why, so a corrupt cache is visible.
        _log.info("%s not usable from cache (%s); downloading", name, exc)
    if opener is None:
        raise WeightsUnavailable(
            f"{name} is not cached and no downloader was supplied; run scripts/fetch_perception_weights.py"
        )
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp = target_dir / f".{name}.part"
    tmp.write_bytes(opener(pin.url, timeout, pin.size + 1))
    digest = _sha256(tmp)
    if digest != pin.sha256:
        tmp.unlink(missing_ok=True)
        raise WeightsUnavailable(f"{name} downloaded sha256 {digest} != pinned {pin.sha256}; discarded")
    final = target_dir / name
    tmp.replace(final)
    return final
