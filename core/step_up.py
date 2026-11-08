# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Step-up authorization: proving the operator at the keyboard, per action.

The owner's direction (2026-10-13), and the reasoning recorded with it:

* **A session is stealable and a request is replayable.** An access token proves
  *what* was logged in some time ago, not *who* is at the keyboard now. For the
  highest-risk superadmin actions the platform therefore asks for a fresh proof,
  bound to the exact operation, at the moment of the operation.
* **Face recognition plus the other factors available.** Face is the factor that
  ties the acting person to the account; the account's own second factor (TOTP,
  the one `require_superadmin_2fa` already protects the nuclear controls with) is
  re-proved in the same breath, because two independent factors are what the
  proof means. Neither replaces the other.
* **Rather than refused.** The point of the mechanism is that a legitimate
  operator can authorize the action. Where a deployment has no matcher
  configured, that is a *named refusal* (`biometric_matcher_not_configured`) —
  fail closed — and never an implicit pass.

What this module deliberately does not claim:

* **Liveness is structural here, not adversarial.** The checks below (a minimum
  number of frames, frames that differ from one another, a fresh nonce echoed
  from the challenge) make a *static repeat of one image* fail. They are not a
  presentation-attack defence; that belongs to a configured matcher, and until
  one is configured the emulated path is labelled `emulated` in every record and
  is not a production enablement.
* **A face matcher is pluggable, not built.** `FaceMatcher` is the seam: a
  configured matcher plugs in with its own name and version, which are recorded
  on every attempt so a verification can be attributed to the thing that
  produced it. The emulated matcher exists so the flow and its controls can be
  exercised, and it is honest about being emulated.

Modes (`HOPEFX_STEP_UP`), and the default is the strongest that cannot break a
deployment that has not enrolled anybody:

``off``       proofs are not accepted at all; the action's existing authorization
              (dual-control approval) stands alone.
``either``    default. An approval **or** a bound step-up proof authorizes.
``enforce``   a step-up proof is required; an approval alone is refused with a
              named check. This is the intended posture once references exist.

An unrecognised value is treated as ``enforce`` and logged at error: a
deployment whose policy cannot be understood is not one that should be quietly
downgraded.
"""

from __future__ import annotations

import hashlib
import math
import os
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from core.ai_tool_permissions import authorization_binding_hash, parameters_hash
from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: The factors a step-up proof requires. Both, always: the design is "face plus
#: the other available security", and a proof that dropped either one would be a
#: different mechanism wearing this one's name.
REQUIRED_FACTORS: tuple[str, ...] = ("face", "second_factor")

#: How long a challenge and a proof live. Short on purpose: this proof is about
#: who is present *now*.
CHALLENGE_TTL_SECONDS = 120.0
PROOF_TTL_SECONDS = 120.0

#: Liveness, structurally. Three frames minimum, and they must not all be the
#: same frame.
LIVENESS_MIN_FRAMES = 3
LIVENESS_MIN_FRAME_DELTA = 1e-9

#: Cosine similarity a configured (or emulated) matcher must reach.
DEFAULT_MATCH_THRESHOLD = 0.80

STEP_UP_MODES = ("off", "either", "enforce")
DEFAULT_STEP_UP_MODE = "either"


# ── The storage contract ─────────────────────────────────────────────────────


class StepUpStorageUnavailable(RuntimeError):
    """The step-up ledger could not be read or written. Never silently degraded."""


class StepUpStorage(Protocol):
    """What a step-up ledger must do.

    ``core`` owns this contract; ``persistence.step_up_store.StepUpStore`` is
    the shipped implementation and is injected into `StepUpService`. Declaring
    the seam here keeps core independent of its own storage — the ownership
    gate refuses a ``core -> persistence`` import, because a contract that
    imports its implementation is not a contract.
    """

    def create_challenge(
        self,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        nonce_hash: str,
        factors: Sequence[str],
        ttl_seconds: float,
        now: datetime | None = None,
    ) -> dict[str, Any]: ...

    def challenge(self, challenge_id: str) -> dict[str, Any] | None: ...

    def mark_challenge_consumed(self, challenge_id: str, *, now: datetime | None = None) -> bool: ...

    def issue_proof(
        self,
        *,
        challenge_id: str,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        factors: Sequence[str],
        matcher: str,
        matcher_kind: str,
        ttl_seconds: float,
        now: datetime | None = None,
    ) -> dict[str, Any]: ...

    def consume_proof(
        self,
        proof_id: str,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        now: datetime | None = None,
    ) -> bool: ...

    def record_attempt(
        self,
        *,
        challenge_id: str,
        user_ref: str,
        action: str,
        factor: str,
        outcome: str,
        reason: str,
        score: float | None = None,
        detail: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]: ...

    def attempts(self, challenge_id: str) -> list[dict[str, Any]]: ...

    def reference(self, user_ref: str) -> dict[str, Any] | None: ...


def step_up_mode() -> str:
    """The deployment's policy. Anything unrecognised fails closed to ``enforce``."""
    raw = os.getenv("HOPEFX_STEP_UP", DEFAULT_STEP_UP_MODE).strip().lower()
    if raw in STEP_UP_MODES:
        return raw
    logger.error(
        "HOPEFX_STEP_UP=%r is not one of %s — treating it as 'enforce' rather than guessing a weaker policy",
        raw,
        ", ".join(STEP_UP_MODES),
    )
    return "enforce"


