# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Supervise one fixed renderer process; not a job store or security sandbox.

Server-owned callers supply interpreter/entrypoint paths. Never derive either
from a model or HTTP payload. Admission, authorisation, durable jobs and artifact
ownership must be supplied by the existing application before production use.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import math
import os
import signal
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.media.scene import MAX_REQUEST_BYTES, SceneRequest

MAX_VIDEO_BYTES = 32 * 1024 * 1024
#: `ftyp` sits at offset 4 and sits inside an 8-byte box header, so a shorter
#: file cannot carry the signature the check below looks for.
_MP4_HEADER_BYTES = 8
#: The ceiling a caller may hand `render_scene` as `timeout_s`.
MAX_RENDER_TIMEOUT_S = 120


class RenderFailure(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class RenderArtifact:
    video: bytes
    sha256: str
    scene_sha256: str
    content_type: str = "video/mp4"
    performance_evidence: bool = False


def _artifact(directory: Path, scene: SceneRequest) -> RenderArtifact:
    target = directory / "scene.mp4"
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise RenderFailure("artifact_missing") from None
    except OSError:
        raise RenderFailure("artifact_invalid") from None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RenderFailure("artifact_invalid")
        if info.st_size > MAX_VIDEO_BYTES:
            raise RenderFailure("artifact_too_large")
        video = stream.read(MAX_VIDEO_BYTES + 1)
    if len(video) > MAX_VIDEO_BYTES:
        raise RenderFailure("artifact_too_large")
    # Container signature smoke check only. Actual decode/playback is a separate
    # acceptance requirement, and is not established by test fixtures.
    if len(video) < _MP4_HEADER_BYTES or video[4:8] != b"ftyp":
        raise RenderFailure("artifact_invalid")
    return RenderArtifact(video, hashlib.sha256(video).hexdigest(), scene.digest())


async def render_scene(
    scene: SceneRequest,
    *,
    python: Path,
    worker: Path,
    timeout_s: float = 90.0,
) -> RenderArtifact:
    """Run once, return bounded bytes, and clean up on every exit.

    Cancelling this coroutine kills its process group and reaps the direct child.
    It does not make a thread-based JobRunner cancellation cooperative by itself.
    Do not wire it through a fire-and-forget thread and claim remote cancellation.
    """
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise RenderFailure("platform_unsupported")
    if type(scene) is not SceneRequest:
        raise ValueError("a validated scene is required")
    # Re-validate even an object modified through a low-level dataclass escape.
    scene = SceneRequest.parse(scene.input_dict())
    if type(timeout_s) not in (int, float) or not math.isfinite(timeout_s) or not 0 < timeout_s <= MAX_RENDER_TIMEOUT_S:
        raise ValueError("timeout must be positive and at most 120 seconds")
    python, worker = Path(python).resolve(), Path(worker).resolve()
    if not python.is_file() or not worker.is_file():
        raise RenderFailure("renderer_unavailable")
    payload = json.dumps(scene.input_dict(), allow_nan=False).encode()
    if len(payload) > MAX_REQUEST_BYTES:
        raise ValueError("scene exceeds request byte limit")
    with tempfile.TemporaryDirectory(prefix="hopefx-render-") as temp:
        directory = Path(temp)
        # No inherited keys, proxy settings, Python injection variables or home.
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": temp,
            "XDG_CACHE_HOME": temp,
            "TMPDIR": temp,
            "LANG": "C.UTF-8",
            "OMP_NUM_THREADS": "2",
        }
        try:
            process = await asyncio.create_subprocess_exec(
                str(python),
                "-I",
                str(worker),
                cwd=temp,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            raise RenderFailure("renderer_unavailable") from None
        try:
            try:
                await asyncio.wait_for(process.communicate(payload), timeout=timeout_s)
            except TimeoutError:
                raise RenderFailure("timed_out") from None
            if process.returncode:
                raise RenderFailure("renderer_failed")
        finally:
            # Kill descendants even when the leader has already exited. No child
            # may keep writing while an artifact is checked or its dir is removed.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
        return _artifact(directory, scene)
