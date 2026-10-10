# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Authorised scan scope — the primary safety control of this package.

Everything else here is secondary to this module. Two-person approval, the kill
switch and the audit log all answer "may *this person* do this?"; scope answers
"may *anyone* do this **to that host**?". A scan that is approved by two
superadmins, killed on demand and perfectly audited is still an unauthorised
scan if the target was never ours.

Three layers, all fail-closed:

1. **Registration.** A host must be registered in the store by a 2FA
   superadmin. Nothing is in the store by default, so a fresh deployment can
   scan nothing.
2. **Deployment allowlist.** ``SECURITY_SCAN_STAGING_HOSTS`` is an operator-set,
   comma-separated list. When it is non-empty a host must appear in it *as
   well as* in the store. This is the clamp: an attacker who compromises a
   superadmin session can edit the store, but not the deployment's environment.
3. **Production refusal.** Production targets are refused unless
   ``SECURITY_SCAN_ALLOW_PRODUCTION=true``. Scanning production is a different
   risk from scanning staging and is not enabled by installing this package.

The host grammar is deliberately narrow. A target is interpolated into TCP and
HTTP calls, and (when external adapters are enabled) into an argv list, so
anything that could be read as a flag, a scheme or a path is rejected here
rather than escaped downstream.
"""

from __future__ import annotations

import os
import re
from typing import Any

#: Deployment-controlled allowlist. Empty means "the store alone decides".
ENV_STAGING_HOSTS = "SECURITY_SCAN_STAGING_HOSTS"

#: Production scanning is off unless the deployment turns it on explicitly.
ENV_ALLOW_PRODUCTION = "SECURITY_SCAN_ALLOW_PRODUCTION"

ENVIRONMENTS = ("staging", "production")

#: Bare hostname or IPv4 literal. No scheme, no path, no port, no userinfo,
#: no wildcards, and no leading dash that could be read as a flag.
_HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
    r"|^(?:\d{1,3}\.){3}\d{1,3}$",
    re.IGNORECASE,
)


class OutOfScopeError(Exception):
    """A target is not authorised to be scanned.

    Raised rather than returning a boolean so that every caller must handle it;
    a scope check that returns ``False`` can be ignored by a caller that forgets
    to look.
    """


def normalise_host(host: str) -> str | None:
    """Return the canonical form of *host*, or ``None`` if it is not a host."""
    candidate = (host or "").strip().lower().rstrip(".")
    if not candidate or any(ch.isspace() for ch in candidate) or candidate.startswith("-"):
        return None
    if not _HOST_RE.match(candidate):
        return None
    return candidate


def validate_host(host: str) -> str:
    """Return the canonical host or raise :class:`OutOfScopeError`."""
    normalised = normalise_host(host)
    if normalised is None:
        raise OutOfScopeError(
            "Target must be a bare hostname or IPv4 literal (no scheme, path, port, wildcard or leading dash)."
        )
    return normalised


def deployment_allowlist() -> set[str]:
    """Hosts named by ``SECURITY_SCAN_STAGING_HOSTS``.

    Empty when unset, which means the deployment has no opinion and the store
    alone decides. An unparseable entry is dropped rather than widening scope.
    """
    raw = os.environ.get(ENV_STAGING_HOSTS, "") or ""
    return {h for h in (normalise_host(part) for part in raw.split(",")) if h}


def production_allowed() -> bool:
    return (os.environ.get(ENV_ALLOW_PRODUCTION, "") or "").strip().lower() in {"1", "true", "yes", "on"}


def registered_entries(store: Any) -> list[dict]:
    """Every registered target, as stored dicts."""
    try:
        entries = store.targets()
    except Exception:
        return []
    return entries if isinstance(entries, list) else []


def find_entry(store: Any, host: str) -> dict | None:
    normalised = normalise_host(host)
    if normalised is None:
        return None
    for entry in registered_entries(store):
        if isinstance(entry, dict) and normalise_host(str(entry.get("host", ""))) == normalised:
            return entry
    return None


def assert_in_scope(store: Any, host: str) -> dict:
    """Return the registration for *host* or raise :class:`OutOfScopeError`.

    Every layer is checked on every call, including at run time immediately
    before the first packet is sent — registering a host, obtaining approval and
    *then* removing the registration must not leave a runnable scan behind.
    """
    normalised = validate_host(host)

    entry = find_entry(store, normalised)
    if entry is None:
        raise OutOfScopeError(f"{normalised!r} is not registered. Register it as a target before scanning it.")

    environment = str(entry.get("environment", "")).strip().lower()
    if environment not in ENVIRONMENTS:
        raise OutOfScopeError(f"{normalised!r} has an unknown environment {environment!r}; refusing to scan it.")

    allowlist = deployment_allowlist()
    if allowlist and normalised not in allowlist:
        raise OutOfScopeError(
            f"{normalised!r} is not in {ENV_STAGING_HOSTS}. The deployment allowlist "
            "clamps scope and cannot be widened from the API."
        )

    if environment == "production" and not production_allowed():
        raise OutOfScopeError(
            f"{normalised!r} is a production target. Production scanning is disabled "
            f"({ENV_ALLOW_PRODUCTION} is not set)."
        )

    return entry
