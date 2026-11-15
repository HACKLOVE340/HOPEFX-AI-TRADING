"""Reviewed capability adapter implementations.

Adapters in this package must remain inside the CA-08 execution boundary.
"""

from ai.capabilities.adapters.ahmia_reference import AhmiaReferenceAdapter
from ai.capabilities.adapters.emailosint_reference import EmailOSINTReferenceAdapter
from ai.capabilities.adapters.osiris_reference import OsirisReferenceAdapter

__all__ = [
    "AhmiaReferenceAdapter",
    "EmailOSINTReferenceAdapter",
    "OsirisReferenceAdapter",
]
