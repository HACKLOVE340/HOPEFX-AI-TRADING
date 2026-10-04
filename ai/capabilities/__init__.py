"""Provider-neutral capability adapter contracts."""

from ai.capabilities.contracts import (
    CONTRACT_VERSION,
    AdapterDescription,
    CapabilityAdapter,
    HealthRequest,
    HealthResult,
    InstallRequest,
    InvokeRequest,
    InvokeResult,
    LifecycleResult,
    RemoveRequest,
)

__all__ = [
    "CONTRACT_VERSION",
    "AdapterDescription",
    "CapabilityAdapter",
    "HealthRequest",
    "HealthResult",
    "InstallRequest",
    "InvokeRequest",
    "InvokeResult",
    "LifecycleResult",
    "RemoveRequest",
]
