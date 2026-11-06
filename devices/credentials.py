# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/credentials.py — device keys by reference, never in a payload.

A device credential is the ability to actuate something in a house or a car, so
it is treated like any other secret in this platform: stored in the vault,
referenced by path, resolved at the moment of use, and never rendered.

Two guarantees are enforced here rather than promised:

* :func:`redact` walks a structure and replaces anything that looks like a
  credential — by key name *or* by shape — before it can reach a log, an audit
  row or an API response. The shape rule matters because vendor payloads leak in
  ways their field names do not admit.
* :func:`assert_scope` refuses a credential reference presented for a device or
  owner it was not issued to. A revoked reference is a distinct error from an
  unknown one, because they need different responses.

Nothing here talks to the vault's storage; the caller supplies a resolver. That
keeps the secret material out of the process that renders the UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping

#: Key names that mark a field as secret regardless of its value's shape.
SECRET_KEY_PATTERNS = (
    re.compile(
        r"(^|_)(token|secret|password|passwd|pwd|apikey|api_key|authorization|auth|credential|private_key|client_secret|pin|otp|code|signature|sig|nonce|cookie|session)(_|$)",
        re.I,
    ),
    re.compile(r"(bearer|oauth|refresh|access)[_-]?token", re.I),
)

#: Values that are secrets whatever they are called.
#: How deep redaction walks before refusing to continue. Deliberately small:
#: a payload nested deeper than this is truncated and SAID to be, because
#: redacting a structure you cannot fully walk is how a field leaks.
_MAX_REDACTION_DEPTH = 8

SECRET_VALUE_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),  # JWT
    re.compile(r"\b(?:sk|pk|ghp|xox[baprs])[-_][A-Za-z0-9]{16,}"),
    re.compile(r"\b[A-Fa-f0-9]{64,}\b"),  # long hex blobs: keys and digests of keys
)

PLACEHOLDER = "[redacted]"


class CredentialError(RuntimeError):
    """Base class for credential refusals."""


class RevokedCredentialError(CredentialError):
    """The credential existed and was revoked — distinct from never having existed."""


class ScopeViolation(CredentialError):
    """The credential was presented for a device or owner it was not issued to."""


@dataclass(frozen=True)
class CredentialRef:
    """A pointer to a secret, with the scope it may be resolved for."""

    ref: str  # e.g. "vault://devices/gw-home-01"
    device_id: str
    owner: str
    scopes: tuple[str, ...]
    issued_at: datetime
    rotated_at: datetime | None = None
    revoked_at: datetime | None = None
    fingerprint: str = ""  # of the public half; safe to display

    def as_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "device_id": self.device_id,
            "owner": self.owner,
            "scopes": list(self.scopes),
            "issued_at": self.issued_at.isoformat(),
            "rotated_at": self.rotated_at.isoformat() if self.rotated_at else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
            "fingerprint": self.fingerprint,
            "state": "revoked" if self.revoked_at else "active",
        }


def assert_scope(ref: CredentialRef, *, device_id: str, owner: str) -> None:
    """Refuse a reference used outside the scope it was issued for."""
    if ref.revoked_at is not None:
        raise RevokedCredentialError(f"credential {ref.ref!r} was revoked on {ref.revoked_at.date().isoformat()}")
    if ref.device_id != device_id:
        raise ScopeViolation(f"credential {ref.ref!r} was issued for {ref.device_id!r}, not {device_id!r}")
    if ref.owner != owner:
        raise ScopeViolation(f"credential {ref.ref!r} belongs to another account")


def resolve(
    ref: CredentialRef,
    *,
    device_id: str,
    owner: str,
    resolver: Callable[[str], str],
) -> str:
    """Resolve a secret *at the point of use*, after the scope check."""
    assert_scope(ref, device_id=device_id, owner=owner)
    return resolver(ref.ref)


def looks_secret(key: str, value: Any) -> bool:
    if any(p.search(key) for p in SECRET_KEY_PATTERNS):
        return True
    if isinstance(value, str):
        return any(p.search(value) for p in SECRET_VALUE_PATTERNS)
    return False


def redact(payload: Any, *, _depth: int = 0) -> Any:
    """Return a copy of ``payload`` with credentials replaced, at any depth.

    Applied to everything that leaves the device subsystem: API responses, audit
    rows, log extras. It is deliberately aggressive — over-redacting a field
    costs a support engineer a lookup, under-redacting one costs a household its
    door lock.
    """
    if _depth > _MAX_REDACTION_DEPTH:
        return "[truncated: nesting too deep to redact safely]"
    if isinstance(payload, Mapping):
        out: dict[str, Any] = {}
        for k, v in payload.items():
            key = str(k)
            out[key] = PLACEHOLDER if looks_secret(key, v) else redact(v, _depth=_depth + 1)
        return out
    if isinstance(payload, (list, tuple, set)):
        return [redact(v, _depth=_depth + 1) for v in payload]
    if isinstance(payload, str):
        value = payload
        for p in SECRET_VALUE_PATTERNS:
            value = p.sub(PLACEHOLDER, value)
        return value
    return payload


def leaked_secrets(payload: Any, *, _depth: int = 0) -> list[str]:
    """Audit helper: name the paths that would leak if ``payload`` were sent.

    Used by the tests and by the response guard, so "we redact before sending" is
    a checkable claim rather than a convention.
    """
    found: list[str] = []
    if _depth > _MAX_REDACTION_DEPTH:
        return found
    if isinstance(payload, Mapping):
        for k, v in payload.items():
            key = str(k)
            if looks_secret(key, v):
                found.append(key)
            else:
                found.extend(f"{key}.{p}" for p in leaked_secrets(v, _depth=_depth + 1))
    elif isinstance(payload, (list, tuple, set)):
        for i, v in enumerate(payload):
            found.extend(f"[{i}].{p}" for p in leaked_secrets(v, _depth=_depth + 1))
    elif isinstance(payload, str) and any(p.search(payload) for p in SECRET_VALUE_PATTERNS):
        found.append("<value>")
    return found


def audit_row(
    *,
    actor: str,
    device_id: str,
    action: str,
    result: str,
    payload: Mapping[str, Any] | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """The audit line for a device action: actor, device, action, result, redacted payload."""
    return {
        "at": (at or datetime.now(timezone.utc)).isoformat(),
        "actor": actor,
        "device_id": device_id,
        "action": action,
        "result": result,
        "payload": redact(dict(payload or {})),
    }


def rotation_due(refs: Iterable[CredentialRef], *, now: datetime | None = None, days: int = 90) -> list[str]:
    """Credentials whose age exceeds the rotation window, named rather than counted."""
    now = now or datetime.now(timezone.utc)
    due: list[str] = []
    for r in refs:
        if r.revoked_at is not None:
            continue
        anchor = r.rotated_at or r.issued_at
        if (now - anchor).days >= days:
            due.append(f"{r.ref} ({(now - anchor).days} days since {'rotation' if r.rotated_at else 'issue'})")
    return due
