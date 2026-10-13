#!/usr/bin/env python3
"""Live check for F-33: readiness and the request path must agree about the store.

  python audit-2026-10/f33_live_check.py --store-up http://127.0.0.1:8100 \\
                                         --store-down http://127.0.0.1:8101 \\
                                         --out audit-2026-10/design/f33-readiness-live.json

Two *running* instances of the application are probed, one whose token-revocation
store answers and one whose store is unreachable, and both are asked the same four
questions:

  * `GET /api/health/ready` — the probe an operator or a load balancer reads;
  * `POST /api/v1/auth/login` — the call that still succeeds while the store is
    down, which is what makes the failure confusing in the first place;
  * `GET /api/v1/auth/me` — an authenticated call, i.e. the one that is refused;
  * the detail text of the refusal, which must name the dependency.

The point of the two instances is that the *other* component must stay green: on
the failing instance `redis` still answers PONG (the sandbox's stand-in is up), so
the run reproduces F-33 exactly — a platform that reports a healthy Redis, answers
login, and refuses every authenticated request.

Nothing here mints, prints or stores a credential: the password is read from the
environment (or `.env`) and only its presence is reported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EMAIL = "superadmin@hopefx.io"
HTTP_OK = 200
HTTP_UNAVAILABLE = 503


def _read_env(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if not env.exists():
        return None
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip("'\"")
    return None


def _opener() -> urllib.request.OpenerDirector:
    jar = CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def _call(opener, method: str, url: str, *, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return exc.code, {"raw": raw.decode(errors="replace")[:400]}


def probe(base: str, email: str, password: str | None) -> dict:
    opener = _opener()
    result: dict = {"base": base}

    status, ready = _call(opener, "GET", f"{base}/api/health/ready")
    components = {c["name"]: {"status": c["status"], "critical": c["critical"], "detail": c["detail"]} for c in ready.get("components", [])}
    result["readiness"] = {
        "http": status,
        "ready": ready.get("ready"),
        "failed_critical": ready.get("failed_critical"),
        "redis": components.get("redis"),
        "token_revocation": components.get("token_revocation"),
    }

    status, csrf = _call(opener, "GET", f"{base}/api/v1/auth/csrf-token")
    token = csrf.get("csrf_token", "")
    result["csrf_token_issued"] = status == HTTP_OK and bool(token)

    login_status, login = _call(
        opener,
        "POST",
        f"{base}/api/v1/auth/login",
        body={"email": email, "password": password or ""},
        headers={"X-CSRF-Token": token},
    )
    access = login.get("access_token")
    result["login"] = {"http": login_status, "issued_access_token": bool(access), "detail": login.get("detail")}

    me_status, me = _call(opener, "GET", f"{base}/api/v1/auth/me", headers={"Authorization": f"Bearer {access or ''}"})
    result["me"] = {"http": me_status, "detail": me.get("detail"), "role": me.get("role")}

    if me_status == HTTP_UNAVAILABLE and isinstance(me.get("detail"), str):
        detail = me["detail"]
        result["refusal_names_the_store"] = "revocation" in detail.lower()
        result["refusal_detail"] = re.sub(r"\s+", " ", detail)
    else:
        result["refusal_names_the_store"] = None
    return result


def wait_until_ready(base: str, timeout_s: int = 150) -> tuple[bool, dict]:
    """Wait for an instance to finish starting, and say what it said meanwhile.

    A booting instance is *supposed* to answer 503 — readiness is the probe that
    keeps traffic away from a process that is not up yet, and `db_pool` reports
    "down" until `set_default_pool()` has run during startup. Probing inside that
    window measures the boot, not the store, so the harness waits; if the instance
    never becomes ready it returns the last body so the caller can name the
    component instead of blaming the store.
    """
    deadline = time.time() + timeout_s
    last: dict = {}
    while True:
        _status, last = _call(_opener(), "GET", f"{base}/api/health/ready")
        if _status == HTTP_OK:
            return True, last
        if time.time() >= deadline:
            return False, last
        time.sleep(5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--store-up", required=True, help="base URL of an instance whose revocation store answers")
    parser.add_argument("--store-down", required=True, help="base URL of an instance whose revocation store is unreachable")
    parser.add_argument("--email", default=DEFAULT_EMAIL)
    parser.add_argument("--out", default="audit-2026-10/design/f33-readiness-live.json")
    args = parser.parse_args()

    if args.store_up.rstrip("/") == args.store_down.rstrip("/"):
        # A single instance cannot be both. Left unchecked, this run "fails" with
        # a confusing verdict (the store-down half simply repeats the store-up
        # half) and overwrites the previous PASS evidence with it. Refuse instead:
        # an evidence file that records a check nobody could have distinguished
        # is worse than no file.
        print("--store-up and --store-down are the same instance — the two halves cannot be told apart")
        return 2

    password = _read_env("BOOTSTRAP_SUPERADMIN_PASSWORD")
    if not password:
        print("no BOOTSTRAP_SUPERADMIN_PASSWORD in the environment or .env — cannot log in")
        return 2

    started = time.time()
    store_up_base = args.store_up.rstrip("/")
    store_down_base = args.store_down.rstrip("/")

    ready, last = wait_until_ready(store_up_base)
    if not ready:
        payload = {
            "harness": "audit-2026-10/f33_live_check.py",
            "at": datetime.now(UTC).isoformat(),
            "inconclusive": True,
            "reason": "the store-up instance never became ready, so this run could not distinguish "
            "the store's state from the instance's: failed_critical="
            f"{last.get('failed_critical')}",
            "passed": False,
        }
        out = ROOT / args.out
        out.write_text(json.dumps(payload, indent=2))
        print(f"INCONCLUSIVE — {payload['reason']}")
        return 3

    up = probe(store_up_base, args.email, password)
    down = probe(store_down_base, args.email, password)

    verdict = {
        "store_up": {
            "readiness_is_200": up["readiness"]["http"] == HTTP_OK and up["readiness"]["ready"] is True,
            "token_revocation_healthy": (up["readiness"]["token_revocation"] or {}).get("status") == "healthy",
            "me_is_ok": up["me"]["http"] == HTTP_OK,
        },
        "store_down": {
            "readiness_is_503": down["readiness"]["http"] == HTTP_UNAVAILABLE,
            "token_revocation_in_failed_critical": "token_revocation" in (down["readiness"]["failed_critical"] or []),
            "redis_still_reports_healthy": (down["readiness"]["redis"] or {}).get("status") == "healthy",
            "login_still_succeeds": down["login"]["http"] == HTTP_OK and down["login"]["issued_access_token"],
            "me_is_503": down["me"]["http"] == HTTP_UNAVAILABLE,
            "refusal_names_the_store": down["refusal_names_the_store"] is True,
        },
    }
    passed = all(verdict["store_up"].values()) and all(verdict["store_down"].values())

    payload = {
        "harness": "audit-2026-10/f33_live_check.py",
        "at": datetime.now(UTC).isoformat(),
        "duration_s": round(time.time() - started, 1),
        "environment": {
            "note": "both instances: STARTUP_GATE=false APP_ENV=development RATE_LIMIT_DEFAULT_ENABLED=false; "
            "the store-down instance keeps REDIS_URL pointed at the reachable store and moves REDIS_HOST/REDIS_PORT "
            "to a port nothing listens on, so `redis` stays green while `token_revocation` is down — F-33's exact shape",
            "emulated_redis_stand_in": "audit-2026-10/redis_protocol_standin.py (labelled; nothing in the app imports it)",
            "limits": [
                "single process, SQLite; the store-down instance also reports db_pool down, which is unrelated to this finding",
                "the stand-in answers the Redis protocol but has no INFO command",
                "no credential is recorded here — only whether one was accepted",
            ],
        },
        "store_up": up,
        "store_down": down,
        "verdict": verdict,
        "passed": passed,
    }
    out = ROOT / args.out
    out.write_text(json.dumps(payload, indent=2))
    print(f"store-up:   readiness {up['readiness']['http']} ready={up['readiness']['ready']} "
          f"token_revocation={(up['readiness']['token_revocation'] or {}).get('status')} me={up['me']['http']}")
    print(f"store-down: readiness {down['readiness']['http']} failed={down['readiness']['failed_critical']} "
          f"redis={(down['readiness']['redis'] or {}).get('status')} login={down['login']['http']} me={down['me']['http']}")
    print(f"refusal names the store: {down.get('refusal_names_the_store')}")
    print(f"{'PASS' if passed else 'FAIL'} — evidence: {args.out}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
