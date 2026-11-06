"""Apply ``REDIS_PASSWORD`` to a Redis URL, and redact one for logs.

Dependency-free on purpose: every ``from_url`` call site in the project
(auth, backtesting, data, ml, mobile, rate limiting, resilience, scripts, cache)
imports this module, and no single registered package is allowed to be imported
by all of them (see ``package_register.toml``). A root-level leaf module adds no
package edge.

Use :func:`redis_url_with_password` on the URL handed to ``from_url``, and
:func:`redact_redis_url` on any URL written to a log.
"""

from __future__ import annotations

import os


def inject_redis_password(url: str, password: str | None) -> str:
    """Return *url* with *password* injected, or *url* unchanged.

    A URL with no ``://`` is returned untouched: there is nowhere to put the
    credential, and refusing to guess beats raising.
    """
    if not password or not url or "://" not in url:
        return url
    scheme, _, rest = url.partition("://")
    if "@" in rest:
        return url  # a credential is already embedded
    return f"{scheme}://:{password}@{rest}"


def redis_url_with_password(url: str) -> str:
    """Return *url* with ``REDIS_PASSWORD`` from the environment injected."""
    return inject_redis_password(url, os.getenv("REDIS_PASSWORD", "") or None)


def redact_redis_url(url: str | None) -> str:
    """Return *url* with any userinfo password replaced by ``***``."""
    if not url:
        return ""
    if "://" not in url:
        return url
    scheme, _, rest = url.partition("://")
    if "@" not in rest:
        return url
    userinfo, _, hostpart = rest.rpartition("@")
    if ":" not in userinfo:
        return url
    return f"{scheme}://{userinfo.split(':', 1)[0]}:***@{hostpart}"
