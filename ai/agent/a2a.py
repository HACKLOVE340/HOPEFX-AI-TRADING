# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Agent-to-agent messages: a signed envelope bound to the sender's credential (crosswalk 3.6.17).

An ``Envelope`` carries sender, recipient, conversation, sequence number, nonce,
timestamps, an intent and a JSON body, plus the sender's agent credential
token (``ai.agent.credentials``) and an HMAC-SHA256 over all of it.

``A2AChannel.deliver`` accepts an envelope only if:

* the sender's credential verifies for that sender (not revoked, not expired,
  agent still APPROVED -- ``CredentialAuthority.verify`` with ``presenter``);
* the envelope HMAC verifies under the channel key (``AGENT_MESSAGE_SIGNING_KEY``,
  no default) -- any tampered field fails;
* the intent is on the channel's allowlist and the recipient is a registered
  mailbox;
* it is not expired, not from the future, its nonce has not been seen, and its
  sequence number is strictly greater than the last one from that sender in
  that conversation (replay and reordering refused).

Delivered bodies are DATA: ``Delivered.as_prompt_data`` fences them through
``ai.guardrails.untrusted.guard``. Transport is in-process; there is no network.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from ai.agent.credentials import CredentialAuthority, CredentialError
from ai.guardrails.untrusted import guard

SIGNING_KEY_ENV = "AGENT_MESSAGE_SIGNING_KEY"
MAX_TTL_SECONDS = 300.0
MIN_KEY_BYTES = 32
CLOCK_SKEW_SECONDS = 5.0


class MessageRefused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Envelope:
    sender: str
    recipient: str
    conversation_id: str
    seq: int
    intent: str
    body: Mapping[str, Any]
    credential: str
    sent_at: float
    expires_at: float
    nonce: str
    signature: str = ""

    def signing_bytes(self) -> bytes:
        d = asdict(self)
        d.pop("signature")
        return json.dumps(d, sort_keys=True, separators=(",", ":"), default=str).encode()


def _key(key: bytes | str | None) -> bytes:
    raw = key if key is not None else os.getenv(SIGNING_KEY_ENV, "")
    raw = raw.encode() if isinstance(raw, str) else raw
    if len(raw) < MIN_KEY_BYTES:
        raise MessageRefused("signing_key_missing")
    return raw


def seal(
    *,
    sender: str,
    recipient: str,
    conversation_id: str,
    seq: int,
    intent: str,
    body: Mapping[str, Any],
    credential: str,
    key: bytes | str | None = None,
    ttl: float = 60.0,
    clock: Callable[[], float] = time.time,
) -> Envelope:
    if not 0 < ttl <= MAX_TTL_SECONDS:
        raise MessageRefused("bad_ttl")
    k = _key(key)
    now = clock()
    env = Envelope(
        sender,
        recipient,
        conversation_id,
        int(seq),
        intent,
        dict(body),
        credential,
        now,
        now + ttl,
        secrets.token_hex(16),
    )
    sig = hmac.new(k, env.signing_bytes(), hashlib.sha256).hexdigest()
    return Envelope(**{**asdict(env), "signature": sig})


@dataclass(frozen=True)
class Delivered:
    envelope: Envelope
    credential_id: str

    def as_prompt_data(self) -> str:
        e = self.envelope
        return guard(json.dumps(dict(e.body), sort_keys=True), f"a2a:{e.sender}->{e.recipient}:{e.intent}").fenced


@dataclass
class _ConvState:
    last_seq: int = -1


@dataclass(frozen=True)
class AuditEntry:
    at: float
    sender: str
    recipient: str
    intent: str
    accepted: bool
    reason: str


class A2AChannel:
    def __init__(
        self,
        authority: CredentialAuthority,
        *,
        intents: Iterable[str],
        key: bytes | str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._auth = authority
        self._key = _key(key)
        self._intents = frozenset(intents)
        self._clock = clock
        self._lock = threading.Lock()
        self._mailboxes: dict[str, list[Delivered]] = {}
        self._seen: dict[str, float] = {}
        self._conv: dict[tuple[str, str], _ConvState] = {}
        self.audit: list[AuditEntry] = []

    def open_mailbox(self, agent_id: str) -> None:
        self._mailboxes.setdefault(agent_id, [])

    def _refuse(self, env: Envelope, reason: str) -> None:
        self.audit.append(AuditEntry(self._clock(), env.sender, env.recipient, env.intent, False, reason))
        raise MessageRefused(reason)

    def deliver(self, env: Envelope) -> Delivered:
        with self._lock:
            expected = hmac.new(self._key, env.signing_bytes(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, env.signature or ""):
                self._refuse(env, "bad_signature")
            try:
                cred = self._auth.verify(env.credential, presenter=env.sender)
            except CredentialError as exc:
                self._refuse(env, f"credential:{getattr(exc, 'reason', type(exc).__name__)}")
            now = self._clock()
            if env.expires_at <= now:
                self._refuse(env, "expired")
            if env.sent_at > now + CLOCK_SKEW_SECONDS or env.expires_at - env.sent_at > MAX_TTL_SECONDS:
                self._refuse(env, "bad_timestamps")
            if env.intent not in self._intents:
                self._refuse(env, "intent_not_allowed")
            if env.recipient not in self._mailboxes or env.recipient == env.sender:
                self._refuse(env, "unknown_recipient")
            self._seen = {n: exp for n, exp in self._seen.items() if exp > now}
            if env.nonce in self._seen:
                self._refuse(env, "replay")
            state = self._conv.setdefault((env.conversation_id, env.sender), _ConvState())
            if env.seq <= state.last_seq:
                self._refuse(env, "out_of_order")
            self._seen[env.nonce] = env.expires_at
            state.last_seq = env.seq
            delivered = Delivered(env, cred.credential_id)
            self._mailboxes[env.recipient].append(delivered)
            self.audit.append(AuditEntry(now, env.sender, env.recipient, env.intent, True, "accepted"))
            return delivered

    def receive(self, agent_id: str) -> list[Delivered]:
        with self._lock:
            box = self._mailboxes.get(agent_id)
            if box is None:
                raise MessageRefused("unknown_recipient")
            out, box[:] = list(box), []
            return out