def emulated_path_enabled() -> bool:
    return os.getenv("HOPEFX_STEP_UP_EMULATED", "").strip().lower() in ("1", "true", "yes", "on")


# ── Matchers ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FaceMatch:
    """One matcher's answer. A refusal always carries the check that failed."""

    accepted: bool
    score: float
    reason: str


class FaceMatcher(Protocol):
    """The seam a real matcher plugs into.

    ``name`` and ``version`` are recorded on every attempt, so a verification can
    be attributed to the exact thing that produced it — and so an emulated
    verification is never mistaken for a configured one afterwards.
    """

    name: str
    version: str
    kind: str  # 'emulated' | 'configured' | 'unconfigured'

    def match(self, reference: Sequence[float], probe: Sequence[float]) -> FaceMatch: ...


class NullFaceMatcher:
    """No matcher configured: refuse, by name, and say what would fix it."""

    name = "null"
    version = "0"
    kind = "unconfigured"

    def match(self, reference: Sequence[float], probe: Sequence[float]) -> FaceMatch:
        return FaceMatch(
            accepted=False,
            score=0.0,
            reason=(
                "biometric_matcher_not_configured: no face matcher is configured on this deployment, so this "
                "verification is refused rather than passed; configure one, or enrol via the emulated path for "
                "review only (HOPEFX_STEP_UP_EMULATED=1)"
            ),
        )


