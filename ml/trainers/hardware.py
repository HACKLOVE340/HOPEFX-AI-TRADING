"""Optional hardware detection. A GPU is used if present, never required."""

from __future__ import annotations

import importlib
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class HardwareReport:
    device: str  # "cpu" or "cuda"
    torch_available: bool
    cuda_available: bool
    note: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect() -> HardwareReport:
    """Return ``cuda`` only when torch imports AND reports a CUDA device."""
    try:
        torch = importlib.import_module("torch")
    except ImportError:
        return HardwareReport("cpu", False, False, "torch not installed; CPU path")
    except Exception as exc:  # a broken install (e.g. missing .so) must not stop CPU training
        return HardwareReport(
            "cpu", False, False, f"torch present but failed to import ({type(exc).__name__}); CPU path"
        )
    try:
        cuda = bool(torch.cuda.is_available())
    except Exception:  # a broken CUDA install must not stop CPU training
        cuda = False
    if cuda:
        return HardwareReport("cuda", True, True, "torch with CUDA available")
    return HardwareReport("cpu", True, False, "torch installed without CUDA; CPU path")
