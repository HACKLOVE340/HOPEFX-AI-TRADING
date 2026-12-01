# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Local Kokoro-82M speech for the presence's captions: pinned, fetched, never committed.

Owner decision 2026-12-01: the presence page's captions may be spoken by a local
Kokoro-82M, optional and off by default. The weights are the onnx-community ONNX
export of ``hexgrad/Kokoro-82M`` (Apache-2.0, read on the model card at its
source), pinned by sha256 at a fixed commit, fetched into the gitignored model
cache by ``scripts/fetch_presence_voice.py`` and never committed. Phonemes come
from espeak-ng through ``kokoro-onnx`` (``requirements-voice.txt``); espeak-ng is
GPL-3.0, which this AGPL-3.0 platform may combine with (GPL-3.0 section 13).

Nothing here runs unless the files are present and verify. ``synthesise`` turns
one short caption into 16-bit mono WAV bytes; it never calls a network.
"""

from __future__ import annotations

import hashlib
import io
import os
import struct
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO: Final = "onnx-community/Kokoro-82M-v1.0-ONNX"
REVISION: Final = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"  # pragma: allowlist secret
SOURCE_MODEL: Final = "hexgrad/Kokoro-82M"
LICENCE: Final = "Apache-2.0 (hexgrad/Kokoro-82M model card; onnx-community export card)"
VOICE: Final = "af_heart"
SAMPLE_RATE: Final = 24000
MAX_CHARS: Final = 400


@dataclass(frozen=True)
class Pin:
    path: str
    sha256: str
    size: int

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{REPO}/resolve/{REVISION}/{self.path}"


PINS: Final = {
    "model": Pin(
        "onnx/model_quantized.onnx",
        "fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478",  # pragma: allowlist secret
        92361116,
    ),
    "voice": Pin(
        f"voices/{VOICE}.bin",
        "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b",  # pragma: allowlist secret
        522240,
    ),
}


class VoiceUnavailable(RuntimeError):
    """The local voice cannot speak; the message says why."""


def cache_dir() -> Path:
    base = os.environ.get("HOPEFX_MODEL_CACHE") or str(
        Path(__file__).resolve().parent.parent / ".cache" / "hopefx-models"
    )
    return Path(base) / "kokoro-82m"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def status() -> dict[str, object]:
    """What is installed and whether it verifies. Reads files only."""
    folder = cache_dir()
    files = {}
    for name, pin in PINS.items():
        p = folder / Path(pin.path).name
        files[name] = {"present": p.exists(), "verified": p.exists() and _sha(p) == pin.sha256}
    try:
        import kokoro_onnx  # noqa: F401

        runtime = True
    except ImportError:
        runtime = False
    ready = runtime and all(f["verified"] for f in files.values())
    reason = (
        ""
        if ready
        else "kokoro-onnx is not installed (pip install -r requirements-voice.txt)"
        if not runtime
        else "the pinned Kokoro files are not installed (python scripts/fetch_presence_voice.py)"
    )
    return {
        "ready": ready,
        "reason": reason,
        "model": SOURCE_MODEL,
        "export": f"{REPO}@{REVISION[:12]}",
        "voice": VOICE,
        "licence": LICENCE,
        "files": files,
    }


def fetch(opener) -> Path:  # opener(url, timeout, max_bytes) -> bytes
    """Download each pinned file, verify its sha256, and write it to the cache."""
    folder = cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for pin in PINS.values():
        dest = folder / Path(pin.path).name
        if dest.exists() and _sha(dest) == pin.sha256:
            continue
        body = opener(pin.url, 600, pin.size + 1)
        digest = hashlib.sha256(body).hexdigest()
        if digest != pin.sha256:
            raise VoiceUnavailable(f"{pin.path}: sha256 {digest[:12]} is not the pin {pin.sha256[:12]}")
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.write_bytes(body)
        tmp.replace(dest)
    return folder


_engine = None
_lock = threading.Lock()


def _load():
    global _engine
    with _lock:
        if _engine is not None:
            return _engine
        st = status()
        if not st["ready"]:
            raise VoiceUnavailable(str(st["reason"]))
        import numpy as np
        from kokoro_onnx import Kokoro

        folder = cache_dir()
        voice = np.fromfile(folder / Path(PINS["voice"].path).name, dtype=np.float32).reshape(-1, 1, 256)
        npz = folder / "voices.npz"
        if not npz.exists():
            np.savez(npz, **{VOICE: voice})
        _engine = Kokoro(str(folder / Path(PINS["model"].path).name), str(npz))
        return _engine


def _wav(samples, rate: int) -> bytes:
    import numpy as np

    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    head = (
        b"RIFF"
        + struct.pack("<I", 36 + len(pcm))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    )
    return head + b"data" + struct.pack("<I", len(pcm)) + pcm


def synthesise(text: str) -> bytes:
    """One caption to WAV bytes, locally. Raises VoiceUnavailable or ValueError."""
    text = " ".join(str(text).split())
    if not text:
        raise ValueError("nothing to say")
    if len(text) > MAX_CHARS:
        raise ValueError(f"caption longer than {MAX_CHARS} characters")
    engine = _load()
    samples, rate = engine.create(text, voice=VOICE, speed=1.0, lang="en-us")
    buf = io.BytesIO(_wav(samples, rate))
    return buf.getvalue()