class EmulatedFaceMatcher:
    """A cosine matcher over synthetic embeddings. **Emulated, labelled as such.**

    It exists so the flow, its bindings and its controls can be exercised without
    claiming a production capability. Every record it writes carries
    ``kind='emulated'``, and the false-accept behaviour it has was *measured*
    (see `measure_false_accept_rate`) rather than assumed.
    """

    name = "emulated-cosine"
    version = "1"
    kind = "emulated"

    def __init__(self, threshold: float = DEFAULT_MATCH_THRESHOLD) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError("threshold must be within (0, 1]")
        self.threshold = threshold

    def match(self, reference: Sequence[float], probe: Sequence[float]) -> FaceMatch:
        reference, probe = list(reference), list(probe)
        if len(reference) != len(probe) or not reference:
            return FaceMatch(
                accepted=False,
                score=0.0,
                reason=f"face_embedding_shape_mismatch: reference has {len(reference)} values, probe has {len(probe)}",
            )
        score = cosine_similarity(reference, probe)
        if score >= self.threshold:
            return FaceMatch(accepted=True, score=score, reason="the probe matched the enrolled reference")
        return FaceMatch(
            accepted=False,
            score=score,
            reason=(
                f"face_did_not_match: the probe scored {score:.4f} against the enrolled reference, below this "
                f"matcher's threshold of {self.threshold:.2f}"
            ),
        )


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Cosine similarity, with a zero vector treated as no similarity at all."""
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    lnorm = math.sqrt(sum(a * a for a in left))
    rnorm = math.sqrt(sum(b * b for b in right))
    if lnorm == 0.0 or rnorm == 0.0:
        return 0.0
    return dot / (lnorm * rnorm)


def configured_matcher() -> FaceMatcher:
    """The matcher this deployment has. Absent one, ``NullFaceMatcher`` refuses."""
    if emulated_path_enabled():
        return EmulatedFaceMatcher()
    return NullFaceMatcher()


def measure_false_accept_rate(
    matcher: FaceMatcher,
    reference: Sequence[float],
    impostors: Sequence[Sequence[float]],
) -> dict[str, Any]:
    """The number behind the "emulated" label: how often an impostor is accepted.

    Returns the measured rate, the sample size, and the same numbers labelled so
    they cannot be quoted as production evidence. A rate of 0.0 over a handful of
    synthetic impostors is a property of this emulation; it says nothing about a
    real matcher, and the ``basis`` field says exactly that.
    """
    accepted = 0
    scores: list[float] = []
    for probe in impostors:
        result = matcher.match(reference, probe)
        scores.append(round(result.score, 6))
        accepted += 1 if result.accepted else 0
    total = len(impostors)
    return {
        "accepted": accepted,
        "attempts": total,
        "false_accept_rate": (accepted / total) if total else None,
        "scores": scores,
        "matcher": f"{matcher.name}@{matcher.version}",
        "matcher_kind": matcher.kind,
        "evidence_kind": "emulated-device",
        "basis": (
            "measured on synthetic embeddings through the emulated matcher — this is not a production "
            "false-accept measurement and must not be quoted as one; a configured matcher must publish its own"
        ),
    }


# ── Liveness ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LivenessResult:
    ok: bool
    reason: str
    detail: dict[str, Any] = field(default_factory=dict)


def evaluate_liveness(frames: Sequence[Sequence[float]]) -> LivenessResult:
    """Structural liveness: enough frames, and not all the same frame.

    Deliberately named for what it is. It refuses `liveness_not_demonstrated` for
    a single frame and `frames_are_identical` for a repeated one; it does not
    claim to detect a presentation attack, and a configured matcher is where that
    belongs.
    """
    count = len(frames)
    detail = {"frames_seen": count, "min_frames": LIVENESS_MIN_FRAMES}
    if count < LIVENESS_MIN_FRAMES:
        return LivenessResult(
            ok=False,
            reason=(
                f"liveness_not_demonstrated: {count} frame(s) presented, and this flow requires at least "
                f"{LIVENESS_MIN_FRAMES} — a single frame cannot show that a person, rather than a file, was present"
            ),
            detail=detail,
        )
    first = list(frames[0])
    distinct = any(
        any(abs(a - b) > LIVENESS_MIN_FRAME_DELTA for a, b in zip(first, list(other), strict=False))
        for other in frames[1:]
    )
    detail["frames_distinct"] = distinct
    if not distinct:
        return LivenessResult(
            ok=False,
            reason=(
                "frames_are_identical: every frame presented is the same frame repeated, which is what a still "
                "image captured from a screen produces"
            ),
            detail=detail,
        )
    return LivenessResult(ok=True, reason="frames differ and the minimum count is met", detail=detail)


# ── The service ──────────────────────────────────────────────────────────────


class StepUpRefusal(Exception):
    """A verification that failed, with every check that failed named."""

    def __init__(self, failed_checks: list[str], detail: dict[str, Any] | None = None) -> None:
        self.failed_checks = failed_checks
        self.detail = detail or {}
        super().__init__("; ".join(failed_checks))


def _default_second_factor(user_ref: str, code: str | None) -> tuple[bool, str]:
    """TOTP through the same service the login flow uses — never a second copy.

    The secret is the account's own, decrypted by the same function that
    decrypts it at login, and verified by the same verifier. A step-up that
    re-implemented TOTP would be a second thing to get wrong.
    """
    if not code:
        return False, "second_factor_missing: no TOTP code was presented with this challenge"
    try:
        from auth.router import get_auth_service
    except Exception as exc:  # pragma: no cover - import failure is environmental
        return False, f"second_factor_unavailable: the auth router could not be loaded ({type(exc).__name__})"
    service = get_auth_service()
    if service is None:
        return False, (
            "second_factor_unavailable: the auth service is not initialised, so no account's second factor can be "
            "re-proved right now — this is a refusal, not a pass"
        )
    try:
        ok, message = service.verify_totp_for_user(user_ref, code)
    except Exception as exc:  # pragma: no cover - a raising verifier is environmental
        return False, f"second_factor_unavailable: the verification raised {type(exc).__name__}, so nothing passed"
    if not ok:
        return False, f"second_factor_failed: {message}"
    return True, message


class StepUpService:
    """Challenges, verification, proofs — one place, so the policy has one shape."""

    def __init__(
        self,
        store: StepUpStorage,
        *,
        matcher: FaceMatcher | None = None,
        second_factor: Callable[[str, str | None], tuple[bool, str]] | None = None,
        clock: Callable[[], float] = time.time,
        challenge_ttl: float = CHALLENGE_TTL_SECONDS,
        proof_ttl: float = PROOF_TTL_SECONDS,
    ) -> None:
        self.store = store
        self.matcher = matcher or configured_matcher()
        self.second_factor = second_factor or _default_second_factor
        self.clock = clock
        self.challenge_ttl = challenge_ttl
        self.proof_ttl = proof_ttl

    def _now(self) -> datetime:
        """The service's clock, as a datetime, so policy and ledger agree.

        Every timestamp the ledger writes for this service's decisions comes from
        here. Two clocks — this one and the store's wall clock — is how an expiry
        check and the row it checks stop agreeing, and a test with an injected
        clock stops testing anything.
        """
        return datetime.fromtimestamp(self.clock(), tz=UTC)

    # ── Challenge ────────────────────────────────────────────────────────────

    def issue_challenge(
        self,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters: dict[str, Any],
        scope: str,
    ) -> dict[str, Any]:
        """Bind a challenge to the session **and the exact operation**.

        ``session_ref`` is the access token's ``jti``. A token with no ``jti``
        cannot be bound, and is refused rather than accepted unbound — the
        binding is the difference between a proof for this session and a proof
        for whoever presents it.
        """
        if not session_ref or not str(session_ref).strip():
            raise StepUpRefusal(
                [
                    "session_not_identifiable: this access token carries no jti, so a proof minted against it "
                    "could not be bound to a session — issue a token with a jti (every token this platform "
                    "issues has one) rather than accepting an unbound proof"
                ]
            )
        params_hash = parameters_hash(parameters)
        binding_hash = authorization_binding_hash(action, parameters, user_ref, scope)
        nonce = secrets.token_urlsafe(24)
        challenge = self.store.create_challenge(
            now=self._now(),
            user_ref=user_ref,
            session_ref=str(session_ref),
            action=action,
            parameters_hash=params_hash,
            binding_hash=binding_hash,
            scope=scope,
            nonce_hash=hashlib.sha256(nonce.encode("utf-8")).hexdigest(),
            factors=REQUIRED_FACTORS,
            ttl_seconds=self.challenge_ttl,
        )
        return {
            "challenge_id": challenge["challenge_id"],
            "nonce": nonce,  # returned once, to be echoed back with the frames
            "action": action,
            "scope": scope,
            "parameters_hash": params_hash,
            "binding_hash": binding_hash,
            "factors_required": list(REQUIRED_FACTORS),
            "matcher": {"name": self.matcher.name, "version": self.matcher.version, "kind": self.matcher.kind},
            "liveness": {"min_frames": LIVENESS_MIN_FRAMES},
            "issued_at": challenge["issued_at"],
            "expires_at": challenge["expires_at"],
            "ttl_seconds": self.challenge_ttl,
        }

    # ── Verification ─────────────────────────────────────────────────────────

    def verify(
        self,
        challenge_id: str,
        *,
        user_ref: str,
        session_ref: str,
        nonce: str,
        frames: Sequence[Sequence[float]],
        totp_code: str | None = None,
    ) -> dict[str, Any]:
        """Run every factor, record every attempt, issue a proof only if all pass."""
        challenge = self.store.challenge(challenge_id)
        if challenge is None:
            raise StepUpRefusal(
                [f"unknown_challenge: no challenge {challenge_id!r} exists — challenge and verify are a pair"]
            )
        action = str(challenge["action"])
        failures: list[str] = []

        nonce_hash = hashlib.sha256(str(nonce or "").encode("utf-8")).hexdigest()
        if nonce_hash != challenge["nonce_hash"]:
            failures.append("nonce_mismatch: the nonce echoed does not match the one this challenge issued")
        if str(challenge["user_ref"]) != user_ref:
            failures.append("challenge_not_yours: this challenge was issued to a different account")
        if session_ref and str(challenge["session_ref"]) != str(session_ref):
            failures.append(
                "session_mismatch: this challenge was issued to a different session — a proof is bound to the "
                "session that asked for it, not to the account alone"
            )
        if self.clock() > _as_epoch(challenge["expires_at"]):
            failures.append(
                f"challenge_expired: the challenge expired at {challenge['expires_at']} and a step-up proof is "
                "about who is present now"
            )
        if failures:
            self._record(challenge_id, user_ref, action, "challenge", "fail", "; ".join(failures))
            raise StepUpRefusal(failures)

        # From here the challenge is bound correctly and live. Spend it before the
        # factors run: the compare-and-set is what stops two racing verifications
        # from both minting a proof for one challenge.
        if not self.store.mark_challenge_consumed(challenge_id, now=self._now()):
            self._record(challenge_id, user_ref, action, "challenge", "fail", "challenge_already_used")
            raise StepUpRefusal(["challenge_already_used: this challenge has already been spent; request a new one"])

        liveness = evaluate_liveness(frames)
        step_failures: list[str] = []
        self._record(
            challenge_id,
            user_ref,
            action,
            "liveness",
            "pass" if liveness.ok else "fail",
            liveness.reason,
            detail={**liveness.detail, "matcher": f"{self.matcher.name}@{self.matcher.version}"},
        )
        if not liveness.ok:
            step_failures.append(liveness.reason)

        reference = self.store.reference(user_ref)
        if reference is None:
            reason = (
                "no_enrolled_reference: this account has no enrolled biometric reference, so there is nothing to "
                "match against — enrol first (the enrolment path is the emulated one until a matcher is configured)"
            )
            self._record(challenge_id, user_ref, action, "face", "fail", reason)
            step_failures.append(reason)
        elif self.matcher.kind == "unconfigured":
            result = self.matcher.match(reference["reference"], _mean_embedding(frames))
            self._record(
                challenge_id,
                user_ref,
                action,
                "face",
                "fail",
                result.reason,
                score=result.score,
                detail={"matcher": f"{self.matcher.name}@{self.matcher.version}", "matcher_kind": self.matcher.kind},
            )
            step_failures.append(result.reason)
        else:
            probe = _mean_embedding(frames)
            result = self.matcher.match(reference["reference"], probe)
            self._record(
                challenge_id,
                user_ref,
                action,
                "face",
                "pass" if result.accepted else "fail",
                result.reason,
                score=result.score,
                detail={
                    "matcher": f"{self.matcher.name}@{self.matcher.version}",
                    "matcher_kind": self.matcher.kind,
                    "reference_kind": reference["kind"],
                },
            )
            if not result.accepted:
                step_failures.append(_named("face", result.reason))

        second_ok, second_reason = self.second_factor(user_ref, totp_code)
        self._record(challenge_id, user_ref, action, "second_factor", "pass" if second_ok else "fail", second_reason)
        if not second_ok:
            # The verifier is pluggable, so its wording is not trusted to name the
            # check: a factor that fails always produces a failure entry that
            # names the factor. A refusal that reads "checked" tells an operator
            # nothing, and the seam exists precisely so other verifiers arrive.
            step_failures.append(_named("second_factor", second_reason))

        if step_failures:
            raise StepUpRefusal(step_failures, detail={"challenge_id": challenge_id})

        proof = self.store.issue_proof(
            now=self._now(),
            challenge_id=challenge_id,
            user_ref=user_ref,
            session_ref=str(challenge["session_ref"]),
            action=action,
            parameters_hash=str(challenge["parameters_hash"]),
            binding_hash=str(challenge["binding_hash"]),
            scope=str(challenge["scope"]),
            factors=REQUIRED_FACTORS,
            matcher=f"{self.matcher.name}@{self.matcher.version}",
            matcher_kind=self.matcher.kind,
            ttl_seconds=self.proof_ttl,
        )
        return {
            "verified": True,
            "proof": {
                "proof_id": proof["proof_id"],
                "action": proof["action"],
                "scope": proof["scope"],
                "parameters_hash": proof["parameters_hash"],
                "binding_hash": proof["binding_hash"],
                "factors": proof["factors"],
                "matcher": proof["matcher"],
                "matcher_kind": proof["matcher_kind"],
                "issued_at": proof["issued_at"],
                "expires_at": proof["expires_at"],
            },
            "attempts": self.store.attempts(challenge_id),
        }

    def consume_proof(
        self,
        proof_id: str,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters: dict[str, Any],
        scope: str,
    ) -> bool:
        """Spend a proof for exactly the operation it was bound to."""
        return self.store.consume_proof(
            proof_id,
            now=self._now(),
            user_ref=user_ref,
            session_ref=str(session_ref),
            action=action,
            parameters_hash=parameters_hash(parameters),
            binding_hash=authorization_binding_hash(action, parameters, user_ref, scope),
            scope=scope,
        )

    # ── Internals ────────────────────────────────────────────────────────────

    def _record(
        self,
        challenge_id: str,
        user_ref: str,
        action: str,
        factor: str,
        outcome: str,
        reason: str,
        *,
        score: float | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        try:
            self.store.record_attempt(
                now=self._now(),
                challenge_id=challenge_id,
                user_ref=user_ref,
                action=action,
                factor=factor,
                outcome=outcome,
                reason=reason,
                score=score,
                detail=detail,
            )
        except StepUpStorageUnavailable:
            # The attempt could not be written. That is a fact worth shouting
            # about, and it must not turn a refusal into a pass: the exception is
            # re-raised as a refusal for the caller to answer with, never
            # swallowed into a success.
            logger.exception("a step-up attempt could not be recorded (challenge %s, factor %s)", challenge_id, factor)
            raise StepUpRefusal(
                [f"attempt_not_recorded: the {factor} outcome could not be written to the ledger"]
            ) from None


def _named(factor: str, reason: str | None) -> str:
    """Name the factor in a failure, whatever wording the pluggable part used."""
    text = (reason or "").strip() or "no reason was given by the verifier"
    return text if text.startswith(factor) else f"{factor}: {text}"


def _mean_embedding(frames: Sequence[Sequence[float]]) -> list[float]:
    """One probe from several frames. Empty frames mean an empty probe, not a zero vector."""
    if not frames:
        return []
    vectors = [list(frame) for frame in frames]
    width = min(len(v) for v in vectors)
    if width == 0:
        return []
    return [sum(v[i] for v in vectors) / len(vectors) for i in range(width)]


def _as_epoch(iso: str) -> float:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except ValueError:
        return 0.0  # an unparseable expiry is treated as already expired
