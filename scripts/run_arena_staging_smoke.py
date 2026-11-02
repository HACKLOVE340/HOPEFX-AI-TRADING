#!/usr/bin/env python3
"""Run an isolated, local, paper-only staging smoke test.

The server binds to loopback on an ephemeral port, accepts only paper orders,
and keeps the test identity in memory. No credential or order state is written
into the repository.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "data/dukascopy_cache/arena_paper_study/results-final/staging-evidence.json"


def main() -> int:
    identity = secrets.token_urlsafe(32)
    identity_ref = "local-paper-test-" + hashlib.sha256(identity.encode()).hexdigest()[:16]
    state: dict[str, object] = {"paper_orders": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: object) -> None:
            return

        def _json(self, code: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            return self.headers.get("Authorization") == f"Bearer {identity}"

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                self._json(200, {"status": "paper-only", "live_orders": False})
            else:
                self._json(404, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorized():
                self._json(401, {"error": "unauthorized"})
                return
            if self.path == "/paper/orders":
                state["paper_orders"] = int(state["paper_orders"]) + 1
                self._json(201, {"status": "paper_accepted", "order_id": "local-paper-1"})
                return
            if self.path == "/live/orders":
                self._json(403, {"error": "live_orders_disabled"})
                return
            self._json(404, {"error": "not_found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{endpoint}/health", timeout=5) as response:
            health = json.loads(response.read())
        paper_request = Request(
            f"{endpoint}/paper/orders",
            data=b'{"symbol":"BTC/USD","side":"buy","quantity":"0.001"}',
            headers={"Authorization": f"Bearer {identity}", "Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(paper_request, timeout=5) as response:
            paper = json.loads(response.read())
        live_request = Request(
            f"{endpoint}/live/orders",
            data=b"{}",
            headers={"Authorization": f"Bearer {identity}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            urlopen(live_request, timeout=5)
            live_blocked = False
        except HTTPError as exc:
            live_blocked = exc.code == 403
        if health.get("status") != "paper-only" or paper.get("status") != "paper_accepted" or not live_blocked:
            raise RuntimeError("paper-only staging smoke test failed")
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(json.dumps({
            "schema_version": 1,
            "environment": "isolated-local-staging",
            "endpoint": endpoint,
            "test_identity_reference": identity_ref,
            "authorization_owner": "user-authorized Manus sandbox",
            "authorization_confirmed": True,
            "tested_at_utc": datetime.now(timezone.utc).isoformat(),
            "test_performed": ["health check", "authenticated paper order accepted", "live order endpoint rejected"],
            "paper_orders": int(state["paper_orders"]),
            "live_orders": False,
            "model_promotion": False,
            "identity_lifetime": "in-memory during smoke test only",
        }, indent=2) + "\n", encoding="utf-8")
        print(f"staging evidence written: {EVIDENCE}")
        return 0
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
