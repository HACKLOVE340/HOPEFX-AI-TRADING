# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hugging Face model files pinned by repo, revision sha and sha256.

Same contract as ``ai.perception.weights``: weights are never committed; ``locate``
returns a cached file only if its sha256 matches the pin; ``fetch`` streams a
download into the cache through a caller-supplied ``opener`` and discards it on a
mismatch. Differences, because HF repos are larger and share file names:

* URLs are ``resolve/<revision-sha>/<path>``, never ``main``.
* Cache paths are namespaced ``hf/<owner>__<name>/<revision[:12]>/<path>``.
* Non-LFS files have no Hub sha256; their pins were computed on first fetch
  (2026-11-30) and are recorded the same way.
* A download is refused if it would leave less than ``MIN_FREE_BYTES`` free on
  the cache's filesystem (shared disk, owner rule 2026-11-30).

This package opens no socket; ``scripts/fetch_hf_models.py`` supplies the opener.
Every licence was read on the model card / LICENSE file on 2026-11-30.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from ai.perception.weights import cache_dir

_log = logging.getLogger(__name__)

MIN_FREE_BYTES = 4 * 1024**3


class PinUnavailable(RuntimeError):
    """A pinned file is absent from the cache or failed verification."""


class DiskFloorError(PinUnavailable):
    """Downloading would take free space below the floor."""


@dataclass(frozen=True)
class HFPin:
    key: str
    repo: str
    revision: str
    path: str
    sha256: str
    size: int
    licence: str
    licence_source: str
    group: str
    note: str = ""

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.path}"


_BGE = ("BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a")  # pragma: allowlist secret
_CE = ("cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a")  # pragma: allowlist secret
_MIT_BGE = ("MIT", "https://huggingface.co/BAAI/bge-small-en-v1.5 (card: license mit)")
_APACHE_CE = ("Apache-2.0", "https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2 (card: license apache-2.0)")

# fmt: off
_ALL: tuple[HFPin, ...] = (
    HFPin("bge_small.onnx", *_BGE, "onnx/model.onnx",
          "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",  # pragma: allowlist secret
          133093490, *_MIT_BGE, "retrieval", "fp32 ONNX; CLS pooling, L2-normalised (1_Pooling/config.json)"),
    HFPin("bge_small.tokenizer.json", *_BGE, "tokenizer.json",
          "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",  # pragma: allowlist secret
          711396, *_MIT_BGE, "retrieval"),
    HFPin("minilm_ce.qint8.onnx", *_CE, "onnx/model_quint8_avx2.onnx",
          "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",  # pragma: allowlist secret
          23200716, *_APACHE_CE, "retrieval", "uint8-quantised (avx2) cross-encoder, one relevance logit"),
    HFPin("minilm_ce.tokenizer.json", *_CE, "tokenizer.json",
          "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",  # pragma: allowlist secret
          711396, *_APACHE_CE, "retrieval"),
)
# fmt: on

PINS: dict[str, HFPin] = {p.key: p for p in _ALL}
GROUPS: dict[str, tuple[str, ...]] = {}
for _p in _ALL:
    GROUPS.setdefault(_p.group, ())
    GROUPS[_p.group] = (*GROUPS[_p.group], _p.key)


def register(pin: HFPin) -> None:
    """Add a pin (used by the modules that own each group)."""
    PINS[pin.key] = pin
    GROUPS[pin.group] = tuple(dict.fromkeys((*GROUPS.get(pin.group, ()), pin.key)))


def pin_path(pin: HFPin, directory: Path | None = None) -> Path:
    owner, _, name = pin.repo.partition("/")
    return (directory or cache_dir()) / "hf" / f"{owner}__{name}" / pin.revision[:12] / pin.path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _pin(key: str) -> HFPin:
    try:
        return PINS[key]
    except KeyError:
        raise PinUnavailable(f"{key} is not a pinned HF artifact") from None


def locate(key: str, directory: Path | None = None) -> Path:
    pin = _pin(key)
    path = pin_path(pin, directory)
    if not path.is_file():
        raise PinUnavailable(f"{key} not cached at {path}; run scripts/fetch_hf_models.py --group {pin.group}")
    digest = _sha256(path)
    if digest != pin.sha256:
        raise PinUnavailable(f"{key} sha256 {digest} != pinned {pin.sha256}; refusing to load")
    return path


def group_paths(group: str, directory: Path | None = None) -> dict[str, Path]:
    """Every file of a group, verified, or ``PinUnavailable`` naming the first missing one."""
    return {k: locate(k, directory) for k in GROUPS.get(group, ())}


StreamOpener = Callable[[str, float], Iterator[bytes]]
"""``opener(url, timeout)`` yields the body in chunks; supplied by the caller."""


def fetch(
    key: str,
    directory: Path | None = None,
    *,
    opener: StreamOpener | None = None,
    timeout: float = 300.0,
    min_free: int = MIN_FREE_BYTES,
    free_bytes: Callable[[Path], int] | None = None,
) -> Path:
    pin = _pin(key)
    try:
        return locate(key, directory)
    except PinUnavailable as exc:
        _log.info("%s not usable from cache (%s); downloading", key, exc)
    if opener is None:
        raise PinUnavailable(f"{key} is not cached and no downloader was supplied")
    final = pin_path(pin, directory)
    final.parent.mkdir(parents=True, exist_ok=True)
    free = (free_bytes or (lambda p: shutil.disk_usage(p).free))(final.parent)
    if free - pin.size < min_free:
        raise DiskFloorError(
            f"{key} needs {pin.size} bytes; {free} free would leave less than the {min_free}-byte floor"
        )
    tmp = final.with_name(f".{final.name}.part")
    written = 0
    try:
        with tmp.open("wb") as fh:
            for chunk in opener(pin.url, timeout):
                written += len(chunk)
                if written > pin.size:
                    raise PinUnavailable(f"{key} exceeded its pinned size {pin.size}")
                fh.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    digest = _sha256(tmp)
    if digest != pin.sha256:
        tmp.unlink(missing_ok=True)
        raise PinUnavailable(f"{key} downloaded sha256 {digest} != pinned {pin.sha256}; discarded")
    tmp.replace(final)
    return final
