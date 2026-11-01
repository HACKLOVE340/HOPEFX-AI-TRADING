#!/usr/bin/env python3
"""Collect honest acceptance evidence for the critical platform surfaces.

Static mode is safe in a source checkout: it proves only that the canonical
route declaration is present. With ``--base-url`` the same contract is probed
with read-only GET requests. Missing credentials, service outages, and 503
readiness responses remain explicit states; they are never converted to a
healthy result.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CONTRACTS = [
    ("ai.summary", "ai-core", "GET", "/api/ai-core/summary", "api/ai_core.py"),
    ("ai.presence", "presence", "GET", "/api/ai-core/presence", "api/ai_core.py"),
    ("ai.models", "model", "GET", "/api/ai-core/models", "api/ai_core.py"),
    ("ai.capabilities", "capability", "GET", "/api/ai-core/capabilities", "api/ai_core.py"),
    ("ai.budget", "budget", "GET", "/api/ai-core/budget", "api/ai_core.py"),
    ("ai.calls", "calls", "GET", "/api/ai-core/calls", "api/ai_core.py"),
    ("ai.telemetry", "telemetry", "GET", "/api/ai-core/telemetry", "api/ai_core.py"),
    ("data.health", "data-layer", "GET", "/api/data-layer/health", "api/data_layer.py"),
    ("data.provider", "provider", "GET", "/api/data-layer/provider-configuration", "api/data_layer.py"),
    ("data.feed", "provider", "GET", "/api/data-layer/feed-status", "api/data_layer.py"),
    ("trading.account", "account", "GET", "/api/trading/account", "api/trading.py"),
    ("trading.positions", "positions", "GET", "/api/trading/positions", "api/trading.py"),
    ("trading.risk", "risk", "GET", "/api/trading/risk", "api/trading.py"),
    ("readiness.ready", "readiness", "GET", "/ready", "api/health.py"),
    ("broker.status", "broker", "GET", "/api/broker/status", "api/broker.py"),
]


def _source_has_route(repo: Path, route: str, module: str) -> bool:
    path = repo / module
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    if route == "/ready":
        return bool(re.search(r'@(?:app|router)\.get\(\s*["\']/ready["\']', text))
    prefix_match = re.search(r'APIRouter\(\s*prefix\s*=\s*["\']([^"\']+)', text)
    prefix = prefix_match.group(1).rstrip("/") if prefix_match else ""
    suffix = route[len(prefix) :] if prefix and route.startswith(prefix) else route
    return bool(re.search(r'@router\.get\(\s*["\']' + re.escape(suffix) + r'["\']', text))


def _static_evidence(repo: Path, item: tuple[str, str, str, str, str]) -> dict[str, object]:
    ident, area, method, path, module = item
    found = _source_has_route(repo, path, module)
    now = datetime.now(timezone.utc).isoformat()
    return {
        "id": ident,
        "area": area,
        "method": method,
        "path": path,
        "status": "unknown" if found else "fail",
        "http_status": None,
        "latency_ms": None,
        "observed_at": now,
        "freshness_seconds": None,
        "source": f"{module} (static route declaration)" if found else module,
        "failure_reason": None if found else "canonical route declaration not found in the expected module",
        "verification": "static",
    }


def _probe(base_url: str, evidence: dict[str, object], timeout: float) -> None:
    url = base_url.rstrip("/") + str(evidence["path"])
    started = time.perf_counter()
    try:
        request = Request(url, method="GET", headers={"Accept": "application/json"})
        with urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            evidence["http_status"] = status
            evidence["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
            evidence["status"] = "pass" if 200 <= status < 300 else ("degraded" if status == 503 else "fail")
            evidence["verification"] = "integration"
            evidence["source"] = url
            evidence["failure_reason"] = None if evidence["status"] == "pass" else f"HTTP {status}"
    except HTTPError as exc:
        evidence["http_status"] = int(exc.code)
        evidence["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        evidence["status"] = "degraded" if exc.code == 503 else "blocked"
        evidence["verification"] = "integration"
        evidence["source"] = url
        evidence["failure_reason"] = f"HTTP {exc.code}: runtime response requires operator interpretation"
    except (URLError, TimeoutError, OSError) as exc:
        evidence["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        evidence["status"] = "unknown"
        evidence["verification"] = "integration"
        evidence["source"] = url
        evidence["failure_reason"] = f"runtime probe failed: {type(exc).__name__}"


def collect(repo: Path, base_url: str | None = None, timeout: float = 5.0) -> dict[str, object]:
    evidence = [_static_evidence(repo, item) for item in CONTRACTS]
    if base_url:
        for item in evidence:
            if item["status"] != "fail":
                _probe(base_url, item, timeout)
            else:
                item["verification"] = "integration"
                item["failure_reason"] = "static route contract failed; runtime probe not attempted"
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": str(repo),
        "base_url": base_url,
        "live_claim": bool(base_url),
        "summary": {
            "total": len(evidence),
            "pass": sum(item["status"] == "pass" for item in evidence),
            "unknown": sum(item["status"] == "unknown" for item in evidence),
            "blocked": sum(item["status"] == "blocked" for item in evidence),
            "degraded": sum(item["status"] == "degraded" for item in evidence),
            "fail": sum(item["status"] == "fail" for item in evidence),
        },
        "evidence": evidence,
        "rules": [
            "Static route presence is not runtime readiness.",
            "A missing credential, service, or provider remains unknown/blocked.",
            "HTTP 503 readiness is degraded, never healthy.",
            "No credentials or response bodies are stored in this report.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base-url", default=None, help="Optional read-only runtime base URL")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    repo = args.repo.resolve()
    payload = collect(repo, args.base_url, args.timeout)
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("acceptance evidence summary is malformed")
    output = (args.json_out or repo / "audit" / "ai_acceptance_evidence.json").resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), **summary}, indent=2))
    return 0 if summary.get("fail") == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
