"""Request scoped correlation for HTTP and AI audit paths."""

from contextvars import ContextVar
from uuid import uuid4

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def correlation_id() -> str:
    """Return the active request ID, or a new ID for an out-of-band call."""
    return request_id.get() or str(uuid4())
