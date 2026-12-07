# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Agent identity, short-lived credentials, delegation and reputation
(owner spec §4.5; AI domain 31).

A credential is a signed claim set bound to an APPROVED ``AgentSpec`` in an
``AgentRegistry``: agent id, spec version, allowed tools (a subset of the
spec's), issuer, issued/expiry times, nonce, and a delegation chain.

Signing is HMAC-SHA256 from the standard library over canonical JSON, with
``hmac.compare_digest`` for comparison. No crypto is invented here. The key
comes from the caller or ``AGENT_CREDENTIAL_SIGNING_KEY``; there is NO default
key in any environment -- without one, issue and verify both refuse.

Verification fails closed on: malformed token, bad signature (tampering),
expiry, revoked credential id, agent no longer approved (or spec version
changed), tool outside the credential, presenter not the credential's agent
(impersonation), or any link of a delegation chain that no longer verifies.

Delegation: a holder may delegate a SUBSET of its own credential's tools to
another approved agent, whose spec must also allow those tools, for a bounded
time no later than the parent's expiry. The chain of credential ids is carried
and signed; depth is limited. Revoking a parent invalidates every descendant.

Reputation: computed only from independently verified outcome events read
from ``ai.learning`` (anything with ``list_events``), never self-reported --
an event whose verifier is the agent itself is ignored.

Every issue, verification failure and revocation is appended to an audit log.
Not wired into trading.

Durability: when ``core.config_store`` is importable, the revoked set and the
audit log are written to it and reloaded on construction. A revocation whose
durable write fails is applied in memory and then REFUSED as done: ``revoke``
raises ``RevocationNotPersisted`` and logs at ERROR, because a revocation that
silently evaporates at the next restart lets the revoked credential verify
again. A failed audit write is logged at ERROR. The signing key is never
persisted: it comes only from the caller or ``AGENT_CREDENTIAL_SIGNING_KEY``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol

from ai.agent.registry import AgentRegistry, AgentRegistryError, AgentStatus

try:
    from core.config_store import config_store

    _CONFIG_STORE_AVAILABLE = True
except ImportError:
    _CONFIG_STORE_AVAILABLE = False

logger = logging.getLogger(__name__)

# ── Durable persistence keys ─────────────────────────────────────────────────
# There is deliberately no key for the signing key: it was once written here
# base64 in plaintext (DB and Redis) and never read back. A deployment that ran
# that code may still hold "agent_credentials:signing_keys" in its config
# store; that value is a live secret and should be deleted and the key rotated.
_KEY_REVOKED = "agent_credentials:revoked"
_KEY_AUDIT = "agent_credentials:audit"

SIGNING_KEY_ENV = "AGENT_CREDENTIAL_SIGNING_KEY"
_MIN_KEY_BYTES = 32
DEFAULT_TTL_SECONDS = 300.0
MAX_TTL_SECONDS = 3600.0
DEFAULT_MAX_DELEGATION_DEPTH = 2
VERIFIED_OUTCOME_EVENT = "agent_outcome_verified"


class CredentialError(Exception):
    """Base for every credential refusal."""


class SigningKeyMissing(CredentialError):
    pass


class CredentialInvalid(CredentialError):
    """Verification failed. ``reason`` is a stable machine-readable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class DelegationRefused(CredentialError):
    pass


class RevocationNotPersisted(CredentialError):
    """The revocation took effect in this process but could not be made durable.

    It is NOT done: after a restart the credential would verify again. The
    caller must retry, or treat the credential as live everywhere else.
    """


@dataclass(frozen=True)
class AgentCredential:
    credential_id: str
    agent_id: str
    agent_version: str
    tools: frozenset[str]
    issuer: str
    issued_at: float
    expires_at: float
    nonce: str
    chain: tuple[str, ...] = ()  # ancestor credential ids, root first
    delegated_by: str | None = None  # agent id of the delegator

    def claims(self) -> dict[str, Any]:
        return {
            "cid": self.credential_id,
            "sub": self.agent_id,
            "ver": self.agent_version,
            "tools": sorted(self.tools),
            "iss": self.issuer,
            "iat": self.issued_at,
            "exp": self.expires_at,
            "nonce": self.nonce,
            "chain": list(self.chain),
            "dby": self.delegated_by,
        }


@dataclass(frozen=True)
class CredentialAuditEntry:
    at: float
    action: str  # issue | delegate | verify_fail | revoke | rotate
    credential_id: str | None
    agent_id: str | None
    actor: str
    detail: Any = field(default_factory=dict)


class _EventReader(Protocol):
    def list_events(self, *, event_type: str | None = None, limit: int = 1000) -> list[Any]: ...


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _resolve_key(key: bytes | str | None) -> bytes:
    raw = key if key is not None else os.getenv(SIGNING_KEY_ENV, "")
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if len(raw) < _MIN_KEY_BYTES:
        raise SigningKeyMissing(f"{SIGNING_KEY_ENV} must be set to at least {_MIN_KEY_BYTES} bytes; refusing to sign")
    return raw


class CredentialAuthority:
    """Issues, verifies, delegates, rotates and revokes agent credentials."""

    def __init__(
        self,
        registry: AgentRegistry,
        *,
        key: bytes | str | None = None,
        issuer: str = "hopefx-agent-authority",
        clock: Callable[[], float] = time.time,
        max_delegation_depth: int = DEFAULT_MAX_DELEGATION_DEPTH,
    ) -> None:
        self._registry = registry
        self._issuer = issuer
        self._clock = clock
        self._max_depth = max_delegation_depth
        self._lock = threading.RLock()
        self._keys: list[bytes] = []  # current first; previous kept for verification until retired
        self._revoked: set[str] = set()
        self._audit: list[CredentialAuditEntry] = []

        # ── Load durable state from ConfigStore (survives restarts) ────────
        if _CONFIG_STORE_AVAILABLE:
            try:
                raw_revoked = config_store.get(_KEY_REVOKED, default=[])
                if isinstance(raw_revoked, list):
                    self._revoked = set(raw_revoked)
                raw_audit = config_store.get(_KEY_AUDIT, default=[])
                if isinstance(raw_audit, list):
                    self._audit = [
                        CredentialAuditEntry(
                            entry.get("timestamp", 0),
                            entry.get("action", ""),
                            entry.get("credential_id"),
                            entry.get("agent"),
                            entry.get("actor", ""),
                            MappingProxyType(entry.get("detail", {})),
                        )
                        for entry in raw_audit
                        if isinstance(entry, dict)
                    ]
            except Exception as exc:
                # Start with empty state and say so: revocations made before
                # this restart are not loaded.
                logger.error("CredentialAuthority: failed to load durable state: %s", exc)

        if key is not None or os.getenv(SIGNING_KEY_ENV):
            self._keys.append(_resolve_key(key))

    # -- internals -----------------------------------------------------------

    def _record(self, action: str, cid: str | None, agent: str | None, actor: str, **detail: Any) -> None:
        entry = CredentialAuditEntry(self._clock(), action, cid, agent, actor, MappingProxyType(dict(detail)))
        self._audit.append(entry)
        if _CONFIG_STORE_AVAILABLE:
            # The persisted field names ("timestamp", "agent") are what the
            # loader in __init__ reads.
            serializable = [
                {
                    "timestamp": e.at,
                    "action": e.action,
                    "credential_id": e.credential_id,
                    "agent": e.agent_id,
                    "actor": e.actor,
                    "detail": dict(e.detail),
                }
                for e in self._audit
            ]
            self._persist(_KEY_AUDIT, serializable)

    @staticmethod
    def _persist(key: str, value: Any) -> bool:
        """Write ``value`` to the config store; True only if the write succeeded.

        ``config_store.set`` returns False when its DB write fails, and may
        raise. Both are logged at ERROR and reported to the caller.
        """
        try:
            ok = config_store.set(key, value)
        except Exception as exc:
            logger.error("CredentialAuthority: durable write of %s raised: %s", key, exc)
            return False
        if ok is not True:
            logger.error("CredentialAuthority: durable write of %s failed (config_store.set returned %r)", key, ok)
            return False
        return True

    def _current_key(self) -> bytes:
        if not self._keys:
            raise SigningKeyMissing(f"{SIGNING_KEY_ENV} is not configured; refusing to issue credentials")
        return self._keys[0]

    def _sign(self, claims: dict[str, Any]) -> str:
        body = _b64(_canonical(claims))
        mac = hmac.new(self._current_key(), body.encode("ascii"), hashlib.sha256).digest()
        return f"{body}.{_b64(mac)}"

    def _fail(self, reason: str, cid: str | None, agent: str | None, presenter: str, detail: str = "") -> None:
        self._record("verify_fail", cid, agent, presenter, reason=reason, detail=detail)
        raise CredentialInvalid(reason, detail)

    def _mint(
        self, agent_id: str, version: str, tools: frozenset[str], ttl: float, chain: tuple[str, ...], dby: str | None
    ) -> tuple[AgentCredential, str]:
        now = self._clock()
        cred = AgentCredential(
            credential_id=secrets.token_hex(16),
            agent_id=agent_id,
            agent_version=version,
            tools=tools,
            issuer=self._issuer,
            issued_at=now,
            expires_at=now + ttl,
            nonce=secrets.token_hex(12),
            chain=chain,
            delegated_by=dby,
        )
        return cred, self._sign(cred.claims())

    @staticmethod
    def _ttl(ttl: float) -> float:
        if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or not 0 < ttl <= MAX_TTL_SECONDS:
            raise CredentialError(f"ttl must be in (0, {MAX_TTL_SECONDS}] seconds")
        return float(ttl)

    # -- public API ----------------------------------------------------------

    def issue(
        self, agent_id: str, *, actor: str, tools: Iterable[str] | None = None, ttl: float = DEFAULT_TTL_SECONDS
    ) -> str:
        """Issue a credential for an APPROVED agent. ``tools`` narrows the spec."""
        ttl = self._ttl(ttl)
        with self._lock:
            self._current_key()
            try:
                spec = self._registry.resolve_for_execution(agent_id)
            except AgentRegistryError as exc:
                raise CredentialError(f"cannot issue: {exc}") from exc
            wanted = spec.allowed_tools if tools is None else frozenset(tools)
            extra = sorted(wanted - spec.allowed_tools)
            if extra:
                raise CredentialError(f"tools outside {agent_id}'s spec: {extra}")
            cred, token = self._mint(agent_id, spec.version, wanted, ttl, (), None)
            self._record("issue", cred.credential_id, agent_id, actor, tools=sorted(wanted), exp=cred.expires_at)
            return token

    def _decode(self, token: str, presenter: str) -> AgentCredential:
        try:
            body, mac_text = token.split(".")
            mac = _unb64(mac_text)
        except (ValueError, AttributeError, TypeError):
            self._fail("malformed", None, None, presenter)
        if not self._keys:
            raise SigningKeyMissing(f"{SIGNING_KEY_ENV} is not configured; cannot verify")
        if not any(
            hmac.compare_digest(hmac.new(k, body.encode("ascii"), hashlib.sha256).digest(), mac) for k in self._keys
        ):
            self._fail("bad_signature", None, None, presenter)
        try:
            c = json.loads(_unb64(body))
            return AgentCredential(
                credential_id=str(c["cid"]),
                agent_id=str(c["sub"]),
                agent_version=str(c["ver"]),
                tools=frozenset(c["tools"]),
                issuer=str(c["iss"]),
                issued_at=float(c["iat"]),
                expires_at=float(c["exp"]),
                nonce=str(c["nonce"]),
                chain=tuple(c["chain"]),
                delegated_by=c["dby"],
            )
        except (ValueError, KeyError, TypeError):
            self._fail("malformed", None, None, presenter)
        raise AssertionError("unreachable")  # pragma: no cover

    def _check_live(self, cred: AgentCredential, presenter: str) -> None:
        if cred.issuer != self._issuer:
            self._fail("wrong_issuer", cred.credential_id, cred.agent_id, presenter)
        if self._clock() >= cred.expires_at:
            self._fail("expired", cred.credential_id, cred.agent_id, presenter)
        revoked = [c for c in (*cred.chain, cred.credential_id) if c in self._revoked]
        if revoked:
            self._fail("revoked", cred.credential_id, cred.agent_id, presenter, detail=revoked[0])
        try:
            spec = self._registry.resolve_for_execution(cred.agent_id)
        except AgentRegistryError as exc:
            self._fail("agent_not_approved", cred.credential_id, cred.agent_id, presenter, detail=str(exc))
        if spec.version != cred.agent_version:
            self._fail("agent_version_changed", cred.credential_id, cred.agent_id, presenter)
        if not cred.tools <= spec.allowed_tools:
            self._fail("tools_outside_spec", cred.credential_id, cred.agent_id, presenter)
        if cred.delegated_by is not None and self._registry.status(cred.delegated_by) is not AgentStatus.APPROVED:
            self._fail("delegator_not_approved", cred.credential_id, cred.agent_id, presenter)

    def verify(self, token: str, *, presenter: str, tool: str | None = None) -> AgentCredential:
        """Verify ``token`` presented by agent ``presenter`` (optionally for ``tool``)."""
        with self._lock:
            cred = self._decode(token, presenter)
            if presenter != cred.agent_id:
                self._fail("impersonation", cred.credential_id, cred.agent_id, presenter)
            self._check_live(cred, presenter)
            if tool is not None and tool not in cred.tools:
                self._fail("tool_not_in_credential", cred.credential_id, cred.agent_id, presenter, detail=tool)
            return cred

    def delegate(
        self, token: str, *, delegator: str, delegate_to: str, tools: Iterable[str], ttl: float = DEFAULT_TTL_SECONDS
    ) -> str:
        """Delegate a subset of the delegator's credential to another approved agent."""
        ttl = self._ttl(ttl)
        with self._lock:
            parent = self.verify(token, presenter=delegator)
            subset = frozenset(tools)
            if not subset:
                raise DelegationRefused("delegation must name at least one tool")
            if not subset <= parent.tools:
                raise DelegationRefused(f"not a subset of the delegator's tools: {sorted(subset - parent.tools)}")
            if delegate_to == delegator:
                raise DelegationRefused("an agent may not delegate to itself")
            chain = (*parent.chain, parent.credential_id)
            if len(chain) > self._max_depth:
                raise DelegationRefused(f"delegation depth limit {self._max_depth} reached")
            try:
                spec = self._registry.resolve_for_execution(delegate_to)
            except AgentRegistryError as exc:
                raise DelegationRefused(f"delegate is not approved: {exc}") from exc
            if not subset <= spec.allowed_tools:
                raise DelegationRefused(f"{delegate_to}'s spec does not allow {sorted(subset - spec.allowed_tools)}")
            ttl = min(ttl, parent.expires_at - self._clock())
            cred, out = self._mint(delegate_to, spec.version, subset, ttl, chain, delegator)
            self._record(
                "delegate", cred.credential_id, delegate_to, delegator, tools=sorted(subset), chain=list(chain)
            )
            return out

    def revoke(self, credential_id: str, *, actor: str, reason: str = "") -> None:
        """Revoke ``credential_id`` (and with it every delegation beneath it).

        The revocation takes effect in this process immediately, whatever
        happens next. If a durable store is configured and the write to it
        fails, ``RevocationNotPersisted`` is raised: the revocation would be
        lost at the next restart, so it is not reported as done.
        """
        with self._lock:
            self._revoked.add(credential_id)
            durable = True
            if _CONFIG_STORE_AVAILABLE:
                durable = self._persist(_KEY_REVOKED, sorted(self._revoked))
            self._record("revoke", credential_id, None, actor, reason=reason, durable=durable)
            if not durable:
                logger.error(
                    "CredentialAuthority: revocation of %s is in memory only; it will be lost at restart",
                    credential_id,
                )
                raise RevocationNotPersisted(
                    f"credential {credential_id} is revoked in this process only; the durable write failed"
                )

    def is_revoked(self, credential_id: str) -> bool:
        with self._lock:
            return credential_id in self._revoked

    def rotate(self, new_key: bytes | str, *, actor: str, keep_previous: bool = True) -> None:
        """Sign with ``new_key`` from now on; optionally keep verifying the previous key."""
        key = _resolve_key(new_key)
        with self._lock:
            self._keys = [key, *self._keys[:1]] if keep_previous else [key]
            self._record("rotate", None, None, actor, keep_previous=keep_previous)

    def audit(self) -> tuple[CredentialAuditEntry, ...]:
        with self._lock:
            return tuple(self._audit)


@dataclass(frozen=True)
class Reputation:
    agent_id: str
    verified_outcomes: int
    successes: int
    score: float | None  # Laplace-smoothed success rate; None with no evidence
    ignored_self_reported: int


def reputation(agent_id: str, reader: _EventReader, *, limit: int = 1000) -> Reputation:
    """Score an agent from independently verified outcome events (read-only).

    An event counts when its payload names ``agent_id``, a boolean ``success``,
    and a ``verified_by`` that is not the agent itself. Self-verified events are
    counted as ignored, never scored.
    """
    total = ok = ignored = 0
    for event in reader.list_events(event_type=VERIFIED_OUTCOME_EVENT, limit=limit):
        payload = getattr(event, "payload", None) or {}
        if payload.get("agent_id") != agent_id or not isinstance(payload.get("success"), bool):
            continue
        verifier = payload.get("verified_by")
        if not isinstance(verifier, str) or not verifier.strip() or verifier == agent_id:
            ignored += 1
            continue
        total += 1
        ok += payload["success"]
    score = None if total == 0 else (ok + 1) / (total + 2)
    return Reputation(agent_id, total, ok, score, ignored)


__all__ = [
    "AgentCredential",
    "CredentialAuditEntry",
    "CredentialAuthority",
    "CredentialError",
    "CredentialInvalid",
    "DelegationRefused",
    "Reputation",
    "RevocationNotPersisted",
    "SIGNING_KEY_ENV",
    "SigningKeyMissing",
    "VERIFIED_OUTCOME_EVENT",
    "reputation",
]
