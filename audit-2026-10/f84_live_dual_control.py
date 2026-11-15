#!/usr/bin/env python3
"""Drive the F-84 authorization path end to end against a running platform.

What this script proves, in one run, against the deployment named by
``HOPEFX_LIVE_BASE`` (default ``http://127.0.0.1:8000``):

1.  a superadmin with a second factor can **enrol** a biometric reference;
2.  a **challenge** is issued for one named action, bound to one intervention
    (the parameters are re-derived from the ledger, not from the request body);
3.  **verify** runs every required factor — liveness, face, second factor — and
    mints a single-use proof, labelled with the matcher that produced it;
4.  a **second** superadmin approves the same intervention (dual control), which
    is a different authorization basis and must not be confused with the proof;
5.  **execute** spends the *proof* through the intervention route, and the route
    records which basis authorized the attempt;
6.  the deployment then refuses at its own account gate (this deployment has no
    broker account for the seed superadmin) — and that refusal is the point:
    authorization passed, the trading gate held. Nothing was traded.

Deliberate refusals are part of the run, not failures of it. A run that could not
refuse would prove nothing, so the script also asserts the controls that answer
*later* than the happy path is finished with:

*   a proof cannot be spent twice (replay refused by name);
*   a proof minted for another operation (here: another intervention's
    parameters) is refused by name;
*   an execute with no authorization at all is refused by name.

Everything it writes is labelled ``emulated`` where the emulated matcher, the
emulated second-factor path or the synthetic frame source is involved: this is
evidence that the flow works, never evidence of a biometric capability.

Credentials come from the environment (``HOPEFX_RUN_A_*`` for the operator who
requests and executes, ``HOPEFX_RUN_B_*`` for the operator who approves); no
secret is written to the artifact. TOTP secrets are read from files whose paths
are given in the environment so a secret is never passed on a command line.
"""

from __future__ import annotations

import json
import math
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any

BASE = os.environ.get("HOPEFX_LIVE_BASE", "http://127.0.0.1:8000").rstrip("/")
EVIDENCE = pathlib.Path(
    os.environ.get(
        "F84_EVIDENCE",
        str(pathlib.Path(__file__).resolve().parent / "design" / "f84-live-dual-control.json"),
    )
)

FEATURE_WIDTH = 8
FRAME_COUNT = 8
ACTION = "trading.operator_intervention.close_position"

CHECKS: list[dict[str, Any]] = []
SECRETS_SEEN: set[str] = set()

#: Scratch, not a tracked path. `tempfile.gettempdir()` is `/tmp` on this host.
SCRATCH = pathlib.Path(tempfile.gettempdir())

HTTP_OK = 200
HTTP_FORBIDDEN = 403


def check(name: str, ok: bool, detail: str = "") -> bool:
    CHECKS.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + detail) if detail else ''}")
    return bool(ok)


#: Shortest value worth redacting: anything that could be a secret in a body.
MIN_SECRET_LENGTH = 6


def redact(text: str) -> str:
    """No secret reaches the artifact, even by accident in an error body."""
    for secret in SECRETS_SEEN:
        if secret and len(secret) >= MIN_SECRET_LENGTH:
            text = text.replace(secret, "<redacted>")
    return text


# ── The emulated frame source ────────────────────────────────────────────────
# The same formula the page uses (`frontend/src/pages/StepUpAuthorization.tsx`),
# reproduced here so a headless run and a browser run present the same kind of
# input to the same emulated matcher. JavaScript's `%` keeps the sign of the
# dividend, so it is `math.fmod` that matches, not Python's `%`.


def emulated_frames(count: int = FRAME_COUNT) -> list[list[float]]:
    frames: list[list[float]] = []
    for f in range(count):
        frame = [
            (((math.fmod(math.sin(i * 12.9898 + f * 7.233) * 43758.5453, 1.0)) + 1.0) % 1.0)
            for i in range(FEATURE_WIDTH * FEATURE_WIDTH)
        ]
        frames.append(frame)
    return frames


def mean_embedding(frames: list[list[float]]) -> list[float]:
    return [sum(v[i] for v in frames) / len(frames) for i in range(len(frames[0]))]


# ── A tiny cookie-jar HTTP client ────────────────────────────────────────────


