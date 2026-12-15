# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Signed agent-to-agent deliberation over council readings and structured debates.

Combines ``ai.agent.credentials.CredentialAuthority``, ``ai.agent.a2a.A2AChannel``,
``ai.agent.synthesis.synthesise``, and ``ai.debate.session.debate`` so agents exchange
cryptographically authenticated, replay-protected messages and never force artificial
consensus when evidence does not separate opposing stances.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from ai.agent.a2a import A2AChannel, Delivered, seal
from ai.agent.credentials import CredentialAuthority
from ai.agent.registry import AgentRegistry
from ai.agent.synthesis import Recommendation, synthesise
from ai.council.session import SUBJECT as COUNCIL_SUBJECT, Reading
from ai.debate.evidence import Evidence, EvidenceQuality
from ai.debate.session import DebateResult, Position, debate

DELIBERATION_INTENTS: tuple[str, ...] = (
    "council.reading",
    "debate.position",
    "debate.challenge",
    "deliberation.synthesis",
)


def _rec_dict(rec: Recommendation | None) -> dict[str, Any] | None:
    if rec is None:
        return None
    return {
        "headline": rec.headline,
        "severity": rec.severity,
        "confidence": rec.confidence,
        "disagreements": list(rec.disagreements),
        "unresolved": list(rec.unresolved),
        "unmapped": list(rec.unmapped),
        "contributing": list(rec.contributing),
    }


