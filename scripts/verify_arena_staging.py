#!/usr/bin/env python3
"""Verify an authorized Arena non-production staging endpoint.

This checker validates configuration and performs only GET requests. It never
places orders, promotes models, changes flags, or accepts a loopback/mock URL.
It intentionally does not prove authorization; the operator must supply the
non-secret authorization reference in the resulting evidence record.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from urllib.parse import urlparse
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _is_loopback_or_private(host: str) -> bool:
    if host.lower() in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        return True
    try:
        return ip_address(host).is_loopback or ip_address(host).is_private or ip_address(host).is_unspecified
    except ValueError:
        try:
            return any(
                ip_address(info[4][0]).is_loopback
                or ip_address(info[4][0]).is_private
                or ip_address(info[4][0]).is_unspecified
                for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            )
        except socket.gaierror:
            return False


def check_config() -> list[Check]:
    checks: list[Check] = []
    base = _env("ARENA_STAGING_BASE_URL")
    parsed = urlparse(base)
    checks.append(Check("base URL configured", bool(base), base or "ARENA_STAGING_BASE_URL is empty"))
    checks.append(Check("HTTPS endpoint", parsed.scheme == "https", f"scheme={parsed.scheme or '(missing)'}"))
    host = parsed.hostname or ""
    checks.append(
        Check("non-loopback host", bool(host) and not _is_loopback_or_private(host), host or "hostname missing")
    )
    checks.append(
        Check(
            "staging environment",
            _env("APP_ENV").lower() == "staging" and _env("ENVIRONMENT").lower() == "staging",
            f"APP_ENV={_env('APP_ENV')!r} ENVIRONMENT={_env('ENVIRONMENT')!r}",
        )
    )
    checks.append(
        Check(
            "paper broker",
            _env("BROKER_TYPE").lower() == "paper" and _env("BROKER").lower() == "paper",
            f"BROKER_TYPE={_env('BROKER_TYPE')!r} BROKER={_env('BROKER')!r}",
        )
    )
    checks.append(
        Check(
            "paper trading enabled",
            _env("PAPER_TRADING").lower() == "true" and _env("TRADING_MODE").lower() == "paper",
            f"PAPER_TRADING={_env('PAPER_TRADING')!r} TRADING_MODE={_env('TRADING_MODE')!r}",
        )
    )
    checks.append(
        Check(
            "live trading disabled",
            _env("FEATURE_LIVE_TRADING").lower() == "false",
            f"FEATURE_LIVE_TRADING={_env('FEATURE_LIVE_TRADING')!r}",
        )
    )
    checks.append(
        Check(
            "stale-model block enabled",
            _env("STALE_MODEL_BLOCK", "true").lower() == "true",
            f"STALE_MODEL_BLOCK={_env('STALE_MODEL_BLOCK', 'true')!r}",
        )
    )
    for name in (
        "ARENA_STAGING_AUTHORIZATION_OWNER",
        "ARENA_STAGING_AUTHORIZATION_SOURCE",
        "ARENA_STAGING_TEST_IDENTITY_REFERENCE",
    ):
        value = _env(name)
        checks.append(
            Check(f"{name} configured", bool(value) and not value.startswith("REPLACE_WITH_"), value or "missing")
        )
    return checks


def get_json(url: str, timeout: float) -> tuple[int, object]:
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "Arena-Staging-Preflight/1.0"}, method="GET"
    )
    with urlopen(request, timeout=timeout) as response:  # nosec B310 - URL is operator-supplied HTTPS staging endpoint
        body = response.read(1_000_000)
        try:
            return response.status, json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return response.status, body[:200].decode("replace")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--skip-network", action="store_true")
    args = parser.parse_args()

    checks = check_config()
    if not args.skip_network and all(check.passed for check in checks):
        base = _env("ARENA_STAGING_BASE_URL").rstrip("/")
        paths = [
            _env("ARENA_STAGING_HEALTH_PATH", "/api/health/live"),
            _env("ARENA_STAGING_READY_PATH", "/api/health/ready"),
            _env("ARENA_STAGING_READ_ONLY_PATH", "/api/health/detailed"),
        ]
        for path in paths:
            url = f"{base}/{path.lstrip('/')}"
            try:
                status, payload = get_json(url, args.timeout)
                checks.append(
                    Check(f"GET {path}", status == 200, f"HTTP {status}; response_type={type(payload).__name__}")
                )
            except Exception as exc:
                checks.append(Check(f"GET {path}", False, f"{type(exc).__name__}: {exc}"))
    elif args.skip_network:
        checks.append(Check("network checks", True, "skipped by explicit --skip-network"))
    else:
        checks.append(Check("network checks", False, "configuration checks failed; endpoint was not contacted"))

    for check in checks:
        print(f"{'PASS' if check.passed else 'FAIL'}  {check.name}: {check.detail}")
    failed = [check for check in checks if not check.passed]
    if failed:
        print(f"STAGING PREFLIGHT: NOT READY ({len(failed)} failure(s))")
        return 1
    print(f"STAGING PREFLIGHT: PASS at {datetime.now(UTC).isoformat()}")
    print("This proves endpoint/configuration checks only; it does not certify authorization or model promotion.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
