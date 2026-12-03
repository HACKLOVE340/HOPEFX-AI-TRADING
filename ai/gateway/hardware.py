"""Host hardware reports and the check a model's hardware need is met.

The real probe only runs ``nvidia-smi`` if it is on PATH and never raises: any
failure means "no GPU". Tests inject a fake probe.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from ai.gateway.tiers import HardwareNeed


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vram_gb: float


@dataclass(frozen=True)
class HostReport:
    cpu_cores: int
    ram_gb: float
    gpus: tuple[GpuInfo, ...] = ()


def host_satisfies(need: HardwareNeed, report: HostReport) -> bool:
    if need.kind == "cpu":
        return True
    if need.kind == "gpu":
        return any(g.vram_gb >= need.min_vram_gb for g in report.gpus)
    return False  # unknown kind: fail closed


def _ram_gb() -> float:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (ValueError, OSError, AttributeError):
        return 0.0


def _real_probe() -> HostReport:
    gpus: list[GpuInfo] = []
    exe = shutil.which("nvidia-smi")
    if exe:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if out.returncode == 0:
            for line in out.stdout.splitlines():
                name, _, mem = line.rpartition(",")
                try:
                    gpus.append(GpuInfo(name.strip(), float(mem) / 1024))
                except ValueError:
                    continue
    return HostReport(os.cpu_count() or 1, _ram_gb(), tuple(gpus))


def detect_host(probe: Callable[[], HostReport] | None = None) -> HostReport:
    """Return a host report; never raises. A failing probe means no GPU."""
    try:
        return (probe or _real_probe)()
    except Exception:
        return HostReport(os.cpu_count() or 1, 0.0, ())