class A2ADeliberationSession:
    """In-process signed A2A mailbox bus for governed multi-agent deliberation."""

    def __init__(
        self,
        registry: AgentRegistry,
        authority: CredentialAuthority,
        *,
        signing_key: bytes | str,
        participants: Iterable[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._registry = registry
        self._authority = authority
        self._signing_key = signing_key
        self._clock = clock
        self._lock = threading.Lock()
        self._seq: dict[tuple[str, str], int] = {}
        self._channel = A2AChannel(authority, intents=DELIBERATION_INTENTS, key=signing_key, clock=clock)
        verified_participants: list[str] = []
        for agent_id in participants:
            registry.resolve_for_execution(agent_id)
            self._channel.open_mailbox(agent_id)
            verified_participants.append(agent_id)
        self.participants: tuple[str, ...] = tuple(verified_participants)

    @property
    def channel(self) -> A2AChannel:
        return self._channel

    def issue_participant_credential(self, agent_id: str, *, actor: str, ttl: float = 300.0) -> str:
        """Issue a short-lived HMAC credential bound to an approved participant."""
        return self._authority.issue(agent_id, actor=actor, ttl=ttl)

    def _next_seq(self, conversation_id: str, sender: str) -> int:
        with self._lock:
            nxt = self._seq.get((conversation_id, sender), 0) + 1
            self._seq[(conversation_id, sender)] = nxt
            return nxt

    def _send(
        self,
        *,
        sender: str,
        recipient: str,
        conversation_id: str,
        intent: str,
        body: Mapping[str, Any],
        credential: str,
        ttl: float = 60.0,
    ) -> Delivered:
        seq = self._next_seq(conversation_id, sender)
        envelope = seal(
            sender=sender,
            recipient=recipient,
            conversation_id=conversation_id,
            seq=seq,
            intent=intent,
            body=body,
            credential=credential,
            key=self._signing_key,
            ttl=ttl,
            clock=self._clock,
        )
        return self._channel.deliver(envelope)

    def send_council_reading(
        self,
        sender: str,
        recipient: str,
        conversation_id: str,
        reading: Reading,
        *,
        credential: str,
    ) -> Delivered:
        """Seal and deliver one ``Reading`` under the ``council.reading`` intent."""
        payload = {
            "department": reading.department,
            "action": reading.action,
            "stance": reading.stance,
            "severity": reading.severity,
            "summary": reading.summary,
            "topic": reading.topic,
        }
        return self._send(
            sender=sender,
            recipient=recipient,
            conversation_id=conversation_id,
            intent="council.reading",
            body=payload,
            credential=credential,
        )

    def send_debate_position(
        self,
        sender: str,
        recipient: str,
        conversation_id: str,
        position: Position,
        *,
        credential: str,
        challenge: bool = False,
    ) -> Delivered:
        """Seal and deliver one ``Position`` under ``debate.position`` or ``debate.challenge``."""
        payload = {
            "agent": position.agent,
            "stance": position.stance,
            "argument": position.argument,
            "evidence": [
                {
                    "claim": ev.claim,
                    "source": ev.source,
                    "quality": ev.quality.value,
                    "observed_at": ev.observed_at.isoformat() if ev.observed_at is not None else None,
                }
                for ev in position.evidence
            ],
        }
        return self._send(
            sender=sender,
            recipient=recipient,
            conversation_id=conversation_id,
            intent="debate.challenge" if challenge else "debate.position",
            body=payload,
            credential=credential,
        )

    def synthesize_council_mailbox(self, recipient: str, *, subject: str = COUNCIL_SUBJECT) -> dict[str, Any]:
        """Drain verified council readings for ``recipient`` and synthesize them without hiding dissent."""
        delivered = self._channel.receive(recipient)
        readings: list[Reading] = []
        verified_senders: list[str] = []
        credential_ids: list[str] = []
        fenced: list[str] = []
        for item in delivered:
            if item.envelope.intent != "council.reading":
                continue
            body = item.envelope.body
            readings.append(
                Reading(
                    department=str(body["department"]),
                    action=str(body["action"]),
                    stance=str(body["stance"]),
                    severity=str(body["severity"]),
                    summary=str(body["summary"]),
                    topic=str(body.get("topic") or ""),
                )
            )
            verified_senders.append(item.envelope.sender)
            credential_ids.append(item.credential_id)
            fenced.append(item.as_prompt_data())
        rec = synthesise(subject=subject, findings=[r.as_finding() for r in readings]) if readings else None
        return {
            "subject": subject,
            "readings": [asdict(r) for r in readings],
            "synthesis": _rec_dict(rec),
            "verified_senders": verified_senders,
            "credential_ids": credential_ids,
            "fenced_envelopes": fenced,
        }

    def resolve_debate_mailbox(
        self,
        recipient: str,
        *,
        subject: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Drain verified debate envelopes for ``recipient`` and weigh them via ``ai.debate.session.debate``."""
        delivered = self._channel.receive(recipient)
        positions: list[Position] = []
        verified_senders: list[str] = []
        credential_ids: list[str] = []
        fenced: list[str] = []
        for item in delivered:
            if item.envelope.intent not in {"debate.position", "debate.challenge"}:
                continue
            body = item.envelope.body
            ev_list: list[Evidence] = []
            for raw_ev in body.get("evidence", ()):
                obs_raw = raw_ev.get("observed_at")
                obs = None
                if obs_raw:
                    parsed = datetime.fromisoformat(str(obs_raw))
                    obs = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
                ev_list.append(
                    Evidence(
                        claim=str(raw_ev["claim"]),
                        source=str(raw_ev["source"]),
                        quality=EvidenceQuality(str(raw_ev["quality"])),
                        observed_at=obs,
                    )
                )
            positions.append(
                Position(
                    agent=str(body["agent"]),
                    stance=str(body["stance"]),
                    argument=str(body["argument"]),
                    evidence=tuple(ev_list),
                )
            )
            verified_senders.append(item.envelope.sender)
            credential_ids.append(item.credential_id)
            fenced.append(item.as_prompt_data())
        result: DebateResult = debate(
            subject=subject,
            positions=positions,
            now=now if now is not None else datetime.fromtimestamp(self._clock(), tz=UTC),
        )
        return {
            **result.as_dict(),
            "prose": result.as_prose(),
            "resolved": result.resolved,
            "verified_senders": verified_senders,
            "credential_ids": credential_ids,
            "fenced_envelopes": fenced,
        }


__all__ = ["A2ADeliberationSession", "DELIBERATION_INTENTS"]
