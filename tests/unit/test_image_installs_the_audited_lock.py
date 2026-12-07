"""The production image installs requirements.lock, the pin set that is audited.

Owner decision 2026-11-30. The Dockerfile ran `pip install -r requirements.txt`,
which holds ranges, so the image got whatever PyPI resolved on build day while
pip-audit and Trivy certified requirements.lock. Now the image installs the lock
with `--no-deps` (nothing is resolved at build time) and runs `pip check`.

The lock is compiled on a Linux host, so it pins the CUDA build of torch and
about 5 GB of nvidia-*/cuda-*/triton wheels (nvidia-nccl-cu13 stays: xgboost needs it). The image runs on CPU-only hosts
(requirements-cpu.txt), so those lines are filtered out by one pattern
(ARG LOCK_GPU_ONLY) and torch is installed from the CPU index at the lock's own
version. These tests pin that the filter removes exactly the GPU wheels and
nothing else, so the image cannot silently drop a runtime dependency.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (ROOT / "Dockerfile").read_text()
_PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)")

# Measured 2026-11-30 from requirements.lock: the CUDA-only wheels torch pulls on Linux.
GPU_ONLY = {
    "cuda-bindings", "cuda-pathfinder", "cuda-toolkit",
    "nvidia-cublas", "nvidia-cuda-cccl", "nvidia-cuda-cupti", "nvidia-cuda-nvrtc",
    "nvidia-cuda-runtime", "nvidia-cudnn-cu13", "nvidia-cufft", "nvidia-cufile",
    "nvidia-cusolver", "nvidia-cusparse", "nvidia-cusparselt-cu13",
    "nvidia-nvjitlink", "nvidia-nvshmem-cu13", "nvidia-nvtx", "triton",
}  # fmt: skip


def _python_stage() -> str:
    return DOCKERFILE[DOCKERFILE.index("FROM python:3.12-slim") :]


def _filter_pattern() -> re.Pattern[str]:
    m = re.search(r"^ARG LOCK_GPU_ONLY='([^']+)'", _python_stage(), re.MULTILINE)
    assert m, "Dockerfile must declare ARG LOCK_GPU_ONLY='<grep -E pattern>'"
    return re.compile(m.group(1))


def _lock_lines() -> list[str]:
    return [ln for ln in (ROOT / "requirements.lock").read_text().splitlines() if _PIN.match(ln)]


def test_image_installs_the_lock_not_the_ranges():
    stage = _python_stage()
    assert "COPY requirements-cpu.txt requirements.lock ./" in stage
    assert not re.search(r"pip install[^\n]*-r requirements\.txt", stage), "image still resolves requirements.txt"
    assert re.search(r"pip install[^\n]*--no-deps[^\n]*-r /tmp/requirements\.image\.txt", stage)
    assert re.search(r"\bpip check\b", stage), "the installed set must be checked for consistency"


def test_filter_removes_exactly_the_gpu_wheels_and_torch():
    pattern = _filter_pattern()
    dropped = {_PIN.match(ln).group(1).lower() for ln in _lock_lines() if pattern.search(ln)}
    assert dropped == GPU_ONLY | {"torch"}, sorted(dropped ^ (GPU_ONLY | {"torch"}))
    assert "nvidia-ml-py" not in dropped  # a CPU-safe monitoring library, a real runtime dependency
    assert "nvidia-nccl-cu13" not in dropped  # xgboost's Linux wheel requires it; pip check fails without it


def test_setuptools_is_pinned_to_the_ci_lock_version():
    # The lock omits setuptools as "unsafe" and python:3.12-slim does not ship it.
    m = re.search(r"^ARG IMAGE_SETUPTOOLS=(\S+)$", _python_stage(), re.MULTILINE)
    assert m, "Dockerfile must pin setuptools via ARG IMAGE_SETUPTOOLS"
    ci = re.search(r"^setuptools==([^\s;\\]+)", (ROOT / "requirements-ci.lock.txt").read_text(), re.MULTILINE)
    assert ci and ci.group(1) == m.group(1)
    assert '"setuptools==${IMAGE_SETUPTOOLS}"' in _python_stage()


def test_cpu_torch_is_the_locked_version():
    torch = [_PIN.match(ln).group(2) for ln in _lock_lines() if _PIN.match(ln).group(1) == "torch"]
    assert len(torch) == 1
    stage = _python_stage()
    assert "--index-url https://download.pytorch.org/whl/cpu" in stage
    # The version is read from the lock at build time, so the two cannot drift.
    assert "sed -n 's/^torch==\\([^ ;]*\\).*/\\1/p' requirements.lock" in stage