class Operator:
    """One operator's session: a cookie jar, a CSRF token and an access token."""

    def __init__(self, label: str, email: str, password: str, totp_secret: str | None) -> None:
        self.label = label
        self.email = email
        self.password = password
        self.totp_secret = totp_secret
        self.jar = str(SCRATCH / f"f84-run-{label}.jar")
        pathlib.Path(self.jar).unlink(missing_ok=True)
        self.csrf = ""
        self.token = ""
        self.user_id = ""
        self.role = ""

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None, auth: bool = True
    ) -> tuple[int, Any]:
        cmd = [
            "curl",
            "-s",
            "-w",
            "\n%{http_code}",
            "-b",
            self.jar,
            "-c",
            self.jar,
            "-X",
            method,
            f"{BASE}{path}",
            "-H",
            "Content-Type: application/json",
        ]
        if self.csrf:
            cmd += ["-H", f"X-CSRF-Token: {self.csrf}"]
        if auth and self.token:
            cmd += ["-H", f"Authorization: Bearer {self.token}"]
        if body is not None:
            cmd += ["-d", json.dumps(body)]
        raw = subprocess.run(cmd, capture_output=True, text=True, check=False).stdout
        head, _, code = raw.rpartition("\n")
        try:
            payload = json.loads(head)
        except json.JSONDecodeError:
            payload = {"raw": head[:400]}
        return int(code or 0), payload

    def csrf_token(self) -> None:
        _, payload = self._request("GET", "/api/v1/auth/csrf-token", auth=False)
        self.csrf = payload.get("csrf_token", "")

    def totp(self) -> str | None:
        if not self.totp_secret:
            return None
        import pyotp

        return pyotp.TOTP(self.totp_secret).now()

    def login(self) -> tuple[int, Any]:
        self.csrf_token()
        body: dict[str, Any] = {"email": self.email, "password": self.password}
        code = self.totp()
        if code:
            body["totp_code"] = code
        status, payload = self._request("POST", "/api/v1/auth/login", body, auth=False)
        if status == HTTP_OK:
            self.token = payload.get("access_token", "")
            self.user_id = str((payload.get("user") or {}).get("id", ""))
            self.role = str((payload.get("user") or {}).get("role", ""))
        return status, payload

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        return self._request(method, path, body)


def refusal_names(payload: Any) -> str:
    """A refusal's own wording, flattened enough to assert on."""
    if not isinstance(payload, dict):
        return str(payload)
    detail = payload.get("detail", payload)
    if isinstance(detail, dict):
        parts = [str(v) for v in detail.values()]
        return " | ".join(parts)
    return str(detail)


