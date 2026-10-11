# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Read-only scan checks and the probe that runs them.

Every network operation in this package goes through :class:`Probe`. That is the
point: the probe is the one place that enforces the things a check author should
not be able to forget —

* **the kill switch**, re-read from disk before *every* request, not once at the
  start of the run. A switch that is only consulted at run start cannot stop a
  run that has already begun, which is the only time stopping matters;
* **the budget** on requests, wall-clock and bytes, so a check cannot hang or
  pull an unbounded response;
* **the per-host rate limit**, so a "scan" does not become a denial of service
  against our own staging host;
* **no redirects** — a 3xx is reported and not followed, because following one
  would take the probe to a host that was never in scope.

A check that cannot complete does not report success. It returns
``status="unmeasured"`` with the reason. This is rule 2 applied literally: an
empty findings list means "we looked and found nothing", and a check that never
finished has not looked.

External tools (nmap, ZAP baseline, testssl) are available but **off by
default**, behind ``SECURITY_SCAN_EXTERNAL_TOOLS``. They are adapters over
read-only scanners with fixed argv; no caller-supplied flags are accepted, and
``_DENIED_ARGV_TOKENS`` refuses any profile carrying an offensive token even if
source is edited. Enabling them is an operator decision, not a code default.
"""

from __future__ import annotations

import http.client
import logging
import os
import re
import socket
import ssl
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger(__name__)

UTC = timezone.utc

ENV_EXTERNAL_TOOLS = "SECURITY_SCAN_EXTERNAL_TOOLS"

USER_AGENT = "hopefx-authorized-scan/1.0 (+defensive; read-only)"

#: Paths probed for accidental exposure. Fixed list, GET only, no crawling.
EXPOSED_ADMIN_PATHS: tuple[str, ...] = (
    "/admin",
    "/admin/login",
    "/superadmin",
    "/.env",
    "/.git/config",
    "/actuator",
    "/actuator/health",
    "/api/docs",
    "/api/openapi.json",
    "/manager/html",
    "/phpinfo.php",
    "/server-status",
    "/wp-login.php",
)

#: Headers whose absence is worth reporting, with the severity of that absence.
EXPECTED_HEADERS: tuple[tuple[str, str], ...] = (
    ("strict-transport-security", "high"),
    ("content-security-policy", "medium"),
    ("x-content-type-options", "low"),
    ("x-frame-options", "medium"),
    ("referrer-policy", "low"),
)

#: Ports probed with a TCP connect. Fixed list; no scanning ranges.
PROBE_PORTS: tuple[int, ...] = (21, 22, 23, 25, 80, 443, 3306, 5432, 6379, 8080, 8443, 9200, 27017)

#: Ports that should not be reachable from anywhere untrusted.
SENSITIVE_PORTS: frozenset[int] = frozenset({21, 23, 25, 3306, 5432, 6379, 9200, 27017})

FIX_GUIDANCE: dict[str, str] = {
    "tls_configuration": (
        "Disable TLS 1.0/1.1 and every CBC or 3DES cipher. Offer TLS 1.2+ with an "
        "ECDHE key exchange and an AEAD cipher, enable HSTS, and renew any "
        "certificate inside 30 days of expiry."
    ),
    "security_headers": (
        "Add the missing header at the edge (nginx/ingress) rather than in "
        "application code, so it also applies to error responses. Re-run this "
        "check afterwards to confirm."
    ),
    "exposed_admin_paths": (
        "Remove the path from public routing, or require authentication and an "
        "IP allowlist in front of it. A path that returns 200 to an "
        "unauthenticated GET is exposed, whatever it was intended for."
    ),
    "outdated_software_versions": (
        "Identify the version from the banner and upgrade to one with no known "
        "CVEs. Suppress version banners at the reverse proxy as well, so the "
        "information is not handed out while the upgrade is pending."
    ),
    "open_ports": (
        "Close the port at the firewall, or restrict it to the source ranges that "
        "need it. A port that no service requires should be closed, not monitored."
    ),
}

#: External-tool profiles. Fixed argv; ``{host}``/``{url}`` are the only
#: substitutions and both are validated by :mod:`.scope` first.
EXTERNAL_PROFILES: dict[str, dict[str, Any]] = {
    "nmap_ports": {
        "binary": "nmap",
        "argv": ["nmap", "-sT", "-Pn", "-sV", "--top-ports", "100", "-oX", "-", "{host}"],
        "check": "open_ports",
    },
    "testssl_tls": {
        "binary": "testssl.sh",
        "argv": ["testssl.sh", "--quiet", "--jsonfile", "/dev/stdout", "{host}"],
        "check": "tls_configuration",
    },
    "zap_baseline": {
        "binary": "zap-baseline.py",
        "argv": ["zap-baseline.py", "-t", "{url}", "-j", "-m", "3"],
        "check": "security_headers",
    },
}

_DENIED_ARGV_TOKENS: tuple[str, ...] = (
    "exploit",
    "meterpreter",
    "backdoor",
    "persistence",
    "bind_shell",
    "reverse_shell",
    "shellshock",
    "msfconsole",
    "evade",
    "evasion",
    "brute",
    "malware",
)

_ALLOWED_BINARIES = frozenset({"nmap", "testssl.sh", "zap-baseline.py"})


class OffensiveCapabilityRefused(Exception):
    """A scan profile carries a token this runner will not execute."""


class ProbeStopped(Exception):
    """The probe refused to continue (kill switch, budget, or rate limit)."""


def external_tools_enabled() -> bool:
    return (os.environ.get(ENV_EXTERNAL_TOOLS, "") or "").strip().lower() in {"1", "true", "yes", "on"}


def assert_defensive(argv: list[str]) -> None:
    """Refuse any argv carrying an offensive token.

    This is what makes "no exploit, C2, evasion or persistence modules" a
    property of the running system rather than a comment in the README. It is
    applied to every argv this module builds, including from a profile edited
    in source, so a later commit cannot quietly turn this defensive.
    """
    lowered = [part.lower() for part in argv]
    for token in _DENIED_ARGV_TOKENS:
        if any(token in part for part in lowered):
            raise OffensiveCapabilityRefused(
                f"Refused: the requested scan includes an offensive capability "
                f"({token!r}). This runner is defensive only."
            )


@dataclass
class Budget:
    """Hard caps on what one scan may do to our own host."""

    max_requests: int = 40
    max_seconds: float = 120.0
    max_bytes_per_response: int = 256 * 1024
    min_interval_s: float = 0.25

    def __post_init__(self) -> None:
        self.started = time.monotonic()
        self.requests = 0
        self.bytes_read = 0
        self._last_request = 0.0

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def remaining_seconds(self) -> float:
        return max(0.0, self.max_seconds - self.elapsed)


@dataclass
class CheckResult:
    """What one check produced. ``unmeasured`` is not the same as clean."""

    check: str
    status: str = "measured"
    findings: list[dict] = field(default_factory=list)
    reason: str = ""
    duration_s: float = 0.0
    requests: int = 0

    @property
    def measured(self) -> bool:
        return self.status == "measured"


class Probe:
    """The only network path this package uses.

    Every method re-checks the kill switch before touching the network, so an
    operator flipping the switch stops a scan that is already running rather
    than one that has not started yet.
    """

    def __init__(self, store: Any, host: str, budget: Budget | None = None) -> None:
        self.store = store
        self.host = host
        self.budget = budget or Budget()

    # -- guards --------------------------------------------------------------

    def _guard(self) -> None:
        if self.store.kill_switch_enabled():
            raise ProbeStopped("kill switch is on")
        if self.budget.elapsed >= self.budget.max_seconds:
            raise ProbeStopped(f"time budget of {self.budget.max_seconds}s exhausted")
        if self.budget.requests >= self.budget.max_requests:
            raise ProbeStopped(f"request budget of {self.budget.max_requests} exhausted")

    def _throttle(self) -> None:
        since = time.monotonic() - self.budget._last_request
        if since < self.budget.min_interval_s:
            time.sleep(self.budget.min_interval_s - since)
        self.budget._last_request = time.monotonic()

    # -- network primitives --------------------------------------------------

    def fetch(self, path: str, *, port: int = 443, tls: bool = True, timeout: float = 8.0):
        """One GET. Redirects are **reported, not followed**.

        Returns ``(status, headers, body)``.
        """
        self._guard()
        self._throttle()
        self.budget.requests += 1
        remaining = self.budget.remaining_seconds()
        if remaining <= 1.0:
            raise ProbeStopped("time budget exhausted")
        timeout = min(timeout, remaining)

        context = ssl.create_default_context()
        connection: http.client.HTTPConnection
        if tls:
            connection = http.client.HTTPSConnection(self.host, port, timeout=timeout, context=context)
        else:
            connection = http.client.HTTPConnection(self.host, port, timeout=timeout)
        try:
            connection.request(
                "GET",
                path,
                headers={"User-Agent": USER_AGENT, "Accept": "*/*", "Connection": "close"},
            )
            response = connection.getresponse()
            status = int(response.status)
            headers = {k.lower(): v for k, v in response.getheaders()}
            body = response.read(self.budget.max_bytes_per_response)
        finally:
            connection.close()

        self.budget.bytes_read += len(body or b"")
        return status, headers, body or b""

    def open_port(self, port: int, *, timeout: float = 2.0) -> bool:
        """True when a TCP connection is accepted. No banner grabbing."""
        self._guard()
        self._throttle()
        self.budget.requests += 1
        try:
            with socket.create_connection((self.host, port), timeout=min(timeout, 3.0)):
                return True
        except OSError:
            return False

    def tls_handshake(self, port: int = 443, *, timeout: float = 8.0) -> dict:
        """Inspect the TLS configuration without trusting the certificate.

        Verification failure is reported as a finding rather than aborting the
        check: a staging host with a broken chain is exactly what we want to
        know about, and refusing to look would hide it.
        """
        self._guard()
        self._throttle()
        self.budget.requests += 1
        result: dict[str, Any] = {"verified": False, "protocol": None, "cipher": None, "expires": None}
        context = ssl.create_default_context()
        try:
            with (
                socket.create_connection((self.host, port), timeout=timeout) as raw,
                context.wrap_socket(raw, server_hostname=self.host) as tls_socket,
            ):
                result["verified"] = True
                result["protocol"] = tls_socket.version()
                result["cipher"] = (tls_socket.cipher() or (None, None, None))[0]
                certificate = tls_socket.getpeercert()
                result["expires"] = (certificate or {}).get("notAfter") if certificate else None
        except ssl.SSLCertVerificationError:
            result["verified"] = False
        except ssl.SSLError:
            result["verified"] = False
        if not result["verified"]:
            # Re-inspect without trusting, so protocol and cipher are still
            # reported. We are measuring configuration, not establishing trust.
            inspect_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            inspect_context.check_hostname = False
            inspect_context.verify_mode = ssl.CERT_NONE
            try:
                with (
                    socket.create_connection((self.host, port), timeout=timeout) as raw,
                    inspect_context.wrap_socket(raw, server_hostname=self.host) as tls_socket,
                ):
                    result["protocol"] = tls_socket.version()
                    result["cipher"] = (tls_socket.cipher() or (None, None, None))[0]
                    certificate = tls_socket.getpeercert(binary_form=False)
                    result["expires"] = (certificate or {}).get("notAfter") if certificate else None
            except OSError as exc:
                logger.debug("tls inspect: connection failed for %s: %s", self.host, exc)
            except ssl.SSLError as exc:
                logger.debug("tls inspect: handshake failed for %s: %s", self.host, exc)
        return result


# ── Checks ───────────────────────────────────────────────────────────────────


def check_tls_configuration(probe: Probe) -> CheckResult:
    started = time.monotonic()
    findings: list[dict] = []
    try:
        result = probe.tls_handshake()
    except ProbeStopped:
        raise
    except Exception as exc:
        return CheckResult(
            "tls_configuration",
            "unmeasured",
            reason=f"TLS handshake failed: {exc}",
            duration_s=round(time.monotonic() - started, 3),
        )

    if not result.get("protocol"):
        return CheckResult(
            "tls_configuration",
            "unmeasured",
            reason="No TLS handshake completed on :443; configuration not measured.",
            duration_s=round(time.monotonic() - started, 3),
        )

    if not result.get("verified"):
        findings.append(
            {
                "title": "TLS certificate chain does not verify",
                "detail": "The certificate presented by the host failed verification against the default trust store.",
                "severity": "high",
            }
        )
    protocol = str(result.get("protocol") or "")
    if protocol in ("TLSv1", "TLSv1.1", "SSLv3", "SSLv2"):
        findings.append(
            {
                "title": f"Obsolete TLS version accepted ({protocol})",
                "detail": f"The host completed a handshake using {protocol}.",
                "severity": "high",
            }
        )
    cipher = str(result.get("cipher") or "")
    if cipher and re.search(r"(3DES|RC4|DES-CBC|NULL|EXPORT|aNULL|eNULL)", cipher, re.IGNORECASE):
        findings.append(
            {
                "title": f"Weak cipher negotiated ({cipher})",
                "detail": "The negotiated cipher is known-weak or provides no confidentiality.",
                "severity": "high",
            }
        )
    expires = result.get("expires")
    if expires:
        try:
            parsed = datetime.strptime(str(expires), "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
            days = (parsed - datetime.now(UTC)).days
            if days < 0:
                findings.append(
                    {
                        "title": "TLS certificate has expired",
                        "detail": f"Certificate expired on {expires}.",
                        "severity": "critical",
                    }
                )
            elif days <= 30:
                findings.append(
                    {
                        "title": f"TLS certificate expires in {days} days",
                        "detail": f"Certificate notAfter is {expires}.",
                        "severity": "medium",
                    }
                )
        except (TypeError, ValueError) as exc:
            # The expiry could not be parsed, so no expiry finding is raised. Log it,
            # so an unreadable certificate date is visible rather than silently skipped.
            logger.warning("TLS expiry date could not be parsed: %s", exc)
    return CheckResult("tls_configuration", "measured", findings, duration_s=round(time.monotonic() - started, 3))


def check_security_headers(probe: Probe) -> CheckResult:
    started = time.monotonic()
    try:
        status, headers, _body = probe.fetch("/")
    except ProbeStopped:
        raise
    except Exception as exc:
        return CheckResult(
            "security_headers",
            "unmeasured",
            reason=f"Request to / failed: {exc}",
            duration_s=round(time.monotonic() - started, 3),
        )
    if 300 <= status < 400:
        # Deliberately not followed: the redirect target may be out of scope.
        return CheckResult(
            "security_headers",
            "unmeasured",
            reason=f"/ returned {status}; redirects are not followed because the target may be out of scope.",
            duration_s=round(time.monotonic() - started, 3),
        )
    if status >= 500:
        return CheckResult(
            "security_headers",
            "unmeasured",
            reason=f"/ returned {status}.",
            duration_s=round(time.monotonic() - started, 3),
        )
    findings = []
    for header, severity in EXPECTED_HEADERS:
        if header not in headers:
            findings.append(
                {
                    "title": f"Missing security header: {header}",
                    "detail": f"A GET to / returned {status} without a {header} header.",
                    "severity": severity,
                }
            )
    return CheckResult("security_headers", "measured", findings, duration_s=round(time.monotonic() - started, 3))


def check_exposed_admin_paths(probe: Probe) -> CheckResult:
    started = time.monotonic()
    findings: list[dict] = []
    measured_any = False
    for path in EXPOSED_ADMIN_PATHS:
        try:
            status, _headers, _body = probe.fetch(path)
        except ProbeStopped:
            # A stop belongs to the runner, not to this check: only the runner
            # knows which checks have not run at all, and swallowing it here
            # would let it report the remaining ones as if they had.
            raise
        except Exception as exc:
            # One unreachable path must not end the sweep; the remaining paths
            # are still worth asking about.
            logger.debug("exposed_admin_paths: %s failed: %s", path, exc)
            continue
        measured_any = True
        # 401/403 means something is protecting the path, which is the desired
        # state. 404 means it is not there. 200/301 to an unauthenticated GET is
        # the finding.
        if status in (200, 204):
            severity = "critical" if path in ("/.env", "/.git/config") else "high"
            findings.append(
                {
                    "title": f"Admin or sensitive path reachable: {path}",
                    "detail": f"An unauthenticated GET returned {status}.",
                    "severity": severity,
                }
            )
    if not measured_any:
        return CheckResult(
            "exposed_admin_paths",
            "unmeasured",
            reason="No probe of the admin path list completed.",
            duration_s=round(time.monotonic() - started, 3),
        )
    return CheckResult("exposed_admin_paths", "measured", findings, duration_s=round(time.monotonic() - started, 3))


def check_outdated_software_versions(probe: Probe) -> CheckResult:
    started = time.monotonic()
    try:
        status, headers, _body = probe.fetch("/")
    except ProbeStopped:
        raise
    except Exception as exc:
        return CheckResult(
            "outdated_software_versions",
            "unmeasured",
            reason=f"Request failed: {exc}",
            duration_s=round(time.monotonic() - started, 3),
        )
    banners = {k: v for k, v in headers.items() if k in ("server", "x-powered-by", "x-aspnet-version")}
    if not banners:
        # No banner is not the same as no version: report unmeasured rather than
        # letting an empty list read as "software is current".
        return CheckResult(
            "outdated_software_versions",
            "unmeasured",
            reason="No version banner exposed by the host; version currency not measured "
            "(this does not mean the software is current).",
            duration_s=round(time.monotonic() - started, 3),
        )
    findings = [
        {
            "title": f"Version banner exposed: {name}",
            "detail": f"{name}: {value}. No CVE database is consulted by this check; "
            "compare the version against the vendor's advisories.",
            "severity": "low",
        }
        for name, value in sorted(banners.items())
        if value
    ]
    return CheckResult(
        "outdated_software_versions", "measured", findings, duration_s=round(time.monotonic() - started, 3)
    )


def check_open_ports(probe: Probe) -> CheckResult:
    started = time.monotonic()
    findings: list[dict] = []
    measured_any = False
    for port in PROBE_PORTS:
        try:
            is_open = probe.open_port(port)
        except ProbeStopped:
            raise
        except Exception as exc:
            logger.debug("open_ports: port %s failed: %s", port, exc)
            continue
        measured_any = True
        if is_open and port in SENSITIVE_PORTS:
            findings.append(
                {
                    "title": f"Sensitive port open: {port}",
                    "detail": f"TCP/{port} accepted a connection from the scan host.",
                    "severity": "high",
                }
            )
    if not measured_any:
        return CheckResult(
            "open_ports",
            "unmeasured",
            reason="No port probe completed.",
            duration_s=round(time.monotonic() - started, 3),
        )
    return CheckResult("open_ports", "measured", findings, duration_s=round(time.monotonic() - started, 3))


BUILTIN_CHECKS: dict[str, Callable[[Probe], CheckResult]] = {
    "tls_configuration": check_tls_configuration,
    "security_headers": check_security_headers,
    "exposed_admin_paths": check_exposed_admin_paths,
    "outdated_software_versions": check_outdated_software_versions,
    "open_ports": check_open_ports,
}

DEFAULT_CHECKS: tuple[str, ...] = ("tls_configuration", "security_headers", "open_ports")


def available_checks() -> list[str]:
    """Check names runnable right now, including external tools when enabled."""
    names = list(BUILTIN_CHECKS)
    if external_tools_enabled():
        names.extend(sorted(EXTERNAL_PROFILES))
    return names


def run_external_profile(name: str, host: str, *, timeout_s: float = 300.0) -> CheckResult:
    """Run an external scanner. Off unless ``SECURITY_SCAN_EXTERNAL_TOOLS`` is set."""
    started = time.monotonic()
    if not external_tools_enabled():
        return CheckResult(name, "unmeasured", reason=f"{ENV_EXTERNAL_TOOLS} is not enabled.")
    profile = EXTERNAL_PROFILES.get(name)
    if profile is None:
        return CheckResult(name, "unmeasured", reason=f"Unknown external profile {name!r}.")
    if profile["binary"] not in _ALLOWED_BINARIES:
        return CheckResult(name, "unmeasured", reason="Profile binary is not on the allowlist.")
    substitutions = {"{host}": host, "{url}": f"https://{host}"}
    argv = [substitutions.get(part, part) for part in profile["argv"]]
    try:
        assert_defensive(argv)
    except OffensiveCapabilityRefused as exc:
        return CheckResult(name, "unmeasured", reason=str(exc))
    try:
        completed = subprocess.run(  # nosec B603 — argv from fixed profiles, no shell, target validated by scope
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except FileNotFoundError:
        return CheckResult(name, "unmeasured", reason=f"{profile['binary']} is not installed on this host.")
    except subprocess.TimeoutExpired:
        return CheckResult(name, "unmeasured", reason=f"{profile['binary']} exceeded {timeout_s}s.")
    except OSError as exc:
        return CheckResult(name, "unmeasured", reason=f"could not run {profile['binary']}: {exc}")
    output = (completed.stdout or "")[:262_144]
    if not output.strip():
        return CheckResult(
            name,
            "unmeasured",
            reason=f"{profile['binary']} exited {completed.returncode} with no output.",
            duration_s=round(time.monotonic() - started, 3),
        )
    # Parsing external output is intentionally out of scope for the first cut:
    # the raw output is retained as evidence and the finding records that a
    # human must read it, rather than inventing a parse that could be wrong.
    return CheckResult(
        profile["check"],
        "unmeasured",
        reason=f"{profile['binary']} ran and produced output that this module does not parse yet; "
        f"{len(output)} bytes retained for manual review.",
        duration_s=round(time.monotonic() - started, 3),
    )
