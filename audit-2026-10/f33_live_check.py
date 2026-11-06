#!/usr/bin/env python3
"""Live check for F-33: the revocation store is the deployment's Redis, or nothing.

  python audit-2026-10/f33_live_check.py --url-live http://127.0.0.1:8100 \
                                         --url-dead http://127.0.0.1:8101 \
                                         --out audit-2026-10/design/f33-readiness-live.json

Two *running* instances are probed, and the pair is chosen so that each half of
the repair is the only explanation for its result:

``--url-live``
    ``REDIS_URL`` points at a reachable store; ``REDIS_HOST``/``REDIS_PORT``
    point at a port nothing listens on. Before the repair the blacklist read only
    the host and port, so this instance refused every authenticated request. Now
    it must be ready and `/auth/me` must be 200 — the URL is what is opened.

``--url-dead``
    The reverse: ``REDIS_URL`` points at the dead port while
    ``REDIS_HOST``/``REDIS_PORT`` point at the reachable store. A fallback would
    make this instance *work* (silently using a different Redis from every other
    component), so `/auth/me` returning 200 here would mean the repair leaked. It
    must refuse, name the dependency, and still answer login.

Both instances are asked the same four questions: ``GET /api/health/ready`` (what
a load balancer reads), ``POST /api/v1/auth/login`` (the call that still succeeds
while the store is down, which is what makes the failure confusing in the first
place), ``GET /api/v1/auth/me`` (the call that is refused), and the *text* of the
refusal, which must name the dependency.

The harness also checks its own premise: in ``--url-dead`` the `redis` readiness
component must not be healthy, because it reads the same variable. If it is
healthy, the instances were not started the way this docstring says and the run
is reported inconclusive rather than passed.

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
    components = {
        c["name"]: {"status": c["status"], "critical": c["critical"], "detail": c["detail"]}
        for c in ready.get("components", [])
    }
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


def wait_until_answering(base: str, timeout_s: int = 150) -> tuple[bool, dict]:
    """Wait until an instance answers readiness *with a component list*.

    The url-dead instance is meant never to be ready, so "wait for 200" would wait
    for something that must not happen. What it must do is answer — with a body
    that names components — and that is what this waits for.
    """
    deadline = time.time() + timeout_s
    last: dict = {}
    while True:
        status, last = _call(_opener(), "GET", f"{base}/api/health/ready")
        if status in (HTTP_OK, HTTP_UNAVAILABLE) and last.get("components"):
            return True, last
        if time.time() >= deadline:
            return False, last
        time.sleep(5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url-live", required=True, help="base URL of an instance whose REDIS_URL is reachable")
    parser.add_argument("--url-dead", required=True, help="base URL of an instance whose REDIS_URL is a dead port")
    parser.add_argument("--email", default=DEFAULT_EMAIL)
    parser.add_argument("--out", default="audit-2026-10/design/f33-readiness-live.json")
    args = parser.parse_args()

    if args.url_live.rstrip("/") == args.url_dead.rstrip("/"):
        # A single instance cannot be both. Left unchecked, this run "fails" with
        # a confusing verdict (the store-down half simply repeats the store-up
        # half) and overwrites the previous PASS evidence with it. Refuse instead:
        # an evidence file that records a check nobody could have distinguished
        # is worse than no file.
        print("--url-live and --url-dead are the same instance — the two halves cannot be told apart")
        return 2

    password = _read_env("BOOTSTRAP_SUPERADMIN_PASSWORD")
    if not password:
        print("no BOOTSTRAP_SUPERADMIN_PASSWORD in the environment or .env — cannot log in")
        return 2

    started = time.time()
    live_base = args.url_live.rstrip("/")
    dead_base = args.url_dead.rstrip("/")

    answering, last = wait_until_answering(dead_base)
    if not answering:
        payload = {
            "harness": "audit-2026-10/f33_live_check.py",
            "at": datetime.now(UTC).isoformat(),
            "inconclusive": True,
            "reason": "the url-dead instance never answered readiness, so this run could not read the "
            "store's state from it.",
            "passed": False,
        }
        (ROOT / args.out).write_text(json.dumps(payload, indent=2))
        print(f"INCONCLUSIVE — {payload['reason']}")
        return 3

    live = probe(live_base, args.email, password)
    dead = probe(dead_base, args.email, password)

    # The premise: both the revocation store and the `redis` component read
    # REDIS_URL now, so a genuinely dead URL must show up in both. If `redis`
    # answers healthy on the url-dead instance, the instance was not configured
    # as this harness says, and no verdict about the store would mean anything.
    premise_holds = (dead["readiness"]["redis"] or {}).get("status") != "healthy"

    verdict = {
        "url_live": {
            "readiness_is_200": live["readiness"]["http"] == HTTP_OK and live["readiness"]["ready"] is True,
            "token_revocation_healthy": (live["readiness"]["token_revocation"] or {}).get("status") == "healthy",
            "login_succeeds": live["login"]["http"] == HTTP_OK and live["login"]["issued_access_token"],
            "me_is_ok": live["me"]["http"] == HTTP_OK,
        },
        "url_dead": {
            "harness_premise_holds": premise_holds,
            "readiness_is_503": dead["readiness"]["http"] == HTTP_UNAVAILABLE,
            "token_revocation_in_failed_critical": "token_revocation" in (dead["readiness"]["failed_critical"] or []),
            "login_still_succeeds": dead["login"]["http"] == HTTP_OK and dead["login"]["issued_access_token"],
            "me_is_503": dead["me"]["http"] == HTTP_UNAVAILABLE,
            "refusal_names_the_store": dead["refusal_names_the_store"] is True,
            "no_fallback_to_the_reachable_host_port": dead["me"]["http"] != HTTP_OK,
        },
    }
    passed = all(verdict["url_live"].values()) and all(verdict["url_dead"].values())

    payload = {
        "harness": "audit-2026-10/f33_live_check.py",
        "at": datetime.now(UTC).isoformat(),
        "duration_s": round(time.time() - started, 1),
        "environment": {
            "instances": {
                "--url-live": "REDIS_URL → the reachable store; REDIS_HOST/REDIS_PORT → a port nothing listens on",
                "--url-dead": "REDIS_URL → the same dead port; REDIS_HOST/REDIS_PORT → the reachable store",
            },
            "why_this_pair": "each instance can only produce its result through the half of the repair it "
            "exercises: url-live is ready only if the URL is opened, url-dead refuses only if the "
            "host/port pair is ignored",
            "both_instances": "STARTUP_GATE=false APP_ENV=development RATE_LIMIT_DEFAULT_ENABLED=false SQLite",
            "emulated_redis_stand_in": "audit-2026-10/redis_protocol_standin.py (labelled; nothing in the app "
            "imports it)",
            "limits": [
                "single process; the url-dead instance also reports other REDIS_URL consumers down, which is "
                "the premise check `harness_premise_holds`, not a second finding",
                "the stand-in answers the Redis protocol but has no INFO command",
                "no credential is recorded here — only whether one was accepted",
            ],
        },
        "url_live": live,
        "url_dead": dead,
        "verdict": verdict,
        "passed": passed,
    }
    out = ROOT / args.out
    out.write_text(json.dumps(payload, indent=2))
    print(
        f"url-live:  readiness {live['readiness']['http']} ready={live['readiness']['ready']} "
        f"token_revocation={(live['readiness']['token_revocation'] or {}).get('status')} login={live['login']['http']} "
        f"me={live['me']['http']}"
    )
    print(
        f"url-dead:  readiness {dead['readiness']['http']} failed={dead['readiness']['failed_critical']} "
        f"redis={(dead['readiness']['redis'] or {}).get('status')} login={dead['login']['http']} "
        f"me={dead['me']['http']}"
    )
    print(f"refusal names the store: {dead.get('refusal_names_the_store')} | premise holds: {premise_holds}")
    print(f"{'PASS' if passed else 'FAIL'} — evidence: {args.out}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