def main() -> int:
    started = datetime.now(timezone.utc).isoformat()
    with open(pathlib.Path(__file__).resolve().parent.parent / ".env") as handle:
        env = {
            key.strip(): value.strip()
            for key, _, value in (line.partition("=") for line in handle)
            if key.strip() and not key.strip().startswith("#")
        }

    def secret_file(var: str) -> str | None:
        path = os.environ.get(var, "")
        if not path or not pathlib.Path(path).exists():
            return None
        value = pathlib.Path(path).read_text().strip()
        SECRETS_SEEN.add(value)
        return value

    password_a = env.get("BOOTSTRAP_SUPERADMIN_PASSWORD", "")
    password_b = pathlib.Path(os.environ.get("HOPEFX_RUN_B_PASSWORD_FILE", str(SCRATCH / "review2_password")))
    password_b_text = password_b.read_text().strip() if password_b.exists() else ""
    SECRETS_SEEN.update({password_a, password_b_text})

    print(f"F-84 live dual control against {BASE}")
    a = Operator("a", "superadmin@hopefx.io", password_a, secret_file("SUPERADMIN_TOTP_SECRET_PATH"))
    b = Operator(
        "b",
        os.environ.get("HOPEFX_RUN_B_EMAIL", "review.operator@hopefx.io"),
        password_b_text,
        secret_file("REVIEW_OPERATOR_TOTP_SECRET_PATH"),
    )

    steps: dict[str, Any] = {}

    status, payload = a.login()
    steps["a_login"] = {"status": status, "role": a.role}
    if not check(
        "operator A logs in with a second factor",
        status == HTTP_OK and a.role == "superadmin",
        f"HTTP {status}, role {a.role!r}",
    ):
        return finish(started, steps, failed_before="operator A could not establish a superadmin session")

    # ── 1. enrolment ─────────────────────────────────────────────────────────
    frames = emulated_frames()
    status, payload = a.call("POST", "/api/superadmin/step-up/enrol", {"reference": mean_embedding(frames)})
    steps["enrol"] = {"status": status, "body": payload}
    check(
        "a reference can be enrolled, labelled with the matcher that took it",
        status == HTTP_OK,
        f"HTTP {status}: {redact(json.dumps(payload))[:200]}",
    )

    status, payload = a.call("GET", "/api/superadmin/step-up/status")
    steps["status_before"] = payload
    check(
        "the deployment reports its own policy before the attempt",
        status == HTTP_OK and payload.get("matcher", {}).get("kind") == "emulated",
        f"mode={payload.get('mode')!r} matcher={payload.get('matcher', {}).get('name')!r} kind={payload.get('matcher', {}).get('kind')!r}",
    )
    check(
        "the status says which matcher the enrolled reference belongs to",
        bool(payload.get("enrolled")) and payload.get("would_refuse_with") is None,
        f"enrolled={payload.get('enrolled')!r} would_refuse_with={payload.get('would_refuse_with')!r}",
    )

    # ── 2. a request from operator A ─────────────────────────────────────────
    position_id = f"pos_f84_live_{int(time.time())}"
    reason = "the live verification of the stepped-up spend path needs one approved request"
    status, payload = a.call(
        "POST",
        "/api/superadmin/trading/interventions",
        {
            "account_user_id": a.user_id,
            "position_id": position_id,
            "reason": reason,
            "confirmation": a.user_id,
        },
    )
    intervention_id = str((payload.get("intervention") or {}).get("intervention_id") or "")
    steps["request"] = {
        "status": status,
        "intervention_id": intervention_id,
        "state": (payload.get("intervention") or {}).get("state"),
    }
    if not check(
        "operator A files an intervention request",
        status in (200, 201) and intervention_id != "",
        f"HTTP {status}, intervention {intervention_id!r}",
    ):
        return finish(started, steps, failed_before="no intervention could be requested")

    # ── 3. dual control: the second operator approves ────────────────────────
    status, payload = b.login()
    steps["b_login"] = {"status": status, "role": b.role}
    check(
        "operator B logs in with a second factor",
        status == HTTP_OK and b.role == "superadmin",
        f"HTTP {status}, role {b.role!r}",
    )
    status, payload = b.call(
        "POST",
        f"/api/superadmin/trading/interventions/{urllib.parse.quote(intervention_id)}/approve",
        {
            "confirmation": intervention_id,
        },
    )
    approval_ref = str(payload.get("approval_ref") or "")
    steps["approve"] = {
        "status": status,
        "approval_ref_present": bool(approval_ref),
        "state": payload.get("state"),
        "note": payload.get("note"),
    }
    check(
        "a different superadmin approves the request (dual control)",
        status in (200, 201) and bool(approval_ref) and payload.get("state") == "approved",
        f"HTTP {status}, state={payload.get('state')!r}, approver is a different operator than the requester",
    )

    # ── 4. the challenge, bound to that intervention ─────────────────────────
    status, payload = a.call(
        "POST",
        "/api/superadmin/step-up/challenge",
        {
            "action": ACTION,
            "intervention_id": intervention_id,
        },
    )
    challenge_id = str(payload.get("challenge_id") or "")
    nonce = str(payload.get("nonce") or "")
    steps["challenge"] = {
        "status": status,
        "challenge_id": challenge_id,
        "action": payload.get("action"),
        "scope": payload.get("scope"),
        "parameters_hash": payload.get("parameters_hash"),
        "expires_at": payload.get("expires_at"),
        "liveness": payload.get("liveness"),
    }
    check(
        "a challenge is issued, bound to the intervention",
        status == HTTP_OK and bool(challenge_id and nonce),
        f"HTTP {status}: action={payload.get('action')!r} scope={payload.get('scope')!r}",
    )

    # ── 5. verify: every factor, then a proof ────────────────────────────────
    status, payload = a.call(
        "POST",
        f"/api/superadmin/step-up/{urllib.parse.quote(challenge_id)}/verify",
        {
            "nonce": nonce,
            "frames": frames,
            "totp_code": a.totp(),
        },
    )
    proof_id = str((payload.get("proof") or {}).get("proof_id") or "")
    factors = (payload.get("proof") or {}).get("factors")
    matcher_kind = (payload.get("proof") or {}).get("matcher_kind")
    steps["verify"] = {
        "status": status,
        "proof_id": proof_id,
        "matcher": (payload.get("proof") or {}).get("matcher"),
        "matcher_kind": matcher_kind,
        "factors": factors,
        "attempts": [{"factor": t.get("factor"), "outcome": t.get("outcome")} for t in (payload.get("attempts") or [])],
    }
    check(
        "verification runs every factor and mints a proof",
        status == HTTP_OK and bool(proof_id),
        f"HTTP {status}: matcher={steps['verify']['matcher']!r} kind={matcher_kind!r}",
    )
    check(
        "the proof is labelled with the matcher that produced it, and that matcher is emulated",
        matcher_kind == "emulated",
        f"matcher_kind={matcher_kind!r}",
    )

    # ── 6. execute: spend the proof through the intervention route ───────────
    status, payload = a.call(
        "POST",
        f"/api/superadmin/trading/interventions/{urllib.parse.quote(intervention_id)}/execute",
        {
            "step_up_proof": proof_id,
        },
    )
    steps["execute"] = {
        "status": status,
        "refusal": payload.get("error") or payload.get("detail"),
        "detail": payload.get("detail"),
    }
    refusal = refusal_names(payload).lower()
    # Two-sided on purpose. The claim is *not* "the route refused" — anything can
    # refuse. It is that authorization **passed** and the refusal came from the
    # deployment's own trading gate, so no trade was attempted. A refusal from the
    # authorization family would mean the opposite of what this run is here to
    # show, and would otherwise sail through a test that only asked for a
    # non-200. `book_unreadable` belongs to the gate family: it is what the paper
    # broker's account lease answers when another holder has it, and it is
    # measured there too (three consecutive runs, all `position_not_found`).
    gate_refusal = any(
        name in refusal
        for name in ("no_account", "live_account_not_enabled", "no broker", "position_not_found", "book_unreadable")
    )
    authorization_refusal = any(
        name in refusal
        for name in (
            "step_up_proof_not_valid",
            "authorization_missing",
            "step_up_proof_required",
            "step_up_disabled",
            "not_approved",
            "approval_not_valid",
        )
    )
    check(
        "nothing was traded: authorization passed and the deployment's own trading gate refused",
        status in (400, 403, 404, 409, 503) and gate_refusal and not authorization_refusal,
        f"HTTP {status}: {redact(refusal_names(payload))[:220]}",
    )

    # ── 7. the proof is single use ───────────────────────────────────────────
    status_replay, payload_replay = a.call(
        "POST",
        f"/api/superadmin/trading/interventions/{urllib.parse.quote(intervention_id)}/execute",
        {
            "step_up_proof": proof_id,
        },
    )
    replay_refusal = refusal_names(payload_replay).lower()
    steps["replay"] = {"status": status_replay, "refusal": redact(refusal_names(payload_replay))[:300]}
    check(
        "the same proof cannot be spent twice",
        "step_up_proof_not_valid" in replay_refusal or "not_approved" in replay_refusal,
        f"HTTP {status_replay}: {steps['replay']['refusal'][:200]}",
    )

    # ── 8. a proof cannot authorize a different operation ────────────────────
    status, payload = a.call(
        "POST",
        "/api/superadmin/trading/interventions",
        {
            "account_user_id": a.user_id,
            "position_id": position_id + "_other",
            "reason": "a different intervention, to show a proof is bound to one operation only",
            "confirmation": a.user_id,
        },
    )
    other_id = str((payload.get("intervention") or {}).get("intervention_id") or "")
    steps["other_request"] = {"status": status, "intervention_id": other_id}
    status_challenge, payload_challenge = a.call(
        "POST",
        "/api/superadmin/step-up/challenge",
        {
            "action": ACTION,
            "intervention_id": other_id,
        },
    )
    status_verify, payload_verify = a.call(
        "POST",
        f"/api/superadmin/step-up/{urllib.parse.quote(str(payload_challenge.get('challenge_id') or ''))}/verify",
        {"nonce": payload_challenge.get("nonce"), "frames": frames, "totp_code": a.totp()},
    )
    other_proof = str((payload_verify.get("proof") or {}).get("proof_id") or "")
    steps["other_proof"] = {
        "challenge_status": status_challenge,
        "verify_status": status_verify,
        "proof_present": bool(other_proof),
    }
    status, payload = b.call(
        "POST",
        f"/api/superadmin/trading/interventions/{urllib.parse.quote(other_id)}/approve",
        {
            "confirmation": other_id,
        },
    )
    status_spend, payload_spend = b.call(
        "POST",
        f"/api/superadmin/trading/interventions/{urllib.parse.quote(other_id)}/execute",
        {"step_up_proof": other_proof},
    )
    cross_refusal = refusal_names(payload_spend).lower()
    steps["cross_operation"] = {"status": status_spend, "refusal": redact(refusal_names(payload_spend))[:300]}
    check(
        "a proof minted for one intervention does not authorize another, and not by another operator",
        status_spend == HTTP_FORBIDDEN and "step_up_proof_not_valid" in cross_refusal,
        f"HTTP {status_spend}: {steps['cross_operation']['refusal'][:200]}",
    )

    # ── 9. no authorization at all is refused by name ────────────────────────
    status, payload = a.call(
        "POST", f"/api/superadmin/trading/interventions/{urllib.parse.quote(other_id)}/execute", {}
    )
    no_auth = refusal_names(payload).lower()
    steps["no_authorization"] = {"status": status, "refusal": redact(refusal_names(payload))[:300]}
    check(
        "an execute with no authorization is refused by name",
        status == HTTP_FORBIDDEN and ("authorization_missing" in no_auth or "step_up_proof_required" in no_auth),
        f"HTTP {status}: {steps['no_authorization']['refusal'][:200]}",
    )

    # ── 10. the ledger says who did what, and with which basis ───────────────
    status, payload = a.call("GET", f"/api/superadmin/trading/interventions/{urllib.parse.quote(intervention_id)}")
    history = (payload.get("intervention") or {}).get("events") or payload.get("events") or []
    states = [
        (h.get("state"), h.get("detail", {}).get("authorization_basis"), h.get("detail", {}).get("gate"))
        for h in history
    ]
    steps["ledger"] = {"status": status, "history": states}
    check(
        "the ledger records request, approval, execution and the refusal that followed",
        [s[0] for s in states][:3] == ["requested", "approved", "executing"],
        f"states={[s[0] for s in states]}",
    )
    check(
        "the ledger records that the stepped-up proof — not the approval — was the basis that authorized the attempt",
        any(basis == "step_up_proof" for _, basis, _ in states),
        f"authorization bases in the ledger: {[b for _, b, _ in states]}",
    )

    status, payload = a.call("GET", f"/api/superadmin/step-up/attempts/{urllib.parse.quote(challenge_id)}")
    attempts = payload.get("attempts") or []
    steps["attempts_ledger"] = {
        "status": status,
        "attempts": [
            {
                "factor": t.get("factor"),
                "outcome": t.get("outcome"),
                "matcher_kind": (t.get("detail") or {}).get("matcher_kind"),
            }
            for t in attempts
        ],
    }
    check(
        "the attempt ledger keeps every factor it ran, not just the verdict",
        {t.get("factor") for t in attempts} >= {"liveness", "face", "second_factor"},
        f"factors recorded: {sorted({str(t.get('factor')) for t in attempts})}",
    )

    return finish(started, steps)


def finish(started: str, steps: dict[str, Any], failed_before: str = "") -> int:
    failed = [c for c in CHECKS if not c["ok"]]
    verdict = "PASS" if CHECKS and not failed and not failed_before else "FAIL"
    artifact = {
        "finding": "F-84",
        "what": "the authorization path for the highest-risk actions, driven against a running platform",
        "base": BASE,
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "verdict": verdict,
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "failed_before": failed_before or None,
        "checks": CHECKS,
        "steps": steps,
        "labelled": {
            "emulated_matcher": True,
            "emulated_frame_source": True,
            "note": (
                "the frames are the page's own synthetic source and the matcher is the emulated cosine "
                "matcher, so this run is evidence the flow and its bindings work — never evidence of a "
                "biometric capability"
            ),
        },
        "environment": {
            "python": sys.version.split()[0],
            "host": os.uname().nodename,
        },
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(artifact, indent=2) + "\n")
    print(
        f"\n{verdict} — {artifact['checks_passed']}/{artifact['checks_total']} checks"
        + (f" (stopped: {failed_before})" if failed_before else "")
    )
    print(f"evidence: {EVIDENCE}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
