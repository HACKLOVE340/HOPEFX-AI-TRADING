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
from ai.capabilities.state import CAPABILITY_STATES, CapabilityState, CapabilityStatus

__all__ = [
    "CAPABILITY_STATES",
    "CONTRACT_VERSION",
    "AdapterDescription",
    "CapabilityAdapter",
    "CapabilityState",
    "CapabilityStatus",
    "HealthRequest",
    "HealthResult",
    "InstallRequest",
    "InvokeRequest",
    "InvokeResult",
    "LifecycleResult",
    "RemoveRequest",
]
